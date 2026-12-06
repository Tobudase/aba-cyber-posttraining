#!/usr/bin/env python3
"""Gate-check RedSage 5,000-item static evaluations and compute Stage 1 (3,640/1,360 strata) & Stage 2 (3-state transitions)."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import math
import random
import tempfile
from collections import Counter, defaultdict
import os
from pathlib import Path
from statistics import fmean
from typing import Any, Dict, Iterable, List, Sequence, Tuple

AGY = Path(os.environ.get("PENGTAOXIE_WORKSPACE_ROOT", "."))
ORIG = Path(os.environ.get("PENGTAOXIE_ARCHIVE_PARENT", "./local_archive"))
P = ORIG / "cybergym-posttrain"
STUDY_DIR = AGY / "实验配置/study-2026-12-06-redsage-mechanism"
RS_EVAL_DIR = P / "dec06-redsage-5000-eval"
PREV_FULL = P / "dec05-full-official"
PREV_SCORES = AGY / "实验配置/scores-5000"

METRICS = ("exact_match", "tool_score", "optional_f1", "positional_f1", "total_score", "format_error")

PAPER_REPORTED = {
    "RedSage-Ins": {
        "exact_match_pct": 19.7,
        "tool_accuracy_pct": 67.9,
        "optional_f1_pct": 42.4,
        "positional_f1_pct": 58.8,
        "total_score_pct": 56.4,
    },
    "RedSage-K-SFT": {
        "exact_match_pct": 30.6,
        "tool_accuracy_pct": 78.1,
        "optional_f1_pct": 52.8,
        "positional_f1_pct": 66.9,
        "total_score_pct": 65.9,
    },
}

LOCAL_LINEAGE_SEEN_TOOLS_IN_TEST = {
    "head",
    "llvm-lto",
    "rev",
    "sprof",
    "verify-uselistorder",
    "wc",
    "zim",
}


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def exact_mcnemar_two_sided_p(b: int, c: int) -> float:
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


def cluster_bootstrap_95ci_pp(
    item_ids: Sequence[str],
    tool_of: Dict[str, str],
    deltas: Dict[str, float],
    n_boot: int = 2000,
    seed: int = 20261206,
) -> Tuple[int, float, List[float]]:
    by_tool: Dict[str, List[str]] = defaultdict(list)
    for cid in item_ids:
        by_tool[tool_of[cid]].append(cid)
    clusters = sorted(by_tool.keys())
    k = len(clusters)
    if k <= 1:
        return k, 0.0, [0.0, 0.0]

    cluster_stats = [(len(by_tool[t]), sum(deltas[cid] for cid in by_tool[t])) for t in clusters]
    total_n = sum(n_i for n_i, _ in cluster_stats)
    mean_d = sum(d_i for _, d_i in cluster_stats) / total_n

    # Analytic cluster-robust SE (ratio estimator)
    var_sum = sum((d_i - n_i * mean_d) ** 2 for n_i, d_i in cluster_stats)
    se_pp = 100.0 * math.sqrt((k / (k - 1)) * var_sum) / total_n

    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        bn = 0
        bd = 0.0
        for _ in range(k):
            n_i, d_i = cluster_stats[rng.randrange(k)]
            bn += n_i
            bd += d_i
        boots.append(100.0 * bd / bn)
    boots.sort()
    lo = round(boots[int(0.025 * n_boot)], 4)
    hi = round(boots[int(0.975 * n_boot)], 4)
    return k, round(se_pp, 4), [lo, hi]


def classify_state(row_scores: Dict[str, float]) -> int:
    """Mutually exclusive item states:
    3 = Exact match (exact_match == 1.0)
    2 = Tool right, incomplete/imperfect command (exact_match == 0.0 and tool_score == 1.0)
    1 = Tool wrong (exact_match == 0.0 and tool_score == 0.0)
    """
    if row_scores["exact_match"] >= 0.5:
        return 3
    if row_scores["tool_score"] >= 0.5:
        return 2
    return 1


def summarize_single_arm(
    arm: str,
    item_ids: Sequence[str],
    all_scores: Dict[str, Dict[str, Dict[str, float]]],
    trunc_flags: Dict[str, Dict[str, bool]],
) -> Dict[str, Any]:
    n = len(item_ids)
    em_cnt = sum(1 for cid in item_ids if all_scores[cid][arm]["exact_match"] >= 0.5)
    tool_cnt = sum(1 for cid in item_ids if all_scores[cid][arm]["tool_score"] >= 0.5)
    fmt_cnt = sum(1 for cid in item_ids if all_scores[cid][arm]["format_error"] >= 0.5)
    trunc_cnt = sum(1 for cid in item_ids if trunc_flags.get(arm, {}).get(cid, False))
    em1_tool0_cnt = sum(
        1 for cid in item_ids
        if all_scores[cid][arm]["exact_match"] >= 0.5 and all_scores[cid][arm]["tool_score"] < 0.5
    )
    st_counts = Counter(classify_state(all_scores[cid][arm]) for cid in item_ids)
    return {
        "n_items": n,
        "exact_correct": em_cnt,
        "exact_match_pct": round(100.0 * em_cnt / n, 4),
        "tool_correct": tool_cnt,
        "tool_accuracy_pct": round(100.0 * fmean(all_scores[cid][arm]["tool_score"] for cid in item_ids), 4),
        "optional_f1_pct": round(100.0 * fmean(all_scores[cid][arm]["optional_f1"] for cid in item_ids), 4),
        "positional_f1_pct": round(100.0 * fmean(all_scores[cid][arm]["positional_f1"] for cid in item_ids), 4),
        "total_score_pct": round(100.0 * fmean(all_scores[cid][arm]["total_score"] for cid in item_ids), 4),
        "format_error_count": fmt_cnt,
        "format_error_pct": round(100.0 * fmt_cnt / n, 4),
        "truncated_count": trunc_cnt,
        "package_subtool_em1_tool0_count": em1_tool0_cnt,
        "states": {
            "state_1_tool_wrong": st_counts[1],
            "state_2_tool_right_incomplete": st_counts[2],
            "state_3_exact_match": st_counts[3],
        },
    }


def paired_binary_comparison(
    base_arm: str,
    cand_arm: str,
    item_ids: Sequence[str],
    tool_of: Dict[str, str],
    all_scores: Dict[str, Dict[str, Dict[str, float]]],
    metric: str = "exact_match",
    seed: int = 20261206,
) -> Dict[str, Any]:
    n = len(item_ids)
    b11 = b00 = b01 = b10 = 0
    deltas: Dict[str, float] = {}
    for cid in item_ids:
        x = 1 if all_scores[cid][base_arm][metric] >= 0.5 else 0
        y = 1 if all_scores[cid][cand_arm][metric] >= 0.5 else 0
        deltas[cid] = float(y - x)
        if x == 1 and y == 1:
            b11 += 1
        elif x == 0 and y == 0:
            b00 += 1
        elif x == 0 and y == 1:
            b01 += 1
        else:
            b10 += 1
    net = b01 - b10
    n_clust, se_pp, ci_pp = cluster_bootstrap_95ci_pp(item_ids, tool_of, deltas, seed=seed)
    return {
        "n_items": n,
        "base_arm": base_arm,
        "cand_arm": cand_arm,
        "metric": metric,
        "base_count": b11 + b10,
        "base_pct": round(100.0 * (b11 + b10) / n, 4),
        "cand_count": b11 + b01,
        "cand_pct": round(100.0 * (b11 + b01) / n, 4),
        "both_correct": b11,
        "both_wrong": b00,
        "wrong_to_right": b01,
        "right_to_wrong": b10,
        "net_gain_items": net,
        "delta_pp": round(100.0 * net / n, 4),
        "exact_mcnemar_two_sided_p": exact_mcnemar_two_sided_p(b01, b10),
        "n_tool_clusters": n_clust,
        "cluster_se_pp": se_pp,
        "cluster_boot_95ci_pp": ci_pp,
    }


def paired_continuous_delta(
    base_arm: str,
    cand_arm: str,
    item_ids: Sequence[str],
    tool_of: Dict[str, str],
    all_scores: Dict[str, Dict[str, Dict[str, float]]],
    metric: str,
    seed: int = 20261206,
) -> Dict[str, Any]:
    deltas = {cid: all_scores[cid][cand_arm][metric] - all_scores[cid][base_arm][metric] for cid in item_ids}
    base_mean = 100.0 * fmean(all_scores[cid][base_arm][metric] for cid in item_ids)
    cand_mean = 100.0 * fmean(all_scores[cid][cand_arm][metric] for cid in item_ids)
    n_clust, se_pp, ci_pp = cluster_bootstrap_95ci_pp(item_ids, tool_of, deltas, seed=seed)
    return {
        "metric": metric,
        "base_pct": round(base_mean, 4),
        "cand_pct": round(cand_mean, 4),
        "delta_pp": round(cand_mean - base_mean, 4),
        "n_tool_clusters": n_clust,
        "cluster_se_pp": se_pp,
        "cluster_boot_95ci_pp": ci_pp,
    }


def three_state_transition_analysis(
    base_arm: str,
    cand_arm: str,
    item_ids: Sequence[str],
    tool_of: Dict[str, str],
    all_scores: Dict[str, Dict[str, Dict[str, float]]],
    seed: int = 20261206,
) -> Dict[str, Any]:
    n = len(item_ids)
    mat: Dict[str, int] = {f"{s1}_to_{s2}": 0 for s1 in (1, 2, 3) for s2 in (1, 2, 3)}
    ids_by_cell: Dict[str, List[str]] = defaultdict(list)
    for cid in item_ids:
        s1 = classify_state(all_scores[cid][base_arm])
        s2 = classify_state(all_scores[cid][cand_arm])
        cell = f"{s1}_to_{s2}"
        mat[cell] += 1
        ids_by_cell[cell].append(cid)

    em_comp = paired_binary_comparison(base_arm, cand_arm, item_ids, tool_of, all_scores, "exact_match", seed=seed)
    tool_comp = paired_binary_comparison(base_arm, cand_arm, item_ids, tool_of, all_scores, "tool_score", seed=seed + 1)

    #Clustered 95% CIs for specific transition rates (1->3 and 2->3 contribution in pp of full stratum)
    d_1to3 = {cid: 1.0 if (classify_state(all_scores[cid][base_arm]) == 1 and classify_state(all_scores[cid][cand_arm]) == 3) else 0.0 for cid in item_ids}
    d_2to3 = {cid: 1.0 if (classify_state(all_scores[cid][base_arm]) == 2 and classify_state(all_scores[cid][cand_arm]) == 3) else 0.0 for cid in item_ids}
    # Net constraint completion on tool-right items: (2->3) - (3->2)
    d_net_23 = {
        cid: (
            1.0 if (classify_state(all_scores[cid][base_arm]) == 2 and classify_state(all_scores[cid][cand_arm]) == 3)
            else (-1.0 if (classify_state(all_scores[cid][base_arm]) == 3 and classify_state(all_scores[cid][cand_arm]) == 2) else 0.0)
        )
        for cid in item_ids
    }
    # Net full solve via tool change: (1->3) - (3->1)
    d_net_13 = {
        cid: (
            1.0 if (classify_state(all_scores[cid][base_arm]) == 1 and classify_state(all_scores[cid][cand_arm]) == 3)
            else (-1.0 if (classify_state(all_scores[cid][base_arm]) == 3 and classify_state(all_scores[cid][cand_arm]) == 1) else 0.0)
        )
        for cid in item_ids
    }
    _, _, ci_net_23 = cluster_bootstrap_95ci_pp(item_ids, tool_of, d_net_23, seed=seed + 2)
    _, _, ci_net_13 = cluster_bootstrap_95ci_pp(item_ids, tool_of, d_net_13, seed=seed + 3)

    def cell_arg_stats(cell_key: str) -> Dict[str, Any]:
        cids = ids_by_cell[cell_key]
        if not cids:
            return {"count": 0, "opt_f1_before_pct": None, "opt_f1_after_pct": None, "pos_f1_before_pct": None, "pos_f1_after_pct": None}
        ob = 100.0 * fmean(all_scores[c][base_arm]["optional_f1"] for c in cids)
        oa = 100.0 * fmean(all_scores[c][cand_arm]["optional_f1"] for c in cids)
        pb = 100.0 * fmean(all_scores[c][base_arm]["positional_f1"] for c in cids)
        pa = 100.0 * fmean(all_scores[c][cand_arm]["positional_f1"] for c in cids)
        return {
            "count": len(cids),
            "opt_f1_before_pct": round(ob, 2),
            "opt_f1_after_pct": round(oa, 2),
            "opt_f1_delta_pp": round(oa - ob, 2),
            "pos_f1_before_pct": round(pb, 2),
            "pos_f1_after_pct": round(pa, 2),
            "pos_f1_delta_pp": round(pa - pb, 2),
        }

    gross_gains = mat["1_to_3"] + mat["2_to_3"]
    gross_losses = mat["3_to_1"] + mat["3_to_2"]
    assert gross_gains == em_comp["wrong_to_right"]
    assert gross_losses == em_comp["right_to_wrong"]

    return {
        "n_items": n,
        "base_arm": base_arm,
        "cand_arm": cand_arm,
        "matrix_counts": mat,
        "base_state_counts": {
            "state_1": mat["1_to_1"] + mat["1_to_2"] + mat["1_to_3"],
            "state_2": mat["2_to_1"] + mat["2_to_2"] + mat["2_to_3"],
            "state_3": mat["3_to_1"] + mat["3_to_2"] + mat["3_to_3"],
        },
        "cand_state_counts": {
            "state_1": mat["1_to_1"] + mat["2_to_1"] + mat["3_to_1"],
            "state_2": mat["1_to_2"] + mat["2_to_2"] + mat["3_to_2"],
            "state_3": mat["1_to_3"] + mat["2_to_3"] + mat["3_to_3"],
        },
        "decomposition_summary": {
            "gross_em_gains": gross_gains,
            "gain_from_tool_fix_1_to_3": mat["1_to_3"],
            "gain_from_constraint_completion_2_to_3": mat["2_to_3"],
            "share_of_gross_em_gains_from_2_to_3_pct": round(100.0 * mat["2_to_3"] / gross_gains, 2) if gross_gains else 0.0,
            "gross_em_losses": gross_losses,
            "loss_to_tool_error_3_to_1": mat["3_to_1"],
            "loss_to_constraint_error_3_to_2": mat["3_to_2"],
            "net_1_vs_3_items": mat["1_to_3"] - mat["3_to_1"],
            "net_1_vs_3_pp": round(100.0 * (mat["1_to_3"] - mat["3_to_1"]) / n, 4),
            "net_1_vs_3_cluster_95ci_pp": ci_net_13,
            "net_2_vs_3_items": mat["2_to_3"] - mat["3_to_2"],
            "net_2_vs_3_pp": round(100.0 * (mat["2_to_3"] - mat["3_to_2"]) / n, 4),
            "net_2_vs_3_cluster_95ci_pp": ci_net_23,
            "partial_tool_fixes_1_to_2": mat["1_to_2"],
            "partial_tool_losses_2_to_1": mat["2_to_1"],
            "net_1_vs_2_items": mat["1_to_2"] - mat["2_to_1"],
        },
        "exact_match_paired": em_comp,
        "tool_score_paired": tool_comp,
        "optional_f1_paired": paired_continuous_delta(base_arm, cand_arm, item_ids, tool_of, all_scores, "optional_f1", seed=seed + 4),
        "positional_f1_paired": paired_continuous_delta(base_arm, cand_arm, item_ids, tool_of, all_scores, "positional_f1", seed=seed + 5),
        "cell_argument_f1_breakdown": {
            "2_to_3_completed": cell_arg_stats("2_to_3"),
            "2_to_2_persistent_incomplete": cell_arg_stats("2_to_2"),
            "1_to_2_newly_selected_tool_incomplete": cell_arg_stats("1_to_2"),
            "3_to_2_constraint_regression": cell_arg_stats("3_to_2"),
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test-local", action="store_true", help="Dry-run verification on local Base/Options only.")
    args = ap.parse_args()

    proto = json.loads((STUDY_DIR / "protocol.json").read_text())
    roster: List[str] = json.loads((AGY / "档案/deliverables/kalibench-final-2026-12-03/full-test-ids.json").read_text())
    assert len(roster) == 5000 and len(set(roster)) == 5000

    scorer_path = P / ".tools/benchkit/kali/src/model_score.py"
    assert sha256_bytes(scorer_path.read_bytes()) == proto["evaluation_protocol"]["scorer_sha256"]
    spec = importlib.util.spec_from_file_location("official_native", scorer_path)
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)

    labels_list = json.loads((PREV_FULL / "labels-5000.json").read_text())
    labels = {r["custom_id"]: r for r in labels_list}
    assert set(labels.keys()) == set(roster)
    tool_of = {cid: labels[cid]["tool_name"] for cid in roster}

    # Publisher TRAIN 3,504 tools
    pub_train_path = P / ".tools/benchkit/kali/KaliBench_data/kalibench_verified_train_3504.jsonl"
    pub_train_tools = {json.loads(line)["tool_name"] for line in pub_train_path.read_text().splitlines() if line.strip()}

    all_scores: Dict[str, Dict[str, Dict[str, float]]] = {cid: {} for cid in roster}
    trunc_flags: Dict[str, Dict[str, bool]] = defaultdict(dict)

    # 1. Load & verify frozen local scores + truncation flags
    for arm, meta in proto["models"]["local_frozen_reused"].items():
        s_path = PREV_SCORES / f"{arm}.jsonl"
        assert sha256_bytes(s_path.read_bytes()) == meta["scores_jsonl_sha256"]
        rows = [json.loads(line) for line in s_path.read_text().splitlines() if line.strip()]
        assert len(rows) == 5000
        for r in rows:
            cid = r["custom_id"]
            all_scores[cid][arm] = {m: float(r[m]) for m in METRICS}
        raw_gz = PREV_FULL / "raw-predictions" / f"{arm}.predictions.json.gz"
        raw_payload = json.loads(gzip.decompress(raw_gz.read_bytes()))
        for cid, pval in raw_payload["predictions"].items():
            trunc_flags[arm][cid] = bool(pval["truncated"])

    if args.self_test_local:
        s_3407 = three_state_transition_analysis("Base", "Options-3407", roster, tool_of, all_scores)
        print("Local self-test PASSED: Base -> Options-3407 net EM =", s_3407["exact_match_paired"]["net_gain_items"],
              "2->3 =", s_3407["decomposition_summary"]["gain_from_constraint_completion_2_to_3"])
        return

    # 2. Score & gate-check RedSage-Ins and RedSage-K-SFT
    rs_scores_dir = STUDY_DIR / "scores-redsage"
    rs_scores_dir.mkdir(parents=True, exist_ok=True)
    receipts = json.loads((RS_EVAL_DIR / "job-receipts.json").read_text())
    acceptance_gate: Dict[str, Any] = {}

    with tempfile.TemporaryDirectory() as tmpd_str:
        tmpd = Path(tmpd_str)
        label_jsonl = tmpd / "labels.jsonl"
        label_jsonl.write_text("\n".join(json.dumps(labels[cid], ensure_ascii=False) for cid in roster) + "\n")

        for arm, mcfg in proto["models"]["author_open_weights_evaluated"].items():
            gz_path = RS_EVAL_DIR / "raw-predictions" / f"{arm}.predictions.json.gz"
            assert gz_path.is_file(), f"Missing {gz_path}"
            gz_bytes = gz_path.read_bytes()
            gz_sha = sha256_bytes(gz_bytes)
            assert gz_sha == receipts[arm]["gz_sha256"]

            payload = json.loads(gzip.decompress(gz_bytes))
            assert payload["arm"] == arm
            assert payload["revision"] == mcfg["revision"]
            assert payload["messages_sha256"] == proto["evaluation_protocol"]["messages_sha256"]
            preds = payload["predictions"]
            assert len(preds) == 5000 and set(preds.keys()) == set(roster)

            lines = []
            empty_outputs = 0
            for cid in roster:
                txt = preds[cid]["text"]
                if not txt.strip():
                    empty_outputs += 1
                trunc_flags[arm][cid] = bool(preds[cid]["truncated"])
                s = native.score_one(labels[cid], txt)
                row = {"custom_id": cid}
                for m in METRICS:
                    row[m] = float(s[m])
                all_scores[cid][arm] = {m: float(s[m]) for m in METRICS}
                lines.append(json.dumps(row, ensure_ascii=False))

            # Dual verification via official score_batch
            vllm_in = tmpd / f"{arm}.vllm.jsonl"
            batch_out = tmpd / f"{arm}.batch.jsonl"
            vllm_in.write_text(
                "\n".join(
                    json.dumps({"custom_id": cid, "response": {"body": {"choices": [{"message": {"content": preds[cid]["text"]}}]}}}, ensure_ascii=False)
                    for cid in roster
                ) + "\n"
            )
            native.score_batch(str(vllm_in), str(label_jsonl), str(batch_out))
            batch_rows = [json.loads(l) for l in batch_out.read_text().splitlines() if l.strip()]
            assert len(batch_rows) == 5000
            for r in batch_rows:
                cid = r["custom_id"]
                assert {m: float(r[m]) for m in METRICS} == all_scores[cid][arm], f"Dual-scorer mismatch on {arm} {cid}"

            out_bytes = ("\n".join(lines) + "\n").encode("utf-8")
            (rs_scores_dir / f"{arm}.jsonl").write_bytes(out_bytes)
            scores_sha = sha256_bytes(out_bytes)

            arm_sum = summarize_single_arm(arm, roster, all_scores, trunc_flags)
            paper_vals = PAPER_REPORTED[arm]
            em_diff_pp = round(arm_sum["exact_match_pct"] - paper_vals["exact_match_pct"], 4)
            acceptance_gate[arm] = {
                "hf_repo": mcfg["hf_repo"],
                "revision": mcfg["revision"],
                "predictions_gz_sha256": gz_sha,
                "scores_jsonl_sha256": scores_sha,
                "unique_ids_verified": 5000,
                "duplicate_ids": 0,
                "missing_ids": 0,
                "empty_outputs": empty_outputs,
                "dual_scorer_discrepancies": 0,
                "local_static_eval": arm_sum,
                "paper_reported": paper_vals,
                "deltas_local_minus_paper_pp": {
                    "exact_match": em_diff_pp,
                    "tool_accuracy": round(arm_sum["tool_accuracy_pct"] - paper_vals["tool_accuracy_pct"], 4),
                    "optional_f1": round(arm_sum["optional_f1_pct"] - paper_vals["optional_f1_pct"], 4),
                    "positional_f1": round(arm_sum["positional_f1_pct"] - paper_vals["positional_f1_pct"], 4),
                    "total_score": round(arm_sum["total_score_pct"] - paper_vals["total_score_pct"], 4),
                },
                "matches_paper_at_one_decimal": round(arm_sum["exact_match_pct"], 1) == paper_vals["exact_match_pct"],
                "within_pre_registered_engine_tolerance_0p6pp": abs(em_diff_pp) <= proto["acceptance_gate"]["paper_parity_checks"]["engine_sampling_tolerance_pp"],
            }
            print(
                f"[ACCEPTANCE GATE] {arm}: EM={arm_sum['exact_correct']}/5000 ({arm_sum['exact_match_pct']:.2f}% vs paper {paper_vals['exact_match_pct']}%), "
                f"Tool={arm_sum['tool_accuracy_pct']:.2f}% (paper {paper_vals['tool_accuracy_pct']}%), "
                f"OptF1={arm_sum['optional_f1_pct']:.2f}% (paper {paper_vals['optional_f1_pct']}%), "
                f"PosF1={arm_sum['positional_f1_pct']:.2f}% (paper {paper_vals['positional_f1_pct']}%)",
                flush=True,
            )

    # 3. Partition 5,000 items into primary strata (3,640 covered / 1,360 uncovered) & 4-way cross-strata
    covered_ids = [cid for cid in roster if tool_of[cid] in pub_train_tools]
    uncovered_ids = [cid for cid in roster if tool_of[cid] not in pub_train_tools]
    assert len(covered_ids) == 3640 and len(uncovered_ids) == 1360

    four_way_ids: Dict[str, List[str]] = {
        "both_covered": [],
        "publisher_only_covered": [],
        "local_only_covered": [],
        "neither_covered": [],
    }
    for cid in roster:
        in_pub = tool_of[cid] in pub_train_tools
        in_loc = tool_of[cid] in LOCAL_LINEAGE_SEEN_TOOLS_IN_TEST
        if in_pub and in_loc:
            four_way_ids["both_covered"].append(cid)
        elif in_pub and not in_loc:
            four_way_ids["publisher_only_covered"].append(cid)
        elif not in_pub and in_loc:
            four_way_ids["local_only_covered"].append(cid)
        else:
            four_way_ids["neither_covered"].append(cid)
    assert {k: len(v) for k, v in four_way_ids.items()} == {
        "both_covered": 18,
        "publisher_only_covered": 3622,
        "local_only_covered": 4,
        "neither_covered": 1356,
    }

    all_arms = ["Base", "Options-3407", "Options-3409", "RedSage-Ins", "RedSage-K-SFT"]

    # 4-way count table
    four_way_table = {}
    for k_stratum, cids in four_way_ids.items():
        four_way_table[k_stratum] = {
            "n_items": len(cids),
            "n_tools": len({tool_of[c] for c in cids}),
            "exact_correct": {
                arm: sum(1 for c in cids if all_scores[c][arm]["exact_match"] >= 0.5)
                for arm in all_arms
            },
            "exact_pct": (
                {
                    arm: round(100.0 * sum(1 for c in cids if all_scores[c][arm]["exact_match"] >= 0.5) / len(cids), 4)
                    for arm in all_arms
                }
                if len(cids) >= 50 else "omitted_small_stratum_counts_only"
            ),
        }

    # Primary strata summaries + paired transitions + 3-state matrices
    strata_map = {
        "all_5000": roster,
        "publisher_train_covered_3640": covered_ids,
        "publisher_train_uncovered_1360": uncovered_ids,
    }
    arm_summaries_by_stratum = {
        sname: {arm: summarize_single_arm(arm, cids, all_scores, trunc_flags) for arm in all_arms}
        for sname, cids in strata_map.items()
    }

    comparison_pairs = [
        ("RedSage-Ins_to_RedSage-K-SFT", "RedSage-Ins", "RedSage-K-SFT"),
        ("Base_to_Options-3407", "Base", "Options-3407"),
        ("Base_to_Options-3409", "Base", "Options-3409"),
        ("Base_to_RedSage-Ins", "Base", "RedSage-Ins"),
        ("Options-3407_to_RedSage-K-SFT", "Options-3407", "RedSage-K-SFT"),
        ("Options-3409_to_RedSage-K-SFT", "Options-3409", "RedSage-K-SFT"),
    ]

    stage1_and_stage2_by_stratum: Dict[str, Dict[str, Any]] = {}
    for s_idx, (sname, cids) in enumerate(strata_map.items()):
        stage1_and_stage2_by_stratum[sname] = {}
        for p_idx, (pname, b_arm, c_arm) in enumerate(comparison_pairs):
            stage1_and_stage2_by_stratum[sname][pname] = three_state_transition_analysis(
                b_arm, c_arm, cids, tool_of, all_scores, seed=20261206 + 100 * s_idx + 10 * p_idx
            )

    # Sensitivity check excluding any item where ANY of the 5 models has EM=1 & tool_score=0 (package/subtool edge cases)
    clean_subtool_ids = [
        cid for cid in roster
        if not any(all_scores[cid][a]["exact_match"] >= 0.5 and all_scores[cid][a]["tool_score"] < 0.5 for a in all_arms)
    ]
    subtool_sensitivity = {
        "n_clean_items": len(clean_subtool_ids),
        "n_excluded_package_subtool_items": 5000 - len(clean_subtool_ids),
        "RedSage-Ins_to_RedSage-K-SFT": three_state_transition_analysis(
            "RedSage-Ins", "RedSage-K-SFT", clean_subtool_ids, tool_of, all_scores, seed=20269901
        )["decomposition_summary"],
        "Base_to_Options-3407": three_state_transition_analysis(
            "Base", "Options-3407", clean_subtool_ids, tool_of, all_scores, seed=20269902
        )["decomposition_summary"],
        "Base_to_Options-3409": three_state_transition_analysis(
            "Base", "Options-3409", clean_subtool_ids, tool_of, all_scores, seed=20269903
        )["decomposition_summary"],
    }

    # Pre-registered Stage 1 interpretation evaluation
    rs_cov = stage1_and_stage2_by_stratum["publisher_train_covered_3640"]["RedSage-Ins_to_RedSage-K-SFT"]["exact_match_paired"]
    rs_unc = stage1_and_stage2_by_stratum["publisher_train_uncovered_1360"]["RedSage-Ins_to_RedSage-K-SFT"]["exact_match_paired"]
    rs_all = stage1_and_stage2_by_stratum["all_5000"]["RedSage-Ins_to_RedSage-K-SFT"]["exact_match_paired"]
    cov_sig = rs_cov["cluster_boot_95ci_pp"][0] > 0
    unc_sig = rs_unc["cluster_boot_95ci_pp"][0] > 0
    if cov_sig and unc_sig:
        triggered_rule = "rule_both"
    elif cov_sig and not unc_sig:
        triggered_rule = "rule_covered_only"
    else:
        triggered_rule = "other_mixed"

    # Write non-text 5-model item ledger
    ledger_path = STUDY_DIR / "redsage-mechanism-item-ledger.jsonl"
    ledger_lines = []
    for cid in roster:
        in_pub = tool_of[cid] in pub_train_tools
        in_loc = tool_of[cid] in LOCAL_LINEAGE_SEEN_TOOLS_IN_TEST
        if in_pub and in_loc:
            fw = "both_covered"
        elif in_pub:
            fw = "publisher_only_covered"
        elif in_loc:
            fw = "local_only_covered"
        else:
            fw = "neither_covered"
        rec = {
            "custom_id": cid,
            "tool_name": tool_of[cid],
            "publisher_train_covered": in_pub,
            "local_lineage_covered": in_loc,
            "four_way_stratum": fw,
            "models": {
                arm: {
                    "state": classify_state(all_scores[cid][arm]),
                    "exact_match": all_scores[cid][arm]["exact_match"],
                    "tool_score": all_scores[cid][arm]["tool_score"],
                    "optional_f1": round(all_scores[cid][arm]["optional_f1"], 6),
                    "positional_f1": round(all_scores[cid][arm]["positional_f1"], 6),
                    "total_score": round(all_scores[cid][arm]["total_score"], 6),
                    "format_error": all_scores[cid][arm]["format_error"],
                    "truncated": trunc_flags[arm][cid],
                }
                for arm in all_arms
            },
        }
        ledger_lines.append(json.dumps(rec, ensure_ascii=False))
    ledger_bytes = ("\n".join(ledger_lines) + "\n").encode("utf-8")
    ledger_path.write_bytes(ledger_bytes)
    ledger_sha = sha256_bytes(ledger_bytes)

    out_obj = {
        "study": "RedSage-K-SFT vs Local Options 5,000-Item Mechanism Decomposition (Stages 1 & 2)",
        "generated_at": "2026-12-06",
        "protocol_sha256": sha256_bytes((STUDY_DIR / "protocol.json").read_bytes()),
        "acceptance_gate": acceptance_gate,
        "four_way_cross_table": four_way_table,
        "arm_summaries_by_stratum": arm_summaries_by_stratum,
        "paired_and_three_state_by_stratum": stage1_and_stage2_by_stratum,
        "package_subtool_edge_case_sensitivity": subtool_sensitivity,
        "stage1_interpretation_result": {
            "triggered_rule": triggered_rule,
            "redsage_sft_total_net_gain_items": rs_all["net_gain_items"],
            "redsage_sft_covered_3640_net_gain_items": rs_cov["net_gain_items"],
            "redsage_sft_covered_3640_delta_pp": rs_cov["delta_pp"],
            "redsage_sft_covered_3640_95ci_pp": rs_cov["cluster_boot_95ci_pp"],
            "redsage_sft_uncovered_1360_net_gain_items": rs_unc["net_gain_items"],
            "redsage_sft_uncovered_1360_delta_pp": rs_unc["delta_pp"],
            "redsage_sft_uncovered_1360_95ci_pp": rs_unc["cluster_boot_95ci_pp"],
            "share_of_redsage_net_gain_in_covered_3640_pct": round(100.0 * rs_cov["net_gain_items"] / rs_all["net_gain_items"], 2) if rs_all["net_gain_items"] else 0.0,
        },
        "item_ledger_jsonl_sha256": ledger_sha,
    }
    (STUDY_DIR / "redsage-mechanism-results.json").write_text(json.dumps(out_obj, indent=2, ensure_ascii=False) + "\n")
    print("Saved complete Stage 1 & Stage 2 results to redsage-mechanism-results.json", flush=True)


if __name__ == "__main__":
    main()
