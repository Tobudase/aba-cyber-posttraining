# Full-benchmark paired evaluation on all 5,000 official KaliBench test items

We evaluated nine pre-frozen checkpoints (plus two equal-step sensitivity checkpoints) across all **5,000 unique official KaliBench TEST items** (`1,642` tools; `55,000` model–item evaluations in total) under the frozen unrestricted strict-output protocol (`Qwen/Qwen3-8B` revision `b968826d9c46dd6066d109eabc6255188de91218`, non-thinking, `Transformers SDPA BF16`, `temperature = 0.2`, `batch_size = 4`, `NVIDIA A10`, publisher scorer `src/model_score.py` SHA-256 `eba42588...`). All three registered comparison groups passed full receipt-matched verification (`complete_receipt_matched`, `5,000/5,000` paired items per group, zero discrepancy on the 160 overlapping model–item records from the earlier [32-item offline subset](../kalibench-offline-32/)).

![Native exact-match accuracy and mean native total score across all 5,000 official KaliBench test items.](strict-accuracy.png)

## Three registered research questions

1. **Does post-training outperform the raw `Qwen3-8B` base?**
   - **Multi-stage rule/order + option SFT chain (`Ordinary` and `Options`): Yes, on both seeds.** Raw `Qwen3-8B` matched **917/5,000 (`18.34%`)** references (matching the 18.3% non-thinking figure in the KaliBench paper snapshot). `Ordinary-128` rose to **971/5,000 (`19.42%`, net `+54`)** for seed 3407 and **984/5,000 (`19.68%`, net `+67`)** for seed 3409; `Options-48` reached **999/5,000 (`19.98%`, net `+82`, `+1.64 pp`, tool-clustered 95% CI `[+1.02, +2.27] pp`)** for seed 3407 and **996/5,000 (`19.92%`, net `+79`, `+1.58 pp`, 95% CI `[+0.94, +2.21] pp`)** for seed 3409. Gains (`+160` and `+163` newly solved items) outweighed regressions (`-78` and `-84` lost items), and format/truncation errors dropped from `31` to `16` and `15`.
   - **Single-stage 64-source teacher study (`A` and `B`): No meaningful change relative to the raw base.** Answer-only `A` scored **916/5,000 (`18.32%`, net `-1`)** on both seeds, and dev-selected short-explanation `B` scored **923/5,000 (`18.46%`, net `+6`)** on seed 3407 and **915/5,000 (`18.30%`, net `-2`)** on seed 3409.
2. **Does parameter SFT (`Options-48`) outperform its same-seed parent checkpoint (`Ordinary-128`)?**
   - **Positive point gains on both seeds, statistically clear on seed 3407 and smaller on seed 3409.** `Options-3407` improved over `Ordinary-3407` by **+28 net items (`971 -> 999`, `+52` gains vs. `-24` losses, `+0.56 pp`, tool-clustered 95% CI `[+0.24, +0.92] pp`, native total `+0.60`)**. `Options-3409` improved over `Ordinary-3409` by **+12 net items (`984 -> 996`, `+38` gains vs. `-26` losses, `+0.24 pp`, 95% CI `[-0.06, +0.58] pp`, native total `+0.38`)**, while cutting format/truncation errors from `24 -> 16` (seed 3407) and `23 -> 15` (seed 3409).
3. **Does adding visible short teacher explanations (`B`) outperform same-seed answer-only SFT (`A`) in direct-answer test evaluation?**
   - **No consistent benefit.** Under the pre-registered 32-item development selection rule (`step 32` for `B-3407-64`, `step 24` for `B-3409-64`, vs. `step 48` for both `A` runs), `B` minus `A` yielded **+7 net items (`+20` / `-13`, `+0.14 pp`, 95% CI `[-0.08, +0.37] pp`)** on seed 3407 and **-1 net item (`+18` / `-19`, `-0.02 pp`, 95% CI `[-0.24, +0.22] pp`)** on seed 3409. In the post-hoc equal-step sensitivity comparison (`step 48` for both `B` and `A`), differences remained small and within noise (**+7 net items / `+0.14 pp`** on seed 3407; **+3 net items / `+0.06 pp`** on seed 3409), with higher truncation/format error counts (`42` and `46` vs. `34` and `37`).

![Paired item transitions (gains vs. losses and net change) by seed across all 5,000 official test items.](paired-gains-losses.png)

## Per-model metrics (all 5,000 official TEST items)

Tool accuracy, optional/positional F1, and native total are reported on a 0–100 scale (`total = (tool + optional_f1 + positional_f1) / 3`). Every format error corresponds to an output hitting the 8,192-token generation cap without closing `<output>...</output>`.

| Setting | Step | Coverage | Exact matches | Exact (%) | Tool acc. | Optional F1 | Positional F1 | Native total | Format / trunc. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Base` (`Qwen3-8B`) | 0 | 5,000/5,000 | 917 | 18.34% | 68.98 | 39.58 | 58.66 | 55.74 | 31 |
| `Ordinary-3407` | 128 | 5,000/5,000 | 971 | 19.42% | 69.74 | 40.59 | 59.41 | 56.58 | 24 |
| `Options-3407` | 48 | 5,000/5,000 | 999 | 19.98% | 70.48 | 41.31 | 59.76 | 57.18 | 16 |
| `Ordinary-3409` | 128 | 5,000/5,000 | 984 | 19.68% | 69.78 | 40.78 | 59.80 | 56.79 | 23 |
| `Options-3409` | 48 | 5,000/5,000 | 996 | 19.92% | 70.50 | 41.05 | 59.93 | 57.16 | 15 |
| `A-3407-64` (answer-only) | 48 | 5,000/5,000 | 916 | 18.32% | 69.26 | 39.48 | 58.87 | 55.87 | 34 |
| `B-3407-64` (short-expl., sel.) | 32 | 5,000/5,000 | 923 | 18.46% | 69.14 | 39.51 | 58.74 | 55.80 | 34 |
| `A-3409-64` (answer-only) | 48 | 5,000/5,000 | 916 | 18.32% | 69.18 | 39.59 | 58.90 | 55.89 | 37 |
| `B-3409-64` (short-expl., sel.) | 24 | 5,000/5,000 | 915 | 18.30% | 69.00 | 39.45 | 58.56 | 55.67 | 33 |
| *Sensitivity:* `B-3407-64-step48` | 48 | 5,000/5,000 | 923 | 18.46% | 69.22 | 39.74 | 59.13 | 56.03 | 42 |
| *Sensitivity:* `B-3409-64-step48` | 48 | 5,000/5,000 | 919 | 18.38% | 68.96 | 39.50 | 58.65 | 55.71 | 46 |

## Paired transitions on all 5,000 items

Every comparison satisfies `gains - losses = candidate_exact - baseline_exact`. Confidence intervals are 95% bootstrap intervals resampled over the `1,642` tool clusters (`2,000` replicates) to account for within-tool template correlation; the two training seeds are reported separately rather than pooled as independent items.

| Group | Baseline -> Candidate | Both right | Both wrong | Wrong -> Right (Gain) | Right -> Wrong (Loss) | Net items | Delta exact (pp) | Tool-cluster 95% CI (pp) | Delta total |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original | `Ordinary-3407` -> `Options-3407` | 947 | 3,977 | +52 | -24 | **+28** | +0.56 | `[+0.24, +0.92]` | +0.60 |
| Original | `Base` -> `Ordinary-3407` | 850 | 3,962 | +121 | -67 | **+54** | +1.08 | `[+0.54, +1.63]` | +0.84 |
| Original | `Base` -> `Options-3407` | 839 | 3,923 | +160 | -78 | **+82** | +1.64 | `[+1.02, +2.27]` | +1.44 |
| Original | `Ordinary-3409` -> `Options-3409` | 958 | 3,978 | +38 | -26 | **+12** | +0.24 | `[-0.06, +0.58]` | +0.38 |
| Original | `Base` -> `Ordinary-3409` | 847 | 3,946 | +137 | -70 | **+67** | +1.34 | `[+0.75, +1.91]` | +1.05 |
| Original | `Base` -> `Options-3409` | 833 | 3,920 | +163 | -84 | **+79** | +1.58 | `[+0.94, +2.21]` | +1.42 |
| Teacher (sel.) | `A-3407-64` -> `B-3407-64` | 903 | 4,064 | +20 | -13 | **+7** | +0.14 | `[-0.08, +0.37]` | -0.07 |
| Teacher (sel.) | `Base` -> `A-3407-64` | 897 | 4,064 | +19 | -20 | **-1** | -0.02 | `[-0.26, +0.22]` | +0.13 |
| Teacher (sel.) | `Base` -> `B-3407-64` | 904 | 4,064 | +19 | -13 | **+6** | +0.12 | `[-0.10, +0.34]` | +0.06 |
| Teacher (sel.) | `A-3409-64` -> `B-3409-64` | 897 | 4,066 | +18 | -19 | **-1** | -0.02 | `[-0.24, +0.22]` | -0.22 |
| Teacher (sel.) | `Base` -> `A-3409-64` | 892 | 4,059 | +24 | -25 | **-1** | -0.02 | `[-0.30, +0.26]` | +0.15 |
| Teacher (sel.) | `Base` -> `B-3409-64` | 901 | 4,069 | +14 | -16 | **-2** | -0.04 | `[-0.26, +0.18]` | -0.07 |
| Equal-step | `A-3407-64` -> `B-3407-64-step48` | 896 | 4,057 | +27 | -20 | **+7** | +0.14 | `[-0.14, +0.40]` | +0.16 |
| Equal-step | `A-3409-64` -> `B-3409-64-step48` | 899 | 4,064 | +20 | -17 | **+3** | +0.06 | `[-0.18, +0.30]` | -0.19 |

## Sensitivity by tool familiarity and data-isolation audit

- **Tools present in publisher TRAIN (`962` tools, `3,640` test items) vs. unseen tools (`680` tools, `1,360` test items)**:
  - `Base`: `544/3,640` (`14.95%`) on TRAIN-covered tools; `373/1,360` (`27.43%`) on unseen tools.
  - `Ordinary-3407` / `Options-3407`: `579/3,640` (`15.91%`) -> `600/3,640` (`16.48%`) on TRAIN-covered tools; `392/1,360` (`28.82%`) -> `399/1,360` (`29.34%`) on unseen tools.
  - `Ordinary-3409` / `Options-3409`: `590/3,640` (`16.21%`) -> `597/3,640` (`16.40%`) on TRAIN-covered tools; `394/1,360` (`28.97%`) -> `399/1,360` (`29.34%`) on unseen tools.
  - Thus, the `Ordinary -> Options` chain improved exact matches on **both** TRAIN-covered tools (`+56` and `+53` over `Base`) and tools absent from publisher TRAIN (`+26` and `+26` over `Base`).
- **Overlap and provenance audit**:
  - Across all six project supervised training sets (`nov30-diagnosis`, `dec01-rule-transfer`, `dec01-rule-transfer/patch`, `dec02-order-study`, `dec02-option-sft`, and `han-sft-1126` 64-source paired set), there are **0 overlapping item IDs**, **0 normalized prompt overlaps**, and **0 normalized command overlaps** with the 5,000 official TEST items. Publisher TRAIN (`3,504` items) has `0` ID or prompt overlaps with TEST (`113` short standardized reference commands recur across splits).
  - Full cryptographic hashes for the dataset release (`5c0be2de...`), 5,000-item roster (`0cd98bb3...`), scorer (`eba42588...`), inference settings (`685ecaf5...`), all 10 LoRA adapters, and all 11 per-item score files are recorded in [summary.json](summary.json) and [paired-comparisons.csv](paired-comparisons.csv). The historical [32-item offline subset](../kalibench-offline-32/) and earlier synthetic/development panels are archived separately and never summed with official TEST scores.
