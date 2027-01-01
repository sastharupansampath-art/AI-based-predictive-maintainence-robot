# Synthetic benchmark

Seed 897. 300 normal windows and 100 each vibration, heat and load. No real machine data. Columns below use [TN, FP, FN, TP].

- forest [300, 0, 221, 79], precision 1.0000, recall 0.2633, false-positive rate 0.0000

- combined [300, 0, 0, 300], precision 1.0000, recall 1.0000, false-positive rate 0.0000

Local p95 inference 4.58 ms. Validation, assessment and SQLite commit together p95 11.15 ms. Excludes network and browser.

Local simulation delivered 100 rows at 9.99 Hz. Event creation to DOM change for 25 distinct displayed frames was 138 ms p95, 208 ms maximum.

The short repeated run completed six default 100-window inspections in 66.6 seconds including simulated approaches. The extended run is recorded below. Run scripts/soak.py with its default 7200-second duration on an isolated demo. The browser displays the latest available sample per SSE interval, so DOM age does not measure the delivery latency of every stored sample.

## M3 synthetic rerun

Seed 897. 300 normal windows and 100 each vibration, heat and load. No real machine data. Columns below use [TN, FP, FN, TP].

- forest [300, 0, 221, 79], precision 1.0000, recall 0.2633, false-positive rate 0.0000

- combined [300, 0, 0, 300], precision 1.0000, recall 1.0000, false-positive rate 0.0000

Local p95 inference 4.94 ms. Validation, assessment and SQLite commit together p95 10.64 ms. Excludes network and browser.

## Dashboard v1 rerun

Local simulation delivered 100 rows at 10.00 Hz. Event creation to DOM change for 26 distinct displayed frames was 215 ms p95, 338 ms maximum.

## Two-hour reliability run · December 24, 2026

The Linux functional simulator ran against an isolated SQLite database with the real Mosquitto broker. The test cycled through normal, increased load, excess vibration and overheating. Each inspection included approach and 100 acquisition windows at the default 10 Hz. The final inspection finished just beyond the 7,200-second target.

| Measure | Observed |
|---|---:|
| Elapsed time | 7,205.63 s |
| Completed inspections | 652 of 652 |
| Completed per scenario | 163 |
| Expected, accepted and uniquely stored messages | 65,200 each |
| Inspection failures | 0 (0%) |
| MQTT errors and reconnects | 0 each |
| Rejected records | 0 |
| Mean API CPU use, one logical core = 100% | 7.26% |
| API RSS at start | 139,399,168 bytes |
| Highest sampled API RSS | 152,236,032 bytes |
| API RSS at last sample | 124,731,392 bytes |
| SQLite file growth including WAL and shared memory | 95,887,360 bytes |

CPU and RSS cover the API process only. RSS was sampled after each inspection, so brief peaks may be higher. The run did not inject broker outages. Recovery was exercised separately. Results apply to this synthetic workload only.

## Hardening evidence boundary

The earlier two-hour soak (652 inspections, 65,200 readings) is retained as the baseline. The hardening regression exercised six simultaneous HTTP clients and a separate eight-scenario demo. Neither measures sustained throughput on the new revision. The nominal 500 Hz firmware sampling schedule still requires timing and sensor bandwidth measurements. Pi resource use and physical stopping distance remain unmeasured.

## H14 evaluation scope

Earlier benchmark numbers describe generated scenarios only. They do not measure field accuracy or predict remaining life. H14 tests check reproducibility, threshold and forest interaction, abstentions and invalid quality on deterministic fixtures. See [method](docs/TRAINING.md#h14-report-interpretation). No labelled machine study or repeat two-hour soak was performed for H14. Delivery latency in health is the latest API-observed persistence-to-receipt interval in milliseconds, with no percentile or service-level guarantee.

## Release interpretation

Earlier numbers describe synthetic fixtures and their original revision. Recompute class precision with the corrected all-decisions denominator before comparing candidates. No measured field accuracy, site throughput, Pi timing or hardware endurance is established here.
