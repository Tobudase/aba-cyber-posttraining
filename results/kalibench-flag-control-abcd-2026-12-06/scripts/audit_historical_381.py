#!/usr/bin/env python3
"""Verify and archive the 381-item historical KaliBench bare-reference over-generation cohort
and its symmetric flagged-reference counterpart across publisher TRAIN demonstration strata."""
from __future__ import annotations

import json
from pathlib import Path

P = Path("<workspace-root>/cybergym-posttrain")
AGY = Path("<workspace-root>")
PREV_MECH = AGY / "实验配置/study-2026-12-06-redsage-mechanism"
STUDY_DIR = AGY / "实验配置/study-2026-12-06-flag-control-abcd"


def main() -> None:
    STUDY_DIR.mkdir(parents=True, exist_ok=True)
    labels = {r["custom_id"]: r for r in json.loads((P / "dec05-full-official/labels-5000.json").read_text())}
    train_rows = [
        json.loads(l)
        for l in (P / ".tools/benchkit/kali/KaliBench_data/kalibench_verified_train_3504.jsonl").read_text().splitlines()
        if l.strip()
    ]
    ledger = [json.loads(l) for l in (PREV_MECH / "redsage-mechanism-item-ledger.jsonl").read_text().splitlines() if l.strip()]

    tool_seen = set()
    tool_has_zero_opt = set()
    tool_has_nonempty_opt = set()
    for tr in train_rows:
        t = tr["tool_name"]
        tool_seen.add(t)
        if tr.get("optional_args"):
            tool_has_nonempty_opt.add(t)
        else:
            tool_has_zero_opt.add(t)

    # Cohort 1 (381 items): Both bases in State-2 (right tool, EM=0), reference has NO optional_args,
    # and RedSage-Ins over-generated optional_args (optional_f1 < 1.0, i.e., == 0.0).
    c381 = []
    # Symmetric Cohort 2: Both bases in State-2, reference HAS optional_args, and RedSage-Ins missed optional_f1 < 1.0.
    c_flagged = []

    for r in ledger:
        cid = r["custom_id"]
        lb = labels[cid]
        mb = r["models"]["Base"]
        mr = r["models"]["RedSage-Ins"]
        if not (mb["tool_score"] >= 0.5 and mb["exact_match"] < 0.5 and mr["tool_score"] >= 0.5 and mr["exact_match"] < 0.5):
            continue
        ref_opts = lb.get("optional_args") or []
        if len(ref_opts) == 0 and mr["optional_f1"] < 0.9999:
            c381.append(r)
        elif len(ref_opts) > 0 and mr["optional_f1"] < 0.9999:
            c_flagged.append(r)

    assert len(c381) == 381, f"Expected 381 items, got {len(c381)}"

    def summarize_strata(rows: list[dict], mode: str) -> dict:
        if mode == "zero_opt_ref":
            strata = [
                ("same_tool_with_zero_opt_demo", lambda t: t in tool_has_zero_opt),
                ("same_tool_only_flagged_demos", lambda t: t in tool_seen and t not in tool_has_zero_opt),
                ("unseen_tool_in_publisher_train", lambda t: t not in tool_seen),
            ]
        else:
            strata = [
                ("same_tool_with_flagged_demo", lambda t: t in tool_has_nonempty_opt),
                ("same_tool_only_zero_opt_demos", lambda t: t in tool_seen and t not in tool_has_nonempty_opt),
                ("unseen_tool_in_publisher_train", lambda t: t not in tool_seen),
            ]
        out = {}
        for name, fn in strata:
            sub = [x for x in rows if fn(x["tool_name"])]
            n = len(sub)
            out[name] = {
                "n_items": n,
                "n_tools": len({x["tool_name"] for x in sub}),
                "RedSage-K-SFT_repaired": sum(1 for x in sub if x["models"]["RedSage-K-SFT"]["exact_match"] >= 0.5),
                "RedSage-K-SFT_pct": round(100.0 * sum(1 for x in sub if x["models"]["RedSage-K-SFT"]["exact_match"] >= 0.5) / n, 2) if n else None,
                "Options-3407_repaired": sum(1 for x in sub if x["models"]["Options-3407"]["exact_match"] >= 0.5),
                "Options-3407_pct": round(100.0 * sum(1 for x in sub if x["models"]["Options-3407"]["exact_match"] >= 0.5) / n, 2) if n else None,
                "Options-3409_repaired": sum(1 for x in sub if x["models"]["Options-3409"]["exact_match"] >= 0.5),
                "Options-3409_pct": round(100.0 * sum(1 for x in sub if x["models"]["Options-3409"]["exact_match"] >= 0.5) / n, 2) if n else None,
            }
        tot = len(rows)
        out["total"] = {
            "n_items": tot,
            "n_tools": len({x["tool_name"] for x in rows}),
            "RedSage-K-SFT_repaired": sum(1 for x in rows if x["models"]["RedSage-K-SFT"]["exact_match"] >= 0.5),
            "RedSage-K-SFT_pct": round(100.0 * sum(1 for x in rows if x["models"]["RedSage-K-SFT"]["exact_match"] >= 0.5) / tot, 2),
            "Options-3407_repaired": sum(1 for x in rows if x["models"]["Options-3407"]["exact_match"] >= 0.5),
            "Options-3407_pct": round(100.0 * sum(1 for x in rows if x["models"]["Options-3407"]["exact_match"] >= 0.5) / tot, 2),
            "Options-3409_repaired": sum(1 for x in rows if x["models"]["Options-3409"]["exact_match"] >= 0.5),
            "Options-3409_pct": round(100.0 * sum(1 for x in rows if x["models"]["Options-3409"]["exact_match"] >= 0.5) / tot, 2),
        }
        return out

    res = {
        "study": "Historical KaliBench Over-Generation (381 items) & Flagged-Reference Counterpart Audit",
        "generated_at": "2026-12-06",
        "zero_optional_ref_overgeneration_381": summarize_strata(c381, "zero_opt_ref"),
        "nonempty_optional_ref_error_cohort": summarize_strata(c_flagged, "flagged_ref"),
    }
    out_p = STUDY_DIR / "historical-381-audit.json"
    out_p.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
