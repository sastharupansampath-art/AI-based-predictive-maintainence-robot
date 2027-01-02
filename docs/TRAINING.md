# Training and replacement

The no-configuration demo fits a deterministic synthetic fallback on startup. For independent inference use a trusted versioned artifact.

~~~bash
mkdir -p models
python scripts/train.py models/demo.joblib --source synthetic --version demo-1
export PM_MODEL=models/demo.joblib
export PM_MODEL_SHA256=$(sha256sum "$PM_MODEL" | cut -d' ' -f1)
python apps/api.py
~~~

For field acquisition keep private CSVs under datasets/. Use the exact columns vibration_rms,vibration_peak,temperature,motor_current,motor_voltage in contract units. Filter bad quality at collection. Missing, nonfinite, negative magnitude and reversed peak/RMS windows fail import. Values above 10000 are outside the wire contract. The pipeline keeps plausible outliers for scoring. Use --source labelled --csv datasets/train.csv with provenance collected and label values healthy and fault. Only healthy rows train the model. For unlabelled data use --source operational with a reviewed stable period, no label and at least 32 windows. Avoid mixing loads without a validation plan. Keep independent labelled runs separated by motor and time for evaluation. scripts/benchmark.py uses synthetic inputs only.

Each artifact records source, feature order, dataset digest, training config, sample count and scikit-learn version. Only load internally generated joblib files, which can execute code. Pin the reviewed digest separately in deployment configuration. Stop the API, back up both settings, install the new file read-only, restart and verify assessment provenance. Roll back both variables together. Quality is the fraction of valid signals, not a confidence estimate. HEALTHY replaces NORMAL for new records. Historical records retain original labels. Largest standardized deviation provides context, not causal attribution. LifeEstimator is an unimplemented extension protocol awaiting degradation data.

## Independent evaluation

Run python scripts/evaluate.py datasets/labelled.csv datasets/report.json --version candidate-1. In addition to the five features, require machine_id, run_id, numeric load in one declared unit, label (healthy or fault), fault_type (use none for healthy), and provenance (synthetic or collected, never mixed). Assign an entire acquisition to one run, never slice overlapping windows across runs. Remove duplicate feature vectors only after investigating provenance. Validation rejects incomplete inputs, inconsistent magnitudes and duplicates. The report records accepted row count, file hash, load range, feature order and training metadata.

Deterministic grouped holdout uses whole machines when possible, otherwise whole runs. Only healthy training rows fit a fresh forest. The scoring set requires both classes. Each per-fault comparison uses held-out healthy windows as negatives. Matrices have rows actual and columns predicted, healthy first. Undefined rates are null. Do not tune against the holdout. The candidate forest runs inside the deployed Engine with unchanged threshold configuration. Keep the report private. No real dataset is included.

Before training on hardware exports, verify the [calibration record](CALIBRATION.md) for each acquisition. Keep raw values and calibration identifiers with the labelled run. Exclude unverified measurements from performance claims.

## H14 report interpretation

Use one stable run ID per acquisition within each machine. If acquisition_id is included it must be globally unique to one machine and run. A CSV cannot reveal undisclosed overlapping acquisitions. Audit the source before splitting. Duplicate feature vectors, missing numeric inputs, invalid magnitudes and contradictory labels fail import.

For collected evaluation provide obstacle_distance, one column named FIELD_quality for each of the six contract fields, and board_id, firmware, record (calibration SHA-256) and calibration (verification status). Supply calibrated values in contract units. Synthetic fixtures default to good quality and a clear 1 m range if omitted. Use explicit quality flags with finite values to test invalid readings. No imputation occurs for missing feature values.

GroupShuffleSplit uses seed 42, a 25% group holdout and up to 64 attempts to include both classes and 32 valid healthy training windows. The report includes dataset and candidate joblib hashes, limits, model metadata, groups and row decisions. The candidate is trained anew, so its hash need not match a separately deployed artifact. Inspect UNKNOWN reasons and coverage first. Only decided rows enter binary metrics. WATCH and ALARM are positive. Invalid rejection is the fraction of flagged or negative-range windows returning UNKNOWN. Per-load cells with no denominator are null. Trigger lists distinguish forest and individual thresholds. Collected files with unverified acquisition provenance fail evaluation before fitting. Evidence is private and must stay outside Git.

## Candidate review versus deployment

Each collected row must also supply FIELD_sensor_id for all six fields (for example temperature_sensor_id). Match every sensor to its channel in the original verified calibration file. Board, firmware, verification status and the exact file digest must match on both sides of the split. Values outside calibrated bounds receive invalid quality. Exclude invalid rows from fitting and retain flagged held-out rows to measure abstentions. The input file and calibration record remain read-only.

The offline CandidateEngine shares production scoring and quality checks. Its model binding accepts a new labelled candidate version while recording the acquisition model separately. For example, a v2 candidate may score v1 acquisitions. Production Engine still requires the calibrated model version, labelled artifact and all hardware gates. The report always sets deployment_approved to false. Review the artifact, approved calibration binding and field evidence separately before any deployment. Synthetic reports and generated collected-format test fixtures establish no field accuracy.

For overall, true class, load and fault comparisons, eligible counts validated labelled held-out rows in that subset. Decided counts HEALTHY, WATCH and ALARM. Abstained counts UNKNOWN. Correct counts correct binary decisions only. WATCH and ALARM predict fault.

| Report field | Denominator and interpretation |
|---|---|
| coverage | decided / eligible |
| accuracy_on_decided | correct / decided, null if none decided |
| coverage_adjusted_accuracy | correct / eligible, every abstention counts as incorrect |
| confusion, precision, recall, F1 and error rates | decided rows only, undefined ratios are null |

Each per_class entry uses only the named true class. Per_fault includes healthy controls. Always report coverage alongside conditional accuracy.

## Candidate evidence

Labelled CLI training uses the evaluation CSV checks, requires collected provenance and matching calibration and excludes invalid or unhealthy baseline windows. Preserve the raw CSV digest, calibration digest and fitted baseline digest. Reserve independent machines or runs before training an artifact. The evaluator splits by machine when possible and otherwise by run. Keep acquisition IDs consistent. Operational baselines are exploratory.

Per-class eligibility, coverage and abstention refer to true-class rows. Each confusion matrix uses all decided rows with that class positive, ordered TN/FP then FN/TP. Precision divides TP by predicted positives, recall by actual decided positives. Undefined ratios are null. Conditional accuracy divides correct by decided and coverage-adjusted accuracy divides correct by eligible. Generated fixtures cannot establish site accuracy, remaining life or deployment approval.
