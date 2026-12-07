#!/usr/bin/env python3
"""Deep Error-Taxonomy & Training-Coverage Audit on Step 1 Formal 512-Item Ledger."""
from __future__ import annotations

import collections
import json
from pathlib import Path

AGY = Path("<workspace-root>")
ORIG = Path("<workspace-root>")
STUDY_DIR = AGY / "实验配置/study-2026-12-06-flag-control-abcd"
PUB_TRAIN = ORIG / "cybergym-posttrain/.tools/benchkit/kali/KaliBench_data/kalibench_verified_train_3504.jsonl"


def main() -> None:
    rows = [json.loads(ln) for ln in (STUDY_DIR / "step1_formal_item_ledger.jsonl").read_text().splitlines() if ln.strip()]
    formal_tools = sorted({r["tool"] for r in rows})

    pub_counts = collections.Counter()
    with PUB_TRAIN.open() as f:
        for ln in f:
            r = json.loads(ln)
            pub_counts[r["tool_name"]] += 1

    pub_cov = {t: pub_counts[t] for t in formal_tools if pub_counts[t] > 0}

    models = ["Base", "Options-3407", "Options-3409", "RedSage-Ins", "RedSage-K-SFT"]
    status_by_model = {}
    side_a_status_by_model = {}
    side_b_status_by_model = {}
    invented_long_flag_examples = []

    for m in models:
        c_all = collections.Counter(r["models"][m]["status"] for r in rows)
        c_avo_a = collections.Counter(r["models"][m]["status"] for r in rows if r["pair_type"] == "add_vs_omit" and r["side"] == "a")
        c_avo_b = collections.Counter(r["models"][m]["status"] for r in rows if r["pair_type"] == "add_vs_omit" and r["side"] == "b")
        status_by_model[m] = dict(c_all)
        side_a_status_by_model[m] = dict(c_avo_a)
        side_b_status_by_model[m] = dict(c_avo_b)

    for r in rows:
        if r["pair_type"] == "add_vs_omit" and r["side"] == "a":
            mr = r["models"]["RedSage-K-SFT"]
            mi = r["models"]["RedSage-Ins"]
            mo = r["models"]["Options-3407"]
            if mr["status"] == "FAIL_WRONG_FLAG":
                invented_long_flag_examples.append({
                    "custom_id": r["custom_id"],
                    "tool": r["tool"],
                    "ref_cmd": r["ref_cmd"],
                    "RedSage_Ins_cmd": mi["extracted_cmd"],
                    "RedSage_Ins_status": mi["status"],
                    "RedSage_K_SFT_cmd": mr["extracted_cmd"],
                    "Options_3407_cmd": mo["extracted_cmd"],
                    "Options_3407_status": mo["status"],
                })

    out = {
        "publisher_train_3504_coverage_of_32_formal_tools": {
            "covered_tools_count": len(pub_cov),
            "uncovered_tools_count": 32 - len(pub_cov),
            "covered_tool_counts": pub_cov,
        },
        "status_512_items_by_model": status_by_model,
        "add_vs_omit_side_a_128_bare_status_by_model": side_a_status_by_model,
        "add_vs_omit_side_b_128_flagged_status_by_model": side_b_status_by_model,
        "redsage_k_sft_bare_wrong_flag_examples": invented_long_flag_examples[:20],
    }
    (STUDY_DIR / "step1_error_taxonomy_audit.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
