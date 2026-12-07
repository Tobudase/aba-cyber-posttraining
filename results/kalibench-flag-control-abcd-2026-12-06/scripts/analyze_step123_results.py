#!/usr/bin/env python3
"""Complete Statistical Analysis & Ledger Assembler for Flag-Control ABCD Study (Steps 1–3).

Implements:
- 10,000-replicate tool-clustered paired bootstrap (32 real tools; 8 fictional tools reported separately)
- Holm-Bonferroni step-down multiplicity correction across pre-specified primary contrasts (H1: A-B, H2: C-D)
- Separate per-seed reporting (primary seeds 3407, 3409 + reserved confirmation seed 3411; never pooled as 3N)
- Fixed-step primary endpoint (`step=60`) + dev-selected secondary sensitivity
- Explicit separation of behavioral equivalence (`behav_ok`) vs canonical syntax (`ref_exact_ok`) + catalog of `PASS_VALID_EQUIV`
- Over-Addition Rate (`多加率`) vs Omission Rate (`漏加率`) decomposition
- Complete item-level JSONL ledgers for independent recomputation
"""
from __future__ import annotations

import collections
import gzip
import hashlib
import json
import random
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from build_formal_abcd_data import (
    FICTIONAL_8_SPECS,
    REAL_32_SPECS,
    version_assignment_fictional,
    version_assignment_real,
)

AGY = Path("<workspace-root>")
ORIG = Path("<workspace-root>")
P = ORIG / "cybergym-posttrain"
STUDY_DIR = AGY / "实验配置/study-2026-12-06-flag-control-abcd"
DATA_DIR = STUDY_DIR / "formal_data"
RAW_BUNDLES_DIR = P / "dec06-flag-control-abcd-bundles"


def cluster_bootstrap_mean(
    values_by_cluster: Dict[str, List[float]],
    n_boot: int = 10000,
    seed: int = 20261206,
) -> Dict[str, Any]:
    clusters = sorted(values_by_cluster.keys())
    k = len(clusters)
    c_means = [sum(values_by_cluster[c]) / len(values_by_cluster[c]) for c in clusters]
    obs = sum(c_means) / k
    rng = random.Random(seed)
    boots: List[float] = []
    for _ in range(n_boot):
        acc = 0.0
        for _j in range(k):
            acc += c_means[rng.randrange(k)]
        boots.append(acc / k)
    boots.sort()
    lo = boots[int(0.025 * n_boot)]
    hi = boots[int(0.975 * n_boot)]
    p_le0 = sum(1 for x in boots if x <= 0.0) / n_boot
    p_ge0 = sum(1 for x in boots if x >= 0.0) / n_boot
    p_two = min(1.0, 2.0 * min(p_le0, p_ge0))
    return {
        "mean_pp": round(100.0 * obs, 2),
        "ci95_pp": [round(100.0 * lo, 2), round(100.0 * hi, 2)],
        "p_two_sided": round(p_two, 5),
        "n_clusters": k,
    }


def holm_adjust(p_values: Dict[str, float]) -> Dict[str, float]:
    """Holm-Bonferroni step-down multiplicity adjustment."""
    m = len(p_values)
    ordered = sorted(p_values.items(), key=lambda kv: kv[1])
    adj: Dict[str, float] = {}
    running_max = 0.0
    for idx, (name, p) in enumerate(ordered):
        cur = min(1.0, p * (m - idx))
        running_max = max(running_max, cur)
        adj[name] = round(running_max, 5)
    return adj


def summarize_single_eval(
    items: List[Dict[str, Any]],
    preds: Dict[str, Dict[str, Any]],
    n_boot: int = 10000,
) -> Dict[str, Any]:
    by_pair: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for it in items:
        by_pair.setdefault(it["pair_id"], {})[it["side"]] = it

    n_items = len(items)
    behav_hits = sum(preds[it["custom_id"]]["behav_ok"] for it in items)
    ref_hits = sum(preds[it["custom_id"]]["ref_exact_ok"] for it in items)
    equiv_hits = sum(preds[it["custom_id"]]["valid_equiv_ok"] for it in items)
    fmt_errs = sum(1 for it in items if preds[it["custom_id"]]["status"] == "FAIL_FORMAT_OR_SYNTAX")

    pair_by_tool: Dict[str, List[float]] = collections.defaultdict(list)
    pair_ok_map: Dict[str, int] = {}
    by_ptype_counts: Dict[str, List[int]] = collections.defaultdict(list)

    for pid, sides in sorted(by_pair.items()):
        t = sides["a"]["tool"]
        pt = sides["a"]["pair_type"]
        ok = int(preds[sides["a"]["custom_id"]]["behav_ok"] == 1 and preds[sides["b"]["custom_id"]]["behav_ok"] == 1)
        pair_ok_map[pid] = ok
        pair_by_tool[t].append(float(ok))
        by_ptype_counts[pt].append(ok)

    pair_ci = cluster_bootstrap_mean(pair_by_tool, n_boot=n_boot, seed=20261206)

    # Add-vs-Omit Over-Addition Rate (Side A) & Omission Rate (Side B)
    avo_pairs = [sides for sides in by_pair.values() if sides["a"]["pair_type"] == "add_vs_omit"]
    oa_cnt = sum(1 for s in avo_pairs if preds[s["a"]["custom_id"]]["status"] == "FAIL_OVER_ADDITION")
    err_a_cnt = sum(1 for s in avo_pairs if preds[s["a"]["custom_id"]]["behav_ok"] == 0)
    om_cnt = sum(1 for s in avo_pairs if preds[s["b"]["custom_id"]]["status"] == "FAIL_OMISSION")
    err_b_cnt = sum(1 for s in avo_pairs if preds[s["b"]["custom_id"]]["behav_ok"] == 0)

    # Collect valid equivalent examples
    equiv_examples = []
    for it in items:
        pr = preds[it["custom_id"]]
        if pr["valid_equiv_ok"] == 1:
            equiv_examples.append({
                "custom_id": it["custom_id"],
                "tool": it["tool"],
                "ref_cmd": it["ref_cmd"],
                "pred_cmd": pr["extracted_cmd"],
            })

    ptype_summary = {}
    for pt, vals in by_ptype_counts.items():
        ptype_summary[pt] = {
            "pairs": len(vals),
            "both_correct": sum(vals),
            "rate_pct": round(100.0 * sum(vals) / len(vals), 2),
        }

    # Ref-exact pair rate (without behavioral equivalence) for sensitivity comparison
    ref_pair_hits = sum(
        1 for sides in by_pair.values()
        if preds[sides["a"]["custom_id"]]["ref_exact_ok"] == 1 and preds[sides["b"]["custom_id"]]["ref_exact_ok"] == 1
    )

    return {
        "pairs_total": len(by_pair),
        "pairs_both_behav_correct": sum(pair_ok_map.values()),
        "pairs_behav_rate_pct": pair_ci["mean_pp"],
        "pairs_behav_ci95_pct": pair_ci["ci95_pp"],
        "pairs_ref_exact_correct": ref_pair_hits,
        "pairs_ref_exact_rate_pct": round(100.0 * ref_pair_hits / len(by_pair), 2),
        "items_total": n_items,
        "items_behav_correct": behav_hits,
        "items_behav_rate_pct": round(100.0 * behav_hits / n_items, 2),
        "items_ref_exact_correct": ref_hits,
        "items_valid_equiv_count": equiv_hits,
        "format_or_syntax_errors": fmt_errs,
        "by_pair_type": ptype_summary,
        "add_vs_omit_decomposition": {
            "pairs": len(avo_pairs),
            "side_a_overaddition_count": oa_cnt,
            "side_a_overaddition_rate_pct": round(100.0 * oa_cnt / len(avo_pairs), 2),
            "side_a_total_error_count": err_a_cnt,
            "side_a_total_error_rate_pct": round(100.0 * err_a_cnt / len(avo_pairs), 2),
            "side_b_omission_count": om_cnt,
            "side_b_omission_rate_pct": round(100.0 * om_cnt / len(avo_pairs), 2),
            "side_b_total_error_count": err_b_cnt,
            "side_b_total_error_rate_pct": round(100.0 * err_b_cnt / len(avo_pairs), 2),
        },
        "valid_equiv_examples_sample": equiv_examples[:25],
        "_pair_ok_map": pair_ok_map,
    }


def paired_contrast(
    items: List[Dict[str, Any]],
    preds_1: Dict[str, Dict[str, Any]],
    preds_0: Dict[str, Dict[str, Any]],
    seed_offset: int = 0,
    n_boot: int = 10000,
) -> Dict[str, Any]:
    by_pair: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for it in items:
        by_pair.setdefault(it["pair_id"], {})[it["side"]] = it

    diffs_by_tool: Dict[str, List[float]] = collections.defaultdict(list)
    avo_diffs_by_tool: Dict[str, List[float]] = collections.defaultdict(list)
    oa_diffs_by_tool: Dict[str, List[float]] = collections.defaultdict(list)
    om_diffs_by_tool: Dict[str, List[float]] = collections.defaultdict(list)

    both_1 = both_0 = gain_10 = loss_01 = 0
    hits_1 = hits_0 = 0
    for pid, sides in sorted(by_pair.items()):
        t = sides["a"]["tool"]
        pt = sides["a"]["pair_type"]
        y1 = int(preds_1[sides["a"]["custom_id"]]["behav_ok"] == 1 and preds_1[sides["b"]["custom_id"]]["behav_ok"] == 1)
        y0 = int(preds_0[sides["a"]["custom_id"]]["behav_ok"] == 1 and preds_0[sides["b"]["custom_id"]]["behav_ok"] == 1)
        hits_1 += y1
        hits_0 += y0
        if y1 == 1 and y0 == 1:
            both_1 += 1
        elif y1 == 0 and y0 == 0:
            both_0 += 1
        elif y1 == 1 and y0 == 0:
            gain_10 += 1
        else:
            loss_01 += 1
        diffs_by_tool[t].append(float(y1 - y0))

        if pt == "add_vs_omit":
            avo_diffs_by_tool[t].append(float(y1 - y0))
            oa1 = int(preds_1[sides["a"]["custom_id"]]["status"] == "FAIL_OVER_ADDITION")
            oa0 = int(preds_0[sides["a"]["custom_id"]]["status"] == "FAIL_OVER_ADDITION")
            om1 = int(preds_1[sides["b"]["custom_id"]]["status"] == "FAIL_OMISSION")
            om0 = int(preds_0[sides["b"]["custom_id"]]["status"] == "FAIL_OMISSION")
            oa_diffs_by_tool[t].append(float(oa1 - oa0))
            om_diffs_by_tool[t].append(float(om1 - om0))

    assert gain_10 - loss_01 == hits_1 - hits_0, "Paired identity failed!"
    ci_all = cluster_bootstrap_mean(diffs_by_tool, n_boot=n_boot, seed=20261206 + seed_offset)
    ci_avo = cluster_bootstrap_mean(avo_diffs_by_tool, n_boot=n_boot, seed=20262206 + seed_offset)
    ci_oa = cluster_bootstrap_mean(oa_diffs_by_tool, n_boot=n_boot, seed=20263206 + seed_offset)
    ci_om = cluster_bootstrap_mean(om_diffs_by_tool, n_boot=n_boot, seed=20264206 + seed_offset)

    return {
        "pairs": len(by_pair),
        "hits_1": hits_1,
        "hits_0": hits_0,
        "both_1": both_1,
        "both_0": both_0,
        "gain_10": gain_10,
        "loss_01": loss_01,
        "net_pairs": gain_10 - loss_01,
        "diff_pp": ci_all["mean_pp"],
        "ci95_pp": ci_all["ci95_pp"],
        "p_two_sided": ci_all["p_two_sided"],
        "add_vs_omit_diff_pp": ci_avo["mean_pp"],
        "add_vs_omit_ci95_pp": ci_avo["ci95_pp"],
        "delta_overaddition_pp": ci_oa["mean_pp"],
        "delta_overaddition_ci95_pp": ci_oa["ci95_pp"],
        "delta_omission_pp": ci_om["mean_pp"],
        "delta_omission_ci95_pp": ci_om["ci95_pp"],
    }


def assemble_abcd_predictions_real(
    confirm_real: List[Dict[str, Any]],
    version_runs: Dict[str, Dict[str, Any]],
    use_devsel: bool = False,
) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """Assemble item-paired A, B, C, D predictions across all 512 real confirmation items from V1..V4."""
    spec_by_tool = {s["tool"]: s for s in REAL_32_SPECS}
    # Map (tool, cond) -> version
    ver_lookup: Dict[Tuple[str, str], str] = {}
    for ver in ("V1", "V2", "V3", "V4"):
        for t, sp in spec_by_tool.items():
            c = version_assignment_real(ver, sp)
            ver_lookup[(t, c)] = ver

    abcd_preds: Dict[str, Dict[str, Dict[str, Any]]] = {"A": {}, "B": {}, "C": {}, "D": {}}
    for cond in ("A", "B", "C", "D"):
        for it in confirm_real:
            ver = ver_lookup[(it["tool"], cond)]
            r_obj = version_runs[ver]
            eval_obj = (r_obj["eval_devsel_real_bare"] or r_obj["eval_fixed_real_bare"]) if use_devsel else r_obj["eval_fixed_real_bare"]
            abcd_preds[cond][it["custom_id"]] = eval_obj["predictions"][it["custom_id"]]
    return abcd_preds


def assemble_abcd_predictions_fictional(
    confirm_fict_m1: List[Dict[str, Any]],
    confirm_fict_m2: List[Dict[str, Any]],
    version_runs: Dict[str, Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Dict[str, Any]]]]:
    """Assemble 48-pair (96-item) item-paired A, B, C, D fictional tool outcomes across V1..V4."""
    fspec_by_tool = {s["tool"]: s for s in FICTIONAL_8_SPECS}
    # Canonical item index by (tool, pair_index_within_tool, side)
    m1_idx = {(it["tool"], it["pair_index_within_tool"], it["side"]): it for it in confirm_fict_m1}
    m2_idx = {(it["tool"], it["pair_index_within_tool"], it["side"]): it for it in confirm_fict_m2}

    canon_items: List[Dict[str, Any]] = []
    for it in confirm_fict_m1:
        cid_canon = f"fict_{it['tool']}_p{it['pair_index_within_tool']}_{it['pair_type']}_{it['side']}"
        pid_canon = f"fict_{it['tool']}_p{it['pair_index_within_tool']}_{it['pair_type']}"
        canon_items.append({**it, "custom_id": cid_canon, "pair_id": pid_canon})

    ver_lookup: Dict[Tuple[str, str], Tuple[str, str]] = {}
    for ver in ("V1", "V2", "V3", "V4"):
        for t, fs in fspec_by_tool.items():
            c, mreg = version_assignment_fictional(ver, fs)
            ver_lookup[(t, c)] = (ver, mreg)

    abcd_preds: Dict[str, Dict[str, Dict[str, Any]]] = {"A": {}, "B": {}, "C": {}, "D": {}}
    for cond in ("A", "B", "C", "D"):
        for cit in canon_items:
            ver, mreg = ver_lookup[(cit["tool"], cond)]
            src_it = (m1_idx if mreg == "M1" else m2_idx)[(cit["tool"], cit["pair_index_within_tool"], cit["side"])]
            pred_map = version_runs[ver]["eval_fixed_fictional_bare"]["predictions"]
            abcd_preds[cond][cit["custom_id"]] = pred_map[src_it["custom_id"]]
    return canon_items, abcd_preds


def compute_interaction_did(
    items: List[Dict[str, Any]],
    preds_a: Dict[str, Dict[str, Any]],
    preds_b: Dict[str, Dict[str, Any]],
    preds_c: Dict[str, Dict[str, Any]],
    preds_d: Dict[str, Dict[str, Any]],
    seed_offset: int = 0,
) -> Dict[str, Any]:
    """Compute tool-clustered CI for `(A - B) - (C - D)` (or cross-backbone `(A - B)_1 - (A - B)_2`)."""
    by_pair: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for it in items:
        by_pair.setdefault(it["pair_id"], {})[it["side"]] = it

    vals_by_tool: Dict[str, List[float]] = collections.defaultdict(list)
    for pid, sides in sorted(by_pair.items()):
        t = sides["a"]["tool"]
        ya = int(preds_a[sides["a"]["custom_id"]]["behav_ok"] == 1 and preds_a[sides["b"]["custom_id"]]["behav_ok"] == 1)
        yb = int(preds_b[sides["a"]["custom_id"]]["behav_ok"] == 1 and preds_b[sides["b"]["custom_id"]]["behav_ok"] == 1)
        yc = int(preds_c[sides["a"]["custom_id"]]["behav_ok"] == 1 and preds_c[sides["b"]["custom_id"]]["behav_ok"] == 1)
        yd = int(preds_d[sides["a"]["custom_id"]]["behav_ok"] == 1 and preds_d[sides["b"]["custom_id"]]["behav_ok"] == 1)
        vals_by_tool[t].append(float((ya - yb) - (yc - yd)))
    return cluster_bootstrap_mean(vals_by_tool, n_boot=10000, seed=20265206 + seed_offset)


def load_merged_phase(phase: str) -> Optional[Dict[str, Any]]:
    fp = RAW_BUNDLES_DIR / f"{phase}__merged.json.gz"
    if not fp.exists():
        return None
    return json.loads(gzip.decompress(fp.read_bytes()).decode("utf-8"))


def main() -> None:
    confirm_real = [json.loads(ln) for ln in (DATA_DIR / "confirm_real_32tools_512items.jsonl").read_text().splitlines() if ln.strip()]
    confirm_fict_m1 = [json.loads(ln) for ln in (DATA_DIR / "confirm_fictional_M1_96items.jsonl").read_text().splitlines() if ln.strip()]
    confirm_fict_m2 = [json.loads(ln) for ln in (DATA_DIR / "confirm_fictional_M2_96items.jsonl").read_text().splitlines() if ln.strip()]

    s1_raw = load_merged_phase("step1")
    assert s1_raw is not None, "Missing step1__merged.json.gz"
    s1_runs = {}
    for w_obj in s1_raw.values():
        s1_runs.update(w_obj["runs"])

    # --- STEP 1 ANALYSIS ---
    s1_models = ["Base", "Options-3407", "Options-3409", "RedSage-Ins", "RedSage-K-SFT"]
    s1_summaries = {}
    for m in s1_models:
        sm = summarize_single_eval(confirm_real, s1_runs[m]["predictions"])
        s1_summaries[m] = {k: v for k, v in sm.items() if not k.startswith("_")}

    # Shared base-error repair subset (pairs where BOTH Base and RedSage-Ins failed)
    by_pair_real: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for it in confirm_real:
        by_pair_real.setdefault(it["pair_id"], {})[it["side"]] = it
    shared_err_pids = [
        pid for pid, sides in sorted(by_pair_real.items())
        if not (s1_runs["Base"]["predictions"][sides["a"]["custom_id"]]["behav_ok"] == 1 and s1_runs["Base"]["predictions"][sides["b"]["custom_id"]]["behav_ok"] == 1)
        and not (s1_runs["RedSage-Ins"]["predictions"][sides["a"]["custom_id"]]["behav_ok"] == 1 and s1_runs["RedSage-Ins"]["predictions"][sides["b"]["custom_id"]]["behav_ok"] == 1)
    ]
    shared_err_items = [it for it in confirm_real if it["pair_id"] in set(shared_err_pids)]

    s1_contrasts = {
        "RedSage_K_SFT_minus_RedSage_Ins": paired_contrast(confirm_real, s1_runs["RedSage-K-SFT"]["predictions"], s1_runs["RedSage-Ins"]["predictions"], 1),
        "Options_3407_minus_Base": paired_contrast(confirm_real, s1_runs["Options-3407"]["predictions"], s1_runs["Base"]["predictions"], 2),
        "Options_3409_minus_Base": paired_contrast(confirm_real, s1_runs["Options-3409"]["predictions"], s1_runs["Base"]["predictions"], 3),
        "RedSage_K_SFT_minus_Options_3407": paired_contrast(confirm_real, s1_runs["RedSage-K-SFT"]["predictions"], s1_runs["Options-3407"]["predictions"], 4),
        "RedSage_K_SFT_minus_Options_3409": paired_contrast(confirm_real, s1_runs["RedSage-K-SFT"]["predictions"], s1_runs["Options-3409"]["predictions"], 5),
        "shared_base_error_subset_RedSage_K_minus_Opt3407": paired_contrast(shared_err_items, s1_runs["RedSage-K-SFT"]["predictions"], s1_runs["Options-3407"]["predictions"], 6),
        "shared_base_error_subset_RedSage_K_minus_Opt3409": paired_contrast(shared_err_items, s1_runs["RedSage-K-SFT"]["predictions"], s1_runs["Options-3409"]["predictions"], 7),
    }

    # Export Step 1 item ledger
    s1_ledger_path = STUDY_DIR / "step1_formal_item_ledger.jsonl"
    with s1_ledger_path.open("w", encoding="utf-8") as f:
        for it in confirm_real:
            cid = it["custom_id"]
            f.write(json.dumps({
                "custom_id": cid,
                "pair_id": it["pair_id"],
                "tool": it["tool"],
                "rule_id": it["rule_id"],
                "pair_type": it["pair_type"],
                "side": it["side"],
                "role": it["role"],
                "ref_cmd": it["ref_cmd"],
                "models": {m: s1_runs[m]["predictions"][cid] for m in s1_models},
            }, ensure_ascii=False) + "\n")

    # --- STEP 2 ANALYSIS ---
    s2_raw = load_merged_phase("step2")
    s2_out: Optional[Dict[str, Any]] = None
    if s2_raw is not None:
        s2_runs = {}
        prechecks_s2 = None
        for w_obj in s2_raw.values():
            if w_obj.get("precompute_checks"):
                prechecks_s2 = w_obj["precompute_checks"]
            s2_runs.update(w_obj["runs"])

        seeds_s2 = [3407, 3409, 3411]
        per_seed_real: Dict[str, Any] = {}
        per_seed_fict: Dict[str, Any] = {}
        s2_ledger_rows: List[Dict[str, Any]] = []
        abcd_by_seed_real: Dict[int, Dict[str, Dict[str, Any]]] = {}

        # Pre-SFT Fictional Baseline (`RedSage-Ins` before SFT)
        rs_ins_fict_m1 = summarize_single_eval(confirm_fict_m1, s1_runs["RedSage-Ins__fict_M1"]["predictions"], n_boot=10000)
        rs_ins_fict_m2 = summarize_single_eval(confirm_fict_m2, s1_runs["RedSage-Ins__fict_M2"]["predictions"], n_boot=10000)

        for idx_s, seed in enumerate(seeds_s2):
            v_runs = {ver: s2_runs[f"RS_{ver}_s{seed}"] for ver in ("V1", "V2", "V3", "V4")}
            abcd_fixed = assemble_abcd_predictions_real(confirm_real, v_runs, use_devsel=False)
            abcd_devsel = assemble_abcd_predictions_real(confirm_real, v_runs, use_devsel=True)
            abcd_by_seed_real[seed] = abcd_fixed

            cond_summaries = {c: {k: v for k, v in summarize_single_eval(confirm_real, abcd_fixed[c]).items() if not k.startswith("_")} for c in ("A", "B", "C", "D")}
            c_ab = paired_contrast(confirm_real, abcd_fixed["A"], abcd_fixed["B"], 10 + idx_s * 10)
            c_cd = paired_contrast(confirm_real, abcd_fixed["C"], abcd_fixed["D"], 11 + idx_s * 10)
            c_ac = paired_contrast(confirm_real, abcd_fixed["A"], abcd_fixed["C"], 12 + idx_s * 10)
            c_a_ins = paired_contrast(confirm_real, abcd_fixed["A"], s1_runs["RedSage-Ins"]["predictions"], 13 + idx_s * 10)
            c_b_ins = paired_contrast(confirm_real, abcd_fixed["B"], s1_runs["RedSage-Ins"]["predictions"], 14 + idx_s * 10)
            c_c_ins = paired_contrast(confirm_real, abcd_fixed["C"], s1_runs["RedSage-Ins"]["predictions"], 15 + idx_s * 10)
            c_d_ins = paired_contrast(confirm_real, abcd_fixed["D"], s1_runs["RedSage-Ins"]["predictions"], 16 + idx_s * 10)
            did = compute_interaction_did(confirm_real, abcd_fixed["A"], abcd_fixed["B"], abcd_fixed["C"], abcd_fixed["D"], idx_s)

            holm_p = holm_adjust({"H1_A_minus_B": c_ab["p_two_sided"], "H2_C_minus_D": c_cd["p_two_sided"]})
            c_ab["p_holm_2"] = holm_p["H1_A_minus_B"]
            c_cd["p_holm_2"] = holm_p["H2_C_minus_D"]

            # Dev-selected sensitivity
            devsel_ab = paired_contrast(confirm_real, abcd_devsel["A"], abcd_devsel["B"], 50 + idx_s)
            devsel_cd = paired_contrast(confirm_real, abcd_devsel["C"], abcd_devsel["D"], 60 + idx_s)

            per_seed_real[str(seed)] = {
                "seed_role": "primary" if seed in (3407, 3409) else "reserved_confirmation",
                "versions_receipts": {
                    ver: {
                        "total_steps": v_runs[ver]["total_steps"],
                        "total_supervised_tokens": v_runs[ver]["total_supervised_tokens"],
                        "loss_first": v_runs[ver]["loss_first"],
                        "loss_final": v_runs[ver]["loss_final"],
                        "best_dev_step": v_runs[ver]["best_dev_step"],
                        "final_step_adapter_sha256": v_runs[ver]["final_step_adapter_sha256"],
                    }
                    for ver in ("V1", "V2", "V3", "V4")
                },
                "conditions_fixed_step60": cond_summaries,
                "primary_A_minus_B": c_ab,
                "primary_C_minus_D": c_cd,
                "secondary_A_minus_C": c_ac,
                "interaction_AB_minus_CD": did,
                "gains_vs_RedSage_Ins": {"A": c_a_ins, "B": c_b_ins, "C": c_c_ins, "D": c_d_ins},
                "dev_selected_sensitivity": {
                    "selected_steps": {ver: v_runs[ver]["best_dev_step"] for ver in ("V1", "V2", "V3", "V4")},
                    "A_minus_B": devsel_ab,
                    "C_minus_D": devsel_cd,
                },
            }

            # Fictional tools (strictly separate!)
            canon_fict, abcd_fict = assemble_abcd_predictions_fictional(confirm_fict_m1, confirm_fict_m2, v_runs)
            f_conds = {c: {k: v for k, v in summarize_single_eval(canon_fict, abcd_fict[c]).items() if not k.startswith("_")} for c in ("A", "B", "C", "D")}
            f_ab = paired_contrast(canon_fict, abcd_fict["A"], abcd_fict["B"], 90 + idx_s)
            f_cd = paired_contrast(canon_fict, abcd_fict["C"], abcd_fict["D"], 95 + idx_s)
            per_seed_fict[str(seed)] = {
                "conditions_fixed_step60": f_conds,
                "A_minus_B": f_ab,
                "C_minus_D": f_cd,
            }

        for it in confirm_real:
            cid = it["custom_id"]
            s2_ledger_rows.append({
                "custom_id": cid,
                "pair_id": it["pair_id"],
                "tool": it["tool"],
                "rule_id": it["rule_id"],
                "pair_type": it["pair_type"],
                "side": it["side"],
                "ref_cmd": it["ref_cmd"],
                "by_seed": {
                    str(sd): {c: abcd_by_seed_real[sd][c][cid] for c in ("A", "B", "C", "D")}
                    for sd in seeds_s2
                },
            })
        s2_ledger_path = STUDY_DIR / "step2_abcd_item_ledger.jsonl"
        with s2_ledger_path.open("w", encoding="utf-8") as f:
            for r in s2_ledger_rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

        s2_out = {
            "precompute_checks": prechecks_s2,
            "real_32tools_256pairs_by_seed": per_seed_real,
            "fictional_8tools_48pairs_separate_panel": {
                "pre_sft_RedSage_Ins_M1": {k: v for k, v in rs_ins_fict_m1.items() if not k.startswith("_")},
                "pre_sft_RedSage_Ins_M2": {k: v for k, v in rs_ins_fict_m2.items() if not k.startswith("_")},
                "pre_sft_RedSage_Ins_M1_rate_pct": rs_ins_fict_m1["pairs_behav_rate_pct"],
                "pre_sft_RedSage_Ins_M2_rate_pct": rs_ins_fict_m2["pairs_behav_rate_pct"],
                "by_seed": per_seed_fict,
            },
            "ledger_sha256": hashlib.sha256(s2_ledger_path.read_bytes()).hexdigest(),
        }

    # --- STEP 3 ANALYSIS ---
    s3_raw = load_merged_phase("step3")
    s3_out: Optional[Dict[str, Any]] = None
    if s3_raw is not None and s2_out is not None:
        s3_runs = {}
        prechecks_qwen = None
        for w_obj in s3_raw.values():
            if w_obj.get("precompute_checks"):
                prechecks_qwen = w_obj["precompute_checks"]
            s3_runs.update(w_obj["runs"])

        # 3A: Context Regimes (`Repeat`, `RelevantDocs`, `IrrelDocs` trained on V1 demos, seeds 3407 & 3409)
        spec_by_tool = {s["tool"]: s for s in REAL_32_SPECS}
        v1_cond_items = {
            c: [it for it in confirm_real if version_assignment_real("V1", spec_by_tool[it["tool"]]) == c]
            for c in ("A", "B", "C", "D")
        }
        v1_seen_items = v1_cond_items["A"]  # Tools trained on target rule in V1 (`8` tools = `64` pairs = `128` items)
        v1_transfer_items = v1_cond_items["C"]  # Peer tools for active rules in V1 (`8` tools = `64` pairs = `128` items)

        exp3a_by_seed: Dict[str, Any] = {}
        for idx_s, seed in enumerate((3407, 3409)):
            arm_res = {}
            for arm in ("Repeat", "RelevantDocs", "IrrelDocs"):
                ro = s3_runs[f"Doc_{arm}_V1_s{seed}"]
                bare_p = ro["eval_fixed_real_bare"]["predictions"]
                doc_p = ro["eval_fixed_real_plus_doc"]["predictions"]
                sm_bare_all = summarize_single_eval(confirm_real, bare_p)
                sm_doc_all = summarize_single_eval(confirm_real, doc_p)
                sm_bare_A = summarize_single_eval(v1_seen_items, bare_p)
                sm_bare_C = summarize_single_eval(v1_transfer_items, bare_p)
                within_doc_gain = paired_contrast(confirm_real, doc_p, bare_p, 200 + idx_s * 10)
                arm_res[arm] = {
                    "supervised_tokens": ro["total_supervised_tokens"],
                    "prompt_tokens_epoch1": ro["total_prompt_tokens_epoch1"],
                    "loss_first": ro["loss_first"],
                    "loss_final": ro["loss_final"],
                    "adapter_sha256": ro["final_step_adapter_sha256"],
                    "bare_all_256pairs_pct": sm_bare_all["pairs_behav_rate_pct"],
                    "bare_all_ci95": sm_bare_all["pairs_behav_ci95_pct"],
                    "bare_stratum_A_64pairs_pct": sm_bare_A["pairs_behav_rate_pct"],
                    "bare_stratum_C_64pairs_pct": sm_bare_C["pairs_behav_rate_pct"],
                    "plus_doc_all_256pairs_pct": sm_doc_all["pairs_behav_rate_pct"],
                    "within_ckpt_plus_doc_minus_bare": within_doc_gain,
                }
            p_rel_b = s3_runs[f"Doc_RelevantDocs_V1_s{seed}"]["eval_fixed_real_bare"]["predictions"]
            p_irr_b = s3_runs[f"Doc_IrrelDocs_V1_s{seed}"]["eval_fixed_real_bare"]["predictions"]
            p_rep_b = s3_runs[f"Doc_Repeat_V1_s{seed}"]["eval_fixed_real_bare"]["predictions"]
            exp3a_by_seed[str(seed)] = {
                "arms": arm_res,
                "RelevantDocs_minus_IrrelDocs_bare_all256": paired_contrast(confirm_real, p_rel_b, p_irr_b, 220 + idx_s),
                "RelevantDocs_minus_Repeat_bare_all256": paired_contrast(confirm_real, p_rel_b, p_rep_b, 230 + idx_s),
                "RelevantDocs_minus_IrrelDocs_bare_stratumA": paired_contrast(v1_seen_items, p_rel_b, p_irr_b, 240 + idx_s),
                "RelevantDocs_minus_IrrelDocs_bare_stratumC": paired_contrast(v1_transfer_items, p_rel_b, p_irr_b, 250 + idx_s),
            }

        # Plus pre-SFT `+doc - bare` on Base and RedSage-Ins!
        pre_sft_doc_effects = {
            "Qwen3_8B_Base_plus_doc_minus_bare": paired_contrast(confirm_real, s1_runs["Base__plus_doc"]["predictions"], s1_runs["Base"]["predictions"], 260),
            "RedSage_Ins_plus_doc_minus_bare": paired_contrast(confirm_real, s1_runs["RedSage-Ins__plus_doc"]["predictions"], s1_runs["RedSage-Ins"]["predictions"], 261),
        }

        # 3B: Qwen3-8B Backbone Interaction (`V1..V4`, seeds 3407 & 3409)
        s2_runs_lookup = {}
        for w_obj in s2_raw.values():
            s2_runs_lookup.update(w_obj["runs"])

        exp3b_by_seed: Dict[str, Any] = {}
        for idx_s, seed in enumerate((3407, 3409)):
            q_vruns = {ver: s3_runs[f"Qwen_{ver}_s{seed}"] for ver in ("V1", "V2", "V3", "V4")}
            r_vruns = {ver: s2_runs_lookup[f"RS_{ver}_s{seed}"] for ver in ("V1", "V2", "V3", "V4")}
            q_abcd = assemble_abcd_predictions_real(confirm_real, q_vruns, use_devsel=False)
            r_abcd = assemble_abcd_predictions_real(confirm_real, r_vruns, use_devsel=False)

            q_conds = {c: {k: v for k, v in summarize_single_eval(confirm_real, q_abcd[c]).items() if not k.startswith("_")} for c in ("A", "B", "C", "D")}
            q_ab = paired_contrast(confirm_real, q_abcd["A"], q_abcd["B"], 300 + idx_s)
            q_cd = paired_contrast(confirm_real, q_abcd["C"], q_abcd["D"], 310 + idx_s)
            cross_backbone_ab_did = compute_interaction_did(confirm_real, r_abcd["A"], r_abcd["B"], q_abcd["A"], q_abcd["B"], 320 + idx_s)
            cross_backbone_cd_did = compute_interaction_did(confirm_real, r_abcd["C"], r_abcd["D"], q_abcd["C"], q_abcd["D"], 330 + idx_s)

            canon_fict, q_fict = assemble_abcd_predictions_fictional(confirm_fict_m1, confirm_fict_m2, q_vruns)
            q_fict_ab = paired_contrast(canon_fict, q_fict["A"], q_fict["B"], 340 + idx_s)

            exp3b_by_seed[str(seed)] = {
                "Qwen3_8B_conditions_fixed_step60": q_conds,
                "Qwen3_8B_A_minus_B": q_ab,
                "Qwen3_8B_C_minus_D": q_cd,
                "Qwen3_8B_fictional_A_minus_B": q_fict_ab,
                "Backbone_DiD_AB_RedSage_minus_Qwen": cross_backbone_ab_did,
                "Backbone_DiD_CD_RedSage_minus_Qwen": cross_backbone_cd_did,
                "pre_sft_baselines_pct": {
                    "Qwen3_8B_Base": s1_summaries["Base"]["pairs_behav_rate_pct"],
                    "RedSage_Ins": s1_summaries["RedSage-Ins"]["pairs_behav_rate_pct"],
                },
            }

        s3_out = {
            "qwen_precompute_checks": prechecks_qwen,
            "pre_sft_plus_doc_effects": pre_sft_doc_effects,
            "exp3a_context_regimes_by_seed": exp3a_by_seed,
            "exp3b_backbone_interaction_by_seed": exp3b_by_seed,
        }

    master_out = {
        "study_id": "study-2026-12-06-flag-control-abcd",
        "protocol_sha256": (STUDY_DIR / "protocol_step123.sha256").read_text().split()[0],
        "historical_381_motivation": json.loads((STUDY_DIR / "historical-381-audit.json").read_text()),
        "pilot_12tools_excluded": json.loads((STUDY_DIR / "pilot_step1_results.json").read_text()),
        "pilot_power_simulation": json.loads((STUDY_DIR / "pilot_power_simulation.json").read_text())["panel_size_decision"],
        "step1_formal_32tools": {
            "models": s1_summaries,
            "paired_contrasts": s1_contrasts,
            "shared_base_error_pairs_count": len(shared_err_pids),
            "ledger_sha256": hashlib.sha256(s1_ledger_path.read_bytes()).hexdigest(),
        },
        "step2_abcd_crossover": s2_out,
        "step3_extensions": s3_out,
    }
    out_file = STUDY_DIR / "flag_control_abcd_results.json"
    out_file.write_text(json.dumps(master_out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote complete analysis to {out_file} ({out_file.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
