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

void IRAM_ATTR edge(void *p){ ticks[(uintptr_t)p]++; }
void disableMotors(){ for(int pin:outputs) digitalWrite(pin,LOW); }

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
void vibration(float &rms,float &peak){
  if(!haveImu || !present(0x68)) return;
  float samples[24],mean=0;
  for(float &v:samples){
    sensors_event_t a,g,t;
    if(!imu.getEvent(&a,&g,&t))return;
    v=a.acceleration.x*accelScale;
    mean+=v/24;
    delay(2);
  }
  rms=peak=0;
  for(float v:samples){
    float x=fabs(v-mean);
    peak=max(peak,x);
    rms+=x*x/24;
  }
  rms=sqrt(rms);
}
void sample(JsonDocument &reply){
  unsigned start=millis();
  float rms=NAN,peak=NAN;
  vibration(rms,peak);
  JsonArray values=reply["values"].to<JsonArray>();
  values.add(rms); values.add(peak);
  float temp=haveIr && present(0x5A)?ir.readObjectTempC()+tempOffset:NAN;
  if(temp < -70 || temp > 380) temp=NAN;
  values.add(temp);
  const bool electrical=havePower && present(0x40);
  values.add(electrical?power.getCurrent_mA()*.001f*currentScale:NAN);
  values.add(electrical?power.getBusVoltage_V()*voltageScale:NAN);
  float clearance=distance();
  values.add(clearance);
  reply["missing"]=(!isfinite(rms)?1:0)|(!isfinite(temp)?2:0)|(!electrical?4:0)|(!isfinite(clearance)?8:0);
  reply["ms"]=millis()-start;
  JsonArray counts=reply["ticks"].to<JsonArray>();
  for(int j=0;j<4;j++) counts.add((uint32_t)ticks[j]);
}
void process(){
  disableMotors();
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
  for(int pin:outputs){pinMode(pin,OUTPUT);digitalWrite(pin,LOW);}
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
      if(!overflow)process();
      used=0;overflow=false;
    }else if(!c||used>=sizeof(line)-1){overflow=true;disableMotors();}
    else line[used++]=c;
  }else delay(1);
  esp_task_wdt_reset();
}
