#include <Arduino.h>
#include <Wire.h>
#include <ArduinoJson.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_MLX90614.h>
#include <Adafruit_INA219.h>
#include <esp_task_wdt.h>
#include "board.h"

Adafruit_MPU6050 imu;
Adafruit_MLX90614 ir;
Adafruit_INA219 power;
bool haveImu, haveIr, havePower;
portMUX_TYPE tickLock=portMUX_INITIALIZER_UNLOCKED;
uint32_t rxErrors=0;
volatile uint32_t ticks[4]={};
unsigned lastCommand=0;
char line[160];
size_t used=0;
bool overflow=false;
uint32_t expectedSeq=0;
bool synced=false;
bool present(uint8_t address){
  Wire.beginTransmission(address);
  return Wire.endTransmission()==0;
}

void IRAM_ATTR edge(void *p){ portENTER_CRITICAL_ISR(&tickLock); ticks[(uintptr_t)p]++; portEXIT_CRITICAL_ISR(&tickLock); }
void disableMotors(){ /* No physical driver compiled. */ }

uint16_t crc(const char *s){
  uint16_t c=0xffff;
  while(*s){
    c^=(uint16_t)(uint8_t)*s++ << 8;
    for(int n=0;n<8;n++) c=(c&0x8000)?(c<<1)^0x1021:c<<1;
  }
  return c;
}
float distance(){
  digitalWrite(triggerPin,LOW); delayMicroseconds(2);
  digitalWrite(triggerPin,HIGH); delayMicroseconds(10);
  digitalWrite(triggerPin,LOW);
  unsigned long us=pulseIn(echoPin,HIGH,24000);
  return us ? us*.0001715f : NAN;
}
void vibration(float &rms,float &peak,JsonDocument &reply){
  if(!haveImu || !present(0x68)) return;
  float samples[sampleCount],mean=0;
  const unsigned target=sampleWindowUs/sampleCount;
  uint32_t start=micros(),last=start,jitter=0;
  size_t n=0;
  for(float &v:samples){
    while(micros()-start<n*target)delayMicroseconds(20);
    uint32_t ts=micros();
    if(n)jitter=max(jitter,(uint32_t)abs((int)(ts-last)-(int)target));
    last=ts;
    n++;
    sensors_event_t a,g,t;
    if(!imu.getEvent(&a,&g,&t))return;
    v=a.acceleration.x*accelScale;
    mean+=v/sampleCount;
  }
  reply["samples"]=n;
  reply["span_us"]=last-start;
  reply["jitter_us"]=jitter;
  if(!present(0x68) || !isfinite(mean))return;
  rms=peak=0;
  for(float v:samples){
    float x=fabs(v-mean);
    peak=max(peak,x);
    rms+=x*x/sampleCount;
  }
  rms=sqrt(rms);
}
void sample(JsonDocument &reply){
  unsigned start=millis();
  float rms=NAN,peak=NAN;
  vibration(rms,peak,reply);
  JsonArray values=reply["values"].to<JsonArray>();
  values.add(rms); values.add(peak);
  float temp=haveIr && present(0x5A)?ir.readObjectTempC()+tempOffset:NAN;
  if(temp < -70 || temp > 380) temp=NAN;
  values.add(temp);
  const bool electrical=havePower && present(0x40);
  float current=electrical?power.getCurrent_mA()*.001f*currentScale:NAN;
  if(!power.success() || current<0)current=NAN;
  float volts=electrical?power.getBusVoltage_V()*voltageScale:NAN;
  if(!power.success() || volts<0)volts=NAN;
  values.add(current);
  values.add(volts);
  float clearance=distance();
  reply["echo_timeout"]=!isfinite(clearance);
  if(clearance<=0 || clearance>24000*.0001715f)clearance=NAN;
  values.add(clearance);
  reply["invalid"]=(!isfinite(temp)&&haveIr?2:0)|(electrical&&(!isfinite(current)||!isfinite(volts))?4:0);
  reply["missing"]=(!isfinite(rms)?1:0)|(!isfinite(temp)?2:0)|(!isfinite(current)||!isfinite(volts)?4:0)|(!isfinite(clearance)?8:0);
  reply["ms"]=millis()-start;
  JsonArray counts=reply["ticks"].to<JsonArray>();
  uint32_t snapshot[4];
  portENTER_CRITICAL(&tickLock);
  for(int j=0;j<4;j++)snapshot[j]=ticks[j];
  portEXIT_CRITICAL(&tickLock);
  for(auto count:snapshot)counts.add(count);
}
void process(){
  disableMotors();
  rxErrors++;
  char *tag=strchr(line,'*');
  if(!tag || strlen(tag+1)!=4)return;
  *tag++=0;
  char expected[5];
  snprintf(expected,sizeof expected,"%04X",crc(line));
  if(strcmp(expected,tag))return;
  JsonDocument d,reply;
  if(deserializeJson(d,line)||d.size()!=3||!d["v"].is<int>()||d["v"].as<int>()!=1||!d["seq"].is<uint32_t>())return;
  const char *cmd=d["cmd"]|"";
  if(strcmp(cmd,"STOP") && strcmp(cmd,"SAMPLE"))return;
  const uint32_t seq=d["seq"].as<uint32_t>();
  if(!strcmp(cmd,"SAMPLE") && (!synced || seq!=expectedSeq))return;
  rxErrors--;
  reply["rx_errors"]=rxErrors;
  reply["firmware"]="bench-1.1";
  synced=true;
  expectedSeq=seq+1;
  lastCommand=millis();
  reply["reset"]=(int)esp_reset_reason();
  reply["v"]=1;reply["seq"]=d["seq"].as<uint32_t>();
  if(!strcmp(cmd,"SAMPLE"))sample(reply);
  char buf[480];
  if(measureJson(reply)>=sizeof buf)return;
  serializeJson(reply,buf,sizeof buf);
  Serial.printf("%s*%04X\n",buf,crc(buf));
}
void setup(){
  disableMotors();
  pinMode(triggerPin,OUTPUT);pinMode(echoPin,INPUT);
  for(uintptr_t j=0;j<4;j++){
    pinMode(encoderPins[j],INPUT);
    attachInterruptArg(encoderPins[j],edge,(void*)j,RISING);
  }
  Serial.begin(115200);
  Wire.begin(sdaPin,sclPin);
  Wire.setTimeOut(20);
  esp_task_wdt_init(3,true);
  esp_task_wdt_add(NULL);
  haveImu=imu.begin();
  haveIr=ir.begin();
  havePower=power.begin();
}
void loop(){
  if(millis()-lastCommand>=timeoutMs){disableMotors(); synced=false;}
  if(Serial.available()){
    char c=Serial.read();
    if(c=='\n'){
      line[used]=0;
      if(!overflow)process();else rxErrors++;
      used=0;overflow=false;
    }else if(!c||used>=sizeof(line)-1){overflow=true;disableMotors();}
    else line[used++]=c;
  }else delay(1);
  esp_task_wdt_reset();
}
