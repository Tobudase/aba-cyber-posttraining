#!/usr/bin/env python3
"""Stage 2 Reproducible Statistical Audit: CTI-RCM (Primary) and CTI-MCQ (Transfer).

Computes per-seed exact fractions, 2x2 McNemar contingency tables, exact two-sided McNemar p-values,
item-level paired bootstrap 95% CIs, and event-clustered sensitivity 95% CIs without pooling seeds.
Exports public-safe item-level audit records (no CC BY-NC-SA benchmark text) and full aggregate JSON.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import random
import re
from collections import defaultdict
import os
from pathlib import Path
from typing import Any, Dict, List, Tuple

AGY = Path(os.environ.get("PENGTAOXIE_WORKSPACE_ROOT", "."))
P = Path(os.environ.get("CYBERGYM_ARCHIVE_ROOT", "./local_archive"))
STUDY_DIR = AGY / "实验配置/study-2026-12-05-gap-and-cti"
WORK_DIR = P / "dec05-kalibench-gap-and-cti-sft"


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def exact_mcnemar_two_sided(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    # Use log-space binomial probabilities for large n stability
    log_half_n = -n * math.log(2.0)
    log_fact = [0.0] * (n + 1)
    for i in range(1, n + 1):
        log_fact[i] = log_fact[i - 1] + math.log(i)
    tail = 0.0
    for i in range(k + 1):
        lp = log_fact[n] - log_fact[i] - log_fact[n - i] + log_half_n
        tail += math.exp(lp)
    return min(1.0, 2.0 * tail)


def item_bootstrap_ci(diffs: List[int], n_boot: int = 10000, seed: int = 20261205) -> List[float]:
    n = len(diffs)
    # Fast multinomial/table bootstrap over {-1, 0, +1} counts!
    c_pos = sum(1 for x in diffs if x == 1)
    c_neg = sum(1 for x in diffs if x == -1)
    p_pos = c_pos / n
    p_neg = c_neg / n
    rng = random.Random(seed)
    boots = []
    # Exact multinomial draw of (pos, neg) over n trials via sequential binomial / normal-exact draw
    # Using Python random choices over cumulative thresholds for n<=2500: optimize via chunked uniform draws
    for _ in range(n_boot):
        # Exact binomial(n, p_pos) then binomial(n - b_pos, p_neg / (1 - p_pos))
        b_pos = _binom_draw(rng, n, p_pos)
        rem = n - b_pos
        p_neg_cond = (p_neg / (1.0 - p_pos)) if (1.0 - p_pos) > 1e-12 else 0.0
        b_neg = _binom_draw(rng, rem, min(1.0, max(0.0, p_neg_cond)))
        boots.append(100.0 * (b_pos - b_neg) / n)
    boots.sort()
    return [round(boots[int(0.025 * n_boot)], 4), round(boots[int(0.975 * n_boot)], 4)]


def _binom_draw(rng: random.Random, n: int, p: float) -> int:
    if n <= 0 or p <= 0.0:
        return 0
    if p >= 1.0:
        return n
    # Exact inverse-CDF draw of Binomial(n, p) in O(mean + 4*sd) arithmetic ops (zero approximation error!)
    u = rng.random()
    q = 1.0 - p
    # Start from k=0 in log-safe or direct recurrence; for n<=2500 use log-space CDF if n*p large
    if n * p < 40:
        prob = q ** n
        cdf = prob
        k = 0
        ratio = p / q
        while u > cdf and k < n:
            k += 1
            prob *= (n - k + 1) / k * ratio
            cdf += prob
        return k
    # Exact log-space summation around mode so underflow never happens
    mode = int((n + 1) * p)
    log_p = math.log(p)
    log_q = math.log(q)
    lg_n1 = math.lgamma(n + 1)

    def pmf(k: int) -> float:
        return math.exp(lg_n1 - math.lgamma(k + 1) - math.lgamma(n - k + 1) + k * log_p + (n - k) * log_q)

    # Accumulate from 0..n starting near max(0, mode - 8*sd)
    sd = math.sqrt(n * p * q)
    lo = max(0, int(mode - 10 * sd - 5))
    hi = min(n, int(mode + 10 * sd + 5))
    cdf = 0.0
    for k in range(lo, hi + 1):
        cdf += pmf(k)
        if u <= cdf:
            return k
    return hi


def cluster_bootstrap_ci(
    item_diffs: List[int],
    cluster_ids: List[str],
    n_boot: int = 10000,
    seed: int = 20261205,
) -> Dict[str, Any]:
    by_cl: Dict[str, List[int]] = defaultdict(list)
    for d, cid in zip(item_diffs, cluster_ids):
        by_cl[cid].append(d)
    keys = sorted(by_cl.keys())
    k = len(keys)
    n_total = len(item_diffs)
    cl_pairs = [(len(by_cl[c]), sum(by_cl[c])) for c in keys]

    mean_d = sum(d for _, d in cl_pairs) / n_total
    if k > 1:
        u_vals = [d_g - n_g * mean_d for n_g, d_g in cl_pairs]
        var_ratio = (k / (k - 1.0)) * sum(u * u for u in u_vals) / (n_total * n_total)
        se_pp = 100.0 * math.sqrt(max(0.0, var_ratio))
    else:
        se_pp = 0.0

    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        tot_n = 0
        tot_d = 0
        for _ in range(k):
            n_g, d_g = cl_pairs[rng.randrange(k)]
            tot_n += n_g
            tot_d += d_g
        boots.append(100.0 * tot_d / tot_n)
    boots.sort()
    return {
        "n_clusters": k,
        "cluster_se_pp": round(se_pp, 4),
        "cluster_boot_95ci_pp": [round(boots[int(0.025 * n_boot)], 4), round(boots[int(0.975 * n_boot)], 4)],
    }


def build_benchmark_event_clusters() -> Tuple[List[str], List[str], List[str]]:
    """Derive deterministic event/source cluster IDs for CTI-RCM (1,000) and CTI-MCQ (2,500) sensitivity."""
    vault = WORK_DIR / "official_eval_vault"
    rcm_event_clusters: List[str] = []
    rcm_cwe_clusters: List[str] = []

    # Group CTI-RCM rows that share identical normalized descriptions (the 10 FAITH duplicates) or same first-4-content-words product stem
    stop = {"the", "in", "a", "an", "of", "for", "to", "and", "prior", "before", "versions", "version", "through", "up", "vulnerability", "flaw", "issue", "was", "discovered", "found"}
    with (vault / "cti-rcm.tsv").open("r", encoding="utf-8") as f:
        for idx, row in enumerate(csv.DictReader(f, delimiter="\t")):
            desc = re.sub(r"\bcve-\d{4}-\d+\b", " ", row["Description"].lower())
            desc = re.sub(r"\b\d+(?:\.\d+)+\b", " ", desc)
            toks = [w for w in re.findall(r"[a-z0-9_]{3,}", desc) if w not in stop]
            stem = " ".join(toks[:3]) if len(toks) >= 3 else f"row-{idx}"
            rcm_event_clusters.append("rcm-ev-" + hashlib.sha256(stem.encode()).hexdigest()[:10])
            rcm_cwe_clusters.append(row["GT"].strip().upper())

    mcq_event_clusters: List[str] = []
    with (vault / "cti-mcq.tsv").open("r", encoding="utf-8") as f:
        for idx, row in enumerate(csv.DictReader(f, delimiter="\t")):
            url = (row.get("URL") or "").strip().lower()
            if url:
                mcq_event_clusters.append("mcq-src-" + hashlib.sha256(url.encode()).hexdigest()[:10])
            else:
                mcq_event_clusters.append(f"mcq-row-{idx:04d}")

    return rcm_event_clusters, rcm_cwe_clusters, mcq_event_clusters


def paired_comparison(
    base_items: List[Dict[str, Any]],
    cand_items: List[Dict[str, Any]],
    event_clusters: List[str],
    cwe_clusters: List[str] | None = None,
    seed_offset: int = 0,
) -> Dict[str, Any]:
    assert len(base_items) == len(cand_items) == len(event_clusters)
    n = len(base_items)
    both_ok = 0
    both_err = 0
    w2r = 0
    r2w = 0
    diffs = []
    for bi, ci in zip(base_items, cand_items):
        assert bi["id"] == ci["id"]
        b = int(bi["correct"])
        c = int(ci["correct"])
        diffs.append(c - b)
        if b == 1 and c == 1:
            both_ok += 1
        elif b == 0 and c == 0:
            both_err += 1
        elif b == 0 and c == 1:
            w2r += 1
        else:
            r2w += 1

    base_ok = both_ok + r2w
    cand_ok = both_ok + w2r
    net = w2r - r2w
    item_ci = item_bootstrap_ci(diffs, n_boot=10000, seed=20261205 + seed_offset)
    ev_cl = cluster_bootstrap_ci(diffs, event_clusters, n_boot=10000, seed=20261250 + seed_offset)

    out: Dict[str, Any] = {
        "denominator": n,
        "ref_correct": base_ok,
        "ref_fraction": f"{base_ok}/{n}",
        "ref_accuracy_pct": round(100.0 * base_ok / n, 4),
        "cand_correct": cand_ok,
        "cand_fraction": f"{cand_ok}/{n}",
        "cand_accuracy_pct": round(100.0 * cand_ok / n, 4),
        "contingency_2x2": {
            "both_correct": both_ok,
            "both_wrong": both_err,
            "wrong_to_right": w2r,
            "right_to_wrong": r2w,
        },
        "net_gain_items": net,
        "delta_pp": round(100.0 * net / n, 4),
        "exact_mcnemar_two_sided_p": exact_mcnemar_two_sided(w2r, r2w),
        "item_boot_95ci_pp": item_ci,
        "event_cluster_sensitivity": ev_cl,
    }
    if cwe_clusters is not None:
        out["cwe_class_cluster_sensitivity"] = cluster_bootstrap_ci(
            diffs, cwe_clusters, n_boot=10000, seed=20261290 + seed_offset
        )
    return out


def classify_two_seed_evidence(c_minus_b_3407: Dict[str, Any], c_minus_b_3409: Dict[str, Any]) -> Dict[str, str]:
    d7 = c_minus_b_3407["delta_pp"]
    d9 = c_minus_b_3409["delta_pp"]
    ci7 = c_minus_b_3407["event_cluster_sensitivity"]["cluster_boot_95ci_pp"]
    ci9 = c_minus_b_3409["event_cluster_sensitivity"]["cluster_boot_95ci_pp"]

    if d7 > 0 and d9 > 0 and ci7[0] > 0 and ci9[0] > 0:
        return {
            "verdict_zh": "两种子均显著正向提升（95% 区间均在零以上）",
            "verdict_en": "consistently positive and statistically significant across both seeds",
        }
    if d7 > 0 and d9 > 0:
        return {
            "verdict_zh": "方向一致，证据尚不足",
            "verdict_en": "directionally consistent positive gains across both seeds, but 95% confidence intervals span zero (insufficient evidence)",
        }
    if d7 < 0 and d9 < 0 and ci7[1] < 0 and ci9[1] < 0:
        return {
            "verdict_zh": "两种子均显著退化（多种呈现不如等量重复）",
            "verdict_en": "consistently negative across both seeds (multi-presentation underperformed repetition)",
        }
    if d7 < 0 and d9 < 0:
        return {
            "verdict_zh": "两种子均呈小幅负向，区间跨零（未优于等量重复）",
            "verdict_en": "slightly negative in both seeds with confidence intervals spanning zero (no advantage over repetition)",
        }
    return {
        "verdict_zh": "两种子方向不一致且区间跨零（持平，证据不足以支持差异）",
        "verdict_en": "mixed-sign near-null differences across seeds with confidence intervals spanning zero",
    }


def main() -> None:
    bundle_path = WORK_DIR / "stage2-complete-bundle.json.gz"
    bundle = json.loads(gzip.decompress(bundle_path.read_bytes()).decode("utf-8"))

    evals = bundle["evaluations"]
    aliases = bundle.get("eval_aliases", {})

    def get_eval(key: str) -> Dict[str, Any]:
        actual_key = aliases.get(key, key)
        return evals[actual_key]

    rcm_ev_cl, rcm_cwe_cl, mcq_ev_cl = build_benchmark_event_clusters()

    # Arm summaries (A, B-3407, C-3407, B-3409, C-3409)
    arm_keys = [
        ("A", "A"),
        ("B-3407", "B-3407__selected"),
        ("C-3407", "C-3407__selected"),
        ("B-3409", "B-3409__selected"),
        ("C-3409", "C-3409__selected"),
    ]

    arm_overview: Dict[str, Any] = {}
    for label, ekey in arm_keys:
        ev = get_eval(ekey)
        tr = bundle["training_runs"].get(label)
        arm_overview[label] = {
            "eval_key": ekey,
            "adapter_file": ev.get("adapter_file"),
            "adapter_sha256": ev.get("adapter_sha256"),
            "selected_step": tr["selected_step"] if tr else 0,
            "dev_strict_correct": tr["selected_checkpoint"]["dev_strict_correct"] if tr else evals["A"]["dev"]["summary"]["strict_correct"],
            "dev_strict_accuracy_pct": tr["selected_checkpoint"]["dev_strict_accuracy_pct"] if tr else evals["A"]["dev"]["summary"]["strict_accuracy_pct"],
            "train_input_prompt_tokens_full_156": tr["total_input_prompt_tokens"] if tr else 0,
            "train_supervised_tokens_full_156": tr["total_supervised_tokens"] if tr else 0,
            "train_input_prompt_tokens_at_selected": tr["selected_checkpoint"]["cum_input_prompt_tokens"] if tr else 0,
            "train_supervised_tokens_at_selected": tr["selected_checkpoint"]["cum_supervised_tokens"] if tr else 0,
            "train_wall_seconds": tr["wall_seconds"] if tr else 0.0,
            "train_gpu_hours": tr["gpu_hours"] if tr else 0.0,
            "peak_cuda_vram_gib": tr["peak_cuda_vram_gib"] if tr else None,
            "cti_rcm": ev["cti_rcm"]["summary"],
            "cti_mcq": ev["cti_mcq"]["summary"],
        }

    # Primary & secondary paired comparisons per seed (Dev-selected primary)
    per_seed_selected: Dict[str, Any] = {}
    for idx_s, seed in enumerate((3407, 3409)):
        s_str = str(seed)
        ev_A = get_eval("A")
        ev_B = get_eval(f"B-{seed}__selected")
        ev_C = get_eval(f"C-{seed}__selected")

        per_seed_selected[s_str] = {
            "cti_rcm_primary_C_minus_B": paired_comparison(
                ev_B["cti_rcm"]["items"], ev_C["cti_rcm"]["items"], rcm_ev_cl, rcm_cwe_cl, seed_offset=10 * idx_s + 1
            ),
            "cti_rcm_secondary_C_minus_A": paired_comparison(
                ev_A["cti_rcm"]["items"], ev_C["cti_rcm"]["items"], rcm_ev_cl, rcm_cwe_cl, seed_offset=10 * idx_s + 2
            ),
            "cti_rcm_secondary_B_minus_A": paired_comparison(
                ev_A["cti_rcm"]["items"], ev_B["cti_rcm"]["items"], rcm_ev_cl, rcm_cwe_cl, seed_offset=10 * idx_s + 3
            ),
            "cti_mcq_transfer_C_minus_B": paired_comparison(
                ev_B["cti_mcq"]["items"], ev_C["cti_mcq"]["items"], mcq_ev_cl, None, seed_offset=10 * idx_s + 4
            ),
            "cti_mcq_transfer_C_minus_A": paired_comparison(
                ev_A["cti_mcq"]["items"], ev_C["cti_mcq"]["items"], mcq_ev_cl, None, seed_offset=10 * idx_s + 5
            ),
            "cti_mcq_transfer_B_minus_A": paired_comparison(
                ev_A["cti_mcq"]["items"], ev_B["cti_mcq"]["items"], mcq_ev_cl, None, seed_offset=10 * idx_s + 6
            ),
        }

    # Equal-exposure endpoint sensitivity (exact step 156 = 3 exposures / 621 presentations / 4,722 sup tokens)
    per_seed_step156: Dict[str, Any] = {}
    for idx_s, seed in enumerate((3407, 3409)):
        s_str = str(seed)
        ev_A = get_eval("A")
        ev_B156 = get_eval(f"B-{seed}__step156")
        ev_C156 = get_eval(f"C-{seed}__step156")
        per_seed_step156[s_str] = {
            "B_step156_rcm_summary": ev_B156["cti_rcm"]["summary"],
            "C_step156_rcm_summary": ev_C156["cti_rcm"]["summary"],
            "B_step156_mcq_summary": ev_B156["cti_mcq"]["summary"],
            "C_step156_mcq_summary": ev_C156["cti_mcq"]["summary"],
            "cti_rcm_C_minus_B_step156": paired_comparison(
                ev_B156["cti_rcm"]["items"], ev_C156["cti_rcm"]["items"], rcm_ev_cl, rcm_cwe_cl, seed_offset=100 + 10 * idx_s + 1
            ),
            "cti_mcq_C_minus_B_step156": paired_comparison(
                ev_B156["cti_mcq"]["items"], ev_C156["cti_mcq"]["items"], mcq_ev_cl, None, seed_offset=100 + 10 * idx_s + 2
            ),
        }

    rcm_verdict = classify_two_seed_evidence(
        per_seed_selected["3407"]["cti_rcm_primary_C_minus_B"],
        per_seed_selected["3409"]["cti_rcm_primary_C_minus_B"],
    )
    mcq_verdict = classify_two_seed_evidence(
        per_seed_selected["3407"]["cti_mcq_transfer_C_minus_B"],
        per_seed_selected["3409"]["cti_mcq_transfer_C_minus_B"],
    )

    descriptive_two_seed = {
        "note": "Descriptive mean across the two training seeds ONLY after reporting each seed independently; never treated as 2,000 or 5,000 independent test items.",
        "cti_rcm_B_mean_accuracy_pct": round(
            0.5 * (arm_overview["B-3407"]["cti_rcm"]["strict_accuracy_pct"] + arm_overview["B-3409"]["cti_rcm"]["strict_accuracy_pct"]), 4
        ),
        "cti_rcm_C_mean_accuracy_pct": round(
            0.5 * (arm_overview["C-3407"]["cti_rcm"]["strict_accuracy_pct"] + arm_overview["C-3409"]["cti_rcm"]["strict_accuracy_pct"]), 4
        ),
        "cti_rcm_C_minus_B_mean_delta_pp": round(
            0.5 * (per_seed_selected["3407"]["cti_rcm_primary_C_minus_B"]["delta_pp"] + per_seed_selected["3409"]["cti_rcm_primary_C_minus_B"]["delta_pp"]), 4
        ),
        "cti_mcq_B_mean_accuracy_pct": round(
            0.5 * (arm_overview["B-3407"]["cti_mcq"]["strict_accuracy_pct"] + arm_overview["B-3409"]["cti_mcq"]["strict_accuracy_pct"]), 4
        ),
        "cti_mcq_C_mean_accuracy_pct": round(
            0.5 * (arm_overview["C-3407"]["cti_mcq"]["strict_accuracy_pct"] + arm_overview["C-3409"]["cti_mcq"]["strict_accuracy_pct"]), 4
        ),
        "cti_mcq_C_minus_B_mean_delta_pp": round(
            0.5 * (per_seed_selected["3407"]["cti_mcq_transfer_C_minus_B"]["delta_pp"] + per_seed_selected["3409"]["cti_mcq_transfer_C_minus_B"]["delta_pp"]), 4
        ),
        "primary_rcm_C_minus_B_verdict": rcm_verdict,
        "transfer_mcq_C_minus_B_verdict": mcq_verdict,
    }

    # Export public-safe item-level audit JSONL (no CC BY-NC-SA prompt/description strings!)
    item_audit_path = STUDY_DIR / "stage2-item-audit.jsonl"
    with item_audit_path.open("w", encoding="utf-8") as out_f:
        for task_name, split_key, ev_clusters in (
            ("CTI-RCM", "cti_rcm", rcm_ev_cl),
            ("CTI-MCQ", "cti_mcq", mcq_ev_cl),
        ):
            items_map = {lbl: get_eval(ekey)[split_key]["items"] for lbl, ekey in arm_keys}
            n_items = len(items_map["A"])
            for i in range(n_items):
                rec = {
                    "task": task_name,
                    "index": i,
                    "id": items_map["A"][i]["id"],
                    "event_cluster_id": ev_clusters[i],
                    "arms": {
                        lbl: {
                            "correct": items_map[lbl][i]["correct"],
                            "format": items_map[lbl][i]["format"],
                            "truncated": items_map[lbl][i]["truncated"],
                        }
                        for lbl, _ in arm_keys
                    },
                }
                out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    dev_curves = {
        rk: {
            "selected_step": tr["selected_step"],
            "checkpoints": {
                st: {
                    "dev_strict_correct": ck["dev_strict_correct"],
                    "dev_strict_accuracy_pct": ck["dev_strict_accuracy_pct"],
                    "sha256": ck["sha256"],
                }
                for st, ck in tr["checkpoints"].items()
            },
        }
        for rk, tr in bundle["training_runs"].items()
    }

    audit_out = {
        "study": "Stage 2 Defensive Root-Cause SFT (CTI-RCM Primary + CTI-MCQ Transfer)",
        "generated_at": "2026-12-05",
        "protocol_sha256": bundle["protocol_sha256"],
        "environment": bundle["environment"],
        "dev_checkpoint_curves": dev_curves,
        "arm_overview": arm_overview,
        "per_seed_dev_selected": per_seed_selected,
        "per_seed_equal_step156_sensitivity": per_seed_step156,
        "descriptive_two_seed_summary": descriptive_two_seed,
        "stage2_item_audit_jsonl_sha256": sha256_bytes(item_audit_path.read_bytes()),
    }
    out_json_path = STUDY_DIR / "stage2-audit-results.json"
    out_json_path.write_text(json.dumps(audit_out, indent=2, ensure_ascii=False) + "\n")
    print("Saved Stage 2 statistical audit:", out_json_path)
    print(json.dumps(descriptive_two_seed, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
