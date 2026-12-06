#!/usr/bin/env python3
"""Render publication-grade Figure C (Stage C 2x2 + IrrelDocs Confirmation & CheckList Results)."""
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


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    res = json.loads((STUDY_DIR / "stage-c-2x2-results.json").read_text())
    pa = res["primary_dev_selected_analysis"]
    ms = pa["model_summaries"]
    s3407 = pa["by_seed"]["3407"]
    s3409 = pa["by_seed"]["3409"]

    n_conf = ms["Qwen3-8B-Base"]["confirm_no_docs"]["denominator"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.6, 6.2), dpi=220, gridspec_kw={"width_ratios": [1.08, 1.15]})

    # --- Panel C1: Confirmation (no-docs) & CheckList (120 pairs both-correct) across 2x2 + IrrelDocs ---
    cond_rows = [
        ("Qwen3-8B Base", "Qwen3-8B-Base", None, "#64748B"),
        ("Q-Repeat (s3407 / s3409)", "Qwen3-8B-Repeat-s3407", "Qwen3-8B-Repeat-s3409", "#3B82F6"),
        ("Q-IrrelDocs (s3407 / s3409)", "Qwen3-8B-IrrelDocs-s3407", "Qwen3-8B-IrrelDocs-s3409", "#93C5FD"),
        ("Q-Docs (s3407 / s3409)", "Qwen3-8B-Docs-s3407", "Qwen3-8B-Docs-s3409", "#1D4ED8"),
        ("RedSage-Ins Base", "RedSage-Ins-Base", None, "#78716C"),
        ("R-Repeat (s3407 / s3409)", "RedSage-Ins-Repeat-s3407", "RedSage-Ins-Repeat-s3409", "#F97316"),
        ("R-IrrelDocs (s3407 / s3409)", "RedSage-Ins-IrrelDocs-s3407", "RedSage-Ins-IrrelDocs-s3409", "#FDBA74"),
        ("R-Docs (s3407 / s3409)", "RedSage-Ins-Docs-s3407", "RedSage-Ins-Docs-s3409", "#B91C1C"),
    ]

    y = np.arange(len(cond_rows))[::-1]
    h = 0.34

    for idx, (lbl, m1, m2, col) in enumerate(cond_rows):
        yi = y[idx]
        c1 = ms[m1]["confirm_no_docs"]["strict_accuracy_pct"]
        k1 = ms[m1]["checklist_no_docs_pairs"]["all_120_pairs_pct"]
        if m2 is None:
            ax1.barh(yi + h / 2, c1, height=h, color=col, alpha=0.92, zorder=3)
            ax1.barh(yi - h / 2, k1, height=h, color=col, alpha=0.52, hatch="//", edgecolor="#1E293B", linewidth=0.5, zorder=3)
            ax1.text(c1 + 0.8, yi + h / 2, f"Conf: {c1:.1f}%", va="center", ha="left", fontsize=7.8, fontweight="bold", color="#0F172A")
            ax1.text(k1 + 0.8, yi - h / 2, f"Pair: {k1:.1f}%", va="center", ha="left", fontsize=7.6, color="#334155")
        else:
            c2 = ms[m2]["confirm_no_docs"]["strict_accuracy_pct"]
            k2 = ms[m2]["checklist_no_docs_pairs"]["all_120_pairs_pct"]
            cm = 0.5 * (c1 + c2)
            km = 0.5 * (k1 + k2)
            ax1.barh(yi + h / 2, cm, height=h, color=col, alpha=0.92, zorder=3)
            ax1.barh(yi - h / 2, km, height=h, color=col, alpha=0.50, hatch="//", edgecolor="#1E293B", linewidth=0.5, zorder=3)
            # Plot individual seed markers (circle=3407, square=3409)
            ax1.plot([c1], [yi + h / 2], "o", color="#0F172A", markersize=4.2, zorder=5)
            ax1.plot([c2], [yi + h / 2], "s", color="#0F172A", markersize=4.0, zorder=5)
            ax1.plot([k1], [yi - h / 2], "o", color="#334155", markersize=3.8, zorder=5)
            ax1.plot([k2], [yi - h / 2], "s", color="#334155", markersize=3.6, zorder=5)
            ax1.text(max(c1, c2) + 0.9, yi + h / 2, f"{c1:.1f}/{c2:.1f}%", va="center", ha="left", fontsize=7.7, fontweight="bold", color="#0F172A")
            ax1.text(max(k1, k2) + 0.9, yi - h / 2, f"{k1:.1f}/{k2:.1f}%", va="center", ha="left", fontsize=7.4, color="#334155")

    ax1.axhline(3.5, color="#94A3B8", linestyle=":", linewidth=1.0)
    ax1.set_yticks(y)
    ax1.set_yticklabels([r[0] for r in cond_rows], fontsize=8.7)
    max_val = max(
        max(ms[m]["confirm_no_docs"]["strict_accuracy_pct"], ms[m]["checklist_no_docs_pairs"]["all_120_pairs_pct"])
        for m in ms
    )
    ax1.set_xlim(0, min(105.0, max_val + 20.0))
    ax1.set_xlabel(f"No-Docs Accuracy (%): Solid = Confirm (N={n_conf}), Hatched = CheckList Pairs (N=120)", fontsize=9.2, fontweight="bold")
    ax1.set_title("C1. Test-Time No-Docs Accuracy & Both-Correct Pair Rates", fontsize=10.6, fontweight="bold", pad=10)
    ax1.grid(axis="y", visible=False)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # --- Panel C2: Paired effects & Key DiD interaction (per seed + 10k event-clustered 95% CIs) ---
    def get_est(seed_obj: dict, endpoint_key: str, comp_key: str) -> tuple[float, float, float]:
        obj = seed_obj[endpoint_key][comp_key]
        d = obj["did_pp"] if "did_pp" in obj else obj["delta_pp"]
        lo, hi = obj["cluster_boot_95ci_pp"]
        return d, lo, hi

    forest_specs = [
        ("Confirm (No-Doc): Q-Docs minus Q-Repeat", "confirm_no_docs_PRIMARY", "Q_Docs_minus_Q_Repeat"),
        ("Confirm (No-Doc): Q-Docs minus Q-IrrelDocs", "confirm_no_docs_PRIMARY", "Q_Docs_minus_Q_IrrelDocs"),
        ("Confirm (No-Doc): R-Docs minus R-Repeat", "confirm_no_docs_PRIMARY", "R_Docs_minus_R_Repeat"),
        ("Confirm (No-Doc): R-Docs minus R-IrrelDocs", "confirm_no_docs_PRIMARY", "R_Docs_minus_R_IrrelDocs"),
        ("Confirm (+Doc RAG): Q-Docs minus Q-Repeat", "confirm_with_blind_docs_SECONDARY", "Q_Docs_minus_Q_Repeat"),
        ("Confirm (+Doc RAG): R-Docs minus R-Repeat", "confirm_with_blind_docs_SECONDARY", "R_Docs_minus_R_Repeat"),
        ("No-Doc DiD: (R-Docs - R-Rep) - (Q-Docs - Q-Rep)", "confirm_no_docs_PRIMARY", "DiD_Docs_vs_Repeat"),
        ("No-Doc DiD: (R-Docs - R-Irr) - (Q-Docs - Q-Irr)", "confirm_no_docs_PRIMARY", "DiD_Docs_vs_IrrelDocs"),
        ("CheckList-120 DiD: (R-Docs - R-Rep) - (Q-Docs - Q-Rep)", "checklist_all_120_pairs_no_docs", "DiD_Docs_vs_Repeat"),
    ]

    yf = np.arange(len(forest_specs))[::-1]
    off = 0.16
    ax2.axvline(0.0, color="#475569", linewidth=1.1, zorder=2)

    all_lo = []
    all_hi = []
    for idx, (lbl, ep_k, cp_k) in enumerate(forest_specs):
        yi = yf[idx]
        d7, lo7, hi7 = get_est(s3407, ep_k, cp_k)
        d9, lo9, hi9 = get_est(s3409, ep_k, cp_k)
        all_lo.extend([lo7, lo9])
        all_hi.extend([hi7, hi9])

        is_did = "DiD" in lbl
        is_rag = "+Doc RAG" in lbl
        c7 = "#B91C1C" if is_did else ("#047857" if is_rag else "#1D4ED8")
        c9 = "#EA580C" if is_did else ("#10B981" if is_rag else "#0EA5E9")

        ax2.errorbar(
            d7, yi + off, xerr=[[max(0.0, d7 - lo7)], [max(0.0, hi7 - d7)]],
            fmt="o", color=c7, ecolor=c7, elinewidth=1.7, capsize=3.2, markersize=5.2,
            label="Seed 3407 (No-Doc)" if idx == 0 else ("Seed 3407 (+Doc RAG)" if idx == 4 else ("Seed 3407 (DiD)" if idx == 6 else None)),
            zorder=4
        )
        ax2.errorbar(
            d9, yi - off, xerr=[[max(0.0, d9 - lo9)], [max(0.0, hi9 - d9)]],
            fmt="s", color=c9, ecolor=c9, elinewidth=1.7, capsize=3.2, markersize=4.8,
            label="Seed 3409 (No-Doc)" if idx == 0 else ("Seed 3409 (+Doc RAG)" if idx == 4 else ("Seed 3409 (DiD)" if idx == 6 else None)),
            zorder=4
        )
        ax2.text(hi7 + 0.6, yi + off, f"{d7:+.1f} [{lo7:+.1f}, {hi7:+.1f}]", va="center", ha="left", fontsize=7.4, color=c7)
        ax2.text(hi9 + 0.6, yi - off, f"{d9:+.1f} [{lo9:+.1f}, {hi9:+.1f}]", va="center", ha="left", fontsize=7.4, color=c9)

    ax2.axhline(4.5, color="#94A3B8", linestyle=":", linewidth=1.0)
    ax2.axhline(2.5, color="#94A3B8", linestyle=":", linewidth=1.0)
    ax2.set_yticks(yf)
    ax2.set_yticklabels([f[0] for f in forest_specs], fontsize=8.2)
    xmin = min(-20.0, min(all_lo) - 2.5)
    xmax = max(25.0, max(all_hi) + 16.5)
    ax2.set_xlim(xmin, xmax)
    ax2.set_xlabel("Paired Difference / DiD (pp, 95% Event-Clustered CI)", fontsize=9.2, fontweight="bold")
    ax2.set_title("C2. No-Doc Effects, +Doc RAG Gains & DiD (10k Bootstraps)", fontsize=10.1, fontweight="bold", pad=10)
    ax2.grid(axis="y", visible=False)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="lower left", frameon=True, facecolor="white", framealpha=0.95, fontsize=7.5)

    fig.suptitle(
        "Stage C Controlled 2x2 (+ IrrelDocs) SFT: Docs Induce No-Doc Crutch on Qwen3-8B, Unlock +Doc RAG Gains on Both",
        fontsize=11.4, fontweight="bold", y=0.98
    )
    fig.tight_layout(rect=[0.01, 0.01, 0.98, 0.93])
    out = FIG_DIR / "stage-c-2x2-confirmation-and-checklist.png"
    fig.savefig(out, dpi=220)
    plt.close(fig)
    print("Rendered:", out)


if __name__ == "__main__":
    main()
