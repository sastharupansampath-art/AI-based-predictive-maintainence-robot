# January bench checklist

The physical mode is a stationary sensor gateway. Place the robot at the station before starting. The firmware assigns no traction GPIOs. Floating inputs cannot guarantee a safe driver state. Use an independent normally disabled enable circuit and a physical emergency stop. Do not energize traction from this prototype.

|ESP32 DevKit V1 signal|Provisional GPIO|
|---|---|
|I²C SDA / SCL|21 / 22|
|HC-SR04 trigger / echo|27 / 32|
|Encoder inputs, rising edge counts|34, 35, 36, 39|

1. Confirm Pi model, ESP32 board variant, pin conflicts, driver truth table, motor stall current, driver continuous and transient ratings and protected 2S pack compatibility. Provide suitable fuses, BMS, compatible charger and regulated Pi rail. No ratings have been established.
2. Level shift 5 V signals including ultrasonic echo. Use external pull resistors on input-only encoder pins. Check logic grounds, I²C pull-up voltage and wire routing with power isolated.
3. Fit the MPU6050 firmly to the test motor. Check X orientation and mounting resonance. Align MLX90614 field of view. Install INA219 in series in the monitored motor supply path with correct polarity and a verified shunt rating. Compare against references before adjusting board.h gains. The sample window is short and unsuitable for spectral diagnosis.
4. Build with PlatformIO. Inspect outputs on a disconnected board first. Verify reset, watchdog, 300 ms disable timeout, serial unplug, missing sensor and obstacle cases. Validate encoder counts externally. Arduino watchdog settings need bench confirmation. An I²C device may return plausible but incorrect data after disconnection.
5. On the host set PM_MODE=hardware for API and gateway. Set PM_SERIAL to the confirmed port and use a fresh PM_DB for physical data. Start apps/hardware.py instead of simulation after the board boots. Only normal inspection is permitted. Verify readings against instruments, retrain thresholds and baseline, and record test evidence before powered movement work.

## Physical status — NOT VERIFIED

The pin list records pre-existing firmware assumptions only. No board-specific wiring diagram is approved. Do not connect a driver from this table without the actual board schematic, input thresholds and enable polarity.

- [ ] Record Pi model, ESP32 variant, pack protection, fuse, regulator peak current and common ground measurements.
- [ ] Check signal levels with an instrument, including UART, I²C pull-ups and ultrasonic echo divider. Verify provisional addresses 0x68, 0x5A and 0x40 before sampling.
- [ ] Check each encoder for bouncing, logic voltage, count per wheel revolution and direction. The present single-channel counts are unsigned and cannot resolve direction. Do not apply simulated wheel dimensions to physical odometry.
- [ ] With traction disconnected, measure all driver outputs during reset, a corrupt frame, a missing heartbeat exceeding 300 ms and a watchdog reset. Confirm a fresh STOP is required after timeout. Disconnect one sensor at a time and check null values and diagnostic bits.
- [ ] Check independent emergency cutoff with a safe test load, even with the controller unpowered. Require manual reset. Review motor driver stall margins and protection before permitting any powered motion.
- [ ] Record scope traces, board revisions, firmware hash, reference readings and acceptance signatures separately. No hardware test can be inferred from compilation or pseudo-terminal checks.

## Acquisition limits

The 24-point X-axis window measures mean-removed RMS and peak only. sampleCount and sampleWindowUs in board.h determine the requested schedule. At default 48 ms the nominal polling target is 500 Hz. Actual conversion rate, bandwidth and timing are NOT VERIFIED. Compute observed host-visible polling rate as (samples minus one) times 1,000,000 divided by span_us. jitter_us is maximum absolute interval error. Confirm conversion timing with the IMU data-ready signal and a logic analyzer, check aliasing and missed conversions, increase window size only after checking SRAM, serial timing and the 300 ms timeout. Do not infer vibration faults from this short unvalidated window.

MLX90614 uses object temperature, not ambient. Compare against a reference surface with documented emissivity, distance and field of view. Verify bus response and thermal equilibrium before adjusting tempOffset. INA219 library defaults are not proof of shunt or motor compatibility. Measure shunt, gain and conversion range, reject reverse current for this unidirectional acquisition profile, verify against an isolated meter. Range timeout returns null, never free space. Echo must be level shifted. Firmware uses a pulse timeout, not a verified calibrated operating range. No sensor driver can guarantee detection of plausible bias.

Before clearing the stationary latch, confirm the intended asset and position visually with traction isolated. Follow the [Pi procedure](PI.md), [serial checks](ESP32.md), [encoder measurements](ENCODERS.md) and [independent cutoff tests](SAFETY.md). Record results in the [acceptance checklist](ACCEPTANCE.md).
