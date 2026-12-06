#!/usr/bin/env python3
"""Render publication-grade Figure A (Stage A Shared-Error Repair Audit) and Figure B (Stage B Uncovered-Tool Similarity Gains)."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

STUDY_DIR = Path(".")
FIG_DIR = STUDY_DIR / "figures"

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
    "axes.edgecolor": "#334155",
    "axes.linewidth": 0.9,
    "axes.grid": True,
    "grid.color": "#E2E8F0",
    "grid.linestyle": "--",
    "grid.linewidth": 0.7,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})

C_RS = "#B91C1C"      # RedSage-K-SFT crimson
C_O7 = "#1D4ED8"      # Options-3407 cobalt
C_O9 = "#0EA5E9"      # Options-3409 sky
C_NEUTRAL = "#64748B"


def render_figure_a() -> Path:
    data = json.loads((STUDY_DIR / "stage-a-shared-error-audit.json").read_text())
    hc = data["headline_cohorts"]
    st = data["stratified_2127_by_joint_pre_error"]
    hy = data["scorer_and_truncation_hygiene"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.2, 6.1), dpi=220, gridspec_kw={"width_ratios": [1.05, 1.15]})

    # --- Panel A1: Repair rates by pre-SFT error category ---
    groups = [
        ("Shared State-[2]\nAll (N=2,127)", hc["shared_state2_2127"]),
        ("Exact-F1-Matched\nSubset (N=1,156)", hc["matched_initial_f1_1156"]),
        ("Opt-F1 Loss Only\n(N=630)", st["opt_loss_only"]),
        ("Pos-F1 Loss Only\n(N=26)", st["pos_loss_only"]),
        ("Both Opt & Pos\nLoss (N=1,114)", st["both_loss"]),
        ("Discordant Base\nSub-error (N=356)", st["discordant_bases"]),
    ]

    y = np.arange(len(groups))[::-1]
    h = 0.25
    rs_vals = [g[1]["RedSage-K-SFT"]["pct"] for g in groups]
    o7_vals = [g[1]["Options-3407"]["pct"] for g in groups]
    o9_vals = [g[1]["Options-3409"]["pct"] for g in groups]

    ax1.barh(y + h, rs_vals, height=h, color=C_RS, label="RedSage-K-SFT (from RedSage-Ins)", zorder=3)
    ax1.barh(y, o7_vals, height=h, color=C_O7, label="Options-3407 (from Qwen3-8B)", zorder=3)
    ax1.barh(y - h, o9_vals, height=h, color=C_O9, label="Options-3409 (from Qwen3-8B)", zorder=3)

    for yi, rv, v7, v9 in zip(y, rs_vals, o7_vals, o9_vals):
        ax1.text(rv + 0.6, yi + h, f"{rv:.1f}%", va="center", ha="left", fontsize=8.5, fontweight="bold", color=C_RS)
        ax1.text(v7 + 0.6, yi, f"{v7:.1f}%", va="center", ha="left", fontsize=8.0, color="#1E3A8A")
        ax1.text(v9 + 0.6, yi - h, f"{v9:.1f}%", va="center", ha="left", fontsize=8.0, color="#0369A1")

    ax1.set_yticks(y)
    ax1.set_yticklabels([g[0] for g in groups], fontsize=9.0)
    ax1.set_xlim(0, 46.0)
    ax1.set_xlabel("Post-SFT Exact-Match Repair Rate (%)", fontsize=9.8, fontweight="bold")
    ax1.set_title("A1. Error-Type Repair Rates on Shared State-[2] Items", fontsize=10.6, fontweight="bold", pad=10)
    ax1.grid(axis="y", visible=False)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(loc="lower right", frameon=True, facecolor="white", framealpha=0.95, fontsize=8.0)

    # --- Panel A2: Paired advantage (RedSage-K-SFT minus Options) + 95% tool-clustered CI ---
    forest_rows = [
        ("Shared State-[2] All\n(N=2,127, K=1,072)", hc["shared_state2_2127"]),
        ("Hygiene-Clean State-[2]\n(N=2,117, K=1,069)", hy["shared_s2_excluding_both"]),
        ("Exact-F1-Matched State-[2]\n(N=1,156, K=753)", hc["matched_initial_f1_1156"]),
        ("Pre-SFT Opt-Loss Only\n(N=630, K=430)", st["opt_loss_only"]),
        ("Pre-SFT Both-Loss\n(N=1,114, K=687)", st["both_loss"]),
        ("Shared State-[3] Retention\n(N=694, K=493)", hc["shared_state3_retention_694"]),
    ]

    yf = np.arange(len(forest_rows))[::-1]
    off = 0.14
    ax2.axvline(0.0, color="#475569", linestyle="-", linewidth=1.1, zorder=2)

    for idx, (lbl, obj) in enumerate(forest_rows):
        yi = yf[idx]
        c7 = obj["comparisons"]["RedSage-K-SFT_minus_Options-3407"]
        c9 = obj["comparisons"]["RedSage-K-SFT_minus_Options-3409"]

        d7, lo7, hi7 = c7["delta_pp"], c7["cluster_boot_95ci_pp"][0], c7["cluster_boot_95ci_pp"][1]
        d9, lo9, hi9 = c9["delta_pp"], c9["cluster_boot_95ci_pp"][0], c9["cluster_boot_95ci_pp"][1]

        ax2.errorbar(
            d7, yi + off, xerr=[[d7 - lo7], [hi7 - d7]],
            fmt="o", color=C_O7, ecolor=C_O7, elinewidth=1.8, capsize=3.5, markersize=5.8,
            label="RedSage-K-SFT minus Options-3407" if idx == 0 else None, zorder=4
        )
        ax2.errorbar(
            d9, yi - off, xerr=[[d9 - lo9], [hi9 - d9]],
            fmt="s", color=C_O9, ecolor=C_O9, elinewidth=1.8, capsize=3.5, markersize=5.4,
            label="RedSage-K-SFT minus Options-3409" if idx == 0 else None, zorder=4
        )

        # Annotate text cleanly to the right of CI bar
        tx7 = max(hi7, 0.5) + 0.7 if d7 >= 0 else hi7 + 0.7
        tx9 = max(hi9, 0.5) + 0.7 if d9 >= 0 else hi9 + 0.7
        ax2.text(tx7, yi + off, f"{d7:+.2f} [{lo7:+.1f}, {hi7:+.1f}]", va="center", ha="left", fontsize=8.0, color="#1E3A8A")
        ax2.text(tx9, yi - off, f"{d9:+.2f} [{lo9:+.1f}, {hi9:+.1f}]", va="center", ha="left", fontsize=8.0, color="#0369A1")

    ax2.set_yticks(yf)
    ax2.set_yticklabels([r[0] for r in forest_rows], fontsize=8.8)
    ax2.set_xlim(-7.5, 44.0)
    ax2.set_xlabel("RedSage-K-SFT minus Options (pp, 95% Tool-Clustered CI)", fontsize=9.8, fontweight="bold")
    ax2.set_title("A2. Paired Advantage & Retention (10k Cluster Bootstraps)", fontsize=10.6, fontweight="bold", pad=10)
    ax2.grid(axis="y", visible=False)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="lower right", frameon=True, facecolor="white", framealpha=0.95, fontsize=8.0)

    fig.suptitle(
        "Stage A Audit: Same-Tool Shared Errors (State-[2]) Drive RedSage-K-SFT's Repair Advantage Across Both Seeds",
        fontsize=12.0, fontweight="bold", y=0.98
    )
    fig.tight_layout(rect=[0.01, 0.01, 0.985, 0.94])
    out = FIG_DIR / "stage-a-shared-error-repair-rates.png"
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out


def render_figure_b() -> Path:
    data = json.loads((STUDY_DIR / "stage-b-structural-similarity.json").read_text())

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.2, 5.9), dpi=220, sharey=True)

    panels = [
        (
            ax1,
            data["raw_lexical_similarity"],
            "B1. Raw Lexical TF-IDF (1,2)-gram Similarity\n(TRAIN Leave-Same-Tool-Out Cuts: 0.196, 0.272)",
        ),
        (
            ax2,
            data["masked_structural_similarity"],
            "B2. Entity/Tool/Path/Flag-Masked Structural TF-IDF (1,3)-gram\n(TRAIN Leave-Same-Tool-Out Cuts: 0.237, 0.320)",
        ),
    ]

    bin_keys = ["low_similarity", "medium_similarity", "high_similarity"]
    bin_titles = ["Low Similarity", "Medium Similarity", "High Similarity"]

    for ax, mobj, title in panels:
        x = np.arange(3)
        w = 0.25
        ax.axhline(0.0, color="#475569", linewidth=1.0, linestyle="-", zorder=2)

        arms = [
            ("RedSage-Ins_to_RedSage-K-SFT", -w, C_RS, "RedSage-Ins -> RedSage-K-SFT"),
            ("Base_to_Options-3407", 0.0, C_O7, "Qwen3-8B -> Options-3407"),
            ("Base_to_Options-3409", +w, C_O9, "Qwen3-8B -> Options-3409"),
        ]

        xtick_labels = []
        for bi, bkey in enumerate(bin_keys):
            binfo = mobj["bins"][bkey]
            xtick_labels.append(
                f"{bin_titles[bi]}\n(N={binfo['n_items']}, K={binfo['n_tools']})\nmed sim={binfo['sim_median']:.2f}"
            )

        for arm_key, dx, col, arm_lbl in arms:
            vals = []
            err_lo = []
            err_hi = []
            for bkey in bin_keys:
                st = mobj["bins"][bkey][arm_key]
                d = st["delta_pp"]
                lo, hi = st["cluster_boot_95ci_pp"]
                vals.append(d)
                err_lo.append(max(0.0, d - lo))
                err_hi.append(max(0.0, hi - d))

            ax.bar(x + dx, vals, width=w * 0.92, color=col, alpha=0.90, label=arm_lbl, zorder=3)
            ax.errorbar(
                x + dx, vals, yerr=[err_lo, err_hi],
                fmt="none", ecolor="#0F172A", elinewidth=1.4, capsize=3.5, zorder=4
            )
            for xi, dv, hi_e in zip(x + dx, vals, err_hi):
                top_y = dv + hi_e + 0.45 if dv >= 0 else hi_e + 0.45
                ax.text(xi, top_y, f"{dv:+.1f}", ha="center", va="bottom", fontsize=8.2, fontweight="bold", color=col)

        slp = mobj["continuous_primary_analysis"]["RedSage-Ins_to_RedSage-K-SFT"]
        s_val = slp["slope_pp_per_0p10_sim"]
        s_lo, s_hi = slp["slope_cluster_boot_95ci"]
        rho = slp["tool_cluster_spearman_rho"]
        ax.text(
            0.03, 0.95,
            f"RedSage continuous slope: {s_val:+.2f} pp / +0.10 sim\n95% CI [{s_lo:+.2f}, {s_hi:+.2f}], cluster rho = {rho:+.2f}",
            transform=ax.transAxes, va="top", ha="left", fontsize=8.4,
            bbox={"boxstyle": "round,pad=0.35", "facecolor": "#F8FAFC", "edgecolor": "#CBD5E1"}
        )

        ax.set_xticks(x)
        ax.set_xticklabels(xtick_labels, fontsize=8.8)
        ax.set_title(title, fontsize=10.3, fontweight="bold", pad=10)
        ax.grid(axis="x", visible=False)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    ax1.set_ylabel("Paired SFT Exact-Match Gain (pp, 95% Tool-Clustered CI)", fontsize=10, fontweight="bold")
    ax1.set_ylim(-2.5, 19.5)
    ax2.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.95, fontsize=8.4)

    fig.suptitle(
        "Stage B Audit: On 1,360 Publisher-Uncovered Items (680 Tools), >90% of RedSage Gain Concentrates in Medium/High Template Similarity",
        fontsize=11.6, fontweight="bold", y=0.98
    )
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    out = FIG_DIR / "stage-b-uncovered-similarity-gains.png"
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fa = render_figure_a()
    fb = render_figure_b()
    print("Rendered:", fa)
    print("Rendered:", fb)


if __name__ == "__main__":
    main()
