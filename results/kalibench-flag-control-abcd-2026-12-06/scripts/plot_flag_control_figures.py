#!/usr/bin/env python3
"""Publication-Grade Figure Renderer for the KaliBench Flag-Control ABCD Study (Steps 1–3).

Generates 3 high-resolution (300 DPI) multi-panel figures in `figures/`:
1. `fig1_step1_audit_and_mechanism.png`: 5-checkpoint formal pair accuracy (behavioral vs canonical syntax) + Over-Addition (`多加率`) vs Omission (`漏加率`) decomposition.
2. `fig2_step2_abcd_crossover_and_fictional.png`: Controlled A/B/C/D crossover across seeds 3407, 3409, 3411 on 32 real tools + separate 8 fictional tools panel.
3. `fig3_step3_docs_and_backbone_interaction.png`: Step 3A (`Repeat` / `RelevantDocs` / `IrrelDocs`, bare vs `+doc`) + Step 3B (`RedSage-Ins` vs `Qwen3-8B` `A - B` interaction).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

STUDY_DIR = Path(__file__).resolve().parent
FIG_DIR = STUDY_DIR / "figures"

# Colorblind-safe Okabe-Ito palette
C_BLUE = "#0072B2"
C_ORANGE = "#E69F00"
C_GREEN = "#009E73"
C_RED = "#D55E00"
C_PURPLE = "#CC79A7"
C_SKY = "#56B4E9"
C_GRAY = "#6C757D"
C_DARK = "#222222"


def setup_style() -> None:
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
        "font.size": 10,
        "axes.titlesize": 11.5,
        "axes.titleweight": "bold",
        "axes.labelsize": 10,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "legend.fontsize": 8.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "grid.linestyle": "--",
    })


def plot_fig1(master: Dict[str, Any]) -> Path:
    s1 = master["step1_formal_32tools"]["models"]
    models = ["Base", "Options-3407", "Options-3409", "RedSage-Ins", "RedSage-K-SFT"]
    labels = ["Qwen3-8B\nBase", "Options\n(s3407)", "Options\n(s3409)", "RedSage\nIns", "RedSage-K\nSFT"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.2), dpi=300)
    x = np.arange(len(models))
    w = 0.36

    behav = [s1[m]["pairs_behav_rate_pct"] for m in models]
    ref_ex = [s1[m]["pairs_ref_exact_rate_pct"] for m in models]
    yerr_lo = [behav[i] - s1[models[i]]["pairs_behav_ci95_pct"][0] for i in range(len(models))]
    yerr_hi = [s1[models[i]]["pairs_behav_ci95_pct"][1] - behav[i] for i in range(len(models))]

    b1 = ax1.bar(x - w / 2, behav, w, label="Behavioral Pair Accuracy (Primary, 3 fixtures)", color=C_BLUE, edgecolor="white", zorder=3)
    b2 = ax1.bar(x + w / 2, ref_ex, w, label="Canonical Reference-Syntax Pair Match", color=C_SKY, alpha=0.85, edgecolor="white", zorder=3)
    ax1.errorbar(x - w / 2, behav, yerr=[yerr_lo, yerr_hi], fmt="none", ecolor=C_DARK, elinewidth=1.3, capsize=3.5, zorder=4)

    for idx_m, (rect, v) in enumerate(zip(b1, behav)):
        top_ci = s1[models[idx_m]]["pairs_behav_ci95_pct"][1]
        ax1.text(rect.get_x() + rect.get_width() / 2, top_ci + 1.3, f"{v:.1f}%", ha="center", va="bottom", fontsize=8.3, fontweight="bold", color=C_DARK)
    for rect, v in zip(b2, ref_ex):
        ax1.text(rect.get_x() + rect.get_width() / 2, v + 0.9, f"{v:.1f}%", ha="center", va="bottom", fontsize=7.8, color="#335577")

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.set_ylabel("Both Sides of Pair Correct (%)")
    ax1.set_ylim(0, 86)
    ax1.set_title("A. Step 1 Blind Audit (32 Disjoint Tools, 256 Pairs = 512 Items)")
    ax1.legend(loc="upper left", frameon=True, facecolor="white", framealpha=0.92)

    # Panel B: Over-Addition Rate (Side A bare) vs Omission Rate (Side B flagged) on 128 Add-vs-Omit pairs
    oa = [s1[m]["add_vs_omit_decomposition"]["side_a_overaddition_rate_pct"] for m in models]
    om = [s1[m]["add_vs_omit_decomposition"]["side_b_omission_rate_pct"] for m in models]
    r1 = ax2.bar(x - w / 2, oa, w, label="Over-Addition Rate on Bare Side A (↓ better)", color=C_RED, edgecolor="white", zorder=3)
    r2 = ax2.bar(x + w / 2, om, w, label="Omission Rate on Flagged Side B (↓ better)", color=C_ORANGE, edgecolor="white", zorder=3)

    for rect, v in zip(r1, oa):
        ax2.text(rect.get_x() + rect.get_width() / 2, v + 0.8, f"{v:.1f}%", ha="center", va="bottom", fontsize=8.2, fontweight="bold", color=C_RED)
    for rect, v in zip(r2, om):
        ax2.text(rect.get_x() + rect.get_width() / 2, v + 0.8, f"{v:.1f}%", ha="center", va="bottom", fontsize=8.2, fontweight="bold", color="#996300")

    ax2.set_xticks(x)
    ax2.set_xticklabels(labels)
    ax2.set_ylabel("Error Rate on 128 Add-vs-Omit Pairs (%)")
    ax2.set_ylim(0, max(max(oa), max(om)) + 15)
    ax2.set_title("B. Flag Over-Addition vs. Omission Error Decomposition")
    ax2.legend(loc="upper right", frameon=True, facecolor="white", framealpha=0.92)

    fig.tight_layout(pad=1.6)
    out = FIG_DIR / "fig1_step1_audit_and_mechanism.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def plot_fig2(master: Dict[str, Any]) -> Path:
    s2 = master["step2_abcd_crossover"]
    real_by_sd = s2["real_32tools_256pairs_by_seed"]
    fict_panel = s2["fictional_8tools_48pairs_separate_panel"]
    fict_by_sd = fict_panel["by_seed"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.6, 5.4), dpi=300)
    seeds = ["3407", "3409", "3411"]
    seed_lbls = ["Seed 3407\n(Primary)", "Seed 3409\n(Primary)", "Seed 3411\n(Confirmation)"]
    conds = ["A", "B", "C", "D"]
    cond_names = {
        "A": "A: Same Tool + Same Rule",
        "B": "B: Same Tool + Diff Rule",
        "C": "C: Diff Tool + Same Rule",
        "D": "D: Diff Tool + Diff Rule",
    }
    cond_colors = {"A": C_GREEN, "B": C_BLUE, "C": C_ORANGE, "D": C_GRAY}

    x = np.arange(len(seeds))
    w = 0.18
    offsets = [-1.5 * w, -0.5 * w, 0.5 * w, 1.5 * w]

    rs_base = master["step1_formal_32tools"]["models"]["RedSage-Ins"]["pairs_behav_rate_pct"]
    ax1.axhline(rs_base, color=C_DARK, linestyle=":", linewidth=1.2, label=f"Pre-SFT RedSage-Ins ({rs_base:.1f}%)")

    max_y1 = rs_base
    for idx_c, c in enumerate(conds):
        vals = [real_by_sd[sd]["conditions_fixed_step60"][c]["pairs_behav_rate_pct"] for sd in seeds]
        max_y1 = max(max_y1, max(vals))
        bars = ax1.bar(x + offsets[idx_c], vals, w, label=cond_names[c], color=cond_colors[c], edgecolor="white", zorder=3)
        for rect, v in zip(bars, vals):
            ax1.text(rect.get_x() + rect.get_width() / 2, v + 0.8, f"{v:.1f}", ha="center", va="bottom", fontsize=7.6, fontweight="bold")

    # Annotate A-B and C-D contrasts above each seed group
    for i, sd in enumerate(seeds):
        ab = real_by_sd[sd]["primary_A_minus_B"]
        cd = real_by_sd[sd]["primary_C_minus_D"]
        txt = f"A−B: {ab['diff_pp']:+.1f} pp (p_H={ab['p_holm_2']:.3f})\nC−D: {cd['diff_pp']:+.1f} pp (p_H={cd['p_holm_2']:.3f})"
        ax1.text(x[i], max_y1 + 6.5, txt, ha="center", va="bottom", fontsize=7.6, bbox=dict(boxstyle="round,pad=0.25", facecolor="#F8F9FA", edgecolor="#CCCCCC"))

    ax1.set_xticks(x)
    ax1.set_xticklabels(seed_lbls)
    ax1.set_ylabel("Pair Behavioral Accuracy (%)")
    ax1.set_ylim(0, max_y1 + 22)
    ax1.set_title("A. Step 2 ABCD Crossover on RedSage-Ins (32 Real Tools, 256 Pairs)")
    ax1.legend(loc="lower right", fontsize=7.9, frameon=True, facecolor="white", framealpha=0.93)

    # Panel B: Separate 8-Tool Fictional Panel (96 items = 48 pairs/seed; swapped counter-prior flags -k/-m, -p/-z)
    pre_m1 = fict_panel["pre_sft_RedSage_Ins_M1"]
    pre_bare_acc = 100.0 - pre_m1["add_vs_omit_decomposition"]["side_a_total_error_rate_pct"]
    pre_item_acc = pre_m1["items_behav_rate_pct"]
    pre_pair_acc = pre_m1["pairs_behav_rate_pct"]

    f_groups = ["Pre-SFT\nRedSage-Ins", "Cond B (s3407)\nDiff Rule", "Cond A (s3407)\nTarget Rule", "Cond A (s3409)\nTarget Rule", "Cond A (s3411)\nTarget Rule"]
    f_specs = [
        (pre_bare_acc, pre_item_acc, pre_pair_acc),
        (
            100.0 - fict_by_sd["3407"]["conditions_fixed_step60"]["B"]["add_vs_omit_decomposition"]["side_a_total_error_rate_pct"],
            fict_by_sd["3407"]["conditions_fixed_step60"]["B"]["items_behav_rate_pct"],
            fict_by_sd["3407"]["conditions_fixed_step60"]["B"]["pairs_behav_rate_pct"],
        ),
        (
            100.0 - fict_by_sd["3407"]["conditions_fixed_step60"]["A"]["add_vs_omit_decomposition"]["side_a_total_error_rate_pct"],
            fict_by_sd["3407"]["conditions_fixed_step60"]["A"]["items_behav_rate_pct"],
            fict_by_sd["3407"]["conditions_fixed_step60"]["A"]["pairs_behav_rate_pct"],
        ),
        (
            100.0 - fict_by_sd["3409"]["conditions_fixed_step60"]["A"]["add_vs_omit_decomposition"]["side_a_total_error_rate_pct"],
            fict_by_sd["3409"]["conditions_fixed_step60"]["A"]["items_behav_rate_pct"],
            fict_by_sd["3409"]["conditions_fixed_step60"]["A"]["pairs_behav_rate_pct"],
        ),
        (
            100.0 - fict_by_sd["3411"]["conditions_fixed_step60"]["A"]["add_vs_omit_decomposition"]["side_a_total_error_rate_pct"],
            fict_by_sd["3411"]["conditions_fixed_step60"]["A"]["items_behav_rate_pct"],
            fict_by_sd["3411"]["conditions_fixed_step60"]["A"]["pairs_behav_rate_pct"],
        ),
    ]
    xf = np.arange(len(f_groups))
    wf = 0.25
    v_bare = [t[0] for t in f_specs]
    v_item = [t[1] for t in f_specs]
    v_pair = [t[2] for t in f_specs]

    bb1 = ax2.bar(xf - wf, v_bare, wf, label="Bare Side-A Accuracy (24 items)", color=C_SKY, edgecolor="white", zorder=3)
    bb2 = ax2.bar(xf, v_item, wf, label="Overall Item Accuracy (96 items)", color=C_BLUE, edgecolor="white", zorder=3)
    bb3 = ax2.bar(xf + wf, v_pair, wf, label="Pair Both-Correct (requires arbitrary -k/-m/-p/-z)", color=C_RED, edgecolor="white", zorder=3)

    for bars in (bb1, bb2, bb3):
        for rect in bars:
            v = rect.get_height()
            ax2.text(rect.get_x() + rect.get_width() / 2, v + 1.0, f"{v:.1f}%", ha="center", va="bottom", fontsize=7.2, fontweight="bold")

    ax2.text(
        2.55, 111.0,
        "12 LoRA exposures eliminate bare over-addition (75%→100%)\nbut do NOT overwrite POSIX priors (-d/-i/-r) with arbitrary -k/-m (0%)",
        ha="center", va="center", fontsize=7.5,
        bbox=dict(boxstyle="round,pad=0.28", facecolor="#FFF8EE", edgecolor="#E69F00"),
    )
    ax2.set_xticks(xf)
    ax2.set_xticklabels(f_groups, fontsize=8.3)
    ax2.set_ylabel("Behavioral Accuracy (%)")
    ax2.set_ylim(0, 142)
    ax2.set_title("B. Fictional Local Tools (8 Tools; Counter-Prior Swapped Flags)")
    ax2.legend(loc="upper left", fontsize=7.6, frameon=True, facecolor="white", framealpha=0.93)

    fig.tight_layout(pad=1.6)
    out = FIG_DIR / "fig2_step2_abcd_crossover_and_fictional.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def plot_fig3(master: Dict[str, Any]) -> Path:
    s3 = master["step3_extensions"]
    e3a = s3["exp3a_context_regimes_by_seed"]
    e3b = s3["exp3b_backbone_interaction_by_seed"]
    s2_real = master["step2_abcd_crossover"]["real_32tools_256pairs_by_seed"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.6, 5.3), dpi=300)

    # Panel A: Repeat vs RelevantDocs vs IrrelDocs (Bare vs +doc evaluation, seeds 3407 & 3409)
    groups = ["Repeat\n(s3407)", "RelDocs\n(s3407)", "IrrelDocs\n(s3407)", "Repeat\n(s3409)", "RelDocs\n(s3409)", "IrrelDocs\n(s3409)"]
    keys = [("3407", "Repeat"), ("3407", "RelevantDocs"), ("3407", "IrrelDocs"), ("3409", "Repeat"), ("3409", "RelevantDocs"), ("3409", "IrrelDocs")]
    bare_vals = [e3a[sd]["arms"][arm]["bare_all_256pairs_pct"] for sd, arm in keys]
    doc_vals = [e3a[sd]["arms"][arm]["plus_doc_all_256pairs_pct"] for sd, arm in keys]

    x1 = np.arange(len(groups))
    w1 = 0.35
    b_bare = ax1.bar(x1 - w1 / 2, bare_vals, w1, label="Bare Evaluation (No Docs at Test)", color=C_BLUE, edgecolor="white", zorder=3)
    b_doc = ax1.bar(x1 + w1 / 2, doc_vals, w1, label="+Doc Evaluation (Neutral Flag Card at Test)", color=C_GREEN, edgecolor="white", zorder=3)

    for rect, v in zip(b_bare, bare_vals):
        ax1.text(rect.get_x() + rect.get_width() / 2, v + 0.8, f"{v:.1f}", ha="center", va="bottom", fontsize=7.6, fontweight="bold")
    for rect, v in zip(b_doc, doc_vals):
        ax1.text(rect.get_x() + rect.get_width() / 2, v + 0.8, f"{v:.1f}", ha="center", va="bottom", fontsize=7.6, fontweight="bold", color="#006B4E")

    ax1.axvline(2.5, color="#BBBBBB", linestyle="--", linewidth=1.0)
    ax1.set_xticks(x1)
    ax1.set_xticklabels(groups)
    ax1.set_ylabel("Pair Behavioral Accuracy on 256 Real Pairs (%)")
    ax1.set_ylim(0, 108)
    ax1.set_title("A. Step 3A Context Regimes: Bare vs. +Doc Test Performance")
    ax1.legend(loc="upper left", frameon=True, facecolor="white", framealpha=0.92)

    # Panel B: Backbone Interaction (`RedSage-Ins` vs `Qwen3-8B` across Pre-SFT, B, and A)
    bk_groups = ["RedSage-Ins\n(s3407)", "Qwen3-8B\n(s3407)", "RedSage-Ins\n(s3409)", "Qwen3-8B\n(s3409)"]
    pre_vals = [
        master["step1_formal_32tools"]["models"]["RedSage-Ins"]["pairs_behav_rate_pct"],
        master["step1_formal_32tools"]["models"]["Base"]["pairs_behav_rate_pct"],
        master["step1_formal_32tools"]["models"]["RedSage-Ins"]["pairs_behav_rate_pct"],
        master["step1_formal_32tools"]["models"]["Base"]["pairs_behav_rate_pct"],
    ]
    b_vals = [
        s2_real["3407"]["conditions_fixed_step60"]["B"]["pairs_behav_rate_pct"],
        e3b["3407"]["Qwen3_8B_conditions_fixed_step60"]["B"]["pairs_behav_rate_pct"],
        s2_real["3409"]["conditions_fixed_step60"]["B"]["pairs_behav_rate_pct"],
        e3b["3409"]["Qwen3_8B_conditions_fixed_step60"]["B"]["pairs_behav_rate_pct"],
    ]
    a_vals = [
        s2_real["3407"]["conditions_fixed_step60"]["A"]["pairs_behav_rate_pct"],
        e3b["3407"]["Qwen3_8B_conditions_fixed_step60"]["A"]["pairs_behav_rate_pct"],
        s2_real["3409"]["conditions_fixed_step60"]["A"]["pairs_behav_rate_pct"],
        e3b["3409"]["Qwen3_8B_conditions_fixed_step60"]["A"]["pairs_behav_rate_pct"],
    ]

    x2 = np.arange(len(bk_groups))
    w2 = 0.25
    r_pre = ax2.bar(x2 - w2, pre_vals, w2, label="Pre-SFT Base", color=C_GRAY, edgecolor="white", zorder=3)
    r_b = ax2.bar(x2, b_vals, w2, label="Condition B (Same Tool, Orthogonal Rule)", color=C_BLUE, edgecolor="white", zorder=3)
    r_a = ax2.bar(x2 + w2, a_vals, w2, label="Condition A (Same Tool, Target Rule)", color=C_PURPLE, edgecolor="white", zorder=3)

    for bars in (r_pre, r_b, r_a):
        for rect in bars:
            v = rect.get_height()
            ax2.text(rect.get_x() + rect.get_width() / 2, v + 0.8, f"{v:.1f}", ha="center", va="bottom", fontsize=7.6, fontweight="bold")

    for idx_sd, sd in enumerate(("3407", "3409")):
        did = e3b[sd]["Backbone_DiD_AB_RedSage_minus_Qwen"]
        cx = 0.5 + idx_sd * 2.0
        ax2.text(cx, max(a_vals) + 6.5, f"Seed {sd} DiD (A−B)_RS − (A−B)_Qwen:\n{did['mean_pp']:+.1f} pp [{did['ci95_pp'][0]:+.1f}, {did['ci95_pp'][1]:+.1f}]", ha="center", va="bottom", fontsize=7.8, bbox=dict(boxstyle="round,pad=0.25", facecolor="#F8F9FA", edgecolor="#CCCCCC"))

    ax2.axvline(1.5, color="#BBBBBB", linestyle="--", linewidth=1.0)
    ax2.set_xticks(x2)
    ax2.set_xticklabels(bk_groups)
    ax2.set_ylabel("Pair Behavioral Accuracy (%)")
    ax2.set_ylim(0, max(a_vals) + 20)
    ax2.set_title("B. Step 3B Backbone Interaction: RedSage-Ins vs. Qwen3-8B")
    ax2.legend(loc="lower right", fontsize=8.0, frameon=True, facecolor="white", framealpha=0.92)

    fig.tight_layout(pad=1.6)
    out = FIG_DIR / "fig3_step3_docs_and_backbone_interaction.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    setup_style()
    master = json.loads((STUDY_DIR / "flag_control_abcd_results.json").read_text(encoding="utf-8"))
    f1 = plot_fig1(master)
    print(f"Saved {f1}")
    if master.get("step2_abcd_crossover"):
        f2 = plot_fig2(master)
        print(f"Saved {f2}")
    if master.get("step3_extensions"):
        f3 = plot_fig3(master)
        print(f"Saved {f3}")


if __name__ == "__main__":
    main()
