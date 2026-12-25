#pragma once
// No traction GPIO is assigned. Leave motor power isolated.
constexpr size_t sampleCount=24;
constexpr unsigned sampleWindowUs=48000;
static_assert(sampleCount>=2 && sampleCount<=128 && sampleWindowUs>=sampleCount && sampleWindowUs<200000,"window bounds");
constexpr int encoderPins[] = {34,35,36,39};
constexpr int triggerPin=27, echoPin=32, sdaPin=21, sclPin=22;
constexpr float accelScale=1, tempOffset=0, currentScale=1, voltageScale=1;
constexpr unsigned timeoutMs=300;
