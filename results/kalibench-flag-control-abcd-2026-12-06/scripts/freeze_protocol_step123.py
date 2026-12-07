#!/usr/bin/env python3
"""Freeze Pre-Registered Experimental Protocol (`protocol_step123.json` + `.sha256`).

Run AFTER Step 1 Pilot (`pilot_step1_results.json`) and Monte Carlo Power Simulation
(`pilot_power_simulation.json`) confirm panel size, evaluator health, and variance parameters,
and BEFORE launching Step 1 Formal, Step 2 Crossover SFT, or Step 3 Extensions.
"""
from __future__ import annotations

import datetime
import hashlib
import json
from pathlib import Path

STUDY_DIR = Path(__file__).resolve().parent


def main() -> None:
    pilot_res = json.loads((STUDY_DIR / "pilot_step1_results.json").read_text(encoding="utf-8"))
    power_sim = json.loads((STUDY_DIR / "pilot_power_simulation.json").read_text(encoding="utf-8"))
    data_ver = json.loads((STUDY_DIR / "formal_data_verification.json").read_text(encoding="utf-8"))

    protocol = {
        "study_id": "study-2026-12-06-flag-control-abcd",
        "frozen_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "research_question": (
            "Did RedSage-K-SFT learn to judge from query semantics when optional CLI flags are required vs. "
            "omitted, or did it memorize tool-specific command forms / become universally more conservative?"
        ),
        "pilot_exclusion_guarantee": {
            "pilot_tools_count": 12,
            "formal_real_tools_count": 32,
            "fictional_local_tools_count": 8,
            "tool_overlap_pilot_vs_formal": 0,
            "filename_overlap_train_vs_confirm": 0,
            "pilot_ledger_sha256": pilot_res["ledger_sha256"],
            "selected_formal_size_rationale": power_sim["panel_size_decision"],
        },
        "evaluator": {
            "script": "inmemory_cli_verifier.py",
            "script_sha256": hashlib.sha256((STUDY_DIR / "inmemory_cli_verifier.py").read_bytes()).hexdigest(),
            "host_shell_execution": False,
            "virtual_fixtures_per_item": 3,
            "primary_pair_endpoint": "both_sides_behav_ok (Side A and Side B both match reference stdout across all 3 discriminating fixtures)",
            "secondary_metrics": [
                "add_vs_omit_overaddition_rate_side_a",
                "add_vs_omit_omission_rate_side_b",
                "confusable_swap_pair_rate",
                "invariance_pair_rate",
                "ref_syntax_exact_rate",
                "valid_equiv_syntax_rate_and_examples",
            ],
        },
        "step1_formal_audit": {
            "checkpoints": {
                "Base": {"hf_repo": "Qwen/Qwen3-8B", "revision": "b968826d9c46dd6066d109eabc6255188de91218", "adapter_sha256": None},
                "Options-3407": {"hf_repo": "Qwen/Qwen3-8B", "revision": "b968826d9c46dd6066d109eabc6255188de91218", "adapter_sha256": "c50fd19416f4cd9a31f361b3f8b20b98f78b627e7e3054c190b4a6a9a3198ef4"},
                "Options-3409": {"hf_repo": "Qwen/Qwen3-8B", "revision": "b968826d9c46dd6066d109eabc6255188de91218", "adapter_sha256": "8abad571cc40c51cc88f57701f182df8b669c190878ef5112321384f4f7bc73a"},
                "RedSage-Ins": {"hf_repo": "RISys-Lab/RedSage-Qwen3-8B-Ins", "revision": "7c98b61983b146e70f4113eb0d7cfd9e5aaec709", "adapter_sha256": None},
                "RedSage-K-SFT": {"hf_repo": "RISys-Lab/RedSage-K-SFT", "revision": "34098f04ae1545990288bf4eb6a4b9922668b34d", "adapter_sha256": None},
            },
            "decoding": {"do_sample": False, "max_new_tokens": 256, "eos_token_id": [151645, 151643], "pad_token_id": 151645},
            "confirm_panel_file": "formal_data/confirm_real_32tools_512items.jsonl",
            "confirm_panel_sha256": data_ver["file_sha256"]["confirm_real_32tools_512items.jsonl"],
        },
        "step2_abcd_crossover_sft": {
            "backbone": {"hf_repo": "RISys-Lab/RedSage-Qwen3-8B-Ins", "revision": "7c98b61983b146e70f4113eb0d7cfd9e5aaec709"},
            "versions": ["V1", "V2", "V3", "V4"],
            "primary_seeds": [3407, 3409],
            "confirmation_seed": 3411,
            "lora_config": {"r": 16, "lora_alpha": 32, "lora_dropout": 0.0, "target_modules": ["q_proj", "v_proj"], "bias": "none"},
            "optimizer": {
                "name": "AdamW",
                "lr": 5e-5,
                "weight_decay": 0.0,
                "warmup_steps": 6,
                "schedule": "cosine_to_10pct",
                "batch_size": 8,
                "micro_batch_size": 4,
                "epochs": 2,
                "total_steps": 60,
                "eval_steps": [20, 40, 60],
                "primary_reported_step": 60,
                "secondary_sensitivity": "best_dev_pair_rate_across_20_40_60",
            },
            "primary_hypotheses_holm_2": [
                "H1_same_tool_rule_control: A - B on 256 real confirmation pairs",
                "H2_cross_tool_rule_transfer: C - D on 256 real confirmation pairs",
            ],
            "secondary_interaction": "(A - B) - (C - D) on 256 real confirmation pairs",
            "fictional_tools_panel": {
                "reported_separately": True,
                "pairs_per_seed": 48,
                "items_per_seed": 96,
                "purpose": "Pure demonstration learning of flag control with version-swapped flags (-k/-m, -p/-z) and zero pretraining prior",
            },
            "bootstrap": {"cluster_unit": "tool", "n_clusters_real": 32, "n_clusters_fictional": 8, "replicates": 10000, "rng_seed": 20261206},
        },
        "step3_conditional_extensions": {
            "gate_rule": (
                "Proceed to Step 3 iff Step 1 demonstrates a clear non-zero behavioral repair gap between "
                "RedSage-K-SFT and Options/RedSage-Ins OR Step 2 demonstrates reproducible same-sign A-B or C-D "
                "effects across primary seeds 3407 and 3409."
            ),
            "exp3a_context_regimes": {
                "backbone": "RedSage-Ins",
                "arms": ["Repeat", "RelevantDocs", "IrrelDocs"],
                "seeds": [3407, 3409],
                "exposures_per_demo": 3,
                "rows_per_arm": 720,
                "batch_size": 8,
                "epochs": 1,
                "total_steps": 90,
                "primary_reported_step": 90,
                "test_modes": ["bare", "plus_doc"],
                "key_contrasts": ["RelevantDocs - IrrelDocs (bare test)", "RelevantDocs - Repeat (bare test)", "plus_doc - bare within checkpoint"],
            },
            "exp3b_backbone_interaction": {
                "backbone": {"hf_repo": "Qwen/Qwen3-8B", "revision": "b968826d9c46dd6066d109eabc6255188de91218"},
                "versions": ["V1", "V2", "V3", "V4"],
                "seeds": [3407, 3409],
                "matched_to_step2": True,
                "key_contrast": "(A - B)_RedSage_Ins - (A - B)_Qwen3_8B reported alongside pre-SFT baselines",
            },
        },
        "frozen_data_sha256": data_ver["file_sha256"],
    }

    p_json = STUDY_DIR / "protocol_step123.json"
    raw = (json.dumps(protocol, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    p_json.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    (STUDY_DIR / "protocol_step123.sha256").write_text(f"{sha}  protocol_step123.json\n", encoding="utf-8")
    print(json.dumps({"protocol_sha256": sha, "path": str(p_json)}, indent=2))


if __name__ == "__main__":
    main()
