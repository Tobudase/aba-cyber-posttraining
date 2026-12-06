# KaliBench Shared-Error Audit, Structural Similarity Boundary & Controlled 2×2 Defensive SFT (2026-12-06)

[中文完整报告 (RESULT_ZH.md)](RESULT_ZH.md) · [Sources & Licenses](sources-and-licenses.json) · [Stage C Frozen Protocol](stage_c_protocol.json)

## Research Question

> **When both `Qwen3-8B` and `RedSage-Ins` already select the correct CLI tool on KaliBench yet miss exact match, why does `RedSage-K-SFT` repair 4×–5× more items than our `Options` SFT—and can the underlying mechanism be reproduced in a controlled defensive task?**

## Main Findings

1. **Stage A — Shared-Error & Counterexample Audit (`N = 2,127` shared State-2 items, zero GPU):**
   - Conditioning on items where both bases chose the right tool yet missed exact match, `RedSage-K-SFT` repairs **365/2,127 (17.16%)** vs. **80/2,127 (3.76%)** and **81/2,127 (3.81%)** for `Options-3407/3409` (**+13.40 pp [11.45, 15.38]**; **+13.35 pp [11.50, 15.32]**, 10,000-replicate tool-clustered bootstrap).
   - On the **1,156** items where both bases also started with identical `optional_f1` and `positional_f1`, `RedSage-K-SFT` repairs **242/1,156 (20.93%)** vs. **52/1,156 (4.50%)** and **53/1,156 (4.58%)** (**+16.44 pp** and **+16.35 pp**).
   - Gains concentrate in optional-flag completion (`opt_loss_only`, `N = 630`: **30.79% vs. 7.46%/7.14%**) and remain unchanged (**+13.46/+13.42 pp**) after removing all 56 `package/subtool` scorer-edge items and all truncated outputs. Retention on shared State-3 items (`N = 694`) shows overlapping CIs (**-2.16 pp [-4.69, +0.29]**; **-1.87 pp [-4.34, +0.58]**).

![Stage A Shared-Error Repair Rates](figures/stage-a-shared-error-repair-rates.png)

2. **Stage B — Uncovered-Tool Structural Similarity Audit (`N = 1,360` items across `680` unseen tools, zero GPU):**
   - Using leave-same-tool-out similarity tertiles locked strictly on publisher `TRAIN` (`3,504` items) prior to viewing any `TEST` score (`stage-b-locked-thresholds.json`), **90.9%–94.7% (`120–125` of `132` net items)** of `RedSage-K-SFT`'s unseen-tool gain comes from Medium/High template-similarity items (**+9.73 to +11.35 pp**).
   - In the Low-similarity tertile, gains shrink to **+3.66 pp [-0.52, +7.81]** (raw lexical TF-IDF, crossing zero) and **+4.74 pp [+0.81, +8.70]** (entity/tool/path/flag-masked structural TF-IDF). Unseen-tool gains therefore reflect transfer of familiar constraint templates onto new tool binaries rather than uniform performance on novel query structures.

![Stage B Uncovered-Tool Structural Similarity Gains](figures/stage-b-uncovered-similarity-gains.png)

3. **Stage C — Controlled `2×2` (+ Length-Matched `IrrelDocs`) Defensive CWE Root-Cause SFT (`220` train / `60` dev / `243` unqueried confirm incidents + `120` CheckList pairs):**
   - **Domain backbone drives standalone no-docs discrimination (`H3`):** Under an example-free prompt with no docs, untrained `RedSage-Ins` scores **186/243 (76.54%)** vs. **96/243 (39.51%)** for `Qwen3-8B` (**90.0% vs. 10.0%** both-correct on `60` minimal-contrast decisive-evidence `DIR` pairs). Trained on the exact same `220` bare incidents and `4,992` supervised tokens (`Repeat`), `RedSage-Ins` reaches **89.71% / 90.12%** vs. **74.07% / 74.07%** on `Qwen3-8B` (**83.3% / 85.0%** vs. **55.0% / 52.5%** on `120` CheckList pairs).
   - **Training with blind-retrieved docs (`H1`) aids test-time RAG inference rather than no-docs internalization:** Evaluated **without docs**, `R-Docs − R-Repeat` is **0.00 pp [-2.88, +2.88]** / **+0.82 pp [-1.23, +2.88]**, whereas `Q-Docs − Q-Repeat` drops **-12.35 pp [-16.87, -7.82]** / **-9.88 pp [-14.40, -5.76]** (`DiD = +12.35 pp [+7.41, +17.70]` and `+10.70 pp [+6.17, +15.64]`). Length-matched irrelevant docs (`Q-IrrelDocs`, within `0.056%` prompt tokens of `Q-Docs`) preserve **74.07% / 73.66%**, proving `Q-Docs` suffered a **training-time retrieval crutch** rather than prompt-length distraction. Conversely, when blind-retrieved docs **are** supplied at test time (`+doc`), `Docs` training unlocks **+13.58 / +13.99 pp** over `Q-Repeat` on `Qwen3-8B` (**79.84%**) and **+7.00 / +7.82 pp** over `R-Repeat` on `RedSage-Ins` (**87.65%**).

![Stage C Controlled 2x2 + IrrelDocs Confirmation and CheckList](figures/stage-c-2x2-confirmation-and-checklist.png)

## Recompute Headline Metrics From Sanitized Item Ledgers

```bash
python3 results/kalibench-repair-and-2x2-workshop-2026-12-06/recompute_workshop_metrics.py
```
