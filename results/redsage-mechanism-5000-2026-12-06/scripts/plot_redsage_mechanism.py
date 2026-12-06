#!/usr/bin/env python3
"""Render Stage 1 (3,640 covered vs 1,360 uncovered) & Stage 2 (3-state transitions) figures."""
from __future__ import annotations

import json
import os
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

_HERE = Path(__file__).resolve().parent
STUDY_DIR = Path(os.environ.get("STUDY_DIR", _HERE.parent if _HERE.name == "scripts" else _HERE))
FIG_DIR = STUDY_DIR / "figures"


def render_figure1(res: dict) -> Path:
    """Stage 1 flagship figure: Covered (3,640) vs Uncovered (1,360) paired SFT gains & pre->post levels."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "axes.edgecolor": "#334155",
        "axes.linewidth": 0.9,
    })

    fig, (ax_top, ax_bot) = plt.subplots(
        2, 1, figsize=(12.2, 8.6), dpi=220, gridspec_kw={"height_ratios": [1.18, 1.0]}
    )
    fig.patch.set_facecolor("white")

    strata = [
        ("publisher_train_covered_3640", "Publisher TRAIN Covered Tools\n(3,640 items across 962 tools)"),
        ("publisher_train_uncovered_1360", "Publisher TRAIN Uncovered Tools\n(1,360 items across 680 tools)"),
    ]
    chains = [
        ("Base_to_Options-3407", "Qwen3-8B -> Options-3407\n(Our SFT, seed 3407)", "#2563eb"),
        ("Base_to_Options-3409", "Qwen3-8B -> Options-3409\n(Our SFT, seed 3409)", "#0284c7"),
        ("RedSage-Ins_to_RedSage-K-SFT", "RedSage-Ins -> RedSage-K-SFT\n(Author SFT, public weights)", "#dc2626"),
    ]

    x_centers = np.array([0.0, 1.35])
    offsets = [-0.28, 0.0, 0.28]
    width = 0.24

    # Top panel: Paired SFT Exact-Match Lift (delta pp + net items + tool-clustered 95% CI)
    ax_top.grid(axis="y", linestyle=":", alpha=0.5, color="#cbd5e1", zorder=0)
    ax_top.axhline(0.0, color="#0f172a", linewidth=1.0, zorder=2)

    max_hi = 14.0
    for c_idx, (ckey, clabel, color) in enumerate(chains):
        xs = x_centers + offsets[c_idx]
        vals, err_lo, err_hi, annots = [], [], [], []
        for skey, _ in strata:
            em = res["paired_and_three_state_by_stratum"][skey][ckey]["exact_match_paired"]
            d = em["delta_pp"]
            lo, hi = em["cluster_boot_95ci_pp"]
            net = em["net_gain_items"]
            w2r, r2w = em["wrong_to_right"], em["right_to_wrong"]
            vals.append(d)
            err_lo.append(max(0.0, d - lo))
            err_hi.append(max(0.0, hi - d))
            max_hi = max(max_hi, hi)
            annots.append(f"{d:+.2f} pp ({net:+d})\n[+{w2r}/-{r2w}]")

        ax_top.bar(xs, vals, width=width, color=color, alpha=0.88, edgecolor="#1e293b", linewidth=0.85, label=clabel, zorder=3)
        ax_top.errorbar(xs, vals, yerr=[err_lo, err_hi], fmt="none", ecolor="#0f172a", elinewidth=1.35, capsize=4.2, zorder=4)
        for xi, v, e_hi, txt in zip(xs, vals, err_hi, annots):
            y_pos = max(v + e_hi, 0.0) + max_hi * 0.035
            ax_top.text(xi, y_pos, txt, ha="center", va="bottom", fontsize=8.4, fontweight="bold", color="#0f172a")

    ax_top.set_xticks(x_centers)
    ax_top.set_xticklabels([s[1] for s in strata], fontsize=10.5, fontweight="bold", color="#0f172a")
    ax_top.set_ylabel("Paired SFT Exact-Match Gain (pp)", fontsize=10.5, fontweight="bold", color="#0f172a")
    ax_top.set_ylim(min(-1.5, -max_hi * 0.08), max_hi * 1.36)
    ax_top.set_title(
        "Stage 1: Paired SFT Exact-Match Gains by Publisher TRAIN Tool Coverage (5,000 Official KaliBench TEST Items)\n"
        "Error bars: 95% tool-clustered bootstrap CIs (962 covered clusters; 680 uncovered clusters)",
        fontsize=11.5, fontweight="bold", color="#0f172a", pad=12,
    )
    ax_top.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#cbd5e1", fontsize=8.8)

    # Bottom panel: Absolute Pre-SFT vs Post-SFT Exact Match (%) within each stratum (illustrating baseline difficulty difference)
    ax_bot.grid(axis="y", linestyle=":", alpha=0.5, color="#cbd5e1", zorder=0)
    models = [
        ("Base", "Qwen3-8B Base", "#94a3b8"),
        ("Options-3407", "Options-3407", "#2563eb"),
        ("Options-3409", "Options-3409", "#0284c7"),
        ("RedSage-Ins", "RedSage-Ins (Pre-SFT)", "#f97316"),
        ("RedSage-K-SFT", "RedSage-K-SFT (Post-SFT)", "#dc2626"),
    ]
    m_offsets = np.linspace(-0.36, 0.36, len(models))
    m_width = 0.165
    top_acc = 40.0
    for m_idx, (mkey, mlabel, mcol) in enumerate(models):
        xs = x_centers + m_offsets[m_idx]
        ys, labels_txt = [], []
        for skey, _ in strata:
            st = res["arm_summaries_by_stratum"][skey][mkey]
            pct = st["exact_match_pct"]
            cnt = st["exact_correct"]
            denom = st["n_items"]
            ys.append(pct)
            top_acc = max(top_acc, pct)
            labels_txt.append(f"{pct:.1f}%\n({cnt}/{denom})")
        ax_bot.bar(xs, ys, width=m_width, color=mcol, alpha=0.90, edgecolor="#1e293b", linewidth=0.8, label=mlabel, zorder=3)
        for xi, yi, t in zip(xs, ys, labels_txt):
            ax_bot.text(xi, yi + top_acc * 0.02, t, ha="center", va="bottom", fontsize=7.6, color="#0f172a", fontweight="bold")

    ax_bot.set_xticks(x_centers)
    ax_bot.set_xticklabels([s[1] for s in strata], fontsize=10.5, fontweight="bold", color="#0f172a")
    ax_bot.set_ylabel("Unrestricted Exact Match (%)", fontsize=10.5, fontweight="bold", color="#0f172a")
    ax_bot.set_ylim(0.0, top_acc * 1.25)
    ax_bot.set_title(
        "Absolute Exact-Match Levels Within Each Stratum (All 5 Models Evaluated Statically on Identical 5,000 Items)",
        fontsize=10.8, fontweight="bold", color="#0f172a", pad=10,
    )
    ax_bot.legend(loc="upper left", ncol=3, frameon=True, facecolor="white", edgecolor="#cbd5e1", fontsize=8.3)

    plt.tight_layout()
    out_p = FIG_DIR / "publisher-coverage-paired-gains.png"
    fig.savefig(out_p, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_p


def render_figure2(res: dict) -> Path:
    """Stage 2 mechanism figure: 3-state transition decomposition & sub-metric lifts."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.8), dpi=220, gridspec_kw={"width_ratios": [1.15, 1.05]})
    fig.patch.set_facecolor("white")

    # Left panel: Decomposition of Exact-Match Transitions on all 5,000 items
    chains = [
        ("Base_to_Options-3407", "Qwen3-8B ->\nOptions-3407"),
        ("Base_to_Options-3409", "Qwen3-8B ->\nOptions-3409"),
        ("RedSage-Ins_to_RedSage-K-SFT", "RedSage-Ins ->\nRedSage-K-SFT"),
    ]
    x = np.arange(len(chains))
    g_13 = [res["paired_and_three_state_by_stratum"]["all_5000"][k]["decomposition_summary"]["gain_from_tool_fix_1_to_3"] for k, _ in chains]
    g_23 = [res["paired_and_three_state_by_stratum"]["all_5000"][k]["decomposition_summary"]["gain_from_constraint_completion_2_to_3"] for k, _ in chains]
    l_32 = [-res["paired_and_three_state_by_stratum"]["all_5000"][k]["decomposition_summary"]["loss_to_constraint_error_3_to_2"] for k, _ in chains]
    l_31 = [-res["paired_and_three_state_by_stratum"]["all_5000"][k]["decomposition_summary"]["loss_to_tool_error_3_to_1"] for k, _ in chains]
    nets = [res["paired_and_three_state_by_stratum"]["all_5000"][k]["exact_match_paired"]["net_gain_items"] for k, _ in chains]

    ax1.grid(axis="y", linestyle=":", alpha=0.5, color="#cbd5e1", zorder=0)
    ax1.axhline(0, color="#0f172a", linewidth=1.0, zorder=2)

    w = 0.44
    ax1.bar(x, g_23, width=w, color="#16a34a", edgecolor="#1e293b", linewidth=0.8, label="Gain [2]->[3] (Tool already right, fixed constraints)", zorder=3)
    ax1.bar(x, g_13, width=w, bottom=g_23, color="#0284c7", edgecolor="#1e293b", linewidth=0.8, label="Gain [1]->[3] (Fixed wrong tool + full args)", zorder=3)
    ax1.bar(x, l_32, width=w, color="#f59e0b", edgecolor="#1e293b", linewidth=0.8, label="Loss [3]->[2] (Kept tool, broke flag/arg)", zorder=3)
    ax1.bar(x, l_31, width=w, bottom=l_32, color="#dc2626", edgecolor="#1e293b", linewidth=0.8, label="Loss [3]->[1] (Lost tool selection)", zorder=3)
    ax1.scatter(x, nets, color="#0f172a", s=46, zorder=5, label="Net Exact-Match Gain (items)")

    max_top = max(a + b for a, b in zip(g_13, g_23))
    min_bot = min(a + b for a, b in zip(l_32, l_31))
    for xi, a23, a13, b32, b31, net in zip(x, g_23, g_13, l_32, l_31, nets):
        ax1.text(
            xi, a23 + a13 + max_top * 0.03,
            f"+{a23 + a13} gains\n([2]->[3]: +{a23}, [1]->[3]: +{a13})\nNet: {net:+d} items",
            ha="center", va="bottom", fontsize=8.0, fontweight="bold", color="#0f172a",
        )
        ax1.text(
            xi, b32 + b31 - max_top * 0.03,
            f"{b32 + b31} losses\n([3]->[2]: {b32}, [3]->[1]: {b31})",
            ha="center", va="top", fontsize=7.8, color="#7f1d1d", fontweight="bold",
        )

    ax1.set_xticks(x)
    ax1.set_xticklabels([c[1] for c in chains], fontsize=9.8, fontweight="bold", color="#0f172a")
    ax1.set_ylabel("Item Count on 5,000 Official TEST Items", fontsize=10.0, fontweight="bold", color="#0f172a")
    ax1.set_ylim(min_bot * 1.75, max_top * 1.35)
    ax1.set_title(
        "Stage 2A: Three-State Exact-Match Transition Decomposition\n(Tool Fix [1]->[3] vs Constraint Completion [2]->[3])",
        fontsize=10.8, fontweight="bold", color="#0f172a", pad=10,
    )
    ax1.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#cbd5e1", fontsize=7.8)

    # Right panel: Sub-metric paired lifts (pp + 95% CI) for RedSage SFT vs Options-3407 across Covered & Uncovered
    metrics_cfg = [
        ("tool_score_paired", "Tool Selection\nAccuracy"),
        ("optional_f1_paired", "Optional-Arg\nF1"),
        ("positional_f1_paired", "Positional-Arg\nF1"),
        ("exact_match_paired", "Full Command\nExact Match"),
    ]
    series = [
        ("publisher_train_covered_3640", "RedSage-Ins_to_RedSage-K-SFT", "RedSage SFT: Covered (3,640)", "#dc2626"),
        ("publisher_train_uncovered_1360", "RedSage-Ins_to_RedSage-K-SFT", "RedSage SFT: Uncovered (1,360)", "#fb7185"),
        ("publisher_train_covered_3640", "Base_to_Options-3407", "Options-3407: Covered (3,640)", "#1d4ed8"),
        ("publisher_train_uncovered_1360", "Base_to_Options-3407", "Options-3407: Uncovered (1,360)", "#38bdf8"),
    ]
    mx = np.arange(len(metrics_cfg))
    s_offs = [-0.27, -0.09, 0.09, 0.27]
    sw = 0.17

    ax2.grid(axis="y", linestyle=":", alpha=0.5, color="#cbd5e1", zorder=0)
    ax2.axhline(0, color="#0f172a", linewidth=1.0, zorder=2)

    max_m = 15.0
    for s_idx, (skey, ckey, slabel, scol) in enumerate(series):
        blk = res["paired_and_three_state_by_stratum"][skey][ckey]
        vals, elo, ehi = [], [], []
        for mfield, _ in metrics_cfg:
            md = blk[mfield]
            d = md["delta_pp"]
            lo, hi = md["cluster_boot_95ci_pp"]
            vals.append(d)
            elo.append(max(0.0, d - lo))
            ehi.append(max(0.0, hi - d))
            max_m = max(max_m, hi)
        pos = mx + s_offs[s_idx]
        ax2.bar(pos, vals, width=sw, color=scol, alpha=0.90, edgecolor="#1e293b", linewidth=0.75, label=slabel, zorder=3)
        ax2.errorbar(pos, vals, yerr=[elo, ehi], fmt="none", ecolor="#0f172a", elinewidth=1.1, capsize=2.8, zorder=4)
        for px, v, eh in zip(pos, vals, ehi):
            ax2.text(px, max(v + eh, 0.0) + max_m * 0.025, f"{v:+.1f}", ha="center", va="bottom", fontsize=7.1, fontweight="bold", color="#0f172a")

    ax2.set_xticks(mx)
    ax2.set_xticklabels([m[1] for m in metrics_cfg], fontsize=9.6, fontweight="bold", color="#0f172a")
    ax2.set_ylabel("Paired Change (percentage points)", fontsize=10.0, fontweight="bold", color="#0f172a")
    ax2.set_ylim(min(-1.5, -max_m * 0.1), max_m * 1.28)
    ax2.set_title(
        "Stage 2B: Component Sub-Metric Gains by Coverage Stratum\n(95% Tool-Clustered Bootstrap CIs)",
        fontsize=10.8, fontweight="bold", color="#0f172a", pad=10,
    )
    ax2.legend(loc="upper right", frameon=True, facecolor="white", edgecolor="#cbd5e1", fontsize=7.9)

    plt.tight_layout()
    out_p = FIG_DIR / "three-state-transitions-decomposition.png"
    fig.savefig(out_p, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_p


def main() -> None:
    res = json.loads((STUDY_DIR / "redsage-mechanism-results.json").read_text())
    f1 = render_figure1(res)
    f2 = render_figure2(res)
    print("Saved Figure 1:", f1)
    print("Saved Figure 2:", f2)


if __name__ == "__main__":
    main()
