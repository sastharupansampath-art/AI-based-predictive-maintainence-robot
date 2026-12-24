#pragma once
// Provisional. Each channel uses two logic inputs with both LOW disabled.
constexpr int outputs[] = {13,14,16,17,18,19,25,26};
constexpr int encoderPins[] = {34,35,36,39};
constexpr int triggerPin=27, echoPin=32, sdaPin=21, sclPin=22;
constexpr float accelScale=1, tempOffset=0, currentScale=1, voltageScale=1;
constexpr unsigned timeoutMs=300;
