#!/usr/bin/env python3
"""Monte Carlo Tool-Clustered Power & Precision Simulation Calibrated on Step 1 Pilot.

Reads `pilot_step1_item_ledger.jsonl` (12 disjoint tools x 4 pairs = 48 pairs = 96 items),
estimates:
1. Baseline pair-level ("both sides behaviorally correct") rate and per-tool empirical dispersion
   (intraclass correlation ICC across tools).
2. Empirical paired discordance rate `d = P(Y_1 != Y_0)` between pre- and post-SFT models
   (`RedSage-Ins` vs `RedSage-K-SFT`, and `Base` vs `Options-3407/3409`).
3. Simulates paired crossover contrasts (`A - B` and `C - D`, including 2-comparison Holm step-down)
   under tool-clustered resampling across candidate tool counts `K in {24, 32, 40, 48}` (each with
   `8` pairs per tool: `4` add_vs_omit + `2` confusable_swap + `2` invariance) to check:
   - Expected 95% cluster-bootstrap half-width (precision),
   - Power for a `5.0 pp` paired effect and an `8.0 pp` paired effect,
   - Recommended formal confirmation panel size before freezing Step 1–3 data.
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import Any, Dict, List

STUDY_DIR = Path(__file__).resolve().parent
LEDGER_PATH = STUDY_DIR / "pilot_step1_item_ledger.jsonl"
OUT_JSON = STUDY_DIR / "pilot_power_simulation.json"


def estimate_pilot_parameters(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_pair: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        by_pair.setdefault(r["pair_id"], {})[r["side"]] = r

    tools = sorted({r["tool"] for r in rows})
    arms = ["Base", "Options-3407", "Options-3409", "RedSage-Ins", "RedSage-K-SFT"]

    pair_outcomes: Dict[str, Dict[str, int]] = {a: {} for a in arms}
    pair_tool: Dict[str, str] = {}
    for pid, sides in by_pair.items():
        pair_tool[pid] = sides["a"]["tool"]
        for a in arms:
            ok = int(sides["a"]["models"][a]["behav_ok"] == 1 and sides["b"]["models"][a]["behav_ok"] == 1)
            pair_outcomes[a][pid] = ok

    # Estimate tool-level variance & ANOVA ICC on RedSage-Ins and RedSage-K-SFT
    def calc_icc(y_map: Dict[str, int]) -> Dict[str, float]:
        k_tools = len(tools)
        m_per = len(by_pair) / k_tools
        grand = sum(y_map.values()) / len(y_map)
        tool_means = []
        ssw = 0.0
        for t in tools:
            vals = [v for pid, v in y_map.items() if pair_tool[pid] == t]
            tm = sum(vals) / len(vals)
            tool_means.append(tm)
            ssw += sum((v - tm) ** 2 for v in vals)
        ssb = sum(m_per * ((tm - grand) ** 2) for tm in tool_means)
        msb = ssb / (k_tools - 1)
        msw = ssw / (len(y_map) - k_tools)
        denom = msb + (m_per - 1.0) * msw
        icc = max(0.0, (msb - msw) / denom) if denom > 1e-12 else 0.0
        return {"mean": round(grand, 4), "icc": round(icc, 4), "tool_sd": round(math.sqrt(ssb / (m_per * (k_tools - 1))), 4)}

    # Paired discordance rate and tool-level diff SD
    def calc_paired_diff_stats(a1: str, a0: str) -> Dict[str, float]:
        diffs_by_tool = []
        disc = 0
        gains = 0
        losses = 0
        for t in tools:
            pids = [pid for pid, tl in pair_tool.items() if tl == t]
            d_vals = []
            for pid in pids:
                d = pair_outcomes[a1][pid] - pair_outcomes[a0][pid]
                d_vals.append(d)
                if d != 0:
                    disc += 1
                if d > 0:
                    gains += 1
                elif d < 0:
                    losses += 1
            diffs_by_tool.append(sum(d_vals) / len(d_vals))
        mean_d = sum(diffs_by_tool) / len(diffs_by_tool)
        var_t = sum((x - mean_d) ** 2 for x in diffs_by_tool) / (len(diffs_by_tool) - 1)
        return {
            "mean_diff": round(mean_d, 4),
            "gains": gains,
            "losses": losses,
            "discordant_pairs": disc,
            "discordant_rate": round(disc / len(by_pair), 4),
            "tool_mean_diff_sd": round(math.sqrt(var_t), 4),
        }

    return {
        "pilot_tools": len(tools),
        "pilot_pairs": len(by_pair),
        "icc_RedSage_Ins": calc_icc(pair_outcomes["RedSage-Ins"]),
        "icc_RedSage_K_SFT": calc_icc(pair_outcomes["RedSage-K-SFT"]),
        "paired_RedSage_K_minus_Ins": calc_paired_diff_stats("RedSage-K-SFT", "RedSage-Ins"),
        "paired_Opt3407_minus_Base": calc_paired_diff_stats("Options-3407", "Base"),
        "paired_Opt3409_minus_Base": calc_paired_diff_stats("Options-3409", "Base"),
        "paired_RedSage_K_minus_Opt3407": calc_paired_diff_stats("RedSage-K-SFT", "Options-3407"),
    }


def run_monte_carlo_grid(emp: Dict[str, Any]) -> Dict[str, Any]:
    """Simulate within-item paired crossover contrasts under tool-clustered random effects."""
    rng = random.Random(20261206)
    # Calibrate paired discordance from within-backbone LoRA pilot (`0.0625`) up to conservative `0.14` for controlled ABCD SFT
    emp_within_disc = 0.5 * (emp["paired_Opt3407_minus_Base"]["discordant_rate"] + emp["paired_Opt3409_minus_Base"]["discordant_rate"])
    disc_base = max(0.12, min(0.20, emp_within_disc * 2.0))
    tool_het_sd = 0.035  # 3.5 pp between-tool treatment heterogeneity SD

    pairs_per_tool = 8
    n_mc = 2500
    n_boot = 600
    grid_out: Dict[str, Any] = {}

    for k_tools in (24, 32, 40, 48):
        out_deltas: Dict[str, Any] = {}
        for true_delta in (0.05, 0.08):
            reject_single = 0
            reject_holm2 = 0
            half_widths: List[float] = []

            for _ in range(n_mc):
                # Simulate two primary contrasts (A-B and C-D) across k_tools x 8 pairs
                tool_means_1: List[float] = []
                tool_means_2: List[float] = []
                for _t in range(k_tools):
                    # Draw tool-specific true contrast around `true_delta`
                    delta_t1 = max(-0.45, min(0.45, rng.gauss(true_delta, tool_het_sd)))
                    delta_t2 = max(-0.45, min(0.45, rng.gauss(true_delta, tool_het_sd)))
                    p10_1 = max(0.005, min(0.95, 0.5 * (disc_base + abs(delta_t1)) + 0.5 * delta_t1))
                    p01_1 = max(0.005, min(0.95, p10_1 - delta_t1))
                    p10_2 = max(0.005, min(0.95, 0.5 * (disc_base + abs(delta_t2)) + 0.5 * delta_t2))
                    p01_2 = max(0.005, min(0.95, p10_2 - delta_t2))

                    s1 = 0
                    s2 = 0
                    for _p in range(pairs_per_tool):
                        u1 = rng.random()
                        s1 += 1 if u1 < p10_1 else (-1 if u1 < p10_1 + p01_1 else 0)
                        u2 = rng.random()
                        s2 += 1 if u2 < p10_2 else (-1 if u2 < p10_2 + p01_2 else 0)
                    tool_means_1.append(s1 / pairs_per_tool)
                    tool_means_2.append(s2 / pairs_per_tool)

                # Tool-clustered bootstrap (600 resamples) for 95% CI & two-sided p-value
                b1 = []
                b2 = []
                for _b in range(n_boot):
                    idxs = [rng.randrange(k_tools) for _ in range(k_tools)]
                    b1.append(sum(tool_means_1[j] for j in idxs) / k_tools)
                    b2.append(sum(tool_means_2[j] for j in idxs) / k_tools)
                b1.sort()
                b2.sort()
                lo1, hi1 = b1[int(0.025 * n_boot)], b1[int(0.975 * n_boot)]
                half_widths.append(0.5 * (hi1 - lo1))
                if lo1 > 0.0 or hi1 < 0.0:
                    reject_single += 1

                # Two-sided bootstrap p-value for Holm(2)
                def boot_pval(boots: List[float]) -> float:
                    pos = sum(1 for x in boots if x <= 0.0) / len(boots)
                    neg = sum(1 for x in boots if x >= 0.0) / len(boots)
                    return min(1.0, 2.0 * min(pos, neg))

                p1 = boot_pval(b1)
                p2 = boot_pval(b2)
                p_min = min(p1, p2)
                if p_min < 0.025:
                    reject_holm2 += 1

            out_deltas[f"delta_{int(round(true_delta*100))}pp"] = {
                "power_single_95ci": round(reject_single / n_mc, 4),
                "power_holm2_at_least_one": round(reject_holm2 / n_mc, 4),
                "median_95ci_halfwidth_pp": round(100.0 * sorted(half_widths)[len(half_widths) // 2], 2),
                "mean_95ci_halfwidth_pp": round(100.0 * (sum(half_widths) / len(half_widths)), 2),
            }
        grid_out[f"tools_{k_tools}_pairs_{k_tools * pairs_per_tool}_items_{k_tools * pairs_per_tool * 2}"] = out_deltas

    return {
        "assumed_paired_discordance_rate": round(disc_base, 4),
        "assumed_between_tool_effect_sd": tool_het_sd,
        "pairs_per_tool": pairs_per_tool,
        "mc_trials": n_mc,
        "bootstrap_replicates_per_trial": n_boot,
        "grid": grid_out,
    }


def main() -> None:
    rows = [json.loads(ln) for ln in LEDGER_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
    emp = estimate_pilot_parameters(rows)
    sim = run_monte_carlo_grid(emp)
    res32_5 = sim["grid"]["tools_32_pairs_256_items_512"]["delta_5pp"]
    res32_8 = sim["grid"]["tools_32_pairs_256_items_512"]["delta_8pp"]
    decision = {
        "pilot_empirical": emp,
        "power_simulation": sim,
        "panel_size_decision": {
            "selected_formal_tools": 32,
            "selected_formal_pairs": 256,
            "selected_formal_items": 512,
            "rationale": (
                f"With 32 independent offline tools x 8 pairs = 256 pairs (512 items), median 95% cluster-bootstrap "
                f"half-width is +/-{res32_5['median_95ci_halfwidth_pp']} pp (power={res32_5['power_single_95ci']} single, "
                f"{res32_5['power_holm2_at_least_one']} Holm-2 at 5 pp; and {res32_8['power_single_95ci']} single / "
                f"{res32_8['power_holm2_at_least_one']} Holm-2 at 8 pp). Any contrast whose 95% CI spans both 0 and 5 pp "
                f"is pre-registered to be reported as indistinguishable ('当前数据无法区分')."
            ),
        },
    }
    OUT_JSON.write_text(json.dumps(decision, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(decision, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
