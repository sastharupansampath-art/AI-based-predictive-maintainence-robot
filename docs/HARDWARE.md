# January bench checklist

The physical mode is a stationary sensor gateway. Place the robot at the station before starting. The firmware always drives the proposed direction inputs LOW and has no motion command. Verify that LOW disables the selected drivers before connecting them. Use an independent normally disabled enable circuit and a physical emergency stop. Do not energize traction from this prototype.

|ESP32 DevKit V1 signal|Provisional GPIO|
|---|---|
|I²C SDA / SCL|21 / 22|
|HC-SR04 trigger / echo|27 / 32|
|Encoder inputs, rising edge counts|34, 35, 36, 39|
|Motor logic pairs|13/14, 16/17, 18/19, 25/26|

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
