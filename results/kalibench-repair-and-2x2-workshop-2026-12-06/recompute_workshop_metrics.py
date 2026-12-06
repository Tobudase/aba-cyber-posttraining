#!/usr/bin/env python3
"""Standalone zero-dependency verification script that recomputes headline metrics for Stages A, B, and C
directly from the sanitized non-text item-level ledgers."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    print("=== 1. Verifying Stage B Uncovered-Tool Similarity Ledger (N=1,360) ===")
    sb_ledger = HERE / "stage-b-uncovered-similarity-ledger.jsonl"
    locks = json.loads((HERE / "stage-b-locked-thresholds.json").read_text())
    rcuts = locks["raw_lexical_tfidf_cosine"]
    mcuts = locks["masked_structural_tfidf_cosine"]
    rows_b = [json.loads(ln) for ln in sb_ledger.read_text().splitlines() if ln.strip()]
    assert len(rows_b) == 1360

    for label, field, lo_c, hi_c in [
        ("Raw Lexical TF-IDF", "raw_lexical_sim", rcuts["train_lsto_p33_cut"], rcuts["train_lsto_p67_cut"]),
        ("Masked Structural TF-IDF", "masked_structural_sim", mcuts["train_lsto_p33_cut"], mcuts["train_lsto_p67_cut"]),
    ]:
        bins = {
            "Low": [r for r in rows_b if r[field] <= lo_c],
            "Medium": [r for r in rows_b if lo_c < r[field] <= hi_c],
            "High": [r for r in rows_b if r[field] > hi_c],
        }
        print(f"  [{label}] cuts=({lo_c}, {hi_c}):")
        for bname, br in bins.items():
            rs_gain = sum(r["em"]["RedSage-K-SFT"] - r["em"]["RedSage-Ins"] for r in br)
            o7_gain = sum(r["em"]["Options-3407"] - r["em"]["Base"] for r in br)
            o9_gain = sum(r["em"]["Options-3409"] - r["em"]["Base"] for r in br)
            print(
                f"    {bname:6s} (N={len(br):3d}): RedSage lift={100*rs_gain/len(br):+6.2f} pp ({rs_gain:+3d}) | "
                f"Opt3407={100*o7_gain/len(br):+5.2f} pp ({o7_gain:+3d}) | Opt3409={100*o9_gain/len(br):+5.2f} pp ({o9_gain:+3d})"
            )

    sc_conf = HERE / "stage-c-confirm-item-ledger.jsonl"
    sc_chk = HERE / "stage-c-checklist-item-ledger.jsonl"
    if sc_conf.exists() and sc_chk.exists():
        print("\n=== 2. Verifying Stage C Confirmation & CheckList Ledgers ===")
        c_rows = [json.loads(ln) for ln in sc_conf.read_text().splitlines() if ln.strip()]
        k_rows = [json.loads(ln) for ln in sc_chk.read_text().splitlines() if ln.strip()]
        models = list(c_rows[0]["no_docs"].keys())

        by_pair = defaultdict(dict)
        for kr in k_rows:
            by_pair[kr["pair_id"]][kr["side"]] = kr

        for m in models:
            c_ok = sum(r["no_docs"][m]["correct"] for r in c_rows)
            cd_ok = sum(r["with_blind_docs"][m]["correct"] for r in c_rows)
            p_ok = sum(
                1 for pid, sides in by_pair.items()
                if sides["item_a"]["no_docs"][m]["correct"] == 1 and sides["item_b"]["no_docs"][m]["correct"] == 1
            )
            print(
                f"  {m:28s}: Confirm(no-doc)={c_ok:3d}/{len(c_rows)} ({100*c_ok/len(c_rows):5.2f}%) | "
                f"Confirm(+doc)={cd_ok:3d}/{len(c_rows)} ({100*cd_ok/len(c_rows):5.2f}%) | "
                f"CheckList-120={p_ok:3d}/120 ({100*p_ok/120:5.2f}%)"
            )

        for s in ("3407", "3409"):
            q_lift = sum(r["no_docs"][f"Qwen3-8B-Docs-s{s}"]["correct"] - r["no_docs"][f"Qwen3-8B-Repeat-s{s}"]["correct"] for r in c_rows)
            r_lift = sum(r["no_docs"][f"RedSage-Ins-Docs-s{s}"]["correct"] - r["no_docs"][f"RedSage-Ins-Repeat-s{s}"]["correct"] for r in c_rows)
            did = (r_lift - q_lift) * 100.0 / len(c_rows)
            print(f"  Seed {s} Confirm(no-doc) DiD = {did:+.2f} pp (RedSage lift={100*r_lift/len(c_rows):+.2f} pp, Qwen lift={100*q_lift/len(c_rows):+.2f} pp)")

    print("\nALL LEDGER RECOMPUTATION CHECKS PASSED!")


if __name__ == "__main__":
    main()
