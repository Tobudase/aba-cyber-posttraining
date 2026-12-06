# Experiment log

[Project overview](README.md) · [Browse results by study](results/README.md) · [中文阅读指南](docs/README.md)

The chapters below preserve the original dated entries, figures, amendments and negative results. Dates reflect when an entry was written. Each chapter opens with its main finding.

| Period in 2026 | Research question and records |
| --- | --- |
| Dec 6 | [5,000-item paired mechanism audit of `RedSage-Ins -> RedSage-K-SFT` vs. `Qwen3-8B -> Options`](results/redsage-mechanism-5000-2026-12-06/). Verbatim static reproduction (`19.76% -> 30.58%`), `3,640` covered vs. `1,360` uncovered tool stratification (`+11.24 pp` and `+9.71 pp`), and three-state transition decomposition (`[2]->[3]` constraint completion vs. `[1]->[3]` tool recovery). |
| Dec 5 | [KaliBench 5,000-item gap audit & controlled multi-presentation defensive SFT (`CTI-RCM` + `CTI-MCQ`)](results/kalibench-gap-and-cti-sft-2026-12-05/). Static lineage stratification (`7/1,642` project-seen tools = `0.44%` of TEST) plus two-seed `A/B/C` SFT testing 3-presentation diversity vs. `3×` exact repetition across `1,000` `CTI-RCM` and `2,500` `CTI-MCQ` items. |
| Dec 5 | [Full 5,000-item official KaliBench TEST paired evaluation](results/kalibench-official-5000/). Nine frozen primary settings plus two equal-step sensitivity checkpoints (`55,000` model–item evaluations), receipt-verified against the [Dec 3 32-item offline subset](results/kalibench-offline-32/). |
| Nov 25 | [Offline checkpoint confirmation and blind teacher comparison](results/offline-utility-confirmation-2026-11-25/RESULT_ZH.md). Five models, 37 paired evaluations per model, plus repeated draws on the screened teacher–student gaps. |
| Nov 19–23 | [Teacher traces and transfer](docs/log/teacher-transfer.md). The student could copy verified teacher demonstrations. On other sources, the advantage varied with the task and how responses were scored. |
| Nov 16–18 | [Student baselines and teacher supervision](docs/log/teacher-baselines.md). Paired answer-only and reasoning experiments established what the student could already solve, which teacher examples qualified, and how often the trained models retained earlier skills. |
| Nov 12–15 | [ABA candidates versus fixed training](docs/log/aba-comparison.md). Fixed SFT and ABA candidates were evaluated against frozen retention criteria. Confirmation results and negative findings are recorded alongside the original selection rules. |
| Nov 1–11 | [ABA integration, label quality and replication](docs/log/aba-and-labels.md). Early ABA runs exposed ambiguous labels, retention regressions and differences between candidate selection and deployment eligibility. |
| Oct 24–31 | [Fixed SFT, output format and retention](docs/log/fixed-sft.md). Qwen3-8B improved on an internal development set. Changes in command format, label quality and the mix of training examples motivated checks on utility and unseen tools. |
| Oct 21–23 and earlier | [Benchmark selection and engineering pilots](docs/log/benchmark-pilots.md). Early pilots compared benchmark interfaces and documented model access, data provenance and scoring. The first experiments established which parts of the pipeline could be exercised locally. |
