#!/usr/bin/env python3
"""Standalone offline verification of Stage 1 & Stage 2 scores from published non-text item ledgers."""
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
    # exact two-sided binomial p-value in log space for numerical stability
    log_denom = n * math.log(2.0)
    probs = []
    log_comb = 0.0
    for i in range(k + 1):
        if i > 0:
            log_comb += math.log(n - i + 1) - math.log(i)
        probs.append(math.exp(log_comb - log_denom))
    return min(1.0, 2.0 * sum(probs))


def load_jsonl_auto(base_dir: Path, stem: str) -> List[Dict]:
    plain = base_dir / f"{stem}.jsonl"
    gz = base_dir / f"{stem}.jsonl.gz"
    if plain.exists():
        lines = plain.read_text().splitlines()
    elif gz.exists():
        lines = gzip.decompress(gz.read_bytes()).decode("utf-8").splitlines()
    else:
        raise FileNotFoundError(f"Neither {plain} nor {gz} found")
    return [json.loads(line) for line in lines if line.strip()]


def main() -> None:
    here = Path(__file__).resolve().parent
    root = here.parent if here.name == "scripts" else here

    # 1. Verify protocol SHA-256
    proto_bytes = (root / "protocol.json").read_bytes()
    proto_sha = hashlib.sha256(proto_bytes).hexdigest()
    expected_proto_sha = (root / "protocol.sha256").read_text().strip().split()[0]
    assert proto_sha == expected_proto_sha, f"Protocol hash mismatch: {proto_sha} != {expected_proto_sha}"
    print(f"[OK] protocol.json SHA-256 verified: {proto_sha}")

    # 2. Verify Stage 1 KaliBench 5,000-item exact match & strata
    s1 = load_jsonl_auto(root, "stage1-item-audit")
    assert len(s1) == 5000, f"Expected 5000 Stage 1 items, got {len(s1)}"
    s1_res = json.loads((root / "stage1-audit-results.json").read_text())

    for arm, expected in [("Base", 917), ("Options-3407", 999), ("Options-3409", 996)]:
        got = sum(int(round(r[arm]["exact_match"])) for r in s1)
        assert got == expected == s1_res["arm_summaries"][arm]["exact_correct"], f"{arm}: {got} != {expected}"
    seen = [r for r in s1 if r["project_seen_tool"]]
    unseen = [r for r in s1 if not r["project_seen_tool"]]
    assert len(seen) == 22 and len(unseen) == 4978
    for seed, exp_net in [("3407", 82), ("3409", 79)]:
        arm = f"Options-{seed}"
        b01 = sum(1 for r in s1 if r["Base"]["exact_match"] < 0.5 and r[arm]["exact_match"] > 0.5)
        b10 = sum(1 for r in s1 if r["Base"]["exact_match"] > 0.5 and r[arm]["exact_match"] < 0.5)
        assert b01 - b10 == exp_net
        p = exact_mcnemar_p(b01, b10)
        print(f"[OK] Stage 1 {arm} vs Base: +{b01}/-{b10} => net +{b01 - b10} ({(b01 - b10)/50.0:+.2f} pp), McNemar p={p:.3e}")

    # 3. Verify Stage 2 CTI-RCM (1,000) & CTI-MCQ (2,500)
    s2 = load_jsonl_auto(root, "stage2-item-audit")
    rcm = [r for r in s2 if r["task"] == "CTI-RCM"]
    mcq = [r for r in s2 if r["task"] == "CTI-MCQ"]
    assert len(rcm) == 1000 and len(mcq) == 2500
    s2_res = json.loads((root / "stage2-audit-results.json").read_text())

    for arm in ["A", "B-3407", "C-3407", "B-3409", "C-3409"]:
        rcm_k = sum(int(r["arms"][arm]["correct"]) for r in rcm)
        mcq_k = sum(int(r["arms"][arm]["correct"]) for r in mcq)
        assert rcm_k == s2_res["arm_overview"][arm]["cti_rcm"]["strict_correct"]
        assert mcq_k == s2_res["arm_overview"][arm]["cti_mcq"]["strict_correct"]
        print(f"[OK] Stage 2 {arm:7s}: CTI-RCM = {rcm_k}/1000 ({rcm_k/10.0:.2f}%), CTI-MCQ = {mcq_k}/2500 ({mcq_k/25.0:.2f}%)")

    for seed in ["3407", "3409"]:
        b_arm, c_arm = f"B-{seed}", f"C-{seed}"
        for task_name, rows, denom in [("CTI-RCM", rcm, 1000), ("CTI-MCQ", mcq, 2500)]:
            w2r = sum(1 for r in rows if r["arms"][b_arm]["correct"] == 0 and r["arms"][c_arm]["correct"] == 1)
            r2w = sum(1 for r in rows if r["arms"][b_arm]["correct"] == 1 and r["arms"][c_arm]["correct"] == 0)
            net = w2r - r2w
            p = exact_mcnemar_p(w2r, r2w)
            print(f"[OK] {task_name} ({seed}) C - B: +{w2r}/-{r2w} => net {net:+d} ({100.0*net/denom:+.2f} pp), McNemar p={p:.3e}")

    print("ALL STANDALONE LEDGER CHECKS PASSED (0 discrepancies).")


if __name__ == "__main__":
    main()
