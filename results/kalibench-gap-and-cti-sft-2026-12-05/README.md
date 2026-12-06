# KaliBench 5,000-Item Gap Audit & Defensive Vulnerability Root-Cause SFT (`A/B/C`)

[中文完整报告 (Full Chinese report)](RESULT_ZH.md) · [Frozen Stage 2 protocol](protocol.json) · [Sources & licensing manifest](sources-and-licenses.json) · [Data notices](NOTICE.md)

This study package combines two linked investigations conducted on December 5, 2026:

1. **Stage 1 — Offline KaliBench Gap Decomposition (`5,000` official TEST items, `1,642` tool clusters)**:
   - Static re-scoring of archived predictions (`0` executed commands; `0` discrepancies against frozen expectations) confirms `Qwen/Qwen3-8B` Base = **917/5,000 (`18.34%`)**, `Options-3407` = **999/5,000 (`19.98%`, `+160/-78`, net `+82`, `+1.64 pp`, tool-clustered 95% CI `[+1.03, +2.25] pp`)**, and `Options-3409` = **996/5,000 (`19.92%`, `+163/-84`, net `+79`, `+1.58 pp`, 95% CI `[+0.95, +2.22] pp`)**.
   - Auditing the complete 5-stage parent–child training lineage (`416` steps, `1,664` presentations, `20,677`/`20,685` supervised tokens) reveals that our training targets touched only **14 CLI tools total**, of which **only `7 / 1,642` (`0.43%`)** appear in KaliBench TEST (**`22 / 5,000 = 0.44%` items**). All `+82` and `+79` net item gains occurred on the **`4,978` zero-shot unseen-tool items** (`909/4,978 -> 991/4,978` and `988/4,978`), with `8/22 -> 8/22` on the 22 seen-tool items.
   - Side-by-side protocol verification against the `RedSage-K-SFT` paper (`30.6%`, reported without per-item outputs) confirms matched evaluation settings (`18.34%` vs `18.3%` on raw `Qwen3-8B`), isolating the remaining `~10.6 pp` gap to confounded differences in `RedSage-Ins` domain pretraining (`19.7%`), `r=64` 7-module LoRA capacity, and in-domain tool coverage (`962/1,642` tools covering `72.80%` of TEST vs our `0.44%`), alongside `RedSage-K`'s 3-presentation data formatting.

![Local KaliBench per-seed paired lift vs paper-reported RedSage-K results.](figures/kalibench-gap-and-paired-lift.png)

2. **Stage 2 — Controlled Defensive Vulnerability Root-Cause SFT (`CTI-RCM`, `N = 1,000`) & Cross-Task Transfer (`CTI-MCQ`, `N = 2,500`)**:
   - Using strictly post-2025 public-domain NVD API 2.0 records + MITRE CWE v4.20 (with incident-first Union-Find clustering, read-only cross-benchmark deduplication against sealed `CTI-Bench`, zero external teacher API calls, and all 4 pre-compute checks passed prior to full GPU runs), we isolated whether presenting each verified training incident in **three distinct non-leaking forms (`C`: concise + faithful paraphrase + evidence-enriched)** outperforms **`3×` exact repetition (`B`)** under identical incidents (`207` train / `53` dev), exposures (`621`), supervised tokens (`4,722`), and optimizer schedule (`156` steps, seeds `3407` and `3409`) over frozen `Qwen/Qwen3-8B` (`A`).
   - **Primary `CTI-RCM` result (`C − B`)**: Negative/null in both seeds — `B-3407 = 560/1,000 (56.00%)` vs `C-3407 = 559/1,000 (55.90%)` (`-1` item, `-0.10 pp`, event-clustered 95% CI `[-1.34, +0.90] pp`, exact McNemar $p = 1.00$; equal-step-156 sensitivity `564/1,000`, `+0.40 pp`, CI `[-0.45, +1.21] pp`), and `B-3409 = 559/1,000 (55.90%)` vs `C-3409 = 558/1,000 (55.80%)` (`-1` item, `-0.10 pp`, CI `[-1.08, +1.06] pp`, $p = 1.00$). Meanwhile, both `B` and `C` improved cleanly over Base `A` (`488/1,000 = 48.80%`) by **`+7.00` to `+7.20 pp`** ($p < 10^{-10}$).
   - **Transfer `CTI-MCQ` result (`2,500` items, 32-token cap)**: Answer-only SFT lifted overall accuracy over `A` (`463/2,500 = 18.52%`) to `789/2,500` (`31.56%`) and `799/2,500` (`31.96%`) in `B`, and `727/2,500` (`29.08%`) and `732/2,500` (`29.28%`) in `C` by reducing verbose output truncation, while `C − B` was `-2.48 pp` (`-62` items) and `-2.68 pp` (`-67` items).

![Stage 2 A/B/C accuracy and paired C-B intervals on CTI-RCM and CTI-MCQ.](figures/cti-rcm-mcq-abc-comparison.png)

## Five-Sentence Takeaway for Han

From archived per-item predictions and new GPU runs, we independently recomputed exact match on all 5,000 official KaliBench TEST items—confirming `Qwen3-8B` Base at `917/5,000` (`18.34%`), `Options-3407` at `999/5,000` (`19.98%`, `+82`), and `Options-3409` at `996/5,000` (`19.92%`, `+79`)—and evaluated Arms `A`/`B`/`C` across `1,000` `CTI-RCM` and `2,500` `CTI-MCQ` items. Our KaliBench setup matches the `RedSage-K-SFT` paper (`30.6%`, reported without per-item outputs) on test split, unrestricted non-thinking prompts, `T=0.2` decoding, `8,192`-token cap, and official scorer (`18.34%` vs `18.3%` on raw `Qwen3-8B`), whereas the remaining `~10.6 pp` gap reflects domain-pretrained `RedSage-Ins` (`19.7%`), `r=64` seven-module LoRA, and in-domain tool coverage (`962/1,642` tools covering `72.8%` of TEST vs our `7/1,642` tools covering `0.44%`, with all `+82`/`+79` of our gains occurring on unseen tools). Under matched post-2025 incidents (`207`), exposures (`621`), and supervised tokens (`4,722`) on `CTI-RCM`, three-style presentation (`C`: `559/1,000` and `558/1,000`) did not beat `3×` exact repetition (`B`: `560/1,000` and `559/1,000`), yielding `C - B = -0.10 pp` (`-1/1,000`) in both seeds with event-clustered 95% CIs spanning zero (`[-1.34, +0.90]` and `[-1.08, +1.06] pp`), even though both arms beat Base `A` (`488/1,000`) by `+7.0` to `+7.2 pp`. On zero-shot `CTI-MCQ` (`2,500` items, 32-token cap), answer-only SFT lifted accuracy over Base `A` (`463/2,500`, `18.52%`) to `31.56%`/`31.96%` (`B`) and `29.08%`/`29.28%` (`C`) primarily by curbing verbose output truncation, while multi-presentation trailed repetition (`C - B = -2.48 pp` and `-2.68 pp`). Because rephrasing the same verified incidents yielded no accuracy or transfer advantage over simple repetition whereas adding verified incidents gained `+7 pp` on `CTI-RCM`, the evidence supports investing next in broader verified tool/incident coverage and documentation-grounded supervision rather than multi-paraphrase augmentation, while teacher-explanation, GRPO, ABA search, and `RedSage-Ins` backbone controls remain pending.

## Quick Offline Reproduction

Verify `protocol.json` SHA-256, all Stage 1 (`5,000` items) and Stage 2 (`1,000` `CTI-RCM` + `2,500` `CTI-MCQ` items) counts, 2×2 paired transition tables, McNemar $p$-values, scorer unit tests, and regenerate both figures directly from this folder:

```bash
python3 scripts/recompute_from_item_ledgers.py
python3 scripts/cti_scorer.py
python3 scripts/plot_stage1_kalibench.py
python3 scripts/plot_stage2_abc.py
```

*(Note: Host-specific workspace directory defaults at the top of `scripts/*.py` were replaced with environment-variable defaults for public portability; pre-sanitization SHA-256 digests of the frozen execution scripts are recorded in [protocol.json](protocol.json).)*
