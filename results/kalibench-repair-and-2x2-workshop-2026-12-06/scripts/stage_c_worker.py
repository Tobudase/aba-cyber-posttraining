#!/usr/bin/env python3
"""Self-contained GPU worker for Stage C 2x2 (+ Length-Matched IrrelDocs) Defensive CWE SFT.

Supports BOTH `Qwen/Qwen3-8B` (native `enable_thinking=False` chat template) and
`RISys-Lab/RedSage-Qwen3-8B-Ins` (native `<|im_start|>assistant\n` chat template without `<think>`),
with identical supervised target tokens (`CWE-<digits><|im_end|>\n`), identical stop token IDs
(`[151645, 151643]`), 4 mandatory pre-compute checks, dev-only checkpoint selection, and full
evaluation on `confirm_unqueried` (no_docs + with_blind_docs), `checklist` (no_docs + with_blind_docs),
and `cti_rcm` (1,000 official items, no_docs).
"""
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

import torch
import torch.nn.functional as F
from peft import LoraConfig, get_peft_model
from safetensors.torch import load_file, save_file
from transformers import AutoModelForCausalLM, AutoTokenizer

sys.path.insert(0, "/input")
import cti_scorer  # noqa: E402

STOP_TOKEN_IDS = [151645, 151643]  # <|im_end|>, <|endoftext|>
PAD_TOKEN_ID = 151645
BUF = 16 * 1024 * 1024


def fast_read_bytes(p: str | Path) -> bytes:
    chunks = []
    with open(p, "rb", buffering=BUF) as f:
        while True:
            b = f.read(BUF)
            if not b:
                break
            chunks.append(b)
    return b"".join(chunks)


def fast_write_bytes(p: str | Path, data: bytes) -> None:
    p = Path(p)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "wb", buffering=BUF) as f:
        mv = memoryview(data)
        for off in range(0, len(data), BUF):
            f.write(mv[off : off + BUF])
    tmp.replace(p)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(fast_read_bytes(p))


def render_user_prefix(tok: Any, backbone_key: str, prompt_text: str) -> str:
    msgs = [{"role": "user", "content": prompt_text}]
    if backbone_key == "Qwen3-8B":
        pfx = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        assert pfx.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n"), f"Bad Qwen3 prefix tail: {pfx[-60:]!r}"
    elif backbone_key == "RedSage-Ins":
        pfx = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        assert pfx.endswith("<|im_start|>assistant\n") and "<think>" not in pfx, f"Bad RedSage prefix tail: {pfx[-60:]!r}"
    else:
        raise ValueError(f"Unknown backbone_key: {backbone_key}")
    return pfx


def encode_sft_example(tok: Any, backbone_key: str, prompt_text: str, target_label: str, max_seq_len: int = 768) -> Dict[str, Any]:
    pfx = render_user_prefix(tok, backbone_key, prompt_text)
    target_suffix = f"{target_label}<|im_end|>\n"
    full = pfx + target_suffix
    p_ids = tok.encode(pfx, add_special_tokens=False)
    f_ids = tok.encode(full, add_special_tokens=False)
    assert f_ids[: len(p_ids)] == p_ids and len(f_ids) > len(p_ids), "BPE boundary merge violated prefix!"
    assert len(f_ids) <= max_seq_len, f"Sequence length {len(f_ids)} > max_seq_len {max_seq_len}"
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


def make_lora(base_model: Any, seed: int, opt_cfg: Dict[str, Any]) -> Any:
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    cfg = LoraConfig(
        task_type="CAUSAL_LM",
        r=int(opt_cfg["lora_rank"]),
        lora_alpha=int(opt_cfg["lora_alpha"]),
        lora_dropout=float(opt_cfg["lora_dropout"]),
        target_modules=list(opt_cfg["lora_target_modules"]),
        bias="none",
    )
    net = get_peft_model(base_model, cfg)
    for p in net.parameters():
        if p.requires_grad:
            p.data = p.data.float()
    return net


def save_lora_safetensors(net: Any, dst_path: Path) -> str:
    state = {n: p.detach().cpu().contiguous() for n, p in net.named_parameters() if p.requires_grad}
    tmp = Path("/scratch/_tmp_adapter.safetensors")
    save_file(state, str(tmp))
    raw = tmp.read_bytes()
    tmp.unlink(missing_ok=True)
    fast_write_bytes(dst_path, raw)
    got = sha256_bytes(raw)
    assert sha256_file(dst_path) == got
    return got


def load_lora_safetensors(base_model: Any, src_path: Path, expected_sha: str, opt_cfg: Dict[str, Any]) -> Any:
    raw = fast_read_bytes(src_path)
    assert sha256_bytes(raw) == expected_sha, f"Adapter SHA mismatch on {src_path}"
    tmp = Path("/scratch/_tmp_load_adapter.safetensors")
    tmp.write_bytes(raw)
    saved = load_file(str(tmp))
    tmp.unlink(missing_ok=True)

    net = make_lora(base_model, 3407, opt_cfg)
    params = {n: p for n, p in net.named_parameters() if p.requires_grad}
    assert set(params.keys()) == set(saved.keys()), "Adapter parameter keys mismatch!"
    with torch.no_grad():
        for n, p in params.items():
            p.copy_(saved[n].to(device=p.device, dtype=p.dtype))
    net.eval()
    return net


def backward_batch_ce_loss(net: Any, encoded_rows: List[Dict[str, Any]], micro_bsz: int = 2) -> Tuple[float, int]:
    total_sup = sum(r["supervised_tokens"] for r in encoded_rows)
    assert total_sup > 0
    loss_weighted_sum = 0.0
    seen_sup = 0
    for start in range(0, len(encoded_rows), micro_bsz):
        sub = encoded_rows[start : start + micro_bsz]
        max_len = max(len(r["input_ids"]) for r in sub)
        bsz = len(sub)
        input_ids = torch.full((bsz, max_len), PAD_TOKEN_ID, dtype=torch.long, device="cuda")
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
        assert valid_count == sub_sup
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
    backbone_key: str,
    prompts: List[str],
    max_new_tokens: int = 48,
    batch_size: int = 16,
    max_batch_tokens: int = 4096,
) -> Tuple[List[Dict[str, Any]], float]:
    net.eval()
    t0 = time.monotonic()
    rendered = [render_user_prefix(tok, backbone_key, p) for p in prompts]
    raw_ids = [tok.encode(r, add_special_tokens=False) for r in rendered]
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

    stop_set = set(STOP_TOKEN_IDS)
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
            pad_token_id=PAD_TOKEN_ID,
            eos_token_id=STOP_TOKEN_IDS,
        )
        for local_i, orig_idx in enumerate(b_indices):
            prompt_toks = int(enc["attention_mask"][local_i].sum().item())
            tail_ids = gen[local_i, in_len:].tolist()
            stop_positions = [pos for pos, tid in enumerate(tail_ids) if tid in stop_set]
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


def evaluate_rcm_rows(
    net: Any,
    tok: Any,
    backbone_key: str,
    rows: List[Dict[str, Any]],
    prompt_field: str,
    id_field: str = "item_id",
    target_field: str = "cwe_label",
    max_new_tokens: int = 48,
) -> Dict[str, Any]:
    prompts = [r[prompt_field] for r in rows]
    gens, wall_s = batched_generate(net, tok, backbone_key, prompts, max_new_tokens=max_new_tokens)
    items = []
    fmt_counts: Dict[str, int] = {}
    trunc_cnt = 0
    for idx, (r, g) in enumerate(zip(rows, gens)):
        sc = cti_scorer.score_rcm_item(g["text"], r[target_field])
        fmt = sc["format"]
        fmt_counts[fmt] = fmt_counts.get(fmt, 0) + 1
        if g["truncated"]:
            trunc_cnt += 1
        items.append({
            "index": idx,
            "id": r[id_field],
            "incident_id": r.get("incident_id", r[id_field]),
            "pair_id": r.get("pair_id"),
            "pair_type": r.get("pair_type"),
            "side": r.get("side"),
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
    }
    return {"summary": summary, "items": items}


@torch.inference_mode()
def compute_dev_target_nll(net: Any, tok: Any, backbone_key: str, dev_rows: List[Dict[str, Any]], max_seq_len: int) -> float:
    """Mean target cross-entropy on dev `prompt_no_docs` for deterministic tie-breaking on dev accuracy ties."""
    net.eval()
    encs = [encode_sft_example(tok, backbone_key, r["prompt_no_docs"], r["cwe_label"], max_seq_len=max_seq_len) for r in dev_rows]
    total_sup = sum(e["supervised_tokens"] for e in encs)
    loss_sum = 0.0
    for start in range(0, len(encs), 8):
        sub = encs[start : start + 8]
        max_len = max(len(e["input_ids"]) for e in sub)
        bsz = len(sub)
        input_ids = torch.full((bsz, max_len), PAD_TOKEN_ID, dtype=torch.long, device="cuda")
        attn_mask = torch.zeros((bsz, max_len), dtype=torch.long, device="cuda")
        labels = torch.full((bsz, max_len), -100, dtype=torch.long, device="cuda")
        for i, e in enumerate(sub):
            L = len(e["input_ids"])
            input_ids[i, :L] = torch.tensor(e["input_ids"], dtype=torch.long, device="cuda")
            attn_mask[i, :L] = 1
            labels[i, :L] = torch.tensor(e["labels"], dtype=torch.long, device="cuda")
        logits = net(input_ids=input_ids, attention_mask=attn_mask, use_cache=False).logits
        shift_logits = logits[:, :-1, :]
        shift_labels = labels[:, 1:]
        mask = shift_labels != -100
        loss_sum += float(F.cross_entropy(shift_logits[mask].float(), shift_labels[mask], reduction="sum").item())
    return loss_sum / float(total_sup)


def run_full_eval_suite(
    net: Any,
    tok: Any,
    backbone_key: str,
    rows_dev: List[Dict[str, Any]],
    rows_confirm: List[Dict[str, Any]],
    rows_checklist: List[Dict[str, Any]],
    rows_cti_rcm: List[Dict[str, Any]],
) -> Dict[str, Any]:
    return {
        "dev_no_docs": evaluate_rcm_rows(net, tok, backbone_key, rows_dev, "prompt_no_docs"),
        "dev_with_blind_docs": evaluate_rcm_rows(net, tok, backbone_key, rows_dev, "prompt_with_blind_docs"),
        "confirm_no_docs": evaluate_rcm_rows(net, tok, backbone_key, rows_confirm, "prompt_no_docs"),
        "confirm_with_blind_docs": evaluate_rcm_rows(net, tok, backbone_key, rows_confirm, "prompt_with_blind_docs"),
        "checklist_no_docs": evaluate_rcm_rows(net, tok, backbone_key, rows_checklist, "prompt_no_docs"),
        "checklist_with_blind_docs": evaluate_rcm_rows(net, tok, backbone_key, rows_checklist, "prompt_with_blind_docs"),
        "cti_rcm_no_docs": evaluate_rcm_rows(net, tok, backbone_key, rows_cti_rcm, "prompt_no_docs"),
    }


def main() -> None:
    t_job0 = time.monotonic()
    assert torch.cuda.is_available() and torch.cuda.device_count() == 1
    gpu_name = torch.cuda.get_device_name(0)
    total_vram = torch.cuda.get_device_properties(0).total_memory
    assert total_vram >= 20 * 1024**3, f"Insufficient VRAM: {total_vram}"

    wspec = json.loads(Path("/input/worker_spec.json").read_text())
    backbone_key: str = wspec["backbone_key"]
    seed: int = int(wspec["seed"])
    run_base_and_prechecks: bool = bool(wspec["run_base_and_prechecks"])
    worker_id = f"{backbone_key}-s{seed}"
    print(f"STAGE_C_WORKER_START id={worker_id} gpu={gpu_name} vram_gib={total_vram / 1024**3:.2f}", flush=True)

    shared_data = Path("/shared/data")
    shared_out = Path("/shared/results")
    shared_adap = Path("/shared/adapters")
    shared_out.mkdir(parents=True, exist_ok=True)
    shared_adap.mkdir(parents=True, exist_ok=True)

    proto_bytes = fast_read_bytes(shared_data / "stage_c_protocol.json")
    expected_proto_sha = (shared_data / "stage_c_protocol.sha256").read_text().strip().split()[0]
    assert sha256_bytes(proto_bytes) == expected_proto_sha, "Protocol SHA mismatch!"
    proto = json.loads(proto_bytes.decode("utf-8"))

    # Verify all staged dataset SHA-256 hashes
    fh = proto["frozen_file_hashes"]
    def load_verified_jsonl(fname: str) -> List[Dict[str, Any]]:
        raw = fast_read_bytes(shared_data / fname)
        got = sha256_bytes(raw)
        assert got == fh[fname], f"SHA mismatch on {fname}: {got} != {fh[fname]}"
        return [json.loads(ln) for ln in raw.decode("utf-8").splitlines() if ln.strip()]

    rows_Repeat = load_verified_jsonl("train-Repeat.jsonl")
    rows_Docs = load_verified_jsonl("train-Docs.jsonl")
    rows_Irrel = load_verified_jsonl("train-IrrelDocs.jsonl")
    rows_dev = load_verified_jsonl("dev-eval.jsonl")
    rows_confirm = load_verified_jsonl("confirm-eval.jsonl")
    rows_checklist = load_verified_jsonl("checklist-eval-items.jsonl")

    rcm_raw = fast_read_bytes(shared_data / "cti-rcm.tsv")
    assert sha256_bytes(rcm_raw) == fh["cti-rcm.tsv"]
    neutral_prompt = proto["prompt_hygiene"]["neutral_prompt"]
    rows_cti_rcm = []
    for idx, r in enumerate(csv.DictReader(io.StringIO(rcm_raw.decode("utf-8")), delimiter="\t")):
        rows_cti_rcm.append({
            "item_id": f"cti-rcm-{idx:04d}",
            "incident_id": f"cti-rcm-{idx:04d}",
            "prompt_no_docs": f"{neutral_prompt}\n\nVulnerability Description:\n{r['Description'].strip()}",
            "cwe_label": r["GT"].strip().upper(),
        })
    assert len(rows_cti_rcm) == 1000

    # Load verified local NVMe model & tokenizer
    tok = AutoTokenizer.from_pretrained("/scratch/model", local_files_only=True, trust_remote_code=False, padding_side="left")
    tok.pad_token_id = PAD_TOKEN_ID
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
    max_seq_len = int(opt_cfg["max_seq_len"])

    # Encode all 3 training arms and assert 100% identical supervised token counts!
    enc_by_arm = {
        "Repeat": {r["row_id"]: encode_sft_example(tok, backbone_key, r["user_prompt"], r["target_text"], max_seq_len) for r in rows_Repeat},
        "Docs": {r["row_id"]: encode_sft_example(tok, backbone_key, r["user_prompt"], r["target_text"], max_seq_len) for r in rows_Docs},
        "IrrelDocs": {r["row_id"]: encode_sft_example(tok, backbone_key, r["user_prompt"], r["target_text"], max_seq_len) for r in rows_Irrel},
    }
    sup_rep = sum(v["supervised_tokens"] for v in enc_by_arm["Repeat"].values())
    sup_doc = sum(v["supervised_tokens"] for v in enc_by_arm["Docs"].values())
    sup_irr = sum(v["supervised_tokens"] for v in enc_by_arm["IrrelDocs"].values())
    assert sup_rep == sup_doc == sup_irr == int(proto["expected_supervised_target_tokens"]), (
        f"Supervised token mismatch: {sup_rep}, {sup_doc}, {sup_irr}"
    )
    print(f"[{worker_id}] VERIFIED_TOKENS supervised_tokens={sup_rep} across all 3 arms", flush=True)

    # Always run fast CPU scorer self-tests + loss-mask decode check
    chk3 = cti_scorer.run_scorer_self_tests()
    assert chk3["status"] == "PASSED"
    sample_check_rows = rows_Repeat[:2] + rows_Docs[:3] + rows_Irrel[:3]
    decoded_samples = []
    for sr in sample_check_rows:
        e = encode_sft_example(tok, backbone_key, sr["user_prompt"], sr["target_text"], max_seq_len)
        p_len = e["prompt_tokens"]
        unmasked = [x for x in e["labels"] if x != -100]
        dec_p = tok.decode(e["input_ids"][:p_len], skip_special_tokens=False)
        dec_y = tok.decode(unmasked, skip_special_tokens=False)
        assert dec_p == e["rendered_prefix"]
        assert dec_y == f"{sr['target_text']}<|im_end|>\n"
        decoded_samples.append({
            "row_id": sr["row_id"],
            "arm": sr["arm"],
            "exposure_type": sr["exposure_type"],
            "prompt_tokens_masked": p_len,
            "supervised_tokens_unmasked": len(unmasked),
            "prompt_suffix_tail": dec_p[-55:],
            "decoded_target": dec_y,
        })

    prechecks_out = None
    base_eval_out = None

    if run_base_and_prechecks:
        t_pre = time.monotonic()
        torch.cuda.reset_peak_memory_stats()

        # Check 1: Single-item overfit + save + reload + normal inference
        one_row = rows_Repeat[0]
        one_enc = enc_by_arm["Repeat"][one_row["row_id"]]
        net1 = make_lora(base, 3407, opt_cfg)
        net1.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        p1 = [p for p in net1.parameters() if p.requires_grad]
        trainable_params = sum(p.numel() for p in p1)
        opt1 = torch.optim.AdamW(p1, lr=1e-4, weight_decay=0.0)
        losses_1 = []
        for _ in range(20):
            net1.train()
            opt1.zero_grad(set_to_none=True)
            lv, _ = backward_batch_ce_loss(net1, [one_enc])
            torch.nn.utils.clip_grad_norm_(p1, 1.0)
            opt1.step()
            losses_1.append(round(lv, 6))
            if lv < 0.005:
                break
        assert losses_1[-1] < 0.05 and losses_1[-1] < 0.25 * losses_1[0], f"Overfit failed: {losses_1}"
        net1.gradient_checkpointing_disable()
        tmp_c1 = shared_adap / f"_tmp_chk1_{worker_id}.safetensors"
        sha1 = save_lora_safetensors(net1, tmp_c1)
        net1.unload()
        assert backbone_fp() == initial_fp
        net1_re = load_lora_safetensors(base, tmp_c1, sha1, opt_cfg)
        gen1, _ = batched_generate(net1_re, tok, backbone_key, [one_row["user_prompt"]], max_new_tokens=32, batch_size=1)
        sc1 = cti_scorer.score_rcm_item(gen1[0]["text"], one_row["target_text"])
        assert sc1["correct"] == 1, f"Reload overfit inference failed: {gen1[0]} -> {sc1}"
        net1_re.unload()
        tmp_c1.unlink(missing_ok=True)
        assert backbone_fp() == initial_fp

        # Check 4: Mini-batch train -> save -> reload -> logits match -> dev sample score
        mb_rows = rows_Docs[:8]
        mb_encs = [enc_by_arm["Docs"][r["row_id"]] for r in mb_rows]
        net4 = make_lora(base, 3409, opt_cfg)
        net4.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        p4 = [p for p in net4.parameters() if p.requires_grad]
        opt4 = torch.optim.AdamW(p4, lr=2e-5, weight_decay=0.01)
        t_s0 = time.monotonic()
        for b_i in (0, 4):
            net4.train()
            opt4.zero_grad(set_to_none=True)
            backward_batch_ce_loss(net4, mb_encs[b_i : b_i + 4])
            torch.nn.utils.clip_grad_norm_(p4, 1.0)
            opt4.step()
        step_sec = (time.monotonic() - t_s0) / 2.0
        net4.gradient_checkpointing_disable()
        net4.eval()
        probe_ids = torch.tensor([mb_encs[0]["input_ids"]], dtype=torch.long, device="cuda")
        with torch.no_grad():
            lb = net4(input_ids=probe_ids, attention_mask=torch.ones_like(probe_ids)).logits[:, -1, :].float().cpu()
        tmp_c4 = shared_adap / f"_tmp_chk4_{worker_id}.safetensors"
        sha4 = save_lora_safetensors(net4, tmp_c4)
        net4.unload()
        assert backbone_fp() == initial_fp
        net4_re = load_lora_safetensors(base, tmp_c4, sha4, opt_cfg)
        with torch.no_grad():
            la = net4_re(input_ids=probe_ids, attention_mask=torch.ones_like(probe_ids)).logits[:, -1, :].float().cpu()
        max_diff = float((lb - la).abs().max().item())
        assert max_diff < 1e-3, f"Logit reload diff: {max_diff}"
        net4_re.unload()
        tmp_c4.unlink(missing_ok=True)
        assert backbone_fp() == initial_fp

        prechecks_out = {
            "backbone_key": backbone_key,
            "status": "ALL_4_PASSED",
            "elapsed_seconds": round(time.monotonic() - t_pre, 3),
            "trainable_lora_params": trainable_params,
            "check_1_single_overfit": {"initial_loss": losses_1[0], "final_loss": losses_1[-1], "reloaded_output": gen1[0]["text"]},
            "check_2_loss_mask_decode": {"samples_verified": len(decoded_samples), "samples": decoded_samples[:4]},
            "check_3_scorer_unit_tests": {"rcm_tests": chk3["rcm_unit_tests"], "mcq_tests": chk3["mcq_unit_tests"]},
            "check_4_minibatch_reload": {
                "reload_max_logit_abs_diff": max_diff,
                "measured_step_seconds_batch4": round(step_sec, 4),
                "peak_cuda_vram_gib": round(int(torch.cuda.max_memory_allocated()) / 1024**3, 3),
            },
        }
        print(f"[{worker_id}] ALL_4_PRECHECKS_PASSED peak_vram_gib={prechecks_out['check_4_minibatch_reload']['peak_cuda_vram_gib']}", flush=True)

        # Evaluate Untrained Base Model (`Q-Base` or `R-Base`) across all endpoints!
        print(f"[{worker_id}] EVAL_BASE_START ({backbone_key})", flush=True)
        base_eval_out = run_full_eval_suite(base, tok, backbone_key, rows_dev, rows_confirm, rows_checklist, rows_cti_rcm)
        print(
            f"[{worker_id}] EVAL_BASE_DONE dev_nodoc={base_eval_out['dev_no_docs']['summary']['strict_correct']}/{len(rows_dev)} "
            f"confirm_nodoc={base_eval_out['confirm_no_docs']['summary']['strict_correct']}/{len(rows_confirm)} "
            f"confirm_doc={base_eval_out['confirm_with_blind_docs']['summary']['strict_correct']}/{len(rows_confirm)} "
            f"rcm={base_eval_out['cti_rcm_no_docs']['summary']['strict_correct']}/1000",
            flush=True,
        )

    # =========================================================================
    # PAIRED-SCHEDULE TRAINING FOR THIS WORKER'S SEED ACROSS ALL 3 ARMS:
    #   `Repeat`, `Docs`, `IrrelDocs`
    # =========================================================================
    by_arm_inc_exp: Dict[str, Dict[str, Dict[int, str]]] = {"Repeat": {}, "Docs": {}, "IrrelDocs": {}}
    for arm_name, rlist in [("Repeat", rows_Repeat), ("Docs", rows_Docs), ("IrrelDocs", rows_Irrel)]:
        for r in rlist:
            by_arm_inc_exp[arm_name].setdefault(r["incident_id"], {})[int(r["exposure_index"])] = r["row_id"]

    all_inc_ids = sorted(by_arm_inc_exp["Repeat"].keys())
    n_inc = len(all_inc_ids)
    batch_size = int(opt_cfg["batch_size"])
    cand_steps = set(proto["dev_checkpoint_selection_rule"]["candidate_steps"])

    def build_identical_schedule(arm_name: str) -> List[List[str]]:
        # Exact same exposure-slot permutation & round incident order across Repeat, Docs, IrrelDocs!
        exp_perm_map: Dict[str, List[int]] = {}
        for inc_id in all_inc_ids:
            slots = [0, 1, 2]
            random.Random(f"stagec_exp:{seed}:{inc_id}").shuffle(slots)
            exp_perm_map[inc_id] = slots

        batches: List[List[str]] = []
        for r_idx in range(3):
            order = list(all_inc_ids)
            random.Random(f"stagec_round:{seed}:{r_idx}").shuffle(order)
            round_rids = [by_arm_inc_exp[arm_name][inc_id][exp_perm_map[inc_id][r_idx]] for inc_id in order]
            for pos in range(0, len(round_rids), batch_size):
                batches.append(round_rids[pos : pos + batch_size])
        return batches

    trained_arms_out: Dict[str, Any] = {}
    for arm_name in ("Repeat", "Docs", "IrrelDocs"):
        run_tag = f"{backbone_key}-{arm_name}-s{seed}"
        assert backbone_fp() == initial_fp
        torch.cuda.reset_peak_memory_stats()
        t_arm0 = time.monotonic()

        enc_map = enc_by_arm[arm_name]
        batches = build_identical_schedule(arm_name)
        total_steps = len(batches)
        assert total_steps == int(opt_cfg["total_optimizer_steps"])

        net = make_lora(base, seed, opt_cfg)
        net.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        params = [p for p in net.parameters() if p.requires_grad]
        base_lr = float(opt_cfg["learning_rate"])
        warmup_steps = max(1, round(0.10 * total_steps))
        optimizer = torch.optim.AdamW(params, lr=base_lr, weight_decay=float(opt_cfg["weight_decay"]))

        def lr_at(step_1idx: int) -> float:
            if step_1idx <= warmup_steps:
                return base_lr * (step_1idx / float(warmup_steps))
            prog = (step_1idx - warmup_steps) / float(max(1, total_steps - warmup_steps))
            return base_lr * 0.5 * (1.0 + math.cos(math.pi * prog))

        cum_prompt_toks = 0
        cum_sup_toks = 0
        trace = []
        ckpt_records: List[Dict[str, Any]] = []

        for step_idx, rids in enumerate(batches, 1):
            cur_lr = lr_at(step_idx)
            for pg in optimizer.param_groups:
                pg["lr"] = cur_lr
            b_encs = [enc_map[rid] for rid in rids]
            net.train()
            optimizer.zero_grad(set_to_none=True)
            loss_val, sup_n = backward_batch_ce_loss(net, b_encs, micro_bsz=int(opt_cfg["micro_batch_size"]))
            gnorm = float(torch.nn.utils.clip_grad_norm_(params, float(opt_cfg["grad_clip_norm"])))
            assert math.isfinite(gnorm)
            optimizer.step()

            cum_prompt_toks += sum(e["prompt_tokens"] for e in b_encs)
            cum_sup_toks += sup_n
            if step_idx == 1 or step_idx % 15 == 0 or step_idx in cand_steps:
                trace.append({
                    "step": step_idx,
                    "lr": round(cur_lr, 8),
                    "loss": round(loss_val, 6),
                    "grad_norm": round(gnorm, 4),
                    "cum_prompt_tokens": cum_prompt_toks,
                    "cum_supervised_tokens": cum_sup_toks,
                })

            if step_idx in cand_steps:
                net.gradient_checkpointing_disable()
                dev_res = evaluate_rcm_rows(net, tok, backbone_key, rows_dev, "prompt_no_docs")
                dev_nll = compute_dev_target_nll(net, tok, backbone_key, rows_dev, max_seq_len)
                ck_name = f"{run_tag}-step{step_idx:03d}.safetensors"
                ck_path = shared_adap / ck_name
                ck_sha = save_lora_safetensors(net, ck_path)
                ckpt_records.append({
                    "step": step_idx,
                    "file": ck_name,
                    "sha256": ck_sha,
                    "dev_no_docs_correct": dev_res["summary"]["strict_correct"],
                    "dev_no_docs_accuracy_pct": dev_res["summary"]["strict_accuracy_pct"],
                    "dev_no_docs_target_nll": round(dev_nll, 6),
                })
                print(
                    f"  [{run_tag}] step={step_idx}/{total_steps} loss={loss_val:.4f} "
                    f"dev_nodoc={dev_res['summary']['strict_correct']}/{len(rows_dev)} nll={dev_nll:.4f}",
                    flush=True,
                )
                net.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})

        train_wall = time.monotonic() - t_arm0
        peak_vram = int(torch.cuda.max_memory_allocated())
        net.gradient_checkpointing_disable()
        net.unload()
        assert backbone_fp() == initial_fp

        # Select winning checkpoint strictly by:
        #   1) highest dev_no_docs_correct
        #   2) lowest dev_no_docs_target_nll
        #   3) earliest step
        best_ck = sorted(
            ckpt_records,
            key=lambda c: (-c["dev_no_docs_correct"], c["dev_no_docs_target_nll"], c["step"]),
        )[0]

        # Delete unselected intermediate checkpoints on /shared/adapters (keep selected + final step)
        final_step_num = total_steps
        for ck in ckpt_records:
            if ck["step"] not in (best_ck["step"], final_step_num):
                (shared_adap / ck["file"]).unlink(missing_ok=True)

        # Reload selected checkpoint cleanly onto verified frozen base model and run full evaluation suite!
        net_sel = load_lora_safetensors(base, shared_adap / best_ck["file"], best_ck["sha256"], opt_cfg)
        eval_suite = run_full_eval_suite(net_sel, tok, backbone_key, rows_dev, rows_confirm, rows_checklist, rows_cti_rcm)
        net_sel.unload()
        assert backbone_fp() == initial_fp

        # Pre-registered equal-3-exposure sensitivity: if dev selected an earlier step, also evaluate final_step_num!
        final_ck = [c for c in ckpt_records if c["step"] == final_step_num][0]
        if best_ck["step"] == final_step_num:
            final_eval_suite = eval_suite
        else:
            net_fin = load_lora_safetensors(base, shared_adap / final_ck["file"], final_ck["sha256"], opt_cfg)
            final_eval_suite = run_full_eval_suite(net_fin, tok, backbone_key, rows_dev, rows_confirm, rows_checklist, rows_cti_rcm)
            net_fin.unload()
            assert backbone_fp() == initial_fp

        print(
            f"[{run_tag}] SELECTED step={best_ck['step']} | "
            f"confirm_nodoc={eval_suite['confirm_no_docs']['summary']['strict_correct']}/{len(rows_confirm)} "
            f"confirm_doc={eval_suite['confirm_with_blind_docs']['summary']['strict_correct']}/{len(rows_confirm)} "
            f"chk_nodoc={eval_suite['checklist_no_docs']['summary']['strict_correct']}/{len(rows_checklist)} "
            f"rcm={eval_suite['cti_rcm_no_docs']['summary']['strict_correct']}/1000 "
            f"train_s={train_wall:.1f}",
            flush=True,
        )

        trained_arms_out[run_tag] = {
            "run_tag": run_tag,
            "backbone_key": backbone_key,
            "arm": arm_name,
            "seed": seed,
            "total_steps": total_steps,
            "total_prompt_tokens": cum_prompt_toks,
            "total_supervised_tokens": cum_sup_toks,
            "train_wall_seconds": round(train_wall, 3),
            "train_gpu_hours": round(train_wall / 3600.0, 6),
            "peak_cuda_vram_gib": round(peak_vram / 1024**3, 3),
            "candidate_checkpoints": ckpt_records,
            "selected_checkpoint": best_ck,
            "final_step_checkpoint": final_ck,
            "train_trace": trace,
            "evaluations": eval_suite,
            "equal_3exposure_final_step_evaluations": final_eval_suite,
        }

    worker_bundle = {
        "worker_id": worker_id,
        "backbone_key": backbone_key,
        "seed": seed,
        "protocol_sha256": expected_proto_sha,
        "completed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "total_worker_wall_seconds": round(time.monotonic() - t_job0, 3),
        "environment": {
            "gpu_name": gpu_name,
            "gpu_vram_gib": round(total_vram / 1024**3, 3),
            "python": sys.version.split()[0],
            "torch": torch.__version__,
            "transformers": version("transformers"),
            "peft": version("peft"),
            "safetensors": version("safetensors"),
        },
        "backbone_initial_final_fp_match": backbone_fp() == initial_fp,
        "prechecks": prechecks_out,
        "base_evaluation": base_eval_out,
        "trained_arms": trained_arms_out,
    }

    gz_bytes = gzip.compress(json.dumps(worker_bundle, ensure_ascii=False).encode("utf-8"), compresslevel=9)
    fast_write_bytes(shared_out / f"bundle-{worker_id}.json.gz", gz_bytes)
    print(f"STAGE_C_WORKER_COMPLETE id={worker_id} bundle_sha256={sha256_bytes(gz_bytes)} wall_s={worker_bundle['total_worker_wall_seconds']}", flush=True)


if __name__ == "__main__":
    main()
