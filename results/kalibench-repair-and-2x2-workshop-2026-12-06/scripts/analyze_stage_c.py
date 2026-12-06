#!/usr/bin/env python3
"""Statistical audit & 10,000-replicate event-clustered bootstrap analysis for Stage C 2x2 (+ IrrelDocs)."""
from __future__ import annotations

import gzip
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence

AGY = Path("<workspace-root>")
ORIG = Path("<workspace-root>")
P = ORIG / "cybergym-posttrain"
STUDY_DIR = AGY / "实验配置/study-2026-12-06-abc-workshop"
WORK_DIR = P / "dec06-stage-c-2x2-workshop"


def exact_mcnemar_p(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    log_denom = n * math.log(2.0)
    probs = []
    log_comb = 0.0
    for i in range(k + 1):
        if i > 0:
            log_comb += math.log(n - i + 1) - math.log(i)
        probs.append(math.exp(log_comb - log_denom))
    return min(1.0, 2.0 * sum(probs))


def cluster_bootstrap_mean_diff_pp(
    clusters: List[str],
    diffs_by_cluster: Dict[str, List[float]],
    n_total: int,
    n_boot: int = 10000,
    seed: int = 20261206,
) -> Dict[str, Any]:
    k = len(clusters)
    c_stats = [(len(diffs_by_cluster[c]), sum(diffs_by_cluster[c])) for c in clusters]
    total_diff = sum(d for _, d in c_stats)
    mean_d = total_diff / n_total
    var_s = sum((di - ni * mean_d) ** 2 for ni, di in c_stats)
    se_pp = 100.0 * math.sqrt((k / (k - 1)) * var_s) / n_total if k > 1 else 0.0

    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        bn = 0
        bd = 0.0
        for _ in range(k):
            ni, di = c_stats[rng.randrange(k)]
            bn += ni
            bd += di
        boots.append(100.0 * bd / bn)
    boots.sort()
    return {
        "n_items_or_pairs": n_total,
        "n_clusters": k,
        "delta_pp": round(100.0 * mean_d, 2),
        "cluster_se_pp": round(se_pp, 4),
        "cluster_boot_95ci_pp": [round(boots[int(0.025 * n_boot)], 2), round(boots[int(0.975 * n_boot)], 2)],
    }


def paired_binary_comparison(
    ids: Sequence[str],
    cluster_of: Dict[str, str],
    x_map: Dict[str, int],
    y_map: Dict[str, int],
    seed: int = 20261206,
) -> Dict[str, Any]:
    """Compare y minus x on binary (0/1) outcomes with McNemar + 10k event-clustered bootstrap."""
    b11 = b00 = b01 = b10 = 0
    by_cl: Dict[str, List[float]] = defaultdict(list)
    for item_id in ids:
        x = int(x_map[item_id])
        y = int(y_map[item_id])
        by_cl[cluster_of[item_id]].append(float(y - x))
        if x == 1 and y == 1:
            b11 += 1
        elif x == 0 and y == 0:
            b00 += 1
        elif x == 0 and y == 1:
            b01 += 1
        else:
            b10 += 1
    clusters = sorted(by_cl.keys())
    cb = cluster_bootstrap_mean_diff_pp(clusters, by_cl, len(ids), seed=seed)
    return {
        "n": len(ids),
        "n_clusters": len(clusters),
        "x_correct": b11 + b10,
        "x_pct": round(100.0 * (b11 + b10) / len(ids), 2),
        "y_correct": b11 + b01,
        "y_pct": round(100.0 * (b11 + b01) / len(ids), 2),
        "both_correct": b11,
        "y_only_correct_wrong_to_right": b01,
        "x_only_correct_right_to_wrong": b10,
        "both_wrong": b00,
        "net_gain": b01 - b10,
        "delta_pp": cb["delta_pp"],
        "exact_mcnemar_two_sided_p": exact_mcnemar_p(b01, b10),
        "cluster_se_pp": cb["cluster_se_pp"],
        "cluster_boot_95ci_pp": cb["cluster_boot_95ci_pp"],
    }


def did_interaction_comparison(
    ids: Sequence[str],
    cluster_of: Dict[str, str],
    r_hi: Dict[str, int],
    r_lo: Dict[str, int],
    q_hi: Dict[str, int],
    q_lo: Dict[str, int],
    seed: int = 20261206,
) -> Dict[str, Any]:
    """Compute DiD = (r_hi - r_lo) - (q_hi - q_lo) with 10,000-replicate event-clustered bootstrap."""
    by_cl: Dict[str, List[float]] = defaultdict(list)
    r_diff_sum = 0
    q_diff_sum = 0
    for item_id in ids:
        rd = int(r_hi[item_id]) - int(r_lo[item_id])
        qd = int(q_hi[item_id]) - int(q_lo[item_id])
        r_diff_sum += rd
        q_diff_sum += qd
        by_cl[cluster_of[item_id]].append(float(rd - qd))
    clusters = sorted(by_cl.keys())
    cb = cluster_bootstrap_mean_diff_pp(clusters, by_cl, len(ids), seed=seed)
    n = len(ids)
    return {
        "n": n,
        "n_clusters": len(clusters),
        "redsage_lift_pp": round(100.0 * r_diff_sum / n, 2),
        "qwen_lift_pp": round(100.0 * q_diff_sum / n, 2),
        "did_pp": cb["delta_pp"],
        "cluster_se_pp": cb["cluster_se_pp"],
        "cluster_boot_95ci_pp": cb["cluster_boot_95ci_pp"],
    }


def score_checklist_pairs(items_list: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_pair: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    pair_meta: Dict[str, Dict[str, str]] = {}
    for it in items_list:
        pid = it["pair_id"]
        by_pair[pid][it["side"]] = it
        pair_meta[pid] = {"pair_type": it["pair_type"], "incident_id": it["incident_id"]}

    pair_outcomes: Dict[str, int] = {}
    inv_outcomes: Dict[str, int] = {}
    dir_outcomes: Dict[str, int] = {}
    inv_consistent_any: int = 0
    for pid in sorted(by_pair.keys()):
        a = by_pair[pid]["item_a"]
        b = by_pair[pid]["item_b"]
        both_ok = int(a["correct"] == 1 and b["correct"] == 1)
        pair_outcomes[pid] = both_ok
        if pair_meta[pid]["pair_type"] == "invariance_surface_wording":
            inv_outcomes[pid] = both_ok
            if a["pred"] is not None and a["pred"] == b["pred"]:
                inv_consistent_any += 1
        else:
            dir_outcomes[pid] = both_ok

    return {
        "pair_both_correct_map": pair_outcomes,
        "inv_both_correct_map": inv_outcomes,
        "dir_both_correct_map": dir_outcomes,
        "pair_cluster_map": {pid: pair_meta[pid]["incident_id"] for pid in pair_outcomes},
        "summary": {
            "all_120_pairs_both_correct": sum(pair_outcomes.values()),
            "all_120_pairs_pct": round(100.0 * sum(pair_outcomes.values()) / len(pair_outcomes), 2),
            "invariance_60_both_correct": sum(inv_outcomes.values()),
            "invariance_60_pct": round(100.0 * sum(inv_outcomes.values()) / len(inv_outcomes), 2),
            "invariance_60_label_agreement_regardless_of_gold": inv_consistent_any,
            "invariance_60_label_agreement_pct": round(100.0 * inv_consistent_any / len(inv_outcomes), 2),
            "directional_60_both_correct": sum(dir_outcomes.values()),
            "directional_60_pct": round(100.0 * sum(dir_outcomes.values()) / len(dir_outcomes), 2),
        },
    }


def main() -> None:
    bundles_dir = WORK_DIR / "bundles"
    bundles = [
        json.loads(gzip.decompress(p.read_bytes()).decode("utf-8"))
        for p in sorted(bundles_dir.glob("bundle-*.json.gz"))
    ]
    assert len(bundles) == 4, f"Expected 4 worker bundles, got {len(bundles)}"

    models_eval: Dict[str, Dict[str, Any]] = {}
    models_fin_eval: Dict[str, Dict[str, Any]] = {}
    training_metadata: Dict[str, Any] = {}

    for b in bundles:
        bkey = b["backbone_key"]
        if b.get("base_evaluation"):
            models_eval[f"{bkey}-Base"] = b["base_evaluation"]
            models_fin_eval[f"{bkey}-Base"] = b["base_evaluation"]
        for rtag, tobj in b["trained_arms"].items():
            models_eval[rtag] = tobj["evaluations"]
            models_fin_eval[rtag] = tobj["equal_3exposure_final_step_evaluations"]
            training_metadata[rtag] = {
                "selected_step": tobj["selected_checkpoint"]["step"],
                "selected_sha256": tobj["selected_checkpoint"]["sha256"],
                "final_step": tobj["final_step_checkpoint"]["step"],
                "final_sha256": tobj["final_step_checkpoint"]["sha256"],
                "total_prompt_tokens": tobj["total_prompt_tokens"],
                "total_supervised_tokens": tobj["total_supervised_tokens"],
                "train_wall_seconds": tobj["train_wall_seconds"],
                "peak_cuda_vram_gib": tobj["peak_cuda_vram_gib"],
                "candidate_checkpoints": tobj["candidate_checkpoints"],
            }

    expected_models = [
        "Qwen3-8B-Base", "RedSage-Ins-Base",
        "Qwen3-8B-Repeat-s3407", "Qwen3-8B-Docs-s3407", "Qwen3-8B-IrrelDocs-s3407",
        "Qwen3-8B-Repeat-s3409", "Qwen3-8B-Docs-s3409", "Qwen3-8B-IrrelDocs-s3409",
        "RedSage-Ins-Repeat-s3407", "RedSage-Ins-Docs-s3407", "RedSage-Ins-IrrelDocs-s3407",
        "RedSage-Ins-Repeat-s3409", "RedSage-Ins-Docs-s3409", "RedSage-Ins-IrrelDocs-s3409",
    ]
    for em in expected_models:
        assert em in models_eval, f"Missing model evaluation: {em}"

    # Build item-level maps for confirm_no_docs, confirm_with_blind_docs, checklist_no_docs, checklist_with_blind_docs, cti_rcm_no_docs
    def analyze_suite(eval_dict: Dict[str, Dict[str, Any]], seed_offset: int = 0) -> Dict[str, Any]:
        # Summary table across all 14 models
        model_summaries: Dict[str, Any] = {}
        chk_parsed: Dict[str, Dict[str, Any]] = {}
        chk_doc_parsed: Dict[str, Dict[str, Any]] = {}

        for m in expected_models:
            ev = eval_dict[m]
            cp_no = score_checklist_pairs(ev["checklist_no_docs"]["items"])
            cp_doc = score_checklist_pairs(ev["checklist_with_blind_docs"]["items"])
            chk_parsed[m] = cp_no
            chk_doc_parsed[m] = cp_doc
            model_summaries[m] = {
                "dev_no_docs": ev["dev_no_docs"]["summary"],
                "confirm_no_docs": ev["confirm_no_docs"]["summary"],
                "confirm_with_blind_docs": ev["confirm_with_blind_docs"]["summary"],
                "checklist_no_docs_items": ev["checklist_no_docs"]["summary"],
                "checklist_no_docs_pairs": cp_no["summary"],
                "checklist_with_blind_docs_pairs": cp_doc["summary"],
                "cti_rcm_no_docs": ev["cti_rcm_no_docs"]["summary"],
            }

        # Extract ID & cluster maps for confirm & cti_rcm
        conf_items0 = eval_dict["Qwen3-8B-Base"]["confirm_no_docs"]["items"]
        conf_ids = [x["id"] for x in conf_items0]
        conf_cl = {x["id"]: x["incident_id"] for x in conf_items0}
        conf_nodoc_map = {m: {x["id"]: x["correct"] for x in eval_dict[m]["confirm_no_docs"]["items"]} for m in expected_models}
        conf_doc_map = {m: {x["id"]: x["correct"] for x in eval_dict[m]["confirm_with_blind_docs"]["items"]} for m in expected_models}

        rcm_items0 = eval_dict["Qwen3-8B-Base"]["cti_rcm_no_docs"]["items"]
        rcm_ids = [x["id"] for x in rcm_items0]
        rcm_cl = {x["id"]: x["incident_id"] for x in rcm_items0}
        rcm_map = {m: {x["id"]: x["correct"] for x in eval_dict[m]["cti_rcm_no_docs"]["items"]} for m in expected_models}

        chk_all_ids = sorted(chk_parsed["Qwen3-8B-Base"]["pair_both_correct_map"].keys())
        chk_inv_ids = sorted(chk_parsed["Qwen3-8B-Base"]["inv_both_correct_map"].keys())
        chk_dir_ids = sorted(chk_parsed["Qwen3-8B-Base"]["dir_both_correct_map"].keys())
        chk_cl = chk_parsed["Qwen3-8B-Base"]["pair_cluster_map"]

        chk_all_map = {m: chk_parsed[m]["pair_both_correct_map"] for m in expected_models}
        chk_inv_map = {m: chk_parsed[m]["inv_both_correct_map"] for m in expected_models}
        chk_dir_map = {m: chk_parsed[m]["dir_both_correct_map"] for m in expected_models}
        chk_doc_all_map = {m: chk_doc_parsed[m]["pair_both_correct_map"] for m in expected_models}

        # Pre-SFT baseline comparison (RedSage-Ins-Base minus Qwen3-8B-Base)
        base_comparisons = {
            "confirm_no_docs_RBase_minus_QBase": paired_binary_comparison(conf_ids, conf_cl, conf_nodoc_map["Qwen3-8B-Base"], conf_nodoc_map["RedSage-Ins-Base"], seed=7001 + seed_offset),
            "confirm_with_docs_RBase_minus_QBase": paired_binary_comparison(conf_ids, conf_cl, conf_doc_map["Qwen3-8B-Base"], conf_doc_map["RedSage-Ins-Base"], seed=7002 + seed_offset),
            "checklist_120_no_docs_RBase_minus_QBase": paired_binary_comparison(chk_all_ids, chk_cl, chk_all_map["Qwen3-8B-Base"], chk_all_map["RedSage-Ins-Base"], seed=7003 + seed_offset),
            "cti_rcm_1000_no_docs_RBase_minus_QBase": paired_binary_comparison(rcm_ids, rcm_cl, rcm_map["Qwen3-8B-Base"], rcm_map["RedSage-Ins-Base"], seed=7004 + seed_offset),
        }

        # Per-seed comparisons & DiD interactions!
        by_seed: Dict[str, Any] = {}
        for s_idx, s in enumerate([3407, 3409]):
            sb = 8000 + seed_offset + s_idx * 200
            qr = f"Qwen3-8B-Repeat-s{s}"
            qd = f"Qwen3-8B-Docs-s{s}"
            qi = f"Qwen3-8B-IrrelDocs-s{s}"
            rr = f"RedSage-Ins-Repeat-s{s}"
            rd = f"RedSage-Ins-Docs-s{s}"
            ri = f"RedSage-Ins-IrrelDocs-s{s}"

            def endpoint_block(ids: Sequence[str], cl: Dict[str, str], m_map: Dict[str, Dict[str, int]], k0: int) -> Dict[str, Any]:
                return {
                    "Q_Repeat_minus_Q_Base": paired_binary_comparison(ids, cl, m_map["Qwen3-8B-Base"], m_map[qr], seed=k0 + 1),
                    "Q_Docs_minus_Q_Base": paired_binary_comparison(ids, cl, m_map["Qwen3-8B-Base"], m_map[qd], seed=k0 + 2),
                    "Q_IrrelDocs_minus_Q_Base": paired_binary_comparison(ids, cl, m_map["Qwen3-8B-Base"], m_map[qi], seed=k0 + 3),
                    "Q_Docs_minus_Q_Repeat": paired_binary_comparison(ids, cl, m_map[qr], m_map[qd], seed=k0 + 4),
                    "Q_Docs_minus_Q_IrrelDocs": paired_binary_comparison(ids, cl, m_map[qi], m_map[qd], seed=k0 + 5),
                    "R_Repeat_minus_R_Base": paired_binary_comparison(ids, cl, m_map["RedSage-Ins-Base"], m_map[rr], seed=k0 + 6),
                    "R_Docs_minus_R_Base": paired_binary_comparison(ids, cl, m_map["RedSage-Ins-Base"], m_map[rd], seed=k0 + 7),
                    "R_IrrelDocs_minus_R_Base": paired_binary_comparison(ids, cl, m_map["RedSage-Ins-Base"], m_map[ri], seed=k0 + 8),
                    "R_Docs_minus_R_Repeat": paired_binary_comparison(ids, cl, m_map[rr], m_map[rd], seed=k0 + 9),
                    "R_Docs_minus_R_IrrelDocs": paired_binary_comparison(ids, cl, m_map[ri], m_map[rd], seed=k0 + 10),
                    "R_Docs_minus_Q_Docs_absolute": paired_binary_comparison(ids, cl, m_map[qd], m_map[rd], seed=k0 + 11),
                    "R_Repeat_minus_Q_Repeat_absolute": paired_binary_comparison(ids, cl, m_map[qr], m_map[rr], seed=k0 + 12),
                    "DiD_Docs_vs_Repeat": did_interaction_comparison(ids, cl, m_map[rd], m_map[rr], m_map[qd], m_map[qr], seed=k0 + 13),
                    "DiD_Docs_vs_IrrelDocs": did_interaction_comparison(ids, cl, m_map[rd], m_map[ri], m_map[qd], m_map[qi], seed=k0 + 14),
                    "DiD_Repeat_vs_Base_H3_gain": did_interaction_comparison(ids, cl, m_map[rr], m_map["RedSage-Ins-Base"], m_map[qr], m_map["Qwen3-8B-Base"], seed=k0 + 15),
                }

            # Also check test-time with_docs vs no_docs within each model on confirm!
            rag_vs_nodoc = {
                m_lbl: paired_binary_comparison(conf_ids, conf_cl, conf_nodoc_map[m_lbl], conf_doc_map[m_lbl], seed=sb + 180 + mi)
                for mi, m_lbl in enumerate(["Qwen3-8B-Base", "RedSage-Ins-Base", qr, qd, qi, rr, rd, ri])
            }

            by_seed[str(s)] = {
                "confirm_no_docs_PRIMARY": endpoint_block(conf_ids, conf_cl, conf_nodoc_map, sb + 10),
                "confirm_with_blind_docs_SECONDARY": endpoint_block(conf_ids, conf_cl, conf_doc_map, sb + 30),
                "checklist_all_120_pairs_no_docs": endpoint_block(chk_all_ids, chk_cl, chk_all_map, sb + 50),
                "checklist_invariance_60_pairs_no_docs": endpoint_block(chk_inv_ids, chk_cl, chk_inv_map, sb + 70),
                "checklist_directional_60_pairs_no_docs": endpoint_block(chk_dir_ids, chk_cl, chk_dir_map, sb + 90),
                "checklist_all_120_pairs_with_blind_docs": endpoint_block(chk_all_ids, chk_cl, chk_doc_all_map, sb + 110),
                "cti_rcm_1000_no_docs_EXTERNAL": endpoint_block(rcm_ids, rcm_cl, rcm_map, sb + 130),
                "test_time_blind_docs_minus_no_docs_on_confirm": rag_vs_nodoc,
            }

        return {
            "model_summaries": model_summaries,
            "base_comparisons": base_comparisons,
            "by_seed": by_seed,
        }

    primary_dev_selected = analyze_suite(models_eval, seed_offset=0)
    equal_step_sensitivity = analyze_suite(models_fin_eval, seed_offset=50000)

    # Save non-text public-safe item-level ledger for Confirmation Set + CheckList Pairs across all 14 models!
    conf_ledger_lines = []
    conf0 = models_eval["Qwen3-8B-Base"]["confirm_no_docs"]["items"]
    for idx in range(len(conf0)):
        cid = conf0[idx]["id"]
        inc = conf0[idx]["incident_id"]
        gt = conf0[idx]["gt"]
        conf_ledger_lines.append(json.dumps({
            "id": cid,
            "incident_id": inc,
            "gt": gt,
            "no_docs": {
                m: {
                    "pred": models_eval[m]["confirm_no_docs"]["items"][idx]["pred"],
                    "correct": models_eval[m]["confirm_no_docs"]["items"][idx]["correct"],
                    "format": models_eval[m]["confirm_no_docs"]["items"][idx]["format"],
                }
                for m in expected_models
            },
            "with_blind_docs": {
                m: {
                    "pred": models_eval[m]["confirm_with_blind_docs"]["items"][idx]["pred"],
                    "correct": models_eval[m]["confirm_with_blind_docs"]["items"][idx]["correct"],
                }
                for m in expected_models
            },
        }))
    (STUDY_DIR / "stage-c-confirm-item-ledger.jsonl").write_text("\n".join(conf_ledger_lines) + "\n")

    chk_ledger_lines = []
    chk0 = models_eval["Qwen3-8B-Base"]["checklist_no_docs"]["items"]
    for idx in range(len(chk0)):
        chk_ledger_lines.append(json.dumps({
            "id": chk0[idx]["id"],
            "pair_id": chk0[idx]["pair_id"],
            "pair_type": chk0[idx]["pair_type"],
            "side": chk0[idx]["side"],
            "incident_id": chk0[idx]["incident_id"],
            "gt": chk0[idx]["gt"],
            "no_docs": {
                m: {
                    "pred": models_eval[m]["checklist_no_docs"]["items"][idx]["pred"],
                    "correct": models_eval[m]["checklist_no_docs"]["items"][idx]["correct"],
                }
                for m in expected_models
            },
            "with_blind_docs": {
                m: {
                    "pred": models_eval[m]["checklist_with_blind_docs"]["items"][idx]["pred"],
                    "correct": models_eval[m]["checklist_with_blind_docs"]["items"][idx]["correct"],
                }
                for m in expected_models
            },
        }))
    (STUDY_DIR / "stage-c-checklist-item-ledger.jsonl").write_text("\n".join(chk_ledger_lines) + "\n")

    out = {
        "study": "Stage C Controlled 2x2 (+ Length-Matched IrrelDocs) Defensive CWE Root-Cause Classification SFT",
        "generated_at": "2026-12-06",
        "bootstrap_replicates": 10000,
        "training_metadata": training_metadata,
        "primary_dev_selected_analysis": primary_dev_selected,
        "equal_3exposure_final_step_sensitivity": equal_step_sensitivity,
    }
    out_path = STUDY_DIR / "stage-c-2x2-results.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print("Stage C statistical audit saved to:", out_path)

    # Print concise executive readout
    ms = primary_dev_selected["model_summaries"]
    print("\n=== PRIMARY MODEL SUMMARIES (Dev-Selected Checkpoints) ===")
    for m in expected_models:
        c_no = ms[m]["confirm_no_docs"]
        c_dc = ms[m]["confirm_with_blind_docs"]
        ck = ms[m]["checklist_no_docs_pairs"]
        rcm = ms[m]["cti_rcm_no_docs"]
        print(
            f"  {m:28s}: Confirm(no-doc)={c_no['strict_correct']:3d}/{c_no['denominator']} ({c_no['strict_accuracy_pct']:5.2f}%) | "
            f"Confirm(+doc)={c_dc['strict_correct']:3d}/{c_dc['denominator']} ({c_dc['strict_accuracy_pct']:5.2f}%) | "
            f"CheckList120={ck['all_120_pairs_both_correct']:3d}/120 ({ck['all_120_pairs_pct']:5.2f}%, INV={ck['invariance_60_both_correct']}/60, DIR={ck['directional_60_both_correct']}/60) | "
            f"CTI-RCM={rcm['strict_correct']:3d}/1000 ({rcm['strict_accuracy_pct']:5.2f}%)"
        )

    for s in ("3407", "3409"):
        sb = primary_dev_selected["by_seed"][s]
        p_cf = sb["confirm_no_docs_PRIMARY"]
        p_ck = sb["checklist_all_120_pairs_no_docs"]
        print(f"\n=== KEY COMPARISONS & DiD (Seed {s}) ===")
        print(f"  Confirm(no-doc) Q-Docs - Q-Repeat : {p_cf['Q_Docs_minus_Q_Repeat']['delta_pp']:+6.2f} pp {p_cf['Q_Docs_minus_Q_Repeat']['cluster_boot_95ci_pp']}")
        print(f"  Confirm(no-doc) R-Docs - R-Repeat : {p_cf['R_Docs_minus_R_Repeat']['delta_pp']:+6.2f} pp {p_cf['R_Docs_minus_R_Repeat']['cluster_boot_95ci_pp']}")
        print(f"  Confirm(no-doc) DiD (Docs-Repeat) : {p_cf['DiD_Docs_vs_Repeat']['did_pp']:+6.2f} pp {p_cf['DiD_Docs_vs_Repeat']['cluster_boot_95ci_pp']}")
        print(f"  Confirm(no-doc) DiD (Docs-Irrel)  : {p_cf['DiD_Docs_vs_IrrelDocs']['did_pp']:+6.2f} pp {p_cf['DiD_Docs_vs_IrrelDocs']['cluster_boot_95ci_pp']}")
        print(f"  CheckList-120   DiD (Docs-Repeat) : {p_ck['DiD_Docs_vs_Repeat']['did_pp']:+6.2f} pp {p_ck['DiD_Docs_vs_Repeat']['cluster_boot_95ci_pp']}")


if __name__ == "__main__":
    main()
