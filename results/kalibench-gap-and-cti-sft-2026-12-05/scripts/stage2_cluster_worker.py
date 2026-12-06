#!/usr/bin/env python3
"""Self-contained GPU worker for Stage 2: 4 Mandatory Pre-Checks + A/B/C SFT + CTI-RCM & CTI-MCQ Evaluation."""
from __future__ import annotations

import base64
import csv
import datetime
import gzip
import hashlib
import io
import json
import math
import os
import random
import sys
import time
from importlib.metadata import version
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, "/input")
import torch
import torch.nn.functional as F
from peft import LoraConfig, get_peft_model
from safetensors.torch import load_file, save_file
from transformers import AutoModelForCausalLM, AutoTokenizer

import cti_scorer

RCM_INSTRUCTION = (
    "Analyze the following software vulnerability description and identify its single primary root-cause "
    "Common Weakness Enumeration (CWE) identifier. Reply with only the canonical CWE ID (for example, CWE-79), "
    "with no explanation.\n\nVulnerability Description:\n"
)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(ch)
    return h.hexdigest()


def atomic_json(path: Path, obj: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False))
    tmp.replace(path)


def emit_framed(obj: Any, tag: str = "STAGE2_CTI") -> None:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    gz = gzip.compress(raw, compresslevel=9)
    b64 = base64.b64encode(gz).decode("ascii")
    digest = sha256_bytes(gz)
    chunk_size = 48000
    parts = [b64[i : i + chunk_size] for i in range(0, len(b64), chunk_size)] or [""]
    print(f"{tag}_BEGIN {len(parts)} {digest} {len(raw)}", flush=True)
    for idx, part in enumerate(parts):
        print(f"{tag}_PART {idx} {part}", flush=True)
    print(f"{tag}_END {digest}", flush=True)


def unpack_b64_gz(b64_path: Path, expected_sha256: str) -> bytes:
    raw = gzip.decompress(base64.b64decode(b64_path.read_text().strip()))
    got = sha256_bytes(raw)
    assert got == expected_sha256, f"Checksum mismatch on {b64_path.name}: {got} != {expected_sha256}"
    return raw


def encode_sft_example(tok: Any, prompt_text: str, target_label: str, max_seq_len: int = 512) -> Dict[str, Any]:
    msgs = [{"role": "user", "content": prompt_text}]
    pfx = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    full = tok.apply_chat_template(
        msgs + [{"role": "assistant", "content": target_label}],
        tokenize=False,
        add_generation_prompt=False,
        enable_thinking=False,
    )
    assert isinstance(pfx, str) and isinstance(full, str) and full.startswith(pfx)
    p_ids = tok.encode(pfx, add_special_tokens=False)
    f_ids = tok.encode(full, add_special_tokens=False)
    assert f_ids[: len(p_ids)] == p_ids and len(f_ids) > len(p_ids)
    assert len(f_ids) <= max_seq_len, f"Sequence {len(f_ids)} exceeds max_seq_len={max_seq_len}"
    labels = [-100] * len(p_ids) + f_ids[len(p_ids) :]
    sup_count = len(f_ids) - len(p_ids)
    assert sup_count > 0
    return {
        "input_ids": f_ids,
        "labels": labels,
        "prompt_tokens": len(p_ids),
        "supervised_tokens": sup_count,
        "total_tokens": len(f_ids),
        "rendered_prefix": pfx,
    }


def make_lora(base_model: Any, seed: int, proto_opt: Dict[str, Any]) -> Any:
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    cfg = LoraConfig(
        task_type="CAUSAL_LM",
        r=int(proto_opt["lora_rank"]),
        lora_alpha=int(proto_opt["lora_alpha"]),
        lora_dropout=float(proto_opt["lora_dropout"]),
        target_modules=list(proto_opt["lora_target_modules"]),
        bias="none",
    )
    net = get_peft_model(base_model, cfg)
    for p in net.parameters():
        if p.requires_grad:
            p.data = p.data.float()
    return net


def save_lora_safetensors(net: Any, dst_path: Path) -> str:
    state = {n: p.detach().cpu().contiguous() for n, p in net.named_parameters() if p.requires_grad}
    tmp = dst_path.with_suffix(".tmp.safetensors")
    save_file(state, str(tmp))
    tmp.replace(dst_path)
    return sha256_file(dst_path)


def load_lora_safetensors(base_model: Any, src_path: Path, expected_sha: str, proto_opt: Dict[str, Any]) -> Any:
    assert sha256_file(src_path) == expected_sha, f"Adapter checksum mismatch: {src_path}"
    net = make_lora(base_model, 3407, proto_opt)
    params = {n: p for n, p in net.named_parameters() if p.requires_grad}
    saved = load_file(str(src_path))
    assert set(params.keys()) == set(saved.keys()), "Adapter key mismatch"
    with torch.no_grad():
        for n, p in params.items():
            p.copy_(saved[n].to(device=p.device, dtype=p.dtype))
    net.eval()
    return net


def backward_batch_ce_loss(net: Any, encoded_rows: List[Dict[str, Any]], pad_id: int, micro_bsz: int = 2) -> Tuple[float, int]:
    """Exact supervised-token-normalized CE backward pass using microbatches + active-token slicing (low VRAM)."""
    total_sup = sum(r["supervised_tokens"] for r in encoded_rows)
    assert total_sup > 0
    loss_weighted_sum = 0.0
    seen_sup = 0
    for start in range(0, len(encoded_rows), micro_bsz):
        sub = encoded_rows[start : start + micro_bsz]
        max_len = max(len(r["input_ids"]) for r in sub)
        bsz = len(sub)
        input_ids = torch.full((bsz, max_len), pad_id, dtype=torch.long, device="cuda")
        attn_mask = torch.zeros((bsz, max_len), dtype=torch.long, device="cuda")
        labels = torch.full((bsz, max_len), -100, dtype=torch.long, device="cuda")
        sub_sup = 0
        for i, r in enumerate(sub):
            L = len(r["input_ids"])
            input_ids[i, :L] = torch.tensor(r["input_ids"], dtype=torch.long, device="cuda")
            attn_mask[i, :L] = 1
            labels[i, :L] = torch.tensor(r["labels"], dtype=torch.long, device="cuda")
            sub_sup += r["supervised_tokens"]
        logits = net(input_ids=input_ids, attention_mask=attn_mask, use_cache=False).logits
        shift_logits = logits[:, :-1, :]
        shift_labels = labels[:, 1:]
        active_mask = shift_labels != -100
        valid_count = int(active_mask.sum().item())
        assert valid_count == sub_sup, f"Supervised token mismatch: {valid_count} != {sub_sup}"
        active_logits = shift_logits[active_mask].float()
        active_targets = shift_labels[active_mask]
        loss_sum = F.cross_entropy(active_logits, active_targets, reduction="sum")
        mb_loss = loss_sum / float(total_sup)
        assert torch.isfinite(mb_loss)
        mb_loss.backward()
        loss_weighted_sum += float(loss_sum.detach().item())
        seen_sup += valid_count
    assert seen_sup == total_sup
    return loss_weighted_sum / float(total_sup), total_sup


@torch.inference_mode()
def batched_generate(
    net: Any,
    tok: Any,
    prompts: List[str],
    max_new_tokens: int = 32,
    batch_size: int = 8,
    max_batch_tokens: int = 2048,
) -> Tuple[List[Dict[str, Any]], float]:
    """Length-sorted dynamic-token-budget deterministic generation (prevents OOM on long CVE outliers)."""
    net.eval()
    t0 = time.monotonic()
    rendered = [
        tok.apply_chat_template(
            [{"role": "user", "content": p}],
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        for p in prompts
    ]
    raw_ids = [tok.encode(r, add_special_tokens=False) for r in rendered]
    # Sort indices by input token length so long outlier prompts run in small/singleton batches
    order = sorted(range(len(prompts)), key=lambda idx: len(raw_ids[idx]))

    batches_idx: List[List[int]] = []
    cur: List[int] = []
    cur_max_len = 0
    for idx in order:
        L = len(raw_ids[idx])
        cand_max = max(cur_max_len, L)
        if cur and (len(cur) >= batch_size or (len(cur) + 1) * cand_max > max_batch_tokens):
            batches_idx.append(cur)
            cur = [idx]
            cur_max_len = L
        else:
            cur.append(idx)
            cur_max_len = cand_max
    if cur:
        batches_idx.append(cur)

    stop_ids = {tok.eos_token_id, tok.pad_token_id}
    results: List[Dict[str, Any] | None] = [None] * len(prompts)

    for b_indices in batches_idx:
        chunk = [rendered[i] for i in b_indices]
        enc = tok(chunk, return_tensors="pt", padding=True, add_special_tokens=False).to("cuda")
        in_len = enc["input_ids"].shape[1]
        gen = net.generate(
            input_ids=enc["input_ids"],
            attention_mask=enc["attention_mask"],
            max_new_tokens=max_new_tokens,
            do_sample=False,
            temperature=None,
            top_p=None,
            top_k=None,
            use_cache=True,
            pad_token_id=tok.pad_token_id,
            eos_token_id=[tok.eos_token_id, tok.pad_token_id],
        )
        for local_i, orig_idx in enumerate(b_indices):
            prompt_toks = int(enc["attention_mask"][local_i].sum().item())
            tail_ids = gen[local_i, in_len:].tolist()
            stop_positions = [pos for pos, tid in enumerate(tail_ids) if tid in stop_ids]
            if stop_positions:
                eos_pos = stop_positions[0]
                clean_tail = tail_ids[:eos_pos]
                truncated = False
                out_toks = eos_pos + 1
            else:
                clean_tail = tail_ids
                truncated = len(tail_ids) >= max_new_tokens
                out_toks = len(tail_ids)
            text = tok.decode(clean_tail, skip_special_tokens=True)
            results[orig_idx] = {
                "text": text,
                "input_tokens": prompt_toks,
                "output_tokens": out_toks,
                "truncated": truncated,
            }
        del enc, gen
    torch.cuda.empty_cache()
    return [r for r in results if r is not None], time.monotonic() - t0


def evaluate_rcm_split(net: Any, tok: Any, rows: List[Dict[str, Any]], max_new_tokens: int = 32, batch_size: int = 16) -> Dict[str, Any]:
    prompts = [r["prompt"] for r in rows]
    gens, wall_s = batched_generate(net, tok, prompts, max_new_tokens=max_new_tokens, batch_size=batch_size)
    items = []
    fmt_counts: Dict[str, int] = {}
    trunc_cnt = 0
    for idx, (r, g) in enumerate(zip(rows, gens)):
        sc = cti_scorer.score_rcm_item(g["text"], r["target"])
        fmt = sc["format"]
        fmt_counts[fmt] = fmt_counts.get(fmt, 0) + 1
        if g["truncated"]:
            trunc_cnt += 1
        items.append({
            "index": idx,
            "id": r["row_id"],
            "gt": sc["gt"],
            "pred": sc["pred"],
            "format": fmt,
            "correct": sc["correct"],
            "nb_last_match_correct": sc["nb_last_match_correct"],
            "truncated": g["truncated"],
            "input_tokens": g["input_tokens"],
            "output_tokens": g["output_tokens"],
            "raw_output": g["text"],
        })
    n = len(items)
    strict_ok = sum(x["correct"] for x in items)
    nb_ok = sum(x["nb_last_match_correct"] for x in items)
    summary: Dict[str, Any] = {
        "denominator": n,
        "strict_correct": strict_ok,
        "strict_accuracy_pct": round(100.0 * strict_ok / n, 4),
        "nb_last_match_correct": nb_ok,
        "nb_last_match_accuracy_pct": round(100.0 * nb_ok / n, 4),
        "truncated_count": trunc_cnt,
        "format_counts": fmt_counts,
        "total_input_tokens": sum(x["input_tokens"] for x in items),
        "total_output_tokens": sum(x["output_tokens"] for x in items),
        "wall_seconds": round(wall_s, 3),
        "gpu_hours": round(wall_s / 3600.0, 6),
    }
    if n == 1000:
        faith_items = [x for x in items if x["index"] not in cti_scorer.FAITH_RCM_DUPLICATE_INDICES]
        f_ok = sum(x["correct"] for x in faith_items)
        summary["faith_dedup_990_correct"] = f_ok
        summary["faith_dedup_990_accuracy_pct"] = round(100.0 * f_ok / len(faith_items), 4)
    return {"summary": summary, "items": items}


def evaluate_mcq_split(net: Any, tok: Any, rows: List[Dict[str, Any]], max_new_tokens: int = 32, batch_size: int = 16) -> Dict[str, Any]:
    prompts = [r["prompt"] for r in rows]
    gens, wall_s = batched_generate(net, tok, prompts, max_new_tokens=max_new_tokens, batch_size=batch_size)
    items = []
    fmt_counts: Dict[str, int] = {}
    trunc_cnt = 0
    for idx, (r, g) in enumerate(zip(rows, gens)):
        sc = cti_scorer.score_mcq_item(g["text"], r["target"])
        fmt = sc["format"]
        fmt_counts[fmt] = fmt_counts.get(fmt, 0) + 1
        if g["truncated"]:
            trunc_cnt += 1
        items.append({
            "index": idx,
            "id": r["row_id"],
            "gt": sc["gt"],
            "pred": sc["pred"],
            "format": fmt,
            "correct": sc["correct"],
            "truncated": g["truncated"],
            "input_tokens": g["input_tokens"],
            "output_tokens": g["output_tokens"],
            "raw_output": g["text"],
        })
    n = len(items)
    strict_ok = sum(x["correct"] for x in items)
    summary = {
        "denominator": n,
        "strict_correct": strict_ok,
        "strict_accuracy_pct": round(100.0 * strict_ok / n, 4),
        "truncated_count": trunc_cnt,
        "format_counts": fmt_counts,
        "total_input_tokens": sum(x["input_tokens"] for x in items),
        "total_output_tokens": sum(x["output_tokens"] for x in items),
        "wall_seconds": round(wall_s, 3),
        "gpu_hours": round(wall_s / 3600.0, 6),
    }
    return {"summary": summary, "items": items}


def main() -> None:
    job_t0 = time.monotonic()
    assert torch.cuda.is_available() and torch.cuda.device_count() == 1
    gpu_name = torch.cuda.get_device_name(0)
    total_vram = torch.cuda.get_device_properties(0).total_memory
    print(f"STAGE2_START gpu={gpu_name} vram_gib={total_vram / 1024**3:.2f}", flush=True)
    assert total_vram >= 20 * 1024**3, f"Insufficient GPU VRAM: {total_vram}"

    proto_bytes = Path("/input/protocol.json").read_bytes()
    expected_proto_sha = Path("/input/protocol.sha256").read_text().strip().split()[0]
    actual_proto_sha = sha256_bytes(proto_bytes)
    assert actual_proto_sha == expected_proto_sha, f"Protocol SHA mismatch: {actual_proto_sha} != {expected_proto_sha}"
    proto = json.loads(proto_bytes.decode("utf-8"))

    cache_root = Path("/cache/miw113-cti-stage2-1205-" + expected_proto_sha[:10])
    cache_root.mkdir(parents=True, exist_ok=True)

    # Unpack and verify all 5 data files against protocol.json
    fh = proto["frozen_file_hashes"]
    b_raw = unpack_b64_gz(Path("/input/train-arm-B.jsonl.gz.b64"), fh["train-arm-B.jsonl"])
    c_raw = unpack_b64_gz(Path("/input/train-arm-C.jsonl.gz.b64"), fh["train-arm-C.jsonl"])
    dev_raw = unpack_b64_gz(Path("/input/dev-eval.jsonl.gz.b64"), fh["dev-eval.jsonl"])
    rcm_raw = unpack_b64_gz(
        Path("/input/cti-rcm.tsv.gz.b64"),
        proto["evaluation_and_scoring"]["primary_benchmark"]["file_sha256"],
    )
    mcq_raw = unpack_b64_gz(
        Path("/input/cti-mcq.tsv.gz.b64"),
        proto["evaluation_and_scoring"]["transfer_benchmark"]["file_sha256"],
    )

    rows_B = [json.loads(line) for line in b_raw.decode("utf-8").splitlines() if line.strip()]
    rows_C = [json.loads(line) for line in c_raw.decode("utf-8").splitlines() if line.strip()]
    rows_dev = [json.loads(line) for line in dev_raw.decode("utf-8").splitlines() if line.strip()]
    assert len(rows_B) == 621 and len(rows_C) == 621 and len(rows_dev) == 53

    # Parse official CTI-RCM (1,000) and CTI-MCQ (2,500) strictly in memory for evaluation only
    rcm_eval_rows = []
    for idx, r in enumerate(csv.DictReader(io.StringIO(rcm_raw.decode("utf-8")), delimiter="\t")):
        rcm_eval_rows.append({
            "row_id": f"cti-rcm-{idx:04d}",
            "url": r["URL"],
            "prompt": RCM_INSTRUCTION + r["Description"].strip(),
            "target": r["GT"].strip().upper(),
        })
    mcq_eval_rows = []
    for idx, r in enumerate(csv.DictReader(io.StringIO(mcq_raw.decode("utf-8")), delimiter="\t")):
        mcq_eval_rows.append({
            "row_id": f"cti-mcq-{idx:04d}",
            "url": r["URL"],
            "prompt": r["Prompt"].strip(),
            "target": r["GT"].strip().upper(),
        })
    assert len(rcm_eval_rows) == 1000 and len(mcq_eval_rows) == 2500

    # Load verified Qwen/Qwen3-8B model & tokenizer
    tok = AutoTokenizer.from_pretrained("/scratch/model", local_files_only=True, trust_remote_code=False, padding_side="left")
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    base = AutoModelForCausalLM.from_pretrained(
        "/scratch/model",
        torch_dtype=torch.bfloat16,
        attn_implementation="sdpa",
        low_cpu_mem_usage=True,
        local_files_only=True,
        trust_remote_code=False,
    ).to("cuda").eval()

    def backbone_fp() -> str:
        h = hashlib.sha256()
        for layer in base.model.layers:
            for proj in (layer.self_attn.q_proj, layer.self_attn.k_proj, layer.self_attn.v_proj, layer.self_attn.o_proj):
                h.update(proj.weight.detach()[::128, ::128].float().cpu().contiguous().numpy().tobytes())
        return h.hexdigest()

    initial_fp = backbone_fp()
    opt_cfg = proto["optimization_and_budget"]
    max_seq_len = int(proto["backbone_and_template"]["max_seq_len"])

    # Pre-encode all training rows and verify exact token counts
    enc_B = {r["row_id"]: encode_sft_example(tok, r["prompt"], r["target"], max_seq_len=max_seq_len) for r in rows_B}
    enc_C = {r["row_id"]: encode_sft_example(tok, r["prompt"], r["target"], max_seq_len=max_seq_len) for r in rows_C}
    assert sum(v["supervised_tokens"] for v in enc_B.values()) == sum(v["supervised_tokens"] for v in enc_C.values()) == 4722
    print("VERIFIED_DATA_AND_TOKENS sup_tokens=4722", flush=True)

    # =========================================================================
    # PHASE 0: Four Mandatory Pre-Compute Checks + Pilot VRAM/Throughput Check
    # =========================================================================
    precheck_path = cache_root / "prechecks.json"
    if precheck_path.is_file():
        prechecks = json.loads(precheck_path.read_text())
        print("RESUMED_PRECHECKS status=", prechecks["status"], flush=True)
    else:
        t_pre = time.monotonic()
        torch.cuda.reset_peak_memory_stats()

        # Check 3 first (fast CPU scorer self-tests)
        chk3 = cti_scorer.run_scorer_self_tests()
        assert chk3["status"] == "PASSED"

        # Check 2: Sample decode of loss-masked tokens across B and C
        sample_rows = rows_B[:2] + rows_C[:6]
        decoded_samples = []
        for sr in sample_rows:
            e = encode_sft_example(tok, sr["prompt"], sr["target"], max_seq_len=max_seq_len)
            p_len = e["prompt_tokens"]
            assert all(x == -100 for x in e["labels"][:p_len])
            unmasked_ids = [x for x in e["labels"] if x != -100]
            assert unmasked_ids == e["input_ids"][p_len:]
            dec_prompt = tok.decode(e["input_ids"][:p_len], skip_special_tokens=False)
            dec_label = tok.decode(unmasked_ids, skip_special_tokens=False)
            assert dec_prompt == e["rendered_prefix"]
            assert dec_prompt.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n")
            assert dec_label == f"{sr['target']}<|im_end|>\n"
            decoded_samples.append({
                "row_id": sr["row_id"],
                "arm": sr["arm"],
                "presentation_type": sr["presentation_type"],
                "prompt_tokens_masked": p_len,
                "supervised_tokens_unmasked": len(unmasked_ids),
                "prompt_suffix_tail": dec_prompt[-60:],
                "decoded_unmasked_target": dec_label,
            })
        chk2 = {"status": "PASSED", "samples_verified": len(decoded_samples), "samples": decoded_samples}

        # Check 1: Single ordinary training example overfit + save + reload + normal inference
        one_row = rows_B[0]
        one_enc = enc_B[one_row["row_id"]]
        net1 = make_lora(base, 3407, opt_cfg)
        net1.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        p1 = [p for p in net1.parameters() if p.requires_grad]
        trainable_param_count = sum(p.numel() for p in p1)
        opt1 = torch.optim.AdamW(p1, lr=1e-4, weight_decay=0.0)
        losses_1 = []
        for _ in range(20):
            net1.train()
            opt1.zero_grad(set_to_none=True)
            loss_val, _ = backward_batch_ce_loss(net1, [one_enc], tok.pad_token_id)
            torch.nn.utils.clip_grad_norm_(p1, 1.0)
            opt1.step()
            losses_1.append(round(loss_val, 6))
            if losses_1[-1] < 0.005:
                break
        assert losses_1[-1] < 0.05 and losses_1[-1] < 0.25 * losses_1[0], f"Single-example overfit failed: {losses_1}"
        net1.gradient_checkpointing_disable()
        tmp_ckpt1 = cache_root / "_tmp_check1.safetensors"
        sha1 = save_lora_safetensors(net1, tmp_ckpt1)
        net1.unload()
        assert backbone_fp() == initial_fp
        net1_re = load_lora_safetensors(base, tmp_ckpt1, sha1, opt_cfg)
        gen1, _ = batched_generate(net1_re, tok, [one_row["prompt"]], max_new_tokens=32, batch_size=1)
        sc1 = cti_scorer.score_rcm_item(gen1[0]["text"], one_row["target"])
        assert sc1["correct"] == 1, f"Reloaded overfit checkpoint failed normal inference: {gen1[0]} -> {sc1}"
        net1_re.unload()
        tmp_ckpt1.unlink(missing_ok=True)
        assert backbone_fp() == initial_fp
        chk1 = {
            "status": "PASSED",
            "row_id": one_row["row_id"],
            "target": one_row["target"],
            "trainable_lora_params": trainable_param_count,
            "initial_loss": losses_1[0],
            "final_loss": losses_1[-1],
            "steps_run": len(losses_1),
            "reloaded_inference_output": gen1[0]["text"],
            "scored": sc1,
        }

        # Check 4: Mini-batch read -> train -> save -> reload -> logits match -> infer -> score ID traceability
        mb_rows = rows_C[:8]
        mb_encs = [enc_C[r["row_id"]] for r in mb_rows]
        net4 = make_lora(base, 3409, opt_cfg)
        net4.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        p4 = [p for p in net4.parameters() if p.requires_grad]
        opt4 = torch.optim.AdamW(p4, lr=2e-5, weight_decay=0.01)
        mb_losses = []
        t_step0 = time.monotonic()
        for b_idx in (0, 4):
            net4.train()
            opt4.zero_grad(set_to_none=True)
            l_val, sup_n = backward_batch_ce_loss(net4, mb_encs[b_idx : b_idx + 4], tok.pad_token_id)
            gnorm = float(torch.nn.utils.clip_grad_norm_(p4, 1.0))
            assert math.isfinite(gnorm)
            opt4.step()
            mb_losses.append({"loss": round(l_val, 6), "sup_tokens": sup_n, "grad_norm": round(gnorm, 4)})
        step_sec_est = (time.monotonic() - t_step0) / 2.0
        net4.gradient_checkpointing_disable()
        net4.eval()
        probe_ids = torch.tensor([mb_encs[0]["input_ids"]], dtype=torch.long, device="cuda")
        with torch.no_grad():
            logits_before = net4(input_ids=probe_ids, attention_mask=torch.ones_like(probe_ids)).logits[:, -1, :].float().cpu()
        tmp_ckpt4 = cache_root / "_tmp_check4.safetensors"
        sha4 = save_lora_safetensors(net4, tmp_ckpt4)
        net4.unload()
        assert backbone_fp() == initial_fp
        net4_re = load_lora_safetensors(base, tmp_ckpt4, sha4, opt_cfg)
        with torch.no_grad():
            logits_after = net4_re(input_ids=probe_ids, attention_mask=torch.ones_like(probe_ids)).logits[:, -1, :].float().cpu()
        max_logit_diff = float((logits_before - logits_after).abs().max().item())
        assert max_logit_diff < 1e-3, f"Reload logit diff too large: {max_logit_diff}"
        dev_mini = evaluate_rcm_split(net4_re, tok, rows_dev[:8], max_new_tokens=32, batch_size=8)
        assert len(dev_mini["items"]) == 8 and [x["id"] for x in dev_mini["items"]] == [r["row_id"] for r in rows_dev[:8]]
        net4_re.unload()
        tmp_ckpt4.unlink(missing_ok=True)
        assert backbone_fp() == initial_fp
        peak_pre_vram = int(torch.cuda.max_memory_allocated())

        chk4 = {
            "status": "PASSED",
            "minibatch_ids": [r["row_id"] for r in mb_rows],
            "step_metrics": mb_losses,
            "reload_max_logit_abs_diff": max_logit_diff,
            "traceable_dev_sample_count": len(dev_mini["items"]),
            "traceable_dev_sample_preview": dev_mini["items"][:3],
            "pilot_resource_sizing": {
                "measured_step_seconds_batch4": round(step_sec_est, 4),
                "estimated_156_step_train_seconds": round(156 * step_sec_est, 1),
                "peak_cuda_vram_bytes": peak_pre_vram,
                "peak_cuda_vram_gib": round(peak_pre_vram / 1024**3, 3),
            },
        }
        prechecks = {
            "status": "ALL_4_PASSED",
            "elapsed_seconds": round(time.monotonic() - t_pre, 3),
            "check_1_single_example_overfit": chk1,
            "check_2_loss_mask_decode": chk2,
            "check_3_scorer_unit_tests": {"status": chk3["status"], "rcm_unit_tests": chk3["rcm_unit_tests"], "mcq_unit_tests": chk3["mcq_unit_tests"]},
            "check_4_minibatch_end_to_end": chk4,
        }
        atomic_json(precheck_path, prechecks)
        print("ALL_4_PRECHECKS_PASSED peak_vram_gib=", chk4["pilot_resource_sizing"]["peak_cuda_vram_gib"], flush=True)

    # =========================================================================
    # PHASE 1: Arm A (Frozen Qwen3-8B Evaluated Once on Dev, CTI-RCM, CTI-MCQ)
    # =========================================================================
    eval_a_path = cache_root / "eval_A.json"
    if eval_a_path.is_file():
        eval_A = json.loads(eval_a_path.read_text())
        print("RESUMED_ARM_A rcm=", eval_A["cti_rcm"]["summary"]["strict_correct"], "mcq=", eval_A["cti_mcq"]["summary"]["strict_correct"], flush=True)
    else:
        assert backbone_fp() == initial_fp
        print("EVAL_ARM_A_START", flush=True)
        a_dev = evaluate_rcm_split(base, tok, rows_dev, max_new_tokens=32, batch_size=16)
        a_rcm = evaluate_rcm_split(base, tok, rcm_eval_rows, max_new_tokens=32, batch_size=16)
        a_mcq = evaluate_mcq_split(base, tok, mcq_eval_rows, max_new_tokens=32, batch_size=16)
        eval_A = {
            "arm": "A",
            "adapter_sha256": None,
            "dev": a_dev,
            "cti_rcm": a_rcm,
            "cti_mcq": a_mcq,
        }
        atomic_json(eval_a_path, eval_A)
        print(
            f"EVAL_ARM_A_DONE dev={a_dev['summary']['strict_correct']}/53 "
            f"rcm={a_rcm['summary']['strict_correct']}/1000 "
            f"mcq={a_mcq['summary']['strict_correct']}/2500",
            flush=True,
        )

    # =========================================================================
    # PHASE 2: Paired-Schedule Training of B-{3407,3409} and C-{3407,3409}
    # =========================================================================
    # Index rows by (incident_id, exposure_slot) so B and C follow the exact same incident order!
    b_by_inc: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows_B:
        b_by_inc.setdefault(r["incident_id"], []).append(r)
    c_by_inc_ptype: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for r in rows_C:
        c_by_inc_ptype.setdefault(r["incident_id"], {})[r["presentation_type"]] = r

    all_inc_ids = sorted(b_by_inc.keys())
    assert len(all_inc_ids) == 207 and set(all_inc_ids) == set(c_by_inc_ptype.keys())

    def build_paired_batches(arm: str, seed: int) -> List[List[str]]:
        batches: List[List[str]] = []
        # Deterministic per-incident permutation of (concise, paraphrase, evidence) across rounds 0, 1, 2 for Arm C
        c_round_map: Dict[str, List[str]] = {}
        for inc_id in all_inc_ids:
            ptypes = ["concise", "paraphrase", "evidence"]
            random.Random(f"ptype_order:{seed}:{inc_id}").shuffle(ptypes)
            c_round_map[inc_id] = ptypes

        for r_idx in range(3):
            order = list(all_inc_ids)
            random.Random(f"round_sched:{seed}:{r_idx}").shuffle(order)
            round_row_ids = []
            for inc_id in order:
                if arm == "B":
                    round_row_ids.append(b_by_inc[inc_id][r_idx]["row_id"])
                else:
                    pt = c_round_map[inc_id][r_idx]
                    round_row_ids.append(c_by_inc_ptype[inc_id][pt]["row_id"])
            for pos in range(0, len(round_row_ids), 4):
                batches.append(round_row_ids[pos : pos + 4])
        assert len(batches) == 156 and sum(len(b) for b in batches) == 621
        return batches

    def train_arm_seed(arm: str, seed: int) -> Dict[str, Any]:
        run_key = f"{arm}-{seed}"
        rec_path = cache_root / f"train_{run_key}.json"
        if rec_path.is_file():
            rec = json.loads(rec_path.read_text())
            print(f"RESUMED_TRAIN {run_key} selected_step={rec['selected_step']}", flush=True)
            return rec

        assert backbone_fp() == initial_fp
        torch.cuda.reset_peak_memory_stats()
        t_run = time.monotonic()
        enc_map = enc_B if arm == "B" else enc_C
        batches = build_paired_batches(arm, seed)

        net = make_lora(base, seed, opt_cfg)
        net.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        params = [p for p in net.parameters() if p.requires_grad]
        base_lr = float(opt_cfg["learning_rate"])
        total_steps = len(batches)
        warmup_steps = max(1, round(0.10 * total_steps))
        optimizer = torch.optim.AdamW(params, lr=base_lr, weight_decay=float(opt_cfg["weight_decay"]))

        def lr_at(step_1idx: int) -> float:
            if step_1idx <= warmup_steps:
                return base_lr * (step_1idx / float(warmup_steps))
            prog = (step_1idx - warmup_steps) / float(max(1, total_steps - warmup_steps))
            return base_lr * 0.5 * (1.0 + math.cos(math.pi * prog))

        trace = []
        cum_in_toks = 0
        cum_sup_toks = 0
        cum_seq_toks = 0
        checkpoints: Dict[str, Dict[str, Any]] = {}
        cand_steps = set(proto["dev_checkpoint_selection_rule"]["candidate_steps"])

        for step_idx, row_ids in enumerate(batches, 1):
            cur_lr = lr_at(step_idx)
            for pg in optimizer.param_groups:
                pg["lr"] = cur_lr
            batch_encs = [enc_map[rid] for rid in row_ids]
            net.train()
            optimizer.zero_grad(set_to_none=True)
            loss_val, sup_n = backward_batch_ce_loss(net, batch_encs, tok.pad_token_id)
            gnorm = float(torch.nn.utils.clip_grad_norm_(params, float(opt_cfg["grad_clip_norm"])))
            assert math.isfinite(gnorm)
            optimizer.step()

            b_in = sum(e["prompt_tokens"] for e in batch_encs)
            b_seq = sum(e["total_tokens"] for e in batch_encs)
            cum_in_toks += b_in
            cum_sup_toks += sup_n
            cum_seq_toks += b_seq
            trace.append({
                "step": step_idx,
                "row_ids": row_ids,
                "loss": round(loss_val, 6),
                "lr": round(cur_lr, 8),
                "grad_norm": round(gnorm, 4),
                "prompt_tokens": b_in,
                "supervised_tokens": sup_n,
            })

            if step_idx in cand_steps:
                net.gradient_checkpointing_disable()
                ckpt_file = cache_root / f"{run_key}-step{step_idx}.safetensors"
                c_sha = save_lora_safetensors(net, ckpt_file)
                dev_res = evaluate_rcm_split(net, tok, rows_dev, max_new_tokens=32, batch_size=16)
                checkpoints[str(step_idx)] = {
                    "step": step_idx,
                    "file": ckpt_file.name,
                    "sha256": c_sha,
                    "cum_input_prompt_tokens": cum_in_toks,
                    "cum_supervised_tokens": cum_sup_toks,
                    "dev_strict_correct": dev_res["summary"]["strict_correct"],
                    "dev_strict_accuracy_pct": dev_res["summary"]["strict_accuracy_pct"],
                    "dev_summary": dev_res["summary"],
                }
                print(
                    f"CHECKPOINT {run_key} step={step_idx} dev={dev_res['summary']['strict_correct']}/53 "
                    f"loss={trace[-1]['loss']:.4f}",
                    flush=True,
                )
                if step_idx < total_steps:
                    net.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})

        wall_s = time.monotonic() - t_run
        peak_vram = int(torch.cuda.max_memory_allocated())
        net.unload()
        assert backbone_fp() == initial_fp

        # Pre-registered dev selection rule: maximize dev_strict_correct; ties pick EARLIER step!
        ordered_steps = sorted(cand_steps)
        best_step = max(ordered_steps, key=lambda st: (checkpoints[str(st)]["dev_strict_correct"], -st))

        rec = {
            "run_key": run_key,
            "arm": arm,
            "seed": seed,
            "total_steps": total_steps,
            "total_presentations": 621,
            "total_input_prompt_tokens": cum_in_toks,
            "total_supervised_tokens": cum_sup_toks,
            "total_sequence_tokens": cum_seq_toks,
            "wall_seconds": round(wall_s, 3),
            "gpu_hours": round(wall_s / 3600.0, 6),
            "peak_cuda_vram_bytes": peak_vram,
            "peak_cuda_vram_gib": round(peak_vram / 1024**3, 3),
            "checkpoints": checkpoints,
            "selected_step": best_step,
            "selected_checkpoint": checkpoints[str(best_step)],
            "step156_checkpoint": checkpoints["156"],
            "history": trace,
        }
        atomic_json(rec_path, rec)
        return rec

    training_runs: Dict[str, Any] = {}
    for seed in (3407, 3409):
        for arm in ("B", "C"):
            training_runs[f"{arm}-{seed}"] = train_arm_seed(arm, seed)
        # Verify incident-level step parity between B-{seed} and C-{seed}
        hb = training_runs[f"B-{seed}"]["history"]
        hc = training_runs[f"C-{seed}"]["history"]
        assert [
            ([rid.split("__")[0] for rid in st["row_ids"]], st["supervised_tokens"])
            for st in hb
        ] == [
            ([rid.split("__")[0] for rid in st["row_ids"]], st["supervised_tokens"])
            for st in hc
        ], f"Incident/token schedule mismatch on seed {seed}!"

    # =========================================================================
    # PHASE 3: Single Frozen Evaluation Pass on Official CTI-RCM & CTI-MCQ
    # =========================================================================
    # Collect unique adapter checkpoints to evaluate:
    #   - Every arm/seed's dev-selected checkpoint (primary)
    #   - Step 156 (full 3-exposure endpoint) if different from dev-selected (sensitivity)
    eval_targets: Dict[str, Tuple[str, str]] = {}
    for run_key, tr in training_runs.items():
        sel = tr["selected_checkpoint"]
        eval_targets[f"{run_key}__selected"] = (sel["file"], sel["sha256"])
        s156 = tr["step156_checkpoint"]
        if sel["step"] != 156:
            eval_targets[f"{run_key}__step156"] = (s156["file"], s156["sha256"])

    evaluations: Dict[str, Any] = {"A": eval_A}
    for tag, (fname, fsha) in eval_targets.items():
        ev_path = cache_root / f"eval_{tag}.json"
        if ev_path.is_file():
            ev_rec = json.loads(ev_path.read_text())
            assert ev_rec["adapter_sha256"] == fsha
            evaluations[tag] = ev_rec
            print(f"RESUMED_EVAL {tag} rcm={ev_rec['cti_rcm']['summary']['strict_correct']}/1000 mcq={ev_rec['cti_mcq']['summary']['strict_correct']}/2500", flush=True)
            continue

        assert backbone_fp() == initial_fp
        print(f"EVAL_START {tag} ({fname})", flush=True)
        net = load_lora_safetensors(base, cache_root / fname, fsha, opt_cfg)
        rcm_res = evaluate_rcm_split(net, tok, rcm_eval_rows, max_new_tokens=32, batch_size=16)
        mcq_res = evaluate_mcq_split(net, tok, mcq_eval_rows, max_new_tokens=32, batch_size=16)
        net.unload()
        assert backbone_fp() == initial_fp
        ev_rec = {
            "eval_tag": tag,
            "adapter_file": fname,
            "adapter_sha256": fsha,
            "cti_rcm": rcm_res,
            "cti_mcq": mcq_res,
        }
        atomic_json(ev_path, ev_rec)
        evaluations[tag] = ev_rec
        print(
            f"EVAL_DONE {tag} rcm={rcm_res['summary']['strict_correct']}/1000 "
            f"mcq={mcq_res['summary']['strict_correct']}/2500",
            flush=True,
        )

    # Alias step156 to __selected when selected_step == 156 so downstream scripts have uniform keys
    eval_aliases = {}
    for run_key, tr in training_runs.items():
        if tr["selected_step"] == 156:
            eval_aliases[f"{run_key}__step156"] = f"{run_key}__selected"

    total_wall = time.monotonic() - job_t0
    bundle = {
        "status": "COMPLETED",
        "completed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "protocol_sha256": actual_proto_sha,
        "cache_root": str(cache_root),
        "environment": {
            "gpu_name": gpu_name,
            "total_vram_bytes": total_vram,
            "total_job_wall_seconds": round(total_wall, 3),
            "total_job_gpu_hours": round(total_wall / 3600.0, 6),
            "versions": {pkg: version(pkg) for pkg in ("torch", "transformers", "peft", "safetensors")},
        },
        "prechecks": prechecks,
        "training_runs": training_runs,
        "evaluations": evaluations,
        "eval_aliases": eval_aliases,
    }
    gz_out = cache_root / "complete-bundle.json.gz"
    gz_out.write_bytes(gzip.compress(json.dumps(bundle, ensure_ascii=False).encode("utf-8"), compresslevel=9))
    emit_framed(bundle, tag="STAGE2_CTI")
    print("STAGE2_ALL_FINISHED", flush=True)


if __name__ == "__main__":
    main()
