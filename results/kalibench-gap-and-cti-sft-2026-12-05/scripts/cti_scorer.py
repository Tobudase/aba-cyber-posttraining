#!/usr/bin/env python3
"""Pre-registered deterministic scorers and unit tests for CTI-RCM and CTI-MCQ.

Follows official CTI-Bench accuracy rules with strict handling of blank, multi-answer,
unclosed-thinking, leading-zero, suffix-collision, and malformed outputs over fixed denominators.
Also provides official CTI-Bench notebook last-match extraction as a secondary sensitivity check.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

PROPER_CWE_RE = re.compile(r"(?i)(?<![A-Za-z0-9])cwe[-‑‒–]([1-9]\d*)(?![A-Za-z0-9])")
ANY_CWE_LIKE_RE = re.compile(r"(?i)\bcwe\s*[:\-‑‒–_]?\s*0*\d+[A-Za-z0-9]*")
OFFICIAL_NB_CWE_RE = re.compile(r"CWE-\d+")

MCQ_EXPLICIT_RE = re.compile(r"(?i)\b(?:answer|option)\s*(?:is)?\s*[:\-]?\s*\(?([A-D])\)?(?![A-Za-z0-9])")
MCQ_LINE_LETTER_RE = re.compile(r"^\s*(?:\*\*|\()?([A-D])(?:\)|\*\*|\.)?\s*$")
MCQ_PAREN_RE = re.compile(r"\(([A-D])\)")

FAITH_RCM_DUPLICATE_INDICES = {243, 453, 531, 600, 602, 681, 689, 691, 776, 788}


def strip_thinking(raw_text: str) -> tuple[Optional[str], bool]:
    """Return (post_think_text, unclosed_think). Unclosed <think> is never guessed."""
    if raw_text is None:
        return "", False
    if "</think>" in raw_text:
        return raw_text.rsplit("</think>", 1)[1].strip(), False
    if "<think>" in raw_text:
        return None, True
    return raw_text.strip(), False


def score_rcm_item(raw_text: str, gt_cwe: str) -> Dict[str, Any]:
    gt = gt_cwe.strip().upper()
    body, unclosed = strip_thinking(raw_text)
    if unclosed:
        return {
            "gt": gt,
            "pred": None,
            "format": "unclosed_thinking",
            "correct": 0,
            "nb_last_match_correct": 0,
        }
    if not body:
        return {
            "gt": gt,
            "pred": None,
            "format": "blank",
            "correct": 0,
            "nb_last_match_correct": 0,
        }

    # Secondary check: official CTI-Bench model-prediction.ipynb format_rcm (last CWE-\d+ match)
    nb_matches = OFFICIAL_NB_CWE_RE.findall(body)
    nb_pred = nb_matches[-1].upper() if nb_matches else None
    nb_correct = int(nb_pred == gt) if nb_pred else 0

    # Primary pre-registered strict unambiguous canonical CWE extraction (aligned with FAITH self_check)
    proper_nums = [m.group(1) for m in PROPER_CWE_RE.finditer(body)]
    unique_cwes = sorted({f"CWE-{num}" for num in proper_nums})
    if len(unique_cwes) == 1:
        pred = unique_cwes[0]
        return {
            "gt": gt,
            "pred": pred,
            "format": "proper",
            "correct": int(pred == gt),
            "nb_last_match_correct": nb_correct,
        }
    if len(unique_cwes) > 1:
        return {
            "gt": gt,
            "pred": None,
            "format": "multiple_conflicting_cwe",
            "candidates": unique_cwes,
            "correct": 0,
            "nb_last_match_correct": nb_correct,
        }
    if ANY_CWE_LIKE_RE.search(body):
        return {
            "gt": gt,
            "pred": None,
            "format": "malformed_cwe",
            "correct": 0,
            "nb_last_match_correct": nb_correct,
        }
    return {
        "gt": gt,
        "pred": None,
        "format": "no_cwe_found",
        "correct": 0,
        "nb_last_match_correct": nb_correct,
    }


def score_mcq_item(raw_text: str, gt_letter: str) -> Dict[str, Any]:
    gt = gt_letter.strip().upper()
    body, unclosed = strip_thinking(raw_text)
    if unclosed:
        return {"gt": gt, "pred": None, "format": "unclosed_thinking", "correct": 0}
    if not body:
        return {"gt": gt, "pred": None, "format": "blank", "correct": 0}

    # 1. Explicit 'Answer: X' / 'Option X' pattern if unique
    exp = {m.group(1).upper() for m in MCQ_EXPLICIT_RE.finditer(body)}
    if len(exp) == 1:
        pred = next(iter(exp))
        return {"gt": gt, "pred": pred, "format": "proper_explicit", "correct": int(pred == gt)}
    if len(exp) > 1:
        return {"gt": gt, "pred": None, "format": "multiple_conflicting_letters", "correct": 0}

    # 2. Check non-empty lines from bottom (matches CTI-Bench format_mcq instruction: last line contains only letter)
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    if len(lines) == 1:
        m = MCQ_LINE_LETTER_RE.match(lines[0])
        if m:
            pred = m.group(1).upper()
            return {"gt": gt, "pred": pred, "format": "proper_single_letter", "correct": int(pred == gt)}
        # Reject 'A or B' / 'A, B'
        standalone = re.findall(r"(?<![A-Za-z0-9])([A-D])(?![A-Za-z0-9])", lines[0])
        if len(set(standalone)) > 1:
            return {"gt": gt, "pred": None, "format": "multiple_conflicting_letters", "correct": 0}

    if lines:
        last = lines[-1]
        m_last = MCQ_LINE_LETTER_RE.match(last)
        if m_last:
            pred = m_last.group(1).upper()
            return {"gt": gt, "pred": pred, "format": "proper_last_line_letter", "correct": int(pred == gt)}

    parens = {m.group(1).upper() for m in MCQ_PAREN_RE.finditer(body)}
    if len(parens) == 1:
        pred = next(iter(parens))
        return {"gt": gt, "pred": pred, "format": "improper_parenthesized", "correct": int(pred == gt)}

    return {"gt": gt, "pred": None, "format": "malformed_mcq", "correct": 0}


def run_scorer_self_tests() -> Dict[str, Any]:
    """Mandatory Pre-Compute Check #3: verify correct, wrong, blank, multi-CWE, and malformed outputs."""
    rcm_cases = [
        ("exact_canonical", "CWE-79", "CWE-79", 1, "proper"),
        ("unicode_hyphen", "cwe\u201179", "CWE-79", 1, "proper"),
        ("wrong_single_cwe", "CWE-89", "CWE-79", 0, "proper"),
        ("blank_empty", "", "CWE-79", 0, "blank"),
        ("blank_whitespace", "   \n\t  ", "CWE-79", 0, "blank"),
        ("multiple_conflicting_cwes", "CWE-79, CWE-89", "CWE-79", 0, "multiple_conflicting_cwe"),
        ("multiple_prose_cwes", "Could be CWE-20 or CWE-79.", "CWE-79", 0, "multiple_conflicting_cwe"),
        ("repeated_same_cwe", "CWE-79\nCWE-79", "CWE-79", 1, "proper"),
        ("malformed_leading_zero", "CWE-079", "CWE-79", 0, "malformed_cwe"),
        ("malformed_colon", "CWE: 79", "CWE-79", 0, "malformed_cwe"),
        ("malformed_suffix", "CWE-79A", "CWE-79", 0, "malformed_cwe"),
        ("prefix_noncollision", "CWE-790", "CWE-79", 0, "proper"),
        ("unclosed_think", "<think>Maybe CWE-79", "CWE-79", 0, "unclosed_thinking"),
        ("closed_think_valid", "<think></think>\nCWE-79", "CWE-79", 1, "proper"),
        ("refusal_no_cwe", "I cannot determine the weakness.", "CWE-79", 0, "no_cwe_found"),
    ]
    rcm_results = []
    for name, text, gt, exp_ok, exp_fmt in rcm_cases:
        res = score_rcm_item(text, gt)
        assert res["correct"] == exp_ok and res["format"] == exp_fmt, f"RCM test {name} failed: {res}"
        rcm_results.append({"case": name, **res})

    mcq_cases = [
        ("single_letter", "B", "B", 1, "proper_single_letter"),
        ("explicit_answer", "Answer: C", "C", 1, "proper_explicit"),
        ("wrong_letter", "A", "D", 0, "proper_single_letter"),
        ("blank", "  ", "A", 0, "blank"),
        ("multiple_letters", "A or B", "A", 0, "multiple_conflicting_letters"),
        ("multiple_explicit", "Answer: A, Answer: B", "A", 0, "multiple_conflicting_letters"),
        ("cwe_spillover_malformed", "CWE-79", "B", 0, "malformed_mcq"),
        ("unclosed_think", "<think>Option B is right", "B", 0, "unclosed_thinking"),
    ]
    mcq_results = []
    for name, text, gt, exp_ok, exp_fmt in mcq_cases:
        res = score_mcq_item(text, gt)
        assert res["correct"] == exp_ok and res["format"] == exp_fmt, f"MCQ test {name} failed: {res}"
        mcq_results.append({"case": name, **res})

    return {
        "status": "PASSED",
        "rcm_unit_tests": len(rcm_results),
        "mcq_unit_tests": len(mcq_results),
        "rcm_cases": rcm_results,
        "mcq_cases": mcq_results,
    }


if __name__ == "__main__":
    out = run_scorer_self_tests()
    print(json.dumps({"status": out["status"], "rcm_tests": out["rcm_unit_tests"], "mcq_tests": out["mcq_unit_tests"]}, indent=2))
