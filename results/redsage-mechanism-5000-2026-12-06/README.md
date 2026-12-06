# Why Does RedSage-K-SFT Gain +10.9 pp While Our SFT Gains +1.6 pp? (5,000-Item Paired Mechanism Audit)

[中文完整报告 (Full Chinese report)](RESULT_ZH.md) · [Frozen protocol](protocol.json) · [Sources & licensing](sources-and-licenses.json) · [Cluster receipts](redsage-eval-receipt.json)

Both training chains use an 8B Qwen3 architecture, yet `RedSage-Ins -> RedSage-K-SFT` lifts KaliBench `unrestricted` exact match from `19.7%` to `30.6%` (`+10.9 pp`) whereas `Qwen3-8B -> Options` lifts `18.34%` to `19.98% / 19.92%` (`+1.64 / +1.58 pp`). To localize this `~9.2 pp` SFT lift difference on the **exact same 5,000 official TEST items**, we statically evaluated the released `RISys-Lab/RedSage-Qwen3-8B-Ins` (`7c98b619...`) and `RISys-Lab/RedSage-K-SFT` (`34098f04...`) weights under our frozen `unrestricted` non-thinking protocol (`0` commands executed).

## 1. Acceptance Gate: Verbatim Reproduction of Paper Table 1

- **`RedSage-Ins`**: **988/5,000 (`19.76%`)** vs. paper `19.7%` (`+0.06 pp`); Tool `67.84%` (paper `67.9%`), Optional F1 `41.98%` (`42.4%`), Positional F1 `58.72%` (`58.8%`), Total `56.18%` (`56.4%`).
- **`RedSage-K-SFT`**: **1,529/5,000 (`30.58%`, rounding to `30.6%` at one decimal place)** vs. paper `30.6%` (`-0.02 pp`); Tool `77.84%` (paper `78.1%`), Optional F1 `52.81%` (`52.8%`), Positional F1 `66.98%` (`66.9%`), Total `65.88%` (`65.9%`).
- **Starting-point check (`Qwen3-8B` vs `RedSage-Ins`)**: `RedSage-Ins` leads raw `Qwen3-8B` (`917/5,000 = 18.34%`) by only `+71` net items (`+1.42 pp`), driven by `+2.40 pp` higher Optional-Arg F1 despite `-1.14 pp` lower Tool Accuracy (`3,392` vs `3,449`).

## 2. Stage 1: Gains Across Publisher TRAIN-Covered (`3,640`) vs Uncovered (`1,360`) Tools

![Stage 1 paired SFT gains by publisher TRAIN tool coverage.](figures/publisher-coverage-paired-gains.png)

- **Covered tools (`3,640` items, `962` tools)**: `RedSage-Ins -> RedSage-K-SFT` gained **`+409` net items (`+508/-99`, `+11.24 pp`, 95% CI `[+9.67, +12.82] pp`)**, accounting for `75.6%` of its `+541` total net item gain (`Options`: `+56` and `+53` net items, `+1.54` and `+1.46 pp`).
- **Uncovered tools (`1,360` items, `680` tools absent from publisher TRAIN)**: `RedSage-Ins -> RedSage-K-SFT` **still gained `+132` net items (`+167/-35`, `+9.71 pp`, 95% CI `[+7.52, +12.04] pp`, $p = 8.08 \times 10^{-22}$)** vs. our `+26` net items (`+1.91 pp`)—ruling out seen-tool memorization alone and proving strong cross-tool generalization (`86.4%` of the covered-stratum pp lift).

## 3. Stage 2: Three-State Error Transition Decomposition (`[1]` Wrong Tool, `[2]` Right Tool / Incomplete Args, `[3]` Exact Match)

![Stage 2 three-state transition decomposition and sub-metric gains.](figures/three-state-transitions-decomposition.png)

- **Constraint completion on already-correct tools (`[2] <-> [3]`) drives `64.1%` of RedSage's net EM gain**: `+467` `[2]->[3]` completions minus `120` `[3]->[2]` regressions = **`+347` net items (`+6.94 pp`, 95% CI `[+5.81, +8.00] pp`)**, compared with `+57` and `+50` net items (`+1.14` and `+1.00 pp`) for `Options-3407/3409`. On those `467` `[2]->[3]` items, Optional-Arg F1 jumped from `22.72%` to `99.93%`.
- **Tool-selection recovery (`[1] -> [3]` and `[1] -> [2]`) drives the remaining `35.9%` plus broad tool-pool expansion**: `+208` `[1]->[3]` minus `14` `[3]->[1]` = **`+194` net items (`+3.88 pp`)**, alongside `+314` net `[1]<->[2]` transitions, lifting overall Tool Accuracy by **`+500` net items (`+10.00 pp`: `67.84% -> 77.84%`)**, including **`+8.90 pp` (`+121` net items)** on the `1,360` unseen-tool items.

## Five-Sentence Takeaway for Han

Evaluating the released `RedSage-Qwen3-8B-Ins` and `RedSage-K-SFT` weights under our exact 5,000-item unrestricted static protocol reproduced the paper's Table 1 almost verbatim—`988/5,000` (`19.76%` vs `19.7%`) to `1,529/5,000` (`30.58%` vs `30.6%`, net `+541` items / `+10.82 pp`)—allowing direct item-by-item pairing against our `Qwen3-8B` Base (`917/5,000`, `18.34%`) and `Options` checkpoints (`999` and `996/5,000`, `+1.64` and `+1.58 pp`). Before task SFT, `RedSage-Ins` beat raw `Qwen3-8B` by only `+1.42 pp` (`+71` items, driven by `+2.40 pp` higher optional-flag F1 despite `-1.14 pp` lower tool accuracy), confirming that the `~10.6 pp` endpoint gap comes overwhelmingly from the SFT stage rather than starting accuracy alone. Stratifying by the 962 tools in publisher TRAIN (`3,640` covered vs `1,360` uncovered TEST items) shows that `RedSage-K-SFT` gained `+11.24 pp` (`+409` net items, `75.6%` of total net gains) on covered tools **and** `+9.71 pp` (`+132` net items, 95% CI `[+7.52, +12.04] pp`, vs our `+1.91 pp`) on the `1,360` completely unseen-tool items, ruling out seen-tool memorization alone and demonstrating strong cross-tool activation. Decomposing every item into three states (`[1]` wrong tool, `[2]` right tool with incomplete/wrong flags or arguments, `[3]` exact match) reveals that `64.1%` of RedSage's net SFT gain (`+347` items, `+6.94 pp` via `+467` `[2]->[3]` completions minus `120` `[3]->[2]` losses, vs our `+57`/`+50` net) came from completing optional/positional flags when the tool was already right, while `35.9%` (`+194` net items, `+3.88 pp`) plus `+314` net `[1]->[2]` shifts came from lifting tool selection by `+10.00 pp` (`67.84% -> 77.84%`). Because these 5,000-item paired results localize *where* and *how* RedSage improved without yet isolating causal weights across `RedSage-Ins` domain pretraining, training-time tool/usage documentation (`hinted`/`restricted` modes), and `3,504`-task / `r=64` LoRA scale, the natural next step is a controlled `2×2` experiment (`Qwen3-8B` vs `RedSage-Ins` × plain repetition vs retrieved reference documentation).

## Quick Offline Reproduction

```bash
python3 scripts/recompute_redsage_mechanism.py
python3 scripts/plot_redsage_mechanism.py
```
