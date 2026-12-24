# Synthetic benchmark

Seed 897. 300 normal windows and 100 each vibration, heat and load. No real machine data. Columns below use [TN, FP, FN, TP].

- forest [300, 0, 221, 79], precision 1.0000, recall 0.2633, false-positive rate 0.0000

- combined [300, 0, 0, 300], precision 1.0000, recall 1.0000, false-positive rate 0.0000

Local p95 inference 4.58 ms. Validation, assessment and SQLite commit together p95 11.15 ms. Excludes network and browser.

Local simulation delivered 100 rows at 9.99 Hz. Event creation to DOM change for 25 distinct displayed frames was 138 ms p95, 208 ms maximum.
