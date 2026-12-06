#!/usr/bin/env python3
"""Render Figure 1: Local KaliBench per-seed paired gains vs paper-reported RedSage-K results."""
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


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    res = json.loads((STUDY_DIR / "stage1-audit-results.json").read_text())

    p3407 = res["paired_comparisons_5000"]["Base_to_Options-3407"]
    p3409 = res["paired_comparisons_5000"]["Base_to_Options-3409"]
    ord3407 = res["paired_comparisons_5000"]["Base_to_Ordinary-3407"]
    ord3409 = res["paired_comparisons_5000"]["Base_to_Ordinary-3409"]

    arms = res["arm_summaries"]

    plt.rcParams.update({
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "axes.edgecolor": "#334155",
        "axes.linewidth": 0.9,
    })

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(15.0, 6.6), gridspec_kw={"width_ratios": [1.06, 1.26]}, dpi=220
    )
    fig.patch.set_facecolor("white")

    # -------------------------------------------------------------------------
    # Panel A: Local Recomputed Paired Gains & 1,642-Tool Cluster 95% CIs
    # -------------------------------------------------------------------------
    pair_rows = [
        ("Options-3407 vs Base\n(Seed 3407, Final Stage 5)", p3407, "#1d4ed8"),
        ("Options-3409 vs Base\n(Seed 3409, Final Stage 5)", p3409, "#2563eb"),
        ("Ordinary-3407 vs Base\n(Seed 3407, Stage 4 Parent)", ord3407, "#64748b"),
        ("Ordinary-3409 vs Base\n(Seed 3409, Stage 4 Parent)", ord3409, "#94a3b8"),
    ]
    y_pos = np.arange(len(pair_rows))[::-1]

    ax1.axvline(0.0, color="#0f172a", linestyle="--", linewidth=1.0, zorder=1)
    ax1.grid(axis="x", linestyle=":", alpha=0.45, color="#cbd5e1", zorder=0)

    for y, (label, pr, col) in zip(y_pos, pair_rows):
        d = pr["delta_pp"]
        lo, hi = pr["cluster_boot_95ci_pp"]
        ax1.barh(y, d, height=0.44, color=col, alpha=0.88, edgecolor="#1e293b", linewidth=0.8, zorder=3)
        ax1.errorbar(
            d, y, xerr=[[d - lo], [hi - d]],
            fmt="o", color="#0f172a", ecolor="#0f172a", elinewidth=1.6, capsize=4.5, markersize=4.5, zorder=4
        )
        annot = (
            f"+{d:.2f} pp [{lo:+.2f}, {hi:+.2f}]\n"
            f"(+{pr['wrong_to_right']} / -{pr['right_to_wrong']}, net +{pr['net_gain_items']})"
        )
        ax1.text(hi + 0.08, y, annot, va="center", ha="left", fontsize=8.4, color="#0f172a", fontweight="medium")

    ax1.set_yticks(y_pos)
    ax1.set_yticklabels([r[0] for r in pair_rows], fontsize=9.0, color="#0f172a")
    ax1.set_xlim(-0.25, 3.65)
    ax1.set_ylim(-1.55, 3.60)
    ax1.set_xlabel("Paired Exact-Match Change vs Frozen Base Qwen3-8B (percentage points)", fontsize=9.5, color="#0f172a")
    ax1.set_title(
        "A. Local Item-Level Paired Lift vs Base (N = 5,000 Official TEST)\n"
        "[Source: Local Static Re-Scoring; Error Bars = 1,642-Tool Cluster 95% CI]",
        fontsize=10.2, fontweight="bold", color="#0f172a", pad=12
    )

    s7_unseen = res["stratified_by_project_seen_tools"]["per_seed"]["3407"]["unseen_stratum"]
    s9_unseen = res["stratified_by_project_seen_tools"]["per_seed"]["3409"]["unseen_stratum"]
    note_box = (
        "Project Training Tool Coverage Audit (5-Stage Parent-Child Lineage):\n"
        "• Seen in our training: 7 / 1,642 TEST tools (22 / 5,000 items = 0.44%) -> net +0 items\n"
        f"• Unseen Kali tools (4,978 items = 99.56%): +{s7_unseen['net_gain_items']} (3407), +{s9_unseen['net_gain_items']} (3409)\n"
        "• Seeds 3407 & 3409 evaluate the same 5,000 TEST items (never pooled as 10,000)"
    )
    ax1.text(
        0.02, 0.02, note_box, transform=ax1.transAxes, fontsize=8.0,
        va="bottom", ha="left", color="#1e293b",
        bbox=dict(boxstyle="round,pad=0.45", facecolor="#f8fafc", edgecolor="#cbd5e1", linewidth=0.9)
    )

    # -------------------------------------------------------------------------
    # Panel B: Side-by-Side Sub-Metrics (Separating Local Recomputed vs Paper)
    # -------------------------------------------------------------------------
    models_b = [
        ("Base\n(Qwen3-8B)\n[Local]", arms["Base"]["exact_match_pct"], arms["Base"]["tool_accuracy_pct"], arms["Base"]["optional_f1_pct"], arms["Base"]["positional_f1_pct"], "local"),
        ("Options-3407\n(Seed 3407)\n[Local]", arms["Options-3407"]["exact_match_pct"], arms["Options-3407"]["tool_accuracy_pct"], arms["Options-3407"]["optional_f1_pct"], arms["Options-3407"]["positional_f1_pct"], "local"),
        ("Options-3409\n(Seed 3409)\n[Local]", arms["Options-3409"]["exact_match_pct"], arms["Options-3409"]["tool_accuracy_pct"], arms["Options-3409"]["optional_f1_pct"], arms["Options-3409"]["positional_f1_pct"], "local"),
        ("Qwen3-8B\n(Table 1)\n[Paper*]", 18.3, 68.9, 39.3, 58.5, "paper"),
        ("RedSage-Ins\n(8B Cyber Base)\n[Paper*]", 19.7, 67.9, 42.4, 58.8, "paper"),
        ("RedSage-K-SFT\n(962 Seen Tools)\n[Paper*]", 30.6, 78.1, 52.8, 66.9, "paper"),
    ]

    x = np.arange(len(models_b))
    w = 0.19
    metric_specs = [
        ("Exact Match (%)", 1, "#1d4ed8"),
        ("Tool Accuracy (%)", 2, "#0d9488"),
        ("Optional-Arg F1 (%)", 3, "#d97706"),
        ("Positional-Arg F1 (%)", 4, "#7c3aed"),
    ]

    ax2.grid(axis="y", linestyle=":", alpha=0.45, color="#cbd5e1", zorder=0)
    ax2.axvline(2.5, color="#dc2626", linestyle="--", linewidth=1.2, zorder=2)

    for m_idx, (m_label, tup_idx, m_col) in enumerate(metric_specs):
        offs = (m_idx - 1.5) * w
        vals = [row[tup_idx] for row in models_b]
        for i, (val, row) in enumerate(zip(vals, models_b)):
            is_paper = row[5] == "paper"
            ax2.bar(
                x[i] + offs, val, width=w,
                color=m_col,
                alpha=0.62 if is_paper else 0.92,
                hatch="///" if is_paper else None,
                edgecolor="#1e293b",
                linewidth=0.7,
                label=m_label if i == 0 else None,
                zorder=3,
            )
            fmt_str = f"{val:.1f}" if is_paper else f"{val:.2f}"
            ax2.text(
                x[i] + offs, val + 1.1, fmt_str,
                ha="center", va="bottom", fontsize=6.9, color="#0f172a", rotation=90
            )

    ax2.text(
        1.0, 95.5, "Local Item-Level Recomputed\n(5,000 / 5,000 Verified Predictions)",
        ha="center", va="top", fontsize=8.3, fontweight="bold", color="#1e3a8a",
        bbox=dict(boxstyle="round,pad=0.32", facecolor="#eff6ff", edgecolor="#93c5fd")
    )
    ax2.text(
        4.0, 95.5, "*Paper Reported Aggregates (arXiv:2610.02206)\nNot Recomputed Item-by-Item (No Author Raw Logs)",
        ha="center", va="top", fontsize=8.3, fontweight="bold", color="#991b1b",
        bbox=dict(boxstyle="round,pad=0.32", facecolor="#fef2f2", edgecolor="#fca5a5")
    )

    ax2.set_xticks(x)
    ax2.set_xticklabels([r[0] for r in models_b], fontsize=8.3, color="#0f172a")
    ax2.set_ylim(0, 108)
    ax2.set_ylabel("Unrestricted Benchmark Score (%)", fontsize=9.5, color="#0f172a")
    ax2.set_title(
        "B. KaliBench Unrestricted Exact Match & Sub-Metrics by Data Provenance\n"
        "[Solid = Local Recomputed; Hatched = Paper Reported Aggregate Only]",
        fontsize=10.2, fontweight="bold", color="#0f172a", pad=12
    )
    ax2.legend(
        loc="upper center", bbox_to_anchor=(0.50, 1.00),
        fontsize=8.1, framealpha=0.95, ncol=4, columnspacing=1.0, handletextpad=0.4
    )

    for ax in (ax1, ax2):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    plt.tight_layout(pad=1.3)
    out_png = FIG_DIR / "kalibench-gap-and-paired-lift.png"
    fig.savefig(out_png, dpi=220)
    plt.close(fig)
    print("Saved Figure 1:", out_png)


if __name__ == "__main__":
    main()
