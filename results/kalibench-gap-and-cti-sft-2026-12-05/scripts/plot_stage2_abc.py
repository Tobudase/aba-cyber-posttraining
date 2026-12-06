#!/usr/bin/env python3
"""Render Figure 2: A/B/C Accuracy and Same-Seed C-B Paired Intervals on CTI-RCM and CTI-MCQ."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import os
_HERE = Path(__file__).resolve().parent
STUDY_DIR = Path(os.environ.get("STUDY_DIR", _HERE.parent if _HERE.name == "scripts" else _HERE))
FIG_DIR = STUDY_DIR / "figures"


def _draw_accuracy_panel(ax: Any, title: str, arm_rows: list[tuple[str, int, int, float, str]], y_label: str) -> None:
    x = np.arange(len(arm_rows))
    vals = [r[3] for r in arm_rows]
    cols = [r[4] for r in arm_rows]
    ax.grid(axis="y", linestyle=":", alpha=0.45, color="#cbd5e1", zorder=0)
    bars = ax.bar(x, vals, width=0.56, color=cols, alpha=0.90, edgecolor="#1e293b", linewidth=0.85, zorder=3)

    # Wilson 95% intervals for visual reference on individual proportions
    for xi, (_, k, n, pct, _) in zip(x, arm_rows):
        p = k / n
        z = 1.95996
        denom = 1.0 + z * z / n
        center = (p + z * z / (2 * n)) / denom
        half = (z * np.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / denom
        lo, hi = 100.0 * max(0.0, center - half), 100.0 * min(1.0, center + half)
        ax.errorbar(xi, pct, yerr=[[pct - lo], [hi - pct]], fmt="none", ecolor="#0f172a", elinewidth=1.3, capsize=3.8, zorder=4)
        ax.text(
            xi, hi + 1.0, f"{pct:.2f}%\n({k}/{n})",
            ha="center", va="bottom", fontsize=8.1, color="#0f172a", fontweight="medium"
        )

    ax.set_xticks(x)
    ax.set_xticklabels([r[0] for r in arm_rows], fontsize=8.6, color="#0f172a")
    max_v = max(vals)
    min_v = min(vals)
    lo_y = max(0.0, np.floor((min_v - 12.0) / 5.0) * 5.0)
    hi_y = min(105.0, max_v + 13.5)
    ax.set_ylim(lo_y, hi_y)
    ax.set_ylabel(y_label, fontsize=9.3, color="#0f172a")
    ax.set_title(title, fontsize=10.1, fontweight="bold", color="#0f172a", pad=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def _draw_paired_diff_panel(ax: Any, title: str, comp_rows: list[tuple[str, dict, str, bool]]) -> None:
    y_pos = np.arange(len(comp_rows))[::-1]
    ax.axvline(0.0, color="#0f172a", linestyle="--", linewidth=1.1, zorder=1)
    ax.grid(axis="x", linestyle=":", alpha=0.45, color="#cbd5e1", zorder=0)

    all_lo = []
    all_hi = []
    for y, (_, pr, _, _) in zip(y_pos, comp_rows):
        lo, hi = pr["event_cluster_sensitivity"]["cluster_boot_95ci_pp"]
        all_lo.append(lo)
        all_hi.append(hi)

    span = max(all_hi) - min(all_lo)
    pad_left = max(1.8, 0.22 * span)
    pad_right = max(6.8, 0.78 * span)
    x_min = min(-1.5, min(all_lo) - pad_left)
    x_max = max(3.5, max(all_hi) + pad_right)

    for y, (lbl, pr, col, is_primary) in zip(y_pos, comp_rows):
        d = pr["delta_pp"]
        lo, hi = pr["event_cluster_sensitivity"]["cluster_boot_95ci_pp"]
        c2 = pr["contingency_2x2"]
        ax.barh(
            y, d, height=0.46 if is_primary else 0.36,
            color=col, alpha=0.90 if is_primary else 0.72,
            edgecolor="#0f172a" if is_primary else "#475569",
            linewidth=1.0 if is_primary else 0.7, zorder=3
        )
        ax.errorbar(
            d, y, xerr=[[d - lo], [hi - d]],
            fmt="o", color="#0f172a", ecolor="#0f172a",
            elinewidth=1.6 if is_primary else 1.2, capsize=4.2, markersize=4.2, zorder=4
        )
        txt = (
            f"{d:+.2f} pp [{lo:+.2f}, {hi:+.2f}]  "
            f"(+{c2['wrong_to_right']}/-{c2['right_to_wrong']}, net {pr['net_gain_items']:+d}, p={pr['exact_mcnemar_two_sided_p']:.2g})"
        )
        anchor_x = max(hi, 0.0) + 0.03 * (x_max - x_min)
        ax.text(
            anchor_x, y, txt, va="center", ha="left",
            fontsize=8.1 if is_primary else 7.7,
            fontweight="bold" if is_primary else "normal",
            color="#0f172a",
        )

    # Subtle separator between primary (C-B) and secondary (C-A, B-A)
    ax.axhline(y_pos[1] - 0.52, color="#94a3b8", linestyle="-.", linewidth=0.8, zorder=2)

    ax.set_yticks(y_pos)
    ax.set_yticklabels([r[0] for r in comp_rows], fontsize=8.4, color="#0f172a")
    ax.set_xlim(x_min, x_max)
    ax.set_ylim(-0.65, len(comp_rows) - 0.30)
    ax.set_xlabel("Same-Seed Paired Accuracy Difference (percentage points; Event-Cluster 95% CI)", fontsize=9.0, color="#0f172a")
    ax.set_title(title, fontsize=10.1, fontweight="bold", color="#0f172a", pad=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    res = json.loads((STUDY_DIR / "stage2-audit-results.json").read_text())
    ao = res["arm_overview"]
    ps = res["per_seed_dev_selected"]

    plt.rcParams.update({
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "axes.edgecolor": "#334155",
        "axes.linewidth": 0.9,
    })

    fig, axes = plt.subplots(
        2, 2, figsize=(15.4, 10.2), gridspec_kw={"width_ratios": [1.0, 1.32]}, dpi=220
    )
    fig.patch.set_facecolor("white")

    # Top-Left: CTI-RCM Accuracy
    rcm_arms = [
        ("A: Base\n(Qwen3-8B)", ao["A"]["cti_rcm"]["strict_correct"], 1000, ao["A"]["cti_rcm"]["strict_accuracy_pct"], "#64748b"),
        ("B-3407\n(3× Repeat)", ao["B-3407"]["cti_rcm"]["strict_correct"], 1000, ao["B-3407"]["cti_rcm"]["strict_accuracy_pct"], "#d97706"),
        ("C-3407\n(3× Diverse)", ao["C-3407"]["cti_rcm"]["strict_correct"], 1000, ao["C-3407"]["cti_rcm"]["strict_accuracy_pct"], "#1d4ed8"),
        ("B-3409\n(3× Repeat)", ao["B-3409"]["cti_rcm"]["strict_correct"], 1000, ao["B-3409"]["cti_rcm"]["strict_accuracy_pct"], "#f59e0b"),
        ("C-3409\n(3× Diverse)", ao["C-3409"]["cti_rcm"]["strict_correct"], 1000, ao["C-3409"]["cti_rcm"]["strict_accuracy_pct"], "#2563eb"),
    ]
    _draw_accuracy_panel(
        axes[0, 0],
        "A. Primary Task (CTI-RCM, N = 1,000): Strict CWE Accuracy",
        rcm_arms,
        "Official CTI-RCM Accuracy (%)",
    )

    # Top-Right: CTI-RCM Paired Differences
    rcm_comps = [
        ("Primary: C-3407 − B-3407\n(Seed 3407)", ps["3407"]["cti_rcm_primary_C_minus_B"], "#1d4ed8", True),
        ("Primary: C-3409 − B-3409\n(Seed 3409)", ps["3409"]["cti_rcm_primary_C_minus_B"], "#2563eb", True),
        ("Secondary: C-3407 − A", ps["3407"]["cti_rcm_secondary_C_minus_A"], "#0d9488", False),
        ("Secondary: B-3407 − A", ps["3407"]["cti_rcm_secondary_B_minus_A"], "#d97706", False),
        ("Secondary: C-3409 − A", ps["3409"]["cti_rcm_secondary_C_minus_A"], "#14b8a6", False),
        ("Secondary: B-3409 − A", ps["3409"]["cti_rcm_secondary_B_minus_A"], "#f59e0b", False),
    ]
    _draw_paired_diff_panel(
        axes[0, 1],
        "B. Primary Task (CTI-RCM): Same-Seed Paired C − B & Post-Train Intervals",
        rcm_comps,
    )

    # Bottom-Left: CTI-MCQ Transfer Accuracy
    mcq_arms = [
        ("A: Base\n(Qwen3-8B)", ao["A"]["cti_mcq"]["strict_correct"], 2500, ao["A"]["cti_mcq"]["strict_accuracy_pct"], "#64748b"),
        ("B-3407\n(3× Repeat)", ao["B-3407"]["cti_mcq"]["strict_correct"], 2500, ao["B-3407"]["cti_mcq"]["strict_accuracy_pct"], "#d97706"),
        ("C-3407\n(3× Diverse)", ao["C-3407"]["cti_mcq"]["strict_correct"], 2500, ao["C-3407"]["cti_mcq"]["strict_accuracy_pct"], "#1d4ed8"),
        ("B-3409\n(3× Repeat)", ao["B-3409"]["cti_mcq"]["strict_correct"], 2500, ao["B-3409"]["cti_mcq"]["strict_accuracy_pct"], "#f59e0b"),
        ("C-3409\n(3× Diverse)", ao["C-3409"]["cti_mcq"]["strict_correct"], 2500, ao["C-3409"]["cti_mcq"]["strict_accuracy_pct"], "#2563eb"),
    ]
    _draw_accuracy_panel(
        axes[1, 0],
        "C. Transfer Task (CTI-MCQ, N = 2,500): Threat-Intel MCQ Accuracy",
        mcq_arms,
        "Official CTI-MCQ Accuracy (%)",
    )

    # Bottom-Right: CTI-MCQ Transfer Paired Differences
    mcq_comps = [
        ("Transfer: C-3407 − B-3407\n(Seed 3407)", ps["3407"]["cti_mcq_transfer_C_minus_B"], "#1d4ed8", True),
        ("Transfer: C-3409 − B-3409\n(Seed 3409)", ps["3409"]["cti_mcq_transfer_C_minus_B"], "#2563eb", True),
        ("Secondary: C-3407 − A", ps["3407"]["cti_mcq_transfer_C_minus_A"], "#0d9488", False),
        ("Secondary: B-3407 − A", ps["3407"]["cti_mcq_transfer_B_minus_A"], "#d97706", False),
        ("Secondary: C-3409 − A", ps["3409"]["cti_mcq_transfer_C_minus_A"], "#14b8a6", False),
        ("Secondary: B-3409 − A", ps["3409"]["cti_mcq_transfer_B_minus_A"], "#f59e0b", False),
    ]
    _draw_paired_diff_panel(
        axes[1, 1],
        "D. Transfer Task (CTI-MCQ): Same-Seed Paired C − B & Transfer Intervals",
        mcq_comps,
    )

    plt.tight_layout(pad=1.5)
    out_png = FIG_DIR / "cti-rcm-mcq-abc-comparison.png"
    fig.savefig(out_png, dpi=220)
    plt.close(fig)
    print("Saved Figure 2:", out_png)


if __name__ == "__main__":
    main()
