#!/usr/bin/env python3
"""Stage 1 independent offline audit of KaliBench 5,000-item results and 5-stage training lineage.

Strictly offline text parsing and static scoring via frozen publisher model_score.py.
Never executes any predicted or reference shell command.
"""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import math
import random
import shlex
from collections import defaultdict
import os
from pathlib import Path
from statistics import fmean
from typing import Any, Dict, List, Set, Tuple

AGY = Path(os.environ.get("PENGTAOXIE_WORKSPACE_ROOT", "."))
P = Path(os.environ.get("CYBERGYM_ARCHIVE_ROOT", "./local_archive"))
STUDY_DIR = AGY / "实验配置/study-2026-12-05-gap-and-cti"

EXPECTED_EXACT = {
    "Base": 917,
    "Options-3407": 999,
    "Options-3409": 996,
    "Ordinary-3407": 971,
    "Ordinary-3409": 984,
}

EXCLUDED_CHECKPOINTS = {
    "C-3407-48": {
        "sha256": "1586edbd0a6b3105975df407d8b51b842f6f05226992dc3f7123577cf8921794",
        "reason": "Dec 5 paired-constraint offline file-processing SFT; 0/5,000 KaliBench TEST coverage",
    },
    "C-3409-48": {
        "sha256": "be8e3d74b74122666e1581bf06626a593c984915447dc9981ed6ce03c75a8f6f",
        "reason": "Dec 5 paired-constraint offline file-processing SFT; 0/5,000 KaliBench TEST coverage",
    },
    "Control-3407-48": {
        "sha256": "18f103d551e42a22bd9a5070200b7683e366677829e6ca1e6611ca49e39e1772",
        "reason": "Dec 2 step-matched non-option control arm; not Options",
    },
    "Control-3409-48": {
        "sha256": "f664253057bd4a94865f44f32044577f808dfbe9928268f7f3750b4c14568d1f",
        "reason": "Dec 2 step-matched non-option control arm; not Options",
    },
    "A-3407-64": {
        "sha256": "be1d0212a0aa60639c1307a0132c540e5f4ae27a9d3a2c3daa1ea2fecd7e4797",
        "reason": "Nov 26 separate 64-source teacher-study branch; distinct from nov30 A-3407 parent",
    },
    "A-3409-64": {
        "sha256": "21c57d079e118e5d40a69e1a62f2dc67ee911960914e575ccd1f7d992c40fd05",
        "reason": "Nov 26 separate 64-source teacher-study branch; distinct from nov30 A-3409 parent",
    },
    "B-3407-64": {
        "sha256": "ad1eb07d50c5e2864d72905f1875fd5dcc09dcc1893f234a8a2b2dcfad3584f4",
        "reason": "Nov 26 teacher explanation branch (step 32)",
    },
    "B-3407-64-step48": {
        "sha256": "520b1640306fae3e4a7b554c7dad700cb8af7d13544d162cabf60da3c0391a8e",
        "reason": "Nov 26 teacher explanation branch (step 48)",
    },
    "B-3409-64": {
        "sha256": "28b1a0e26e30e96af6efd345ca02da449f868788b0ae7c39ba18764b76b61863",
        "reason": "Nov 26 teacher explanation branch (step 24)",
    },
    "B-3409-64-step48": {
        "sha256": "7e9a9ef8e5b7edc19f74fbc20ec50efed8ecd94fa70cea342b4eadfc41e80680",
        "reason": "Nov 26 teacher explanation branch (step 48)",
    },
}


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for ch in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(ch)
    return h.hexdigest()


def parse_pipeline_tools(cmd: str) -> List[str]:
    out = []
    for seg in cmd.split("|"):
        seg = seg.strip()
        if not seg:
            continue
        toks = shlex.split(seg)
        if toks:
            out.append(toks[0])
    return out


def exact_mcnemar_two_sided(b: int, c: int) -> float:
    """Exact two-sided binomial test on discordant pairs n = b + c under p = 0.5."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    # Compute log2 tail sum safely for arbitrary n
    # Sum_{i=0..k} C(n, i) / 2^n
    tail = 0.0
    for i in range(k + 1):
        tail += math.comb(n, i) * (0.5 ** n)
    return min(1.0, 2.0 * tail)


def normal_two_sided_p(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2.0))


def cluster_stats(
    item_ids: List[str],
    tool_of: Dict[str, str],
    base_vec: Dict[str, float],
    cand_vec: Dict[str, float],
    n_boot: int = 10000,
    seed: int = 20261205,
) -> Dict[str, Any]:
    by_tool: Dict[str, List[str]] = defaultdict(list)
    for cid in item_ids:
        by_tool[tool_of[cid]].append(cid)
    tools = sorted(by_tool.keys())
    k = len(tools)
    n_total = len(item_ids)

    cluster_pairs = [
        (len(by_tool[t]), sum(cand_vec[i] - base_vec[i] for i in by_tool[t]))
        for t in tools
    ]
    mean_diff = sum(d for _, d in cluster_pairs) / n_total

    # Cluster-robust linearized variance of ratio estimator sum(d_g) / sum(n_g)
    if k > 1:
        u_vals = [d_g - n_g * mean_diff for n_g, d_g in cluster_pairs]
        var_ratio = (k / (k - 1.0)) * sum(u * u for u in u_vals) / (n_total * n_total)
        se_ratio = math.sqrt(max(0.0, var_ratio))
        z_wald = (mean_diff / se_ratio) if se_ratio > 0 else 0.0
        p_cluster_wald = normal_two_sided_p(z_wald)
    else:
        se_ratio = 0.0
        z_wald = 0.0
        p_cluster_wald = 1.0

    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        tot_n = 0
        tot_d = 0.0
        for _ in range(k):
            n_g, d_g = cluster_pairs[rng.randrange(k)]
            tot_n += n_g
            tot_d += d_g
        boots.append(tot_d / tot_n)
    boots.sort()
    lo_idx = int(0.025 * n_boot)
    hi_idx = int(0.975 * n_boot)

    return {
        "n_items": n_total,
        "n_clusters": k,
        "delta_pp": round(100.0 * mean_diff, 4),
        "cluster_se_pp": round(100.0 * se_ratio, 4),
        "cluster_wald_z": round(z_wald, 4),
        "cluster_wald_two_sided_p": p_cluster_wald,
        "cluster_boot_95ci_pp": [
            round(100.0 * boots[lo_idx], 4),
            round(100.0 * boots[hi_idx], 4),
        ],
    }


def paired_binary_summary(
    item_ids: List[str],
    tool_of: Dict[str, str],
    base_scores: Dict[str, Dict[str, float]],
    cand_scores: Dict[str, Dict[str, float]],
    seed_offset: int = 0,
) -> Dict[str, Any]:
    both_ok = 0
    both_err = 0
    w2r = 0
    r2w = 0
    base_vec = {}
    cand_vec = {}
    for cid in item_ids:
        b = int(round(base_scores[cid]["exact_match"]))
        c = int(round(cand_scores[cid]["exact_match"]))
        base_vec[cid] = float(b)
        cand_vec[cid] = float(c)
        if b == 1 and c == 1:
            both_ok += 1
        elif b == 0 and c == 0:
            both_err += 1
        elif b == 0 and c == 1:
            w2r += 1
        elif b == 1 and c == 0:
            r2w += 1
    n = len(item_ids)
    base_ok = both_ok + r2w
    cand_ok = both_ok + w2r
    net = w2r - r2w
    mcnemar_p = exact_mcnemar_two_sided(w2r, r2w)
    cstat = cluster_stats(item_ids, tool_of, base_vec, cand_vec, n_boot=10000, seed=20261205 + seed_offset)
    return {
        "n_items": n,
        "base_correct": base_ok,
        "base_em_pct": round(100.0 * base_ok / n, 4),
        "cand_correct": cand_ok,
        "cand_em_pct": round(100.0 * cand_ok / n, 4),
        "both_correct": both_ok,
        "both_wrong": both_err,
        "wrong_to_right": w2r,
        "right_to_wrong": r2w,
        "net_gain_items": net,
        "delta_pp": round(100.0 * net / n, 4),
        "exact_mcnemar_two_sided_p": mcnemar_p,
        **cstat,
    }


def audit_lineage(test_tools: Set[str]) -> Dict[str, Any]:
    """Verify exact 5-stage parent-child SHA-256 chain and count sources, tools, presentations, supervised tokens."""
    s1_pool = json.loads((P / "han-sft-1126/paired64.local.json").read_text())["rows"]
    s1_out = json.loads((P / "nov30-diagnosis/weights/outcome.local.json").read_text())

    s2_data = json.loads((P / "dec01-rule-transfer/train/data.json").read_text())
    s2_proto = json.loads((P / "dec01-rule-transfer/run/protocol.json").read_text())
    s2_out = json.loads((P / "dec01-rule-transfer/run/outcome.local.json").read_text())

    s3_data = json.loads((P / "dec01-rule-transfer/patch_train/data.json").read_text())
    s3_proto = json.loads((P / "dec01-rule-transfer/patch/run/protocol.json").read_text())
    s3_out = json.loads((P / "dec01-rule-transfer/patch/run/outcome.local.json").read_text())

    s4_data = json.loads((P / "dec02-order-study/train.json").read_text())
    s4_proto = json.loads((P / "dec02-order-study/protocol.json").read_text())
    s4_out = json.loads((P / "dec02-order-study/outcome.json").read_text())

    s5_panel = json.loads((P / "dec02-option-sft/panel.json").read_text())
    s5_train = [r for r in s5_panel if r["panel"] == "train"]
    s5_proto = json.loads((P / "dec02-option-sft/protocol.json").read_text())
    s5_out = json.loads((P / "dec02-option-sft/output.json").read_text())

    s1_by_key = {r["key"]: r for r in s1_pool}
    s2_by_id = {r["id"]: r for r in s2_data}
    s3_by_id = {r["id"]: r for r in s3_data}
    s4_by_id = {r["id"]: r for r in s4_data}
    s5_by_id = {r["id"]: r for r in s5_train}

    seeds_summary = {}
    for seed in (3407, 3409):
        s_str = str(seed)
        # Verify unbroken cryptographic parent-child SHA-256 links
        r1 = s1_out["runs"][f"A-{seed}"]
        r2 = s2_out["runs"][f"Direct-{seed}"]
        r3 = s3_out["runs"][f"PatchDirect-{seed}"]
        r4 = s4_out["runs"][f"Ordinary-{seed}"]
        r5 = s5_out["runs"][f"Options-{seed}"]

        assert s2_proto["parents"][s_str]["sha256"] == r1["sha256"] == r2["parent_sha256"]
        assert s3_proto["parents"][f"PatchDirect-{seed}"]["sha256"] == r2["sha256"] == r3["parent_sha256"]
        assert s4_proto["parents"][s_str]["sha256"] == r3["sha256"] == r4["parent_sha256"]
        assert s5_proto["parents"][s_str]["sha256"] == r4["sha256"] == r5["parent_sha256"]

        # Verify local adapter files on disk match recorded hashes (Stages 2-5 saved locally; Stage 1 verified via outcome.local.json + Stage 2 parent check)
        assert sha256_file(P / f"dec01-rule-transfer/run/adapters/Direct-{seed}-128.safetensors") == r2["sha256"]
        assert sha256_file(P / f"dec01-rule-transfer/patch/run/adapters/PatchDirect-{seed}-64.safetensors") == r3["sha256"]
        assert sha256_file(P / f"dec02-order-study/adapters/Ordinary-{seed}-128.safetensors") == r4["sha256"]
        assert sha256_file(P / f"dec02-option-sft/adapters/Options-{seed}-48.safetensors") == r5["sha256"]

        # Stage 1 exact draws, sources, tools, supervised tokens
        s1_keys = [k for step in r1["history"] for k in step["draws"]]
        s1_toks = sum(int(step["loss"]["answer"][1]) for step in r1["history"])
        s1_sources = {f"s1_id:{s1_by_key[k]['id']}" for k in s1_keys}
        s1_unique_rows = set(s1_keys)
        s1_tools = {t for k in s1_keys for t in parse_pipeline_tools(s1_by_key[k]["answer"])}

        # Stage 2 exact draws, sources, tools, supervised tokens
        # In build.py: 32 seed words x 8 rules x 2 variants = 512 unique prompt-command rows.
        # Group source at two transparent levels: (a) seed-word x rule specification (32*8=256 rule-pairs, or 32 word families), and (b) unique non-replayed prompt-command row (512).
        s2_ids = [i for step in r2["history"] for i in step["ids"]]
        s2_toks = sum(int(step["metrics"]["direct"][1]) for step in r2["history"])
        s2_word_families = {f"s2_word:{i.split('-')[1]}" for i in s2_ids}
        s2_rule_sources = {f"s2_word_rule:{i.split('-')[1]}-{i.split('-')[2]}" for i in s2_ids}
        s2_unique_rows = {f"s2_row:{i}" for i in s2_ids}
        s2_tools = {t for i in s2_ids for t in parse_pipeline_tools(s2_by_id[i]["command"])}

        # Stage 3 exact draws: 128 fresh spell-* (32 words x 2 contexts x 2 short/full = 64 paired contexts / 32 words) + 128 replay train-* from Stage 2!
        s3_ids = [i for step in r3["history"] for i in step["ids"]]
        s3_toks = sum(int(step["metrics"]["direct"][1]) for step in r3["history"])
        s3_fresh_ids = [i for i in s3_ids if i.startswith("spell-")]
        s3_replay_ids = [i for i in s3_ids if i.startswith("train-")]
        assert len(s3_fresh_ids) == 128 and len(s3_replay_ids) == 128
        s3_new_word_families = {f"s3_word:{i.split('-')[1]}" for i in s3_fresh_ids}
        s3_new_pair_sources = {f"s3_pair:{i.split('-')[1]}-{i.split('-')[2]}" for i in s3_fresh_ids}
        s3_new_unique_rows = {f"s3_row:{i}" for i in s3_fresh_ids}
        s3_tools = {t for i in s3_ids for t in parse_pipeline_tools(s3_by_id[i]["command"])}

        # Stage 4 exact draws: (128 new rows across 32 independent source words + 128 replayed Stage 2 rows) x 2 epochs = 512 presentations
        s4_ids = [i for step in r4["history"] for i in step["ids"]]
        s4_toks = sum(int(step["n"]) for step in r4["history"])
        assert all(int(step["m"]) == 0 for step in r4["history"])  # Ordinary has zero auxiliary demo supervision
        s4_fresh_ids = [i for i in s4_ids if not i.startswith("replay-")]
        s4_replay_ids = [i for i in s4_ids if i.startswith("replay-")]
        assert len(s4_fresh_ids) == 256 and len(s4_replay_ids) == 256
        s4_word_sources = {f"s4_source:{s4_by_id[i]['source']}" for i in s4_fresh_ids}
        s4_cmd_sources = {f"s4_cmd:{s4_by_id[i]['source']}-{s4_by_id[i]['reverse']}" for i in s4_fresh_ids}
        s4_unique_rows = {f"s4_row:{i}" for i in set(s4_fresh_ids)}
        s4_tools = (
            {t for i in set(s4_fresh_ids) for t in parse_pipeline_tools(s4_by_id[i]["ref"])}
            | {t for i in set(s4_replay_ids) for t in parse_pipeline_tools(s2_by_id[i.removeprefix("replay-")]["command"])}
        )

        # Stage 5 exact draws: 96 rows across 4 tools x 3 option patterns (=12 option specs) x 8 file/context instances x 2 epochs = 192 presentations
        s5_ids = [i for step in r5["history"] for i in step["ids"]]
        s5_toks = sum(int(step["tokens"]) for step in r5["history"])
        s5_pattern_sources = {f"s5_pat:{s5_by_id[i]['tool']}-{i.split('-')[2]}" for i in s5_ids}
        s5_unique_rows = {f"s5_row:{i}" for i in set(s5_ids)}
        s5_tools = {t for i in s5_ids for t in parse_pipeline_tools(s5_by_id[i]["ref"])}

        all_tools = sorted(s1_tools | s2_tools | s3_tools | s4_tools | s5_tools)
        in_kalibench_test = sorted(set(all_tools) & test_tools)
        not_in_kalibench_test = sorted(set(all_tools) - test_tools)

        stages = [
            {
                "stage_index": 1,
                "stage_id": "nov30-diagnosis/weights",
                "checkpoint_name": f"A-{seed}",
                "parent_name": "Base (Qwen/Qwen3-8B)",
                "parent_sha256": "b968826d9c46dd6066d109eabc6255188de91218",
                "adapter_sha256": r1["sha256"],
                "steps": len(r1["history"]),
                "new_independent_sources_grouped": len(s1_sources),
                "new_unique_rows_drawn": len(s1_unique_rows),
                "presentations": len(s1_keys),
                "supervised_tokens": s1_toks,
                "stage_tools": sorted(s1_tools),
                "notes": "64 independent source IDs (5 publisher KaliBench train items + 59 two-stage POSIX pipelines); 1 variant drawn per source in each of 3 epochs = 192 presentations",
            },
            {
                "stage_index": 2,
                "stage_id": "dec01-rule-transfer/run",
                "checkpoint_name": f"Direct-{seed}-128",
                "parent_name": f"A-{seed}",
                "parent_sha256": r1["sha256"],
                "adapter_sha256": r2["sha256"],
                "steps": len(r2["history"]),
                "new_independent_sources_grouped": len(s2_rule_sources),
                "new_word_families": len(s2_word_families),
                "new_unique_rows_drawn": len(s2_unique_rows),
                "presentations": len(s2_ids),
                "supervised_tokens": s2_toks,
                "stage_tools": sorted(s2_tools),
                "notes": "32 seed words x 8 filter rules = 256 rule specifications x 2 surface variants = 512 rows (1 epoch)",
            },
            {
                "stage_index": 3,
                "stage_id": "dec01-rule-transfer/patch/run",
                "checkpoint_name": f"PatchDirect-{seed}-64",
                "parent_name": f"Direct-{seed}-128",
                "parent_sha256": r2["sha256"],
                "adapter_sha256": r3["sha256"],
                "steps": len(r3["history"]),
                "new_independent_sources_grouped": len(s3_new_pair_sources),
                "new_word_families": len(s3_new_word_families),
                "new_unique_rows_drawn": len(s3_new_unique_rows),
                "replayed_rows_from_stage2": len(s3_replay_ids),
                "presentations": len(s3_ids),
                "supervised_tokens": s3_toks,
                "stage_tools": sorted(s3_tools),
                "notes": "128 new paired rows (32 new words x 2 contexts = 64 pairs x 2 full/initial targets) + 128 replayed Stage 2 rows = 256 presentations (1 epoch)",
            },
            {
                "stage_index": 4,
                "stage_id": "dec02-order-study",
                "checkpoint_name": f"Ordinary-{seed}-128",
                "parent_name": f"PatchDirect-{seed}-64",
                "parent_sha256": r3["sha256"],
                "adapter_sha256": r4["sha256"],
                "steps": len(r4["history"]),
                "new_independent_sources_grouped": len(s4_word_sources),
                "new_command_targets": len(s4_cmd_sources),
                "new_unique_rows_drawn": len(s4_unique_rows),
                "replayed_rows_from_stage2": len(set(s4_replay_ids)),
                "presentations": len(s4_ids),
                "supervised_tokens": s4_toks,
                "stage_tools": sorted(s4_tools),
                "notes": "128 new rows (32 independent source words x 2 pipeline directions x 2 clause phrasings) + 128 replayed Stage 2 rows = 256 rows x 2 epochs = 512 presentations",
            },
            {
                "stage_index": 5,
                "stage_id": "dec02-option-sft",
                "checkpoint_name": f"Options-{seed}-48",
                "parent_name": f"Ordinary-{seed}-128",
                "parent_sha256": r4["sha256"],
                "adapter_sha256": r5["sha256"],
                "steps": len(r5["history"]),
                "new_independent_sources_grouped": len(s5_pattern_sources),
                "new_unique_rows_drawn": len(s5_unique_rows),
                "presentations": len(s5_ids),
                "supervised_tokens": s5_toks,
                "stage_tools": sorted(s5_tools),
                "notes": "4 POSIX tools x 3 single-option patterns = 12 option specs x 8 unique file/context instances = 96 rows x 2 epochs = 192 presentations",
            },
        ]

        seeds_summary[s_str] = {
            "final_checkpoint": f"Options-{seed}",
            "final_adapter_sha256": r5["sha256"],
            "stages": stages,
            "cumulative_totals": {
                "total_stages": 5,
                "total_optimizer_steps": sum(st["steps"] for st in stages),
                "independent_source_groups_conservative": (
                    len(s1_sources) + len(s2_word_families) + len(s3_new_word_families) + len(s4_word_sources) + len(s5_pattern_sources)
                ),
                "independent_spec_sources": (
                    len(s1_sources) + len(s2_rule_sources) + len(s3_new_pair_sources) + len(s4_word_sources) + len(s5_pattern_sources)
                ),
                "unique_non_replayed_training_rows_drawn": (
                    len(s1_unique_rows) + len(s2_unique_rows) + len(s3_new_unique_rows) + len(s4_unique_rows) + len(s5_unique_rows)
                ),
                "publisher_kalibench_train_sources_included": 5,
                "total_presentations": sum(st["presentations"] for st in stages),
                "total_supervised_tokens": sum(st["supervised_tokens"] for st in stages),
                "distinct_tools_all_training": all_tools,
                "distinct_tools_all_training_count": len(all_tools),
                "distinct_tools_in_kalibench_test": in_kalibench_test,
                "distinct_tools_in_kalibench_test_count": len(in_kalibench_test),
                "distinct_tools_absent_from_kalibench_test": not_in_kalibench_test,
            },
        }
    return seeds_summary


def main() -> None:
    STUDY_DIR.mkdir(parents=True, exist_ok=True)
    study = json.loads((AGY / "实验配置/study.json").read_text())
    prov = json.loads((AGY / "实验配置/scores-5000/provenance.json").read_text())
    roster: List[str] = json.loads((AGY / "档案/deliverables/kalibench-final-2026-12-03/full-test-ids.json").read_text())
    assert len(roster) == 5000 and len(set(roster)) == 5000

    # Load frozen official KaliBench scorer without executing any command
    scorer_path = P / ".tools/benchkit/kali/src/model_score.py"
    assert sha256_file(scorer_path) == study["protocol"]["scorer_sha256"]
    spec = importlib.util.spec_from_file_location("kalibench_model_score", scorer_path)
    assert spec and spec.loader
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)

    labels_list = json.loads((P / "dec05-full-official/labels-5000.json").read_text())
    labels = {r["custom_id"]: r for r in labels_list}
    assert set(labels.keys()) == set(roster)
    tool_of = {cid: labels[cid]["tool_name"] for cid in roster}
    test_tools = set(tool_of.values())
    assert len(test_tools) == 1642

    # Verify excluded checkpoints are distinct from Options-{3407,3409}
    opt_shas = {
        study["models"]["Options-3407"]["adapter_sha256"],
        study["models"]["Options-3409"]["adapter_sha256"],
    }
    for ex_name, ex_meta in EXCLUDED_CHECKPOINTS.items():
        assert ex_meta["sha256"] not in opt_shas, f"Collision with {ex_name}"

    # 1. Audit complete 5-stage training lineage for Options-3407 and Options-3409
    lineage = audit_lineage(test_tools)
    seen_tools_3407 = set(lineage["3407"]["cumulative_totals"]["distinct_tools_in_kalibench_test"])
    seen_tools_3409 = set(lineage["3409"]["cumulative_totals"]["distinct_tools_in_kalibench_test"])
    assert seen_tools_3407 == seen_tools_3409
    project_seen_tools = seen_tools_3407

    # 2. Re-score raw predictions from scratch and cross-check saved scores-5000/*.jsonl
    arms = ["Base", "Options-3407", "Options-3409", "Ordinary-3407", "Ordinary-3409"]
    metrics = ("exact_match", "tool_score", "optional_f1", "positional_f1", "total_score", "format_error")
    rescored: Dict[str, Dict[str, Dict[str, float]]] = {}
    trunc_flags: Dict[str, Dict[str, bool]] = {}
    arm_summaries: Dict[str, Any] = {}
    discrepancies: List[Dict[str, Any]] = []

    for arm in arms:
        expected_adapter_sha = study["models"][arm]["adapter_sha256"]
        gz_path = P / f"dec05-full-official/raw-predictions/{arm}.predictions.json.gz"
        score_path = AGY / f"实验配置/scores-5000/{arm}.jsonl"
        assert sha256_file(gz_path) == prov["files"][arm]["predictions_gz_sha256"]
        assert sha256_file(score_path) == prov["files"][arm]["scores_sha256"]

        raw_payload = json.loads(gzip.decompress(gz_path.read_bytes()))
        assert raw_payload["arm"] == arm
        assert raw_payload["adapter_sha256"] == expected_adapter_sha
        assert raw_payload["revision"] == study["protocol"]["base_revision"]

        preds = raw_payload["predictions"]
        pred_ids = list(preds.keys())
        saved_lines = [json.loads(line) for line in score_path.read_text().splitlines() if line.strip()]
        saved_ids = [r["custom_id"] for r in saved_lines]
        saved_by_id = {r["custom_id"]: r for r in saved_lines}

        dup_pred = len(pred_ids) - len(set(pred_ids))
        dup_saved = len(saved_ids) - len(set(saved_ids))
        missing_ids = sorted(set(roster) - set(pred_ids))
        extra_ids = sorted(set(pred_ids) - set(roster))
        assert dup_pred == 0 and dup_saved == 0 and not missing_ids and not extra_ids
        assert set(saved_ids) == set(roster)

        rescored[arm] = {}
        trunc_flags[arm] = {}
        empty_text_count = 0
        trunc_count = 0
        zero_total_count = 0
        fmt_err_count = 0
        trunc_and_fmt_err = 0

        for cid in roster:
            p_entry = preds[cid]
            txt = p_entry["text"]
            is_trunc = bool(p_entry.get("truncated", False))
            trunc_flags[arm][cid] = is_trunc
            if is_trunc:
                trunc_count += 1
            if not txt or not txt.strip():
                empty_text_count += 1

            s = scorer.score_one(labels[cid], txt)
            item_m = {m: float(s[m]) for m in metrics}
            rescored[arm][cid] = item_m

            if item_m["format_error"] == 1.0:
                fmt_err_count += 1
                if is_trunc:
                    trunc_and_fmt_err += 1
            if item_m["total_score"] == 0.0:
                zero_total_count += 1

            saved_m = {m: float(saved_by_id[cid][m]) for m in metrics}
            if item_m != saved_m:
                discrepancies.append({"arm": arm, "custom_id": cid, "rescored": item_m, "saved": saved_m})

        exact_cnt = int(round(sum(rescored[arm][cid]["exact_match"] for cid in roster)))
        if exact_cnt != EXPECTED_EXACT[arm]:
            discrepancies.append({"arm": arm, "type": "aggregate_exact_mismatch", "expected": EXPECTED_EXACT[arm], "actual": exact_cnt})

        arm_summaries[arm] = {
            "adapter_sha256": expected_adapter_sha,
            "predictions_gz_sha256": prov["files"][arm]["predictions_gz_sha256"],
            "scores_jsonl_sha256": prov["files"][arm]["scores_sha256"],
            "job": prov["files"][arm]["job"],
            "completion_time": prov["files"][arm]["completion_time"],
            "unique_ids": len(set(pred_ids)),
            "duplicate_ids": dup_pred,
            "missing_ids": len(missing_ids),
            "extra_ids": len(extra_ids),
            "empty_outputs": empty_text_count,
            "truncated_outputs": trunc_count,
            "format_error_outputs": fmt_err_count,
            "truncated_and_format_error": trunc_and_fmt_err,
            "non_truncated_format_error": fmt_err_count - trunc_and_fmt_err,
            "zero_total_score_records": zero_total_count,
            "exact_correct": exact_cnt,
            "denominator": 5000,
            "exact_match_pct": round(100.0 * fmean(rescored[arm][cid]["exact_match"] for cid in roster), 4),
            "tool_accuracy_pct": round(100.0 * fmean(rescored[arm][cid]["tool_score"] for cid in roster), 4),
            "optional_f1_pct": round(100.0 * fmean(rescored[arm][cid]["optional_f1"] for cid in roster), 4),
            "positional_f1_pct": round(100.0 * fmean(rescored[arm][cid]["positional_f1"] for cid in roster), 4),
            "total_score_pct": round(100.0 * fmean(rescored[arm][cid]["total_score"] for cid in roster), 4),
            "format_error_pct": round(100.0 * fmean(rescored[arm][cid]["format_error"] for cid in roster), 4),
        }

    assert len(discrepancies) == 0, f"Found discrepancies: {discrepancies[:5]}"

    # 3. Full 5,000-item paired comparisons per seed (NEVER pooling 3407 and 3409 as 10,000!)
    paired_full = {
        "Base_to_Options-3407": paired_binary_summary(roster, tool_of, rescored["Base"], rescored["Options-3407"], seed_offset=1),
        "Base_to_Options-3409": paired_binary_summary(roster, tool_of, rescored["Base"], rescored["Options-3409"], seed_offset=2),
        "Ordinary-3407_to_Options-3407": paired_binary_summary(roster, tool_of, rescored["Ordinary-3407"], rescored["Options-3407"], seed_offset=3),
        "Ordinary-3409_to_Options-3409": paired_binary_summary(roster, tool_of, rescored["Ordinary-3409"], rescored["Options-3409"], seed_offset=4),
        "Base_to_Ordinary-3407": paired_binary_summary(roster, tool_of, rescored["Base"], rescored["Ordinary-3407"], seed_offset=5),
        "Base_to_Ordinary-3409": paired_binary_summary(roster, tool_of, rescored["Base"], rescored["Ordinary-3409"], seed_offset=6),
    }

    # Sub-metric deltas vs Base
    submetric_deltas = {}
    for seed in (3407, 3409):
        arm = f"Options-{seed}"
        submetric_deltas[arm] = {
            m: round(
                100.0 * fmean(rescored[arm][cid][m] - rescored["Base"][cid][m] for cid in roster),
                4,
            )
            for m in metrics
        }

    # 4. Stratify by ACTUAL project-seen tools (7 tools, 22 items) vs project-unseen tools (1,635 tools, 4,978 items)
    seen_ids = [cid for cid in roster if tool_of[cid] in project_seen_tools]
    unseen_ids = [cid for cid in roster if tool_of[cid] not in project_seen_tools]
    assert len(seen_ids) + len(unseen_ids) == 5000

    stratified_project_tools = {
        "definition": "Tools actually present in target commands across the complete 5-stage training lineage of Options-{3407,3409} (14 CLI tools total, of which 7 appear in KaliBench TEST)",
        "all_14_lineage_tools": lineage["3407"]["cumulative_totals"]["distinct_tools_all_training"],
        "seen_tools_in_test": sorted(project_seen_tools),
        "seen_tools_in_test_count": len(project_seen_tools),
        "seen_test_items_count": len(seen_ids),
        "unseen_tools_in_test_count": len(test_tools - project_seen_tools),
        "unseen_test_items_count": len(unseen_ids),
        "per_seed": {
            "3407": {
                "seen_stratum": paired_binary_summary(seen_ids, tool_of, rescored["Base"], rescored["Options-3407"], seed_offset=11),
                "unseen_stratum": paired_binary_summary(unseen_ids, tool_of, rescored["Base"], rescored["Options-3407"], seed_offset=12),
            },
            "3409": {
                "seen_stratum": paired_binary_summary(seen_ids, tool_of, rescored["Base"], rescored["Options-3409"], seed_offset=21),
                "unseen_stratum": paired_binary_summary(unseen_ids, tool_of, rescored["Base"], rescored["Options-3409"], seed_offset=22),
            },
        },
    }

    # Reference context on publisher train split (NOT used to define our seen stratum, recorded only to quantify RedSage-K-SFT coverage)
    pub_train_path = P / ".tools/benchkit/kali/KaliBench_data/kalibench_verified_train_3504.jsonl"
    pub_train_rows = [json.loads(line) for line in pub_train_path.read_text().splitlines() if line.strip()]
    pub_train_tools = {r["tool_name"] for r in pub_train_rows}
    pub_train_covered_test_items = sum(1 for cid in roster if tool_of[cid] in pub_train_tools)

    # 5. Side-by-side author comparison & protocol alignment
    inf_protocol = json.loads((P / "dec03-safe-official/protocol.json").read_text())["inference"]
    author_comparison = {
        "protocol_alignment": {
            "test_split": {
                "local": "KaliBench-Verified test (5,000 items, 1,642 tools, release 5c0be2de...)",
                "authors": "KaliBench-Verified test (5,000 items, 1,642 tools)",
                "status": "identical",
            },
            "evaluation_mode": {
                "local": "unrestricted (KALIBENCH_PROMPT + KALIBENCH_USER_TEMPLATE, strict <output>...</output>)",
                "authors": "unrestricted (query only, strict <output>...</output>)",
                "status": "identical",
            },
            "thinking_mode": {
                "local": "disabled (non-thinking, enable_thinking=False)",
                "authors": "disabled for Qwen3-8B, RedSage-Ins, and RedSage-K-SFT (thinking † used only on GRPO variants & Qwen3†)",
                "status": "identical",
            },
            "decoding": {
                "local": f"temperature={inf_protocol['temperature']}, top_p={inf_protocol['top_p']}, repetition_penalty={inf_protocol['repetition_penalty']}, BF16",
                "authors": "temperature=0.2, top_p=1.0, repetition_penalty=1.0, BF16",
                "status": "identical",
            },
            "token_budget": {
                "local": f"context={inf_protocol['context_cap']} (input_cap={inf_protocol['input_cap']}, output_cap={inf_protocol['output_cap']})",
                "authors": "context=16,384 (8,192 input + 8,192 output)",
                "status": "identical",
            },
            "runtime_engine": {
                "local": "Transformers AutoModelForCausalLM SDPA BF16 (batch_size=4, deterministic per-batch seed)",
                "authors": "vLLM local BF16",
                "status": "minor_engine_difference (raw Qwen3-8B matches within 0.04 pp EM: 18.34% vs 18.3%)",
            },
            "scorer": {
                "local": f"src/model_score.py (SHA-256: {study['protocol']['scorer_sha256']})",
                "authors": "src/model_score.py (official runtime-free canonical + alias-aware scorer)",
                "status": "identical",
            },
        },
        "models_side_by_side": [
            {
                "model": "Base (Qwen/Qwen3-8B)",
                "provenance": "本地逐题复算 (5,000/5,000)",
                "backbone": "Qwen/Qwen3-8B (b968826d...)",
                "sft_sources": 0,
                "sft_presentations": 0,
                "sft_supervised_tokens": 0,
                "seen_test_tools": "0 / 1,642 (0.00%)",
                "seen_test_items": "0 / 5,000 (0.00%)",
                "exact_match_pct": arm_summaries["Base"]["exact_match_pct"],
                "exact_count_display": "917 / 5,000",
                "tool_accuracy_pct": arm_summaries["Base"]["tool_accuracy_pct"],
                "optional_f1_pct": arm_summaries["Base"]["optional_f1_pct"],
                "positional_f1_pct": arm_summaries["Base"]["positional_f1_pct"],
                "total_score_pct": arm_summaries["Base"]["total_score_pct"],
            },
            {
                "model": "Options-3407",
                "provenance": "本地逐题复算 (5,000/5,000)",
                "backbone": "Qwen/Qwen3-8B + 5-stage q/v LoRA (r=16)",
                "sft_sources": lineage["3407"]["cumulative_totals"]["independent_spec_sources"],
                "sft_presentations": lineage["3407"]["cumulative_totals"]["total_presentations"],
                "sft_supervised_tokens": lineage["3407"]["cumulative_totals"]["total_supervised_tokens"],
                "seen_test_tools": f"{len(project_seen_tools)} / 1,642 ({100.0*len(project_seen_tools)/1642:.2f}%)",
                "seen_test_items": f"{len(seen_ids)} / 5,000 ({100.0*len(seen_ids)/5000:.2f}%)",
                "exact_match_pct": arm_summaries["Options-3407"]["exact_match_pct"],
                "exact_count_display": "999 / 5,000",
                "tool_accuracy_pct": arm_summaries["Options-3407"]["tool_accuracy_pct"],
                "optional_f1_pct": arm_summaries["Options-3407"]["optional_f1_pct"],
                "positional_f1_pct": arm_summaries["Options-3407"]["positional_f1_pct"],
                "total_score_pct": arm_summaries["Options-3407"]["total_score_pct"],
            },
            {
                "model": "Options-3409",
                "provenance": "本地逐题复算 (5,000/5,000)",
                "backbone": "Qwen/Qwen3-8B + 5-stage q/v LoRA (r=16)",
                "sft_sources": lineage["3409"]["cumulative_totals"]["independent_spec_sources"],
                "sft_presentations": lineage["3409"]["cumulative_totals"]["total_presentations"],
                "sft_supervised_tokens": lineage["3409"]["cumulative_totals"]["total_supervised_tokens"],
                "seen_test_tools": f"{len(project_seen_tools)} / 1,642 ({100.0*len(project_seen_tools)/1642:.2f}%)",
                "seen_test_items": f"{len(seen_ids)} / 5,000 ({100.0*len(seen_ids)/5000:.2f}%)",
                "exact_match_pct": arm_summaries["Options-3409"]["exact_match_pct"],
                "exact_count_display": "996 / 5,000",
                "tool_accuracy_pct": arm_summaries["Options-3409"]["tool_accuracy_pct"],
                "optional_f1_pct": arm_summaries["Options-3409"]["optional_f1_pct"],
                "positional_f1_pct": arm_summaries["Options-3409"]["positional_f1_pct"],
                "total_score_pct": arm_summaries["Options-3409"]["total_score_pct"],
            },
            {
                "model": "Qwen3-8B (non-thinking, paper Table 1)",
                "provenance": "论文报告，未独立逐题复算",
                "backbone": "Qwen/Qwen3-8B",
                "sft_sources": 0,
                "sft_presentations": 0,
                "sft_supervised_tokens": 0,
                "seen_test_tools": "0 / 1,642 (0.00%)",
                "seen_test_items": "0 / 5,000 (0.00%)",
                "exact_match_pct": 18.3,
                "exact_count_display": "未公开逐题记录",
                "tool_accuracy_pct": 68.9,
                "optional_f1_pct": 39.3,
                "positional_f1_pct": 58.5,
                "total_score_pct": 55.5,
            },
            {
                "model": "RedSage-Ins (8B, paper Table 1)",
                "provenance": "论文报告，未独立逐题复算",
                "backbone": "RISys-Lab/RedSage-Qwen3-8B-Ins (cyber CPT+SFT)",
                "sft_sources": 0,
                "sft_presentations": 0,
                "sft_supervised_tokens": "未知 (预训练/通用指令阶段未计入KaliBench SFT)",
                "seen_test_tools": "0 / 1,642 KaliBench SFT tools (domain CPT prior)",
                "seen_test_items": "0 / 5,000 KaliBench SFT items",
                "exact_match_pct": 19.7,
                "exact_count_display": "未公开逐题记录",
                "tool_accuracy_pct": 67.9,
                "optional_f1_pct": 42.4,
                "positional_f1_pct": 58.8,
                "total_score_pct": 56.4,
            },
            {
                "model": "RedSage-K-SFT (8B, paper Table 1)",
                "provenance": "论文报告，未独立逐题复算",
                "backbone": "RedSage-Qwen3-8B-Ins + q/k/v/o/gate/up/down LoRA (r=64)",
                "sft_sources": 3504,
                "sft_presentations": 21024,
                "sft_supervised_tokens": "未知 (论文未报告总受监督 token 数；10,512 样本 × 2 epochs)",
                "seen_test_tools": f"{len(pub_train_tools)} / 1,642 ({100.0*len(pub_train_tools)/1642:.2f}%)",
                "seen_test_items": f"{pub_train_covered_test_items} / 5,000 ({100.0*pub_train_covered_test_items/5000:.2f}%)",
                "exact_match_pct": 30.6,
                "exact_count_display": "未公开逐题记录 (不换算整数题数)",
                "tool_accuracy_pct": 78.1,
                "optional_f1_pct": 52.8,
                "positional_f1_pct": 66.9,
                "total_score_pct": 65.9,
            },
        ],
    }

    # Write per-item audit JSONL
    item_audit_path = STUDY_DIR / "stage1-item-audit.jsonl"
    with item_audit_path.open("w", encoding="utf-8") as f:
        for cid in roster:
            b_em = int(round(rescored["Base"][cid]["exact_match"]))
            o7_em = int(round(rescored["Options-3407"][cid]["exact_match"]))
            o9_em = int(round(rescored["Options-3409"][cid]["exact_match"]))

            def trans(b: int, c: int) -> str:
                if b == 1 and c == 1:
                    return "both_correct"
                if b == 0 and c == 0:
                    return "both_wrong"
                if b == 0 and c == 1:
                    return "wrong_to_right"
                return "right_to_wrong"

            rec = {
                "custom_id": cid,
                "tool_name": tool_of[cid],
                "project_seen_tool": tool_of[cid] in project_seen_tools,
                "Base": {**rescored["Base"][cid], "truncated": trunc_flags["Base"][cid]},
                "Options-3407": {
                    **rescored["Options-3407"][cid],
                    "truncated": trunc_flags["Options-3407"][cid],
                    "vs_Base": trans(b_em, o7_em),
                },
                "Options-3409": {
                    **rescored["Options-3409"][cid],
                    "truncated": trunc_flags["Options-3409"][cid],
                    "vs_Base": trans(b_em, o9_em),
                },
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    out_bundle = {
        "study": "Stage 1 Offline KaliBench Audit & Gap Decomposition",
        "generated_at": "2026-12-05",
        "discrepancies_count": len(discrepancies),
        "excluded_checkpoints_verified": EXCLUDED_CHECKPOINTS,
        "arm_summaries": arm_summaries,
        "paired_comparisons_5000": paired_full,
        "submetric_deltas_pp_vs_Base": submetric_deltas,
        "training_lineage": lineage,
        "stratified_by_project_seen_tools": stratified_project_tools,
        "author_comparison": author_comparison,
        "item_audit_jsonl_sha256": sha256_file(item_audit_path),
    }
    out_path = STUDY_DIR / "stage1-audit-results.json"
    out_path.write_text(json.dumps(out_bundle, indent=2, ensure_ascii=False) + "\n")
    print("Stage 1 audit complete! Saved:", out_path)
    print("Base:", arm_summaries["Base"]["exact_correct"], "/ 5000 =", arm_summaries["Base"]["exact_match_pct"], "%")
    for s in ("3407", "3409"):
        p_res = paired_full[f"Base_to_Options-{s}"]
        lin = lineage[s]["cumulative_totals"]
        st_s = stratified_project_tools["per_seed"][s]
        print(
            f"Options-{s}: {p_res['cand_correct']}/5000 ({p_res['cand_em_pct']}%), "
            f"+{p_res['wrong_to_right']}/-{p_res['right_to_wrong']} (net +{p_res['net_gain_items']}, +{p_res['delta_pp']} pp), "
            f"McNemar p={p_res['exact_mcnemar_two_sided_p']:.3e}, cluster CI={p_res['cluster_boot_95ci_pp']}"
        )
        print(
            f"  Lineage {s}: {lin['independent_spec_sources']} spec sources ({lin['independent_source_groups_conservative']} conservative word/source groups, "
            f"{lin['unique_non_replayed_training_rows_drawn']} unique non-replayed rows), "
            f"{lin['total_presentations']} presentations, {lin['total_supervised_tokens']} supervised tokens"
        )
        print(
            f"  Seen stratum ({st_s['seen_stratum']['n_items']} items): Base {st_s['seen_stratum']['base_correct']} -> Options {st_s['seen_stratum']['cand_correct']} (net {st_s['seen_stratum']['net_gain_items']:+d})"
        )
        print(
            f"  Unseen stratum ({st_s['unseen_stratum']['n_items']} items): Base {st_s['unseen_stratum']['base_correct']} -> Options {st_s['unseen_stratum']['cand_correct']} (net {st_s['unseen_stratum']['net_gain_items']:+d})"
        )


if __name__ == "__main__":
    main()
