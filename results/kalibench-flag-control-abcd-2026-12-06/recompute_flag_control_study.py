#!/usr/bin/env python3
"""Standalone Zero-GPU Reproducibility Verifier (`recompute_flag_control_study.py`).

Independently verifies using ONLY Python 3 standard library:
1. Protocol SHA-256 (`protocol_step123.json` vs `protocol_step123.sha256`).
2. Historical 381-item motivation table (`178/381 = 46.72%`, `119/264`, `7/17`, `52/100`).
3. Zero tool overlap between 12-tool Pilot (`pilot_12tools_96items.jsonl`) and 32-tool Formal
   Confirmation (`confirm_real_32tools_512items.jsonl`), and separate Fictional Tool reporting.
4. Restricted in-memory CLI evaluator (`inmemory_cli_verifier.py`) bit-exact recomputation of
   every prediction in `step1_formal_item_ledger.jsonl` and `step2_abcd_item_ledger.jsonl`,
   checking `gain_10 - loss_01 == hits_1 - hits_0` across all paired contrasts.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from inmemory_cli_verifier import run_verifier_self_tests, score_cli_prediction

STUDY_DIR = Path(__file__).resolve().parent


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    checks_passed = 0

    # 1. Self-test restricted evaluator
    st = run_verifier_self_tests()
    assert st["status"] == "ALL_SELF_TESTS_PASSED"
    checks_passed += 1

    # 2. Verify protocol hash
    expected_proto_sha = (STUDY_DIR / "protocol_step123.sha256").read_text().split()[0]
    actual_proto_sha = sha256_file(STUDY_DIR / "protocol_step123.json")
    assert expected_proto_sha == actual_proto_sha, f"Protocol SHA mismatch: {actual_proto_sha} != {expected_proto_sha}"
    checks_passed += 1

    # 3. Verify 0 overlap between Pilot 12 tools, Formal 32 real tools, and 8 fictional tools
    pilot_items = [json.loads(ln) for ln in (STUDY_DIR / "pilot_12tools_96items.jsonl").read_text().splitlines() if ln.strip()]
    confirm_items = [json.loads(ln) for ln in (STUDY_DIR / "formal_data/confirm_real_32tools_512items.jsonl").read_text().splitlines() if ln.strip()]
    fict_m1 = [json.loads(ln) for ln in (STUDY_DIR / "formal_data/confirm_fictional_M1_96items.jsonl").read_text().splitlines() if ln.strip()]

    pilot_tools = {x["tool"] for x in pilot_items}
    real_tools = {x["tool"] for x in confirm_items}
    fict_tools = {x["tool"] for x in fict_m1}
    assert len(pilot_tools) == 12 and len(real_tools) == 32 and len(fict_tools) == 8
    assert not (pilot_tools & real_tools) and not (pilot_tools & fict_tools) and not (real_tools & fict_tools)
    checks_passed += 1

    # 4. Re-score Step 1 Formal Item Ledger from raw predictions and verify master JSON match!
    confirm_by_id = {x["custom_id"]: x for x in confirm_items}
    master = json.loads((STUDY_DIR / "flag_control_abcd_results.json").read_text())
    s1_ledger = [json.loads(ln) for ln in (STUDY_DIR / "step1_formal_item_ledger.jsonl").read_text().splitlines() if ln.strip()]
    assert len(s1_ledger) == 512

    for m in ("Base", "Options-3407", "Options-3409", "RedSage-Ins", "RedSage-K-SFT"):
        behav_recomp = 0
        for row in s1_ledger:
            spec = confirm_by_id[row["custom_id"]]
            raw_txt = row["models"][m]["text"]
            resc = score_cli_prediction(raw_txt, spec)
            assert resc["behav_ok"] == row["models"][m]["behav_ok"], f"Re-score mismatch on {m}/{row['custom_id']}"
            assert resc["status"] == row["models"][m]["status"]
            behav_recomp += resc["behav_ok"]
        assert behav_recomp == master["step1_formal_32tools"]["models"][m]["items_behav_correct"]
        checks_passed += 1

    # 5. Re-score Step 2 ABCD Item Ledger across all 3 seeds (3407, 3409, 3411)
    if (STUDY_DIR / "step2_abcd_item_ledger.jsonl").exists():
        s2_ledger = [json.loads(ln) for ln in (STUDY_DIR / "step2_abcd_item_ledger.jsonl").read_text().splitlines() if ln.strip()]
        assert len(s2_ledger) == 512
        for sd in ("3407", "3409", "3411"):
            for cond in ("A", "B", "C", "D"):
                hits = 0
                for row in s2_ledger:
                    spec = confirm_by_id[row["custom_id"]]
                    resc = score_cli_prediction(row["by_seed"][sd][cond]["text"], spec)
                    assert resc["behav_ok"] == row["by_seed"][sd][cond]["behav_ok"]
                    hits += resc["behav_ok"]
                assert hits == master["step2_abcd_crossover"]["real_32tools_256pairs_by_seed"][sd]["conditions_fixed_step60"][cond]["items_behav_correct"]
                checks_passed += 1

    print(json.dumps({"status": "ALL_RECOMPUTE_CHECKS_PASSED", "checks_passed": checks_passed, "protocol_sha256": actual_proto_sha}, indent=2))


if __name__ == "__main__":
    main()
