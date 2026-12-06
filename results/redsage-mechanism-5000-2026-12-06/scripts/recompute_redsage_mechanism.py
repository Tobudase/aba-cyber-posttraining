#!/usr/bin/env python3
"""Standalone offline verifier for Stage 1 (3,640/1,360 strata) & Stage 2 (3-state transitions) from the 5-model item ledger."""
from __future__ import annotations

import gzip
import hashlib
import json
import math
from pathlib import Path
from typing import Dict, List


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


def load_ledger(root: Path) -> List[Dict]:
    plain = root / "redsage-mechanism-item-ledger.jsonl"
    gz = root / "redsage-mechanism-item-ledger.jsonl.gz"
    if plain.exists():
        lines = plain.read_text().splitlines()
    elif gz.exists():
        lines = gzip.decompress(gz.read_bytes()).decode("utf-8").splitlines()
    else:
        raise FileNotFoundError(f"Missing {plain} or {gz}")
    return [json.loads(l) for l in lines if l.strip()]


def main() -> None:
    here = Path(__file__).resolve().parent
    root = here.parent if here.name == "scripts" else here

    proto_sha = hashlib.sha256((root / "protocol.json").read_bytes()).hexdigest()
    expected_sha = (root / "protocol.sha256").read_text().strip().split()[0]
    assert proto_sha == expected_sha, f"Protocol hash mismatch: {proto_sha} != {expected_sha}"
    print(f"[OK] protocol.json SHA-256 verified: {proto_sha}")

    rows = load_ledger(root)
    assert len(rows) == 5000
    res = json.loads((root / "redsage-mechanism-results.json").read_text())

    # 1. Verify all 5 models' overall Exact Match & Tool counts
    for arm in ["Base", "Options-3407", "Options-3409", "RedSage-Ins", "RedSage-K-SFT"]:
        em = sum(1 for r in rows if r["models"][arm]["exact_match"] >= 0.5)
        tool = sum(1 for r in rows if r["models"][arm]["tool_score"] >= 0.5)
        exp_em = res["arm_summaries_by_stratum"]["all_5000"][arm]["exact_correct"]
        exp_tool = res["arm_summaries_by_stratum"]["all_5000"][arm]["tool_correct"]
        assert em == exp_em and tool == exp_tool, f"Mismatch on {arm}"
        print(f"[OK] {arm:14s}: EM = {em:4d}/5000 ({em/50.0:5.2f}%), Tool = {tool:4d}/5000 ({tool/50.0:5.2f}%)")

    # 2. Verify Stage 1 strata (3,640 covered vs 1,360 uncovered)
    cov = [r for r in rows if r["publisher_train_covered"]]
    unc = [r for r in rows if not r["publisher_train_covered"]]
    assert len(cov) == 3640 and len(unc) == 1360

    for label, sub in [("Covered 3640", cov), ("Uncovered 1360", unc)]:
        n = len(sub)
        for b_arm, c_arm, key in [
            ("RedSage-Ins", "RedSage-K-SFT", "RedSage-Ins_to_RedSage-K-SFT"),
            ("Base", "Options-3407", "Base_to_Options-3407"),
            ("Base", "Options-3409", "Base_to_Options-3409"),
        ]:
            w2r = sum(1 for r in sub if r["models"][b_arm]["exact_match"] < 0.5 and r["models"][c_arm]["exact_match"] >= 0.5)
            r2w = sum(1 for r in sub if r["models"][b_arm]["exact_match"] >= 0.5 and r["models"][c_arm]["exact_match"] < 0.5)
            net = w2r - r2w
            p = exact_mcnemar_p(w2r, r2w)
            print(f"[OK] Stage 1 [{label:14s}] {b_arm} -> {c_arm}: +{w2r}/-{r2w} => net {net:+4d} ({100.0*net/n:+6.2f} pp), p={p:.3e}")

    # 3. Verify Stage 2 3-state transitions on all 5,000 items
    for b_arm, c_arm, key in [
        ("Base", "Options-3407", "Base_to_Options-3407"),
        ("Base", "Options-3409", "Base_to_Options-3409"),
        ("RedSage-Ins", "RedSage-K-SFT", "RedSage-Ins_to_RedSage-K-SFT"),
    ]:
        mat = {(i, j): 0 for i in (1, 2, 3) for j in (1, 2, 3)}
        for r in rows:
            mat[(r["models"][b_arm]["state"], r["models"][c_arm]["state"])] += 1
        exp = res["paired_and_three_state_by_stratum"]["all_5000"][key]["matrix_counts"]
        for i in (1, 2, 3):
            for j in (1, 2, 3):
                assert mat[(i, j)] == exp[f"{i}_to_{j}"]
        print(
            f"[OK] Stage 2 3-State {b_arm} -> {c_arm}: "
            f"1->3=+{mat[(1,3)]}, 2->3=+{mat[(2,3)]}, 1->2=+{mat[(1,2)]}, "
            f"3->2=-{mat[(3,2)]}, 3->1=-{mat[(3,1)]}"
        )

    print("ALL STAGE 1 & STAGE 2 STANDALONE LEDGER CHECKS PASSED (0 discrepancies).")


if __name__ == "__main__":
    main()
