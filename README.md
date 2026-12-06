# ABA post-training on KaliBench

[中文项目导览](docs/README.md) · [Results by topic](results/README.md) · [Experiment log](EXPERIMENT_LOG.md) · [Reproduce the scores](docs/REPRODUCTION.md)

Can post-training help a small open-weight model solve new cybersecurity-related command-line tasks while retaining the tasks it already solves? We studied Qwen3-8B on KaliBench through fixed supervised fine-tuning (SFT), automated candidate training with ABA, and SFT on teacher demonstrations.

**Full-benchmark result (all 5,000 official KaliBench TEST items):** Under the frozen unrestricted strict-output protocol, the multi-stage post-training chain (`Ordinary-128` -> `Options-48`) surpassed the original `Qwen3-8B` base (**917/5,000, 18.34%**) on both seeds, reaching **999/5,000 (19.98%, net +82 items)** for seed 3407 and **996/5,000 (19.92%, net +79 items)** for seed 3409, with `Options-48` also improving over its same-seed `Ordinary-128` parent (**+28** and **+12** net items). By contrast, in the 64-source teacher-explanation experiment (`A` answer-only vs. `B` answer + visible short explanation), adding short explanations showed no consistent direct-answer transfer across seeds (**+7** and **-1** net items under pre-registered dev selection; **+7** and **+3** at equal step 48). [Full 5,000-item figures, paired transitions, and provenance](results/kalibench-official-5000/)

**Direct 5,000-item paired mechanism audit (`RedSage-Ins -> RedSage-K-SFT` vs. `Qwen3-8B -> Options`):** Evaluating the released `RedSage-Qwen3-8B-Ins` and `RedSage-K-SFT` weights statically under our exact 5,000-item `unrestricted` protocol reproduced Table 1 (`988/5,000 = 19.76%` vs. `19.7%`, rising to `1,529/5,000 = 30.58%` vs. `30.6%`; net **+541 items / +10.82 pp**). Stratifying by publisher TRAIN tool coverage (`3,640` covered vs. `1,360` uncovered items) showed that `RedSage-K-SFT` gained **+11.24 pp (`+409` items)** on covered tools **and +9.71 pp (`+132` items)** on the `1,360` unseen-tool items (vs. our **+1.54/+1.46 pp** and **+1.91/+1.91 pp**), while three-state decomposition revealed that **64.1% (`+347` net items, `+6.94 pp`)** of RedSage's gain came from completing optional/positional constraints when the tool was already right and **35.9% (`+194` net items, `+3.88 pp`)** plus `+314` partial shifts came from lifting tool selection (`67.84% -> 77.84%`). [5,000-item RedSage mechanism figures, 3-state matrices, and ledger](results/redsage-mechanism-5000-2026-12-06/)

**Follow-up gap audit & controlled defensive root-cause SFT (`CTI-RCM` + `CTI-MCQ`):** Auditing the complete 5-stage training lineage of `Options-{3407,3409}` showed that our training covered only **7 of 1,642** KaliBench TEST tools (**22/5,000 = 0.44% items**), meaning all **+82** and **+79** net gains occurred on unseen tools while the gap to paper-reported `RedSage-K-SFT` (`30.6%`, covering `962/1,642` tools = `72.8%` of TEST) remained confounded with multi-presentation augmentation. Testing multi-presentation directly on defensive vulnerability root-cause classification (`CTI-RCM`, `1,000` items) with matched post-2025 NVD incidents (`207`), exposures (`621`), and supervised tokens (`4,722`), three-style presentation (`C`: **559/1,000** and **558/1,000**) did not outperform `3×` exact repetition (`B`: **560/1,000** and **559/1,000**, `C − B = -0.10 pp` in both seeds), whereas adding verified incidents lifted both arms over raw `Qwen3-8B` (`A`: **488/1,000**) by **+7.0 to +7.2 pp** (and `C − B` trailed by `-2.48` and `-2.68 pp` on zero-shot `CTI-MCQ`). [Gap audit, A/B/C figures, and reproducible ledgers](results/kalibench-gap-and-cti-sft-2026-12-05/)

Earlier, on a preselected 32-item offline subset (0.64% of TEST), Qwen3-8B matched **19/32** references exactly and each `Ordinary`/`Options` checkpoint matched **17/32** due to two `dos2unix -n` regressions—illustrating why full-benchmark paired accounting is essential when post-training introduces both gains and regressions. [Subset figure, metrics and item-level evidence](results/kalibench-offline-32/)

On 24 new offline utility tasks, the base, ABA-selected checkpoint and fixed continuation scored **2/24, 4/24 and 3/24**. Both trained checkpoints lost one previously correct retention item. [Five-model confirmation and blind teacher comparison](results/offline-utility-confirmation-2026-11-25/RESULT_ZH.md)

## What the experiments found

| Research question | Finding | Read the study |
| --- | --- | --- |
| Can fixed SFT help? | Strict correctness rose from **18/87 to 26/87** on previously unqueried examples. For tools absent from training it stayed at **5/22**. | [Baseline and error analysis](docs/KALI_QWEN_UNQUERIED_CONFIRMATION_ZH_2026-10-28.md) |
| Can ABA select a better checkpoint? | ABA trained and scored two candidates. Both candidates and the fixed SFT control missed at least one requirement for retaining old capabilities or returning complete answers. | [Selection and confirmation](results/kali-qwen-native-aba-2026-11-15/RESULT_ZH.md) |
| Do teacher trajectories transfer? | Across eight prospectively selected sources, the base passed **23/24** sampled responses, answer-only SFT **21/24**, Qwen trajectory SFT **18/24**, and DeepSeek trajectory SFT **17/24**. | [Paired scores on eight sources](results/constraint-audit-2026-11-23/RESULT_ZH.md) |

The studies use different tasks and denominators. Comparisons are paired **within** a study. Three decoding attempts on each of eight sources yield 24 responses.

## What the student actually learned

On a second training example, the original model selected the right option to list functions or global variables on every attempt, but omitted the program name each time. Both answer-only and Qwen trajectory SFT repaired all eight responses. The Qwen trajectory group also retained performance on a separate bitcode-partitioning task where answer-only SFT failed both attempts.

![Strict passes out of two per prompt. Answer-only and Qwen trajectory SFT passed all four same-source conditions. Qwen trajectory SFT also retained both separate tasks.](results/teacher-transfer-2026-11-23/second-source-transfer.png)

The four columns on the left share one training source. The two on the right are separate TRAIN tasks. Each cell shows two decoding attempts from one model, with one training seed per trained model. Both teacher-trained students reproduced their demonstrations on the original prompt. [Study report and limitations](results/teacher-transfer-2026-11-23/RESULT_ZH.md) · [Per-response scores](results/teacher-transfer-2026-11-23/second-source-sft.json)

**Open question.** Would teacher reasoning help on a broader set where the student repeatedly chooses the wrong operation? Three of 64 screened sources qualify for a planned study requiring eight sources across three skills. [Screening record](results/teacher-transfer-2026-11-23/evidence.json)

## Explore the repository

- **Find a result or figure.** The [results catalogue](results/README.md) groups the studies by research question. The [experiment log](EXPERIMENT_LOG.md) preserves the original dated accounts, including negative results and corrections.
- **Understand a method or reproduce a score.** The [documentation guide](docs/README.md) connects reports to code, data and configurations. The [reproduction guide](docs/REPRODUCTION.md) starts with offline score checks.
- **Review the earlier benchmarks.** The [benchmark pilots](docs/log/benchmark-pilots.md) cover CyberGym engineering checks and the CTI-Bench and AthenaBench preparation work. [Data and source notices](NOTICE.md)
