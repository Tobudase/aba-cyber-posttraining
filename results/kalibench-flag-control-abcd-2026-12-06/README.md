# KaliBench Flag-Control Mechanism Study: Tool Memorization vs. Semantic Requirement Judgment (2026-12-06)

[中文完整报告 (RESULT_ZH.md)](RESULT_ZH.md) · [Frozen Protocol](protocol_step123.json) · [Protocol SHA-256](protocol_step123.sha256) · [Sources & Licenses](sources-and-licenses.json)

## Concise English Takeaway for Han

**Core question:** *Did `RedSage-K-SFT` improve on KaliBench because it memorized tool-specific syntax, became universally more conservative (writing fewer flags everywhere), or learned to judge from query semantics when optional flags are required vs. omitted?*

Across a pre-registered three-step study (**12 disjoint pilot tools** excluded prior to confirmation, **32 disjoint formal offline CLI tools** = `256` minimal-contrast pairs / `512` items scored by a restricted pure-Python in-memory behavioral evaluator across 3 discriminating virtual fixtures, plus a separate **8-tool fictional panel** and **26 controlled LoRA runs**), we separate **three distinct mechanisms**:

1. **Not universal conservatism — `RedSage-K-SFT` reads query polarity, yet fails on unseen tools' flag inventories (Step 1 Blind Audit, zero training):**
   - On the `128` Add-vs-Omit pairs (`31/32` formal tools absent from publisher KaliBench `TRAIN`), `RedSage-K-SFT` cuts valid-flag **Over-Addition Rate** on bare commands from **25.00% (`32/128`) to 10.16% (`13/128`, Δ = −14.84 pp [−22.66, −7.03])** while leaving **Omission Rate** on flagged commands essentially flat (**3.91% → 4.69%, +0.78 pp [0.00, +2.34]**). That rules out blind flag-dropping.
   - Yet overall pair behavioral accuracy barely moves (**45.70% → 48.05%, +2.34 pp [−6.64, +11.33]**, $p = 0.635$), whereas our POSIX-trained `Options-3407/3409` checkpoints rise significantly over `Qwen3-8B Base` (**48.05% → 55.86% / 57.81%, +7.81 pp [+0.78, +15.23] / +9.77 pp [+2.73, +16.80]**). Error auditing reveals why: on tools absent from its SFT set, `RedSage-K-SFT` translates default query clauses into **non-existent `--long-option` guesses** (e.g., `diff --case-sensitive`, `nl --number-nonblank`, `stat --dereference=false`), tripling `FAIL_WRONG_FLAG` on bare items (`9/128 → 27/128`). Meanwhile, `RedSage-K-SFT` emits valid GNU long aliases on **151/512** items (`ref_exact` pair match **16.41%** vs. behavioral match **48.05%**), showing why behavioral equivalence scoring is essential.

![Step 1 Blind Audit and Error Decomposition](figures/fig1_step1_audit_and_mechanism.png)

2. **Causal decomposition (`A / B / C / D` Latin-Square Crossover on `RedSage-Ins`, seeds `3407`, `3409` + reserved confirmation seed `3411`):**
   - **Global format & bare-command calibration (`D − Pre-SFT`):** Balanced 50%/50% bare-vs-flagged SFT lifts even unseen-tool, unseen-rule pairs (`D`) from **45.70%** to **61.33% / 61.33% / 60.55%** (**+14.84 to +15.62 pp**), cutting bare over-addition to **7.03%**.
   - **Tool-specific latent flag binding (`A − B`), NOT cross-tool rule transfer (`C − D`):** Demonstrating the target semantic rule on the **same tool** (`A`) beats training the same tool equal times on an orthogonal option (`B`) across seeds (**+5.86 pp [+0.39, +12.11]**, $p_{\text{Holm}} = 0.093$; **+6.64 pp [+1.17, +12.89]**, $p_{\text{Holm}} = 0.032$; confirmation seed `3411`: **+4.69 pp [−0.39, +10.94]**, dev-selected **+6.64 pp**). By contrast, demonstrating the exact same semantic rule on **peer tools** (`C − D`) yields **−2.73 / −3.12 / −3.52 pp** (no positive transfer; slight over-addition nudge `7.03% → 10.16%–11.72%`). The interaction `(A − B) − (C − D)` is consistently positive (**+8.59 pp [+0.78, +16.80]**, **+9.77 pp [+3.91, +16.41]**, **+8.20 pp [+1.17, +15.62]**).
   - **Fictional local tools (`8` tools, counter-prior swapped flags `-k/-m`, `-p/-z`):** `12` gradient exposures eliminate bare over-addition (**75.0% → 100.0%** on bare Side A; item accuracy **31.25% → 41.67%**), but **0/48** pairs adopt arbitrary counter-prior `-k/-m` flags (models still emit pretrained POSIX `-d/-i/-r`). Short-horizon LoRA therefore **calibrates and binds existing pretrained tool-flag knowledge** rather than teaching novel flag vocabularies from scratch.

![Step 2 ABCD Crossover and Fictional Tools](figures/fig2_step2_abcd_crossover_and_fictional.png)

3. **Training-time docs vs. test-time docs & backbone comparison (Step 3):**
   - **Context regimes (`Repeat` vs. `RelevantDocs` vs. `IrrelDocs`, 3 exposures/item):** Evaluated **without docs (`bare`)**, `RelevantDocs − IrrelDocs` is **+3.52 pp [0.00, +8.59]** / **+1.56 pp [−2.34, +6.64]** and `RelevantDocs − Repeat` is **+1.95 pp [−1.56, +7.03]** / **+1.56 pp [−2.34, +6.64]** — statistically indistinguishable (`当前数据无法区分`). By contrast, providing a neutral flag reference card **at test time (`+doc`)** boosts accuracy by **+19.14 to +25.00 pp** (to **83.59%–85.94%**), and boosts **untrained** `RedSage-Ins` by **+35.55 pp** (`45.70% → 81.25%`).
   - **Backbone interaction (`RedSage-Ins` vs. `Qwen3-8B`):** Under identical `V1..V4` SFT, `RedSage-Ins` reaches higher absolute accuracy (`A`: **66.02%** vs. **58.20% / 60.94%** on `Qwen3-8B`), driven by stronger baseline SFT calibration (`B/D` lower omission rate), while the differential `(A − B)_RedSage − (A − B)_Qwen` interaction (**+4.30 pp [−1.56, +10.55]**; **+0.78 pp [−5.86, +8.20]**) crosses zero.

![Step 3 Context Regimes and Backbone Interaction](figures/fig3_step3_docs_and_backbone_interaction.png)

**Actionable implication for ABA post-training:** To close the KaliBench gap without test-time docs, post-training must **broaden direct tool-inventory coverage** (paired bare-default + required-flag demonstrations per target CLI tool, especially tools with non-obvious GNU long/short flags) rather than relying on cross-tool rule generalization or training-only documentation views.

## Standalone Zero-GPU Verification

```bash
python3 results/kalibench-flag-control-abcd-2026-12-06/recompute_flag_control_study.py
```
