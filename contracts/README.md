# Version 1 protocols

Use JSON UTF-8. Both schemas reject unknown envelope keys. The lab has one robot rover and asset motor. UTC event timestamps may be at most 5 s old or 2 s ahead on arrival. Synchronize clocks. A packet belongs to one active inspection and configured source mode. Sequence numbers start at zero and increase within the configured window count. Gaps can be ingested but prevent a complete result. Unique message IDs protect against redelivery across runs. Received time is stamped by the API.

|Measurement|Unit|
|---|---|
|vibration_rms, vibration_peak|m/s²|
|temperature|°C|
|motor_current|A|
|motor_voltage|V|
|obstacle_distance|m|

Each entry has value and quality (good, missing, invalid). Omitted values or non-good indicators lead to UNKNOWN. Safety clearance loss stops acquisition. Reject malformed or nonfinite numbers at ingress.

## MQTT 5

Under pm/v1/lab/rover/, commands/inspection and commands/stop carry inspection_command.v1. The gateway sends telemetry.v1 to telemetry and sends inspection_id and status to results/inspection. Terminal status includes completed, blocked, failed, stopped, disconnected, interrupted and timeout. H14 also carries application receipts on this topic. See [delivery protocol](../docs/ARCHITECTURE.md#h14-delivery-protocol). Only state is retained. It carries status, mode and normally time. An offline will covers unexpected disconnects. Messages expire after five seconds. QoS 1 is required. A disconnected worker resubscribes on reconnect. Only journaled terminal evidence has application-level periodic replay.

## ESP32 USB

115200 baud 8N1. Send compact JSON bytes, an asterisk, four uppercase hexadecimal CRC-16/CCITT-FALSE digits over the JSON only, and LF. The host limits replies to 512 bytes. Requests must fit 159 bytes before LF. Use the frame and decode functions in src/pm_robot/adapters/serial_device.py. Requests contain v (1), seq (unsigned integer) and cmd (STOP or SAMPLE). The device echoes v and seq. SAMPLE adds ms, ticks in pin order and values ordered as RMS, peak, temperature, current, voltage and distance. Null represents missing data. Malformed frames are discarded. The gateway applies a 400 ms read timeout and fails the inspection on a broken response.

## Processing and recovery

Heartbeats arrive every 500 ms. An offline will or four seconds without fresh state disables starts and aborts ongoing work. MQTT 5 QoS 1 defaults to broker acknowledgement and Paho transport retries with 1–8 second reconnect delay. Transport acknowledgement does not guarantee a database commit. The worker returns after processing or recording a rejection, avoiding poison-message loops. The API stores rejection time, route and exception class in rejected without copying untrusted payloads. If storage fails it logs a dead_letter_unavailable event. Inspect this table locally and correct the producer. Never replay motion commands. After bounded automated delivery attempts, a terminal failure requires a new inspection. No unbounded retries or offline historical replay.

The hardened v1 firmware requires STOP to synchronize a new 32-bit sequence. SAMPLE must increment by one modulo 2^32. A 300 ms command gap invalidates synchronization. Stop and begin a fresh inspection after failure. The device also returns reset (ESP reset reason) and missing (bit values 1 acceleration, 2 infrared, 4 electrical, 8 range). Null values remain authoritative. A missing range blocks acquisition. Optional diagnostics carry ticks, reset, masks, echo timeout, firmware version, sampling span, jitter and error counts. Legacy packets can omit this object.

## H14 result receipts

On results/inspection the gateway sends inspection_id, action, digest (SHA-256 of sorted-key Python JSON with default separators), time and reason. Progress uses phase received or started. Terminal events add result_id and either inspection status, phase rejected, or stop phase completed. Exact retries return the original event. For terminal evidence the API publishes commands/confirm containing inspection_id, action, digest, result_id and outcome (the exact terminal status or phase). This is a separate receipt envelope under the existing commands/+ ACL. Never route it to a device. The v1 sensor packet is unchanged.
