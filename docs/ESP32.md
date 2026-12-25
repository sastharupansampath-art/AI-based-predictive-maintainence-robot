# Stationary ESP32 protocol v1

Keep traction isolated. Build with `pio run -d firmware/esp32`. Review [wiring](HARDWARE.md) before connecting a board. Use the [wire contract](../contracts/README.md) and [host codec](../src/pm_robot/adapters/serial_device.py) for exact framing and field order.

1. Open the dedicated USB port at 115200 8N1. Allow for a board reset. Send a STOP frame with a fresh uint32 sequence to synchronize. Check the echoed sequence and version.
2. Increment the sequence modulo 2³² for each SAMPLE. CRC-16/CCITT-FALSE covers the JSON bytes before the asterisk. Append four uppercase hex digits and LF. Allow 159 request bytes before LF. Firmware uses a 480-byte JSON buffer and the host limits frames to 512 bytes.
3. The nominal interval is 48,000 µs divided by 24 samples, or 2 ms. Compare reported jitter and span with an independent timing trace before interpreting vibration. Check reset reason, missing-channel mask, range timeout, error counts and unsigned tick changes. Treat nulls as missing. Follow [calibration](CALIBRATION.md) before using measured values.
4. A 300 ms command gap invalidates synchronization. On timeout, CRC failure, unexpected sequence or reset, stop acquisition, inspect the board and resynchronize with STOP before a fresh inspection. Never replay an interrupted run.

Only STOP and SAMPLE are supported. STOP synchronizes the sensing protocol. It cannot interrupt traction power. The mock drive protocol has no firmware implementation. See [bench checks](SAFETY.md).
