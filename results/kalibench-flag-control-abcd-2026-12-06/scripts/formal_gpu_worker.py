#!/usr/bin/env python3
"""GPU Worker for Step 1 Formal Audit, Step 2 ABCD Crossover SFT, and Step 3 Extensions.

Reads `/input/job_task.json` and uses cached `/shared/hf_models/{Qwen3-8B, RedSage-Ins, RedSage-K-SFT}`
plus `/shared/runtime-deps.tar` and `/shared/formal_data/*` on `miw113-flag-abcd-rwx-1206`.
Never executes generated CLI commands on the host; outputs raw generations + SHA-256 adapter receipts
to `/shared/results/<phase>/<worker_name>.json.gz` and base64 stdout chunks.
"""
from __future__ import annotations

import base64
import datetime
import gc
import gzip
import hashlib
import io
import json
import math
import os
import random
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

BUF = 16 * 1024 * 1024


def stream_copy_file(src: str | Path, dst: str | Path) -> None:
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f"{dst.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    with open(src, "rb", buffering=BUF) as fs, open(tmp, "wb", buffering=BUF) as fd:
        while True:
            b = fs.read(BUF)
            if not b:
                break
            fd.write(b)
    tmp.replace(dst)


def sha_file(p: str | Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb", buffering=BUF) as f:
        while True:
            b = f.read(BUF)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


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
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.tmp.{os.getpid()}")
    with open(tmp, "wb", buffering=BUF) as f:
        mv = memoryview(data)
        for off in range(0, len(data), BUF):
            f.write(mv[off : off + BUF])
    tmp.replace(p)


def bootstrap_deps(runtime_sha: str) -> None:
    subprocess.run(
        [sys.executable, "-c", "import torch; assert torch.cuda.is_available(); d=torch.cuda.get_device_name(); m=torch.cuda.get_device_properties(0).total_memory/(1024**3); print(f'CUDA: {d} ({m:.1f} GiB)', flush=True); assert m >= 20.0"],
        check=True,
    )
    deps = Path("/scratch/deps")
    if not (deps / "transformers").exists():
        deps.mkdir(parents=True, exist_ok=True)
        raw = fast_read_bytes("/shared/runtime-deps.tar")
        assert hashlib.sha256(raw).hexdigest() == runtime_sha
        with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
            tar.extractall(deps, filter="data")
        del raw
    sys.path.insert(0, str(deps))
    sys.path.insert(0, "/shared/code")


def main() -> None:
    task = json.loads(Path("/input/job_task.json").read_text(encoding="utf-8"))
    bootstrap_deps(task["runtime_archive_sha256"])

    import concurrent.futures
    import peft
    import requests
    import torch
    import torch.nn.functional as F
    import transformers
    from inmemory_cli_verifier import score_cli_prediction
    from peft import LoraConfig, get_peft_model
    from safetensors.torch import load_file, save_file
    from transformers import AutoModelForCausalLM, AutoTokenizer

    EOS_IDS = [151645, 151643]
    EOS_SET = set(EOS_IDS)
    PAD_ID = 151645

    sys_unres = task["prompts"]["system_unrestricted"]
    usr_unres = task["prompts"]["user_unrestricted_template"]
    sys_res = task["prompts"]["system_restricted"]
    usr_hint = task["prompts"]["user_hinted_template"]

    def stage_local_model(mkey: str) -> Path:
        mspec = task["hf_models"][mkey]
        src_dir = Path("/shared/hf_models") / mkey
        dst_dir = Path("/scratch/models") / mkey
        if dst_dir.exists():
            shutil.rmtree(dst_dir)
        dst_dir.mkdir(parents=True, exist_ok=True)

        def fetch_one(fn: str) -> None:
            sp = src_dir / fn
            dp = dst_dir / fn
            exp = mspec["sha256"].get(fn)
            # Small config/tokenizer files (<20 MB): read instantaneously from /shared if cached
            if not fn.endswith(".safetensors") and sp.exists() and sp.stat().st_size > 0:
                stream_copy_file(sp, dp)
                if exp is None or sha_file(dp) == exp:
                    return
            # Large shards: stream at ~350 MB/s from HF CDN to local NVMe, with /shared/hf_models as instant fallback!
            for attempt in range(3):
                try:
                    url = f"https://huggingface.co/{mspec['hf_repo']}/resolve/{mspec['revision']}/{fn}"
                    if attempt:
                        url += f"?download=true&attempt={attempt}"
                    with requests.get(url, stream=True, timeout=(15, 150)) as r:
                        r.raise_for_status()
                        with dp.open("wb") as f:
                            for ch in r.iter_content(8 * 1024 * 1024):
                                if ch:
                                    f.write(ch)
                    if exp is not None:
                        assert sha_file(dp) == exp, f"SHA mismatch {mkey}/{fn}"
                    return
                except Exception:
                    if attempt == 2 and sp.exists():
                        stream_copy_file(sp, dp)
                        if exp is not None:
                            assert sha_file(dp) == exp, f"Fallback SHA mismatch {mkey}/{fn}"
                        return
                    time.sleep(2 * (attempt + 1))
            raise RuntimeError(f"Failed staging {mkey}/{fn}")

        t0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(fetch_one, mspec["files"]))
        print(f"[{task['worker_name']}] Staged {mkey} on local NVMe in {time.time()-t0:.1f}s", flush=True)
        return dst_dir

    def build_messages(query: str, prompt_mode: str, tool: str = "", doc_text: str | None = None) -> List[Dict[str, str]]:
        if prompt_mode == "bare":
            return [
                {"role": "system", "content": sys_unres},
                {"role": "user", "content": usr_unres.format(query=query)},
            ]
        elif prompt_mode in ("hinted_doc", "plus_doc"):
            assert doc_text, f"Missing doc_text for {prompt_mode}"
            allowed_block = f"- {tool}\n\n{doc_text}"
            return [
                {"role": "system", "content": sys_res},
                {"role": "user", "content": usr_hint.format(allowed_tools=allowed_block, query=query)},
            ]
        raise ValueError(f"Unknown prompt_mode: {prompt_mode}")

    def render_prefix(tok: Any, is_qwen: bool, msgs: List[Dict[str, str]]) -> str:
        if is_qwen:
            pfx = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
            assert pfx.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n")
            return pfx
        pfx = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        assert pfx.endswith("<|im_start|>assistant\n") and "<think>" not in pfx
        return pfx

    def encode_sft_item(tok: Any, is_qwen: bool, row: Dict[str, Any]) -> Dict[str, Any]:
        pmode = row.get("prompt_mode", "bare")
        msgs = build_messages(row["query"], pmode, row["tool"], row.get("doc_text"))
        pfx = render_prefix(tok, is_qwen, msgs)
        target_str = f"<output>\n{row['ref_cmd']}\n</output><|im_end|>\n"
        full = pfx + target_str
        p_ids = tok.encode(pfx, add_special_tokens=False)
        f_ids = tok.encode(full, add_special_tokens=False)
        assert f_ids[: len(p_ids)] == p_ids and len(f_ids) > len(p_ids), "BPE boundary violation!"
        assert len(f_ids) <= 1024, f"Training item exceeded 1024 tokens: {len(f_ids)}"
        labels = [-100] * len(p_ids) + f_ids[len(p_ids) :]
        return {
            "input_ids": f_ids,
            "labels": labels,
            "prompt_tokens": len(p_ids),
            "supervised_tokens": len(f_ids) - len(p_ids),
            "is_bare": int(row["is_bare"]),
            "target_str": target_str,
            "row": row,
        }

    def backbone_fingerprint(base_model: Any) -> str:
        h = hashlib.sha256()
        for layer in base_model.model.layers:
            for proj in (layer.self_attn.q_proj, layer.self_attn.v_proj):
                h.update(proj.weight.detach()[::128, ::128].float().cpu().contiguous().numpy().tobytes())
        return h.hexdigest()

    def make_lora(base_model: Any, seed: int) -> Any:
        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
        cfg = LoraConfig(
            task_type="CAUSAL_LM",
            r=16,
            lora_alpha=32,
            lora_dropout=0.0,
            target_modules=["q_proj", "v_proj"],
            bias="none",
        )
        net = get_peft_model(base_model, cfg)
        for p in net.parameters():
            if p.requires_grad:
                p.data = p.data.float()
        return net

    def save_adapter_state(net: Any, dst_path: Path) -> str:
        state = {n: p.detach().cpu().contiguous() for n, p in net.named_parameters() if p.requires_grad}
        tmp = Path("/scratch/_tmp_save.safetensors")
        save_file(state, str(tmp))
        raw = tmp.read_bytes()
        tmp.unlink(missing_ok=True)
        fast_write_bytes(dst_path, raw)
        got = hashlib.sha256(raw).hexdigest()
        assert sha_file(dst_path) == got
        return got

    def load_adapter_into(net: Any, src_path: Path, exp_sha: str) -> None:
        assert sha_file(src_path) == exp_sha
        tmp = Path("/scratch/_tmp_load.safetensors")
        stream_copy_file(src_path, tmp)
        saved = load_file(str(tmp))
        tmp.unlink(missing_ok=True)
        params = {n: p for n, p in net.named_parameters() if p.requires_grad}
        assert set(params.keys()) == set(saved.keys())
        with torch.no_grad():
            for n, p in params.items():
                p.copy_(saved[n].to(device=p.device, dtype=p.dtype))
        net.eval()

    def step_ce_backward(net: Any, batch_enc: List[Dict[str, Any]], micro_bsz: int = 1) -> Tuple[float, int]:
        total_sup = sum(x["supervised_tokens"] for x in batch_enc)
        loss_sum_val = 0.0
        for s in range(0, len(batch_enc), micro_bsz):
            sub = batch_enc[s : s + micro_bsz]
            mlen = max(len(x["input_ids"]) for x in sub)
            bsz = len(sub)
            inp = torch.full((bsz, mlen), PAD_ID, dtype=torch.long, device="cuda")
            att = torch.zeros((bsz, mlen), dtype=torch.long, device="cuda")
            lbl = torch.full((bsz, mlen), -100, dtype=torch.long, device="cuda")
            for i, x in enumerate(sub):
                L = len(x["input_ids"])
                inp[i, :L] = torch.tensor(x["input_ids"], dtype=torch.long, device="cuda")
                att[i, :L] = 1
                lbl[i, :L] = torch.tensor(x["labels"], dtype=torch.long, device="cuda")
            logits = net(input_ids=inp, attention_mask=att, use_cache=False).logits
            sh_logits = logits[:, :-1, :]
            sh_labels = lbl[:, 1:]
            mask = sh_labels != -100
            lsum = F.cross_entropy(sh_logits[mask].float(), sh_labels[mask], reduction="sum")
            (lsum / float(total_sup)).backward()
            loss_sum_val += float(lsum.detach().item())
            del inp, att, lbl, logits, sh_logits, sh_labels, lsum
        return loss_sum_val / float(total_sup), total_sup

    @torch.inference_mode()
    def evaluate_items(tok: Any, net: Any, is_qwen: bool, items: List[Dict[str, Any]], test_mode: str = "bare", bsz: int = 16) -> Dict[str, Any]:
        net.eval()
        t0 = time.time()
        preds: Dict[str, Any] = {}
        behav_hits = 0
        for i in range(0, len(items), bsz):
            batch = items[i : i + bsz]
            prompts = []
            for it in batch:
                doc_txt = it.get("neutral_doc") if test_mode == "plus_doc" else None
                msgs = build_messages(it["query"], "plus_doc" if test_mode == "plus_doc" else "bare", it["tool"], doc_txt)
                prompts.append(render_prefix(tok, is_qwen, msgs))
            ins = tok(prompts, padding=True, add_special_tokens=False, return_tensors="pt").to("cuda")
            out = net.generate(
                **ins,
                max_new_tokens=256,
                do_sample=False,
                temperature=None,
                top_p=None,
                top_k=None,
                eos_token_id=EOS_IDS,
                pad_token_id=PAD_ID,
                use_cache=True,
            )
            plen = ins.input_ids.shape[1]
            seqs = out[:, plen:].tolist()
            del ins, out
            for it, seq in zip(batch, seqs):
                cut = next((idx for idx, tid in enumerate(seq) if tid in EOS_SET), len(seq))
                txt = tok.decode(seq[:cut], skip_special_tokens=False, clean_up_tokenization_spaces=False)
                sc = score_cli_prediction(txt, it)
                behav_hits += sc["behav_ok"]
                preds[it["custom_id"]] = {
                    "text": txt,
                    "tokens": cut,
                    "truncated": cut == 256,
                    **sc,
                }
        return {
            "elapsed_sec": round(time.time() - t0, 2),
            "items_count": len(items),
            "behav_hits": behav_hits,
            "predictions": preds,
        }

    def run_mandatory_prechecks(tok: Any, base_model: Any, is_qwen: bool, fp_ref: str, sample_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        enc = [encode_sft_item(tok, is_qwen, r) for r in sample_rows[:10]]
        # Check 1: exact unmasked decode matches target_str
        for e in enc:
            unmasked = [tid for tid, l in zip(e["input_ids"], e["labels"]) if l != -100]
            dec = tok.decode(unmasked, skip_special_tokens=False, clean_up_tokenization_spaces=False)
            assert dec == e["target_str"], f"Check 1 failed: {dec!r} != {e['target_str']!r}"

        # Check 4: zero-init LoRA identity
        net0 = make_lora(base_model, 3407)
        net0.eval()
        with torch.inference_mode():
            inp_t = torch.tensor([enc[0]["input_ids"]], dtype=torch.long, device="cuda")
            l_lora = net0(input_ids=inp_t, use_cache=False).logits.float()
        net0.unload()
        del net0
        with torch.inference_mode():
            l_base = base_model(input_ids=inp_t, use_cache=False).logits.float()
            max_diff = float((l_lora - l_base).abs().max().item())
        del l_lora, l_base, inp_t
        torch.cuda.empty_cache()
        assert max_diff < 1e-4, f"Check 4 LoRA zero-init diff too high: {max_diff}"
        assert backbone_fingerprint(base_model) == fp_ref

        # Check 3: 10-item mini-overfit to 10/10 behavioral accuracy
        net_ov = make_lora(base_model, 3407)
        net_ov.train()
        opt = torch.optim.AdamW([p for p in net_ov.parameters() if p.requires_grad], lr=1.2e-4, weight_decay=0.0)
        loss_first = None
        loss_last = None
        for st in range(22):
            opt.zero_grad(set_to_none=True)
            lv, _ = step_ce_backward(net_ov, enc, micro_bsz=1)
            torch.nn.utils.clip_grad_norm_([p for p in net_ov.parameters() if p.requires_grad], 1.0)
            opt.step()
            if st == 0:
                loss_first = lv
            loss_last = lv
        ov_eval_items = [{**r, "custom_id": r["train_id"]} for r in sample_rows[:10]]
        ov_res = evaluate_items(tok, net_ov, is_qwen, ov_eval_items, "bare", bsz=10)
        net_ov.unload()
        del net_ov, opt
        torch.cuda.empty_cache()
        assert backbone_fingerprint(base_model) == fp_ref
        assert ov_res["behav_hits"] == 10, f"Mini-overfit reached {ov_res['behav_hits']}/10 (<10)"
        print(f"[{task['worker_name']}] 4/4 Pre-compute checks PASSED (loss {loss_first:.3f}->{loss_last:.4f}, overfit 10/10)", flush=True)
        return {
            "check1_mask_boundary_exact": True,
            "check2_max_seq_len_le_1024": max(len(e["input_ids"]) for e in enc),
            "check3_mini_overfit_10_of_10": {"loss_step0": round(loss_first, 4), "loss_step21": round(loss_last, 5), "hits": ov_res["behav_hits"]},
            "check4_zero_init_max_logit_diff": max_diff,
        }

    def build_stratified_batches(encoded_list: List[Dict[str, Any]], seed: int, epochs: int, batch_size: int = 8) -> List[List[Dict[str, Any]]]:
        """Construct stratified batches of 8 (4 bare + 4 flagged) so every step has exact 50/50 bare ratio."""
        bare = [x for x in encoded_list if x["is_bare"] == 1]
        flagged = [x for x in encoded_list if x["is_bare"] == 0]
        assert len(bare) == len(flagged), f"Unbalanced bare/flagged: {len(bare)} vs {len(flagged)}"
        half_b = batch_size // 2
        batches: List[List[Dict[str, Any]]] = []
        for ep in range(epochs):
            rng = random.Random(seed * 1009 + ep * 37)
            b_shuf = list(bare)
            f_shuf = list(flagged)
            rng.shuffle(b_shuf)
            rng.shuffle(f_shuf)
            for idx in range(0, len(b_shuf), half_b):
                chunk = b_shuf[idx : idx + half_b] + f_shuf[idx : idx + half_b]
                rng.shuffle(chunk)
                batches.append(chunk)
        return batches

    confirm_real = [json.loads(ln) for ln in Path("/shared/formal_data/confirm_real_32tools_512items.jsonl").read_text().splitlines() if ln.strip()]
    confirm_fict_m1 = [json.loads(ln) for ln in Path("/shared/formal_data/confirm_fictional_M1_96items.jsonl").read_text().splitlines() if ln.strip()]
    confirm_fict_m2 = [json.loads(ln) for ln in Path("/shared/formal_data/confirm_fictional_M2_96items.jsonl").read_text().splitlines() if ln.strip()]

    out_bundle: Dict[str, Any] = {
        "phase": task["phase"],
        "worker_name": task["worker_name"],
        "hostname": socket.gethostname(),
        "device": torch.cuda.get_device_name(),
        "runtime": {"pytorch": torch.__version__, "transformers": transformers.__version__, "peft": peft.__version__},
        "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "precompute_checks": None,
        "runs": {},
    }

    if task["phase"] == "step1":
        if task["role"] == "qwen":
            l_dir = stage_local_model("Qwen3-8B")
            tok = AutoTokenizer.from_pretrained(str(l_dir), local_files_only=True, padding_side="left")
            tok.pad_token = tok.eos_token
            base = AutoModelForCausalLM.from_pretrained(str(l_dir), torch_dtype=torch.bfloat16, attn_implementation="sdpa", low_cpu_mem_usage=True, local_files_only=True).to("cuda").eval()
            fp0 = backbone_fingerprint(base)
            out_bundle["runs"]["Base"] = evaluate_items(tok, base, True, confirm_real, "bare")
            if task.get("also_eval_plus_doc"):
                out_bundle["runs"]["Base__plus_doc"] = evaluate_items(tok, base, True, confirm_real, "plus_doc")

            for arm, asha in task["adapters"].items():
                ap = Path("/shared/frozen_adapters") / f"{arm}.safetensors"
                net = make_lora(base, 3407)
                load_adapter_into(net, ap, asha)
                res = evaluate_items(tok, net, True, confirm_real, "bare")
                res["adapter_sha256"] = asha
                out_bundle["runs"][arm] = res
                net.unload()
                del net
                torch.cuda.empty_cache()
                assert backbone_fingerprint(base) == fp0
        elif task["role"] == "rs":
            for mkey in ("RedSage-Ins", "RedSage-K-SFT"):
                l_dir = stage_local_model(mkey)
                tok = AutoTokenizer.from_pretrained(str(l_dir), local_files_only=True, padding_side="left")
                tok.pad_token = tok.eos_token
                net = AutoModelForCausalLM.from_pretrained(str(l_dir), torch_dtype=torch.bfloat16, attn_implementation="sdpa", low_cpu_mem_usage=True, local_files_only=True).to("cuda").eval()
                out_bundle["runs"][mkey] = evaluate_items(tok, net, False, confirm_real, "bare")
                if mkey == "RedSage-Ins":
                    out_bundle["runs"]["RedSage-Ins__plus_doc"] = evaluate_items(tok, net, False, confirm_real, "plus_doc")
                    out_bundle["runs"]["RedSage-Ins__fict_M1"] = evaluate_items(tok, net, False, confirm_fict_m1, "bare")
                    out_bundle["runs"]["RedSage-Ins__fict_M2"] = evaluate_items(tok, net, False, confirm_fict_m2, "bare")
                del net, tok
                gc.collect()
                torch.cuda.empty_cache()
                shutil.rmtree(l_dir, ignore_errors=True)

    elif task["phase"] in ("step2", "step3"):
        bkey = task["backbone_key"]
        is_qwen = (bkey == "Qwen3-8B")
        l_dir = stage_local_model(bkey)
        tok = AutoTokenizer.from_pretrained(str(l_dir), local_files_only=True, padding_side="left")
        tok.pad_token = tok.eos_token
        base = AutoModelForCausalLM.from_pretrained(str(l_dir), torch_dtype=torch.bfloat16, attn_implementation="sdpa", low_cpu_mem_usage=True, local_files_only=True).to("cuda").eval()
        fp0 = backbone_fingerprint(base)

        if task.get("run_prechecks"):
            sample_tr = [json.loads(ln) for ln in Path("/shared/formal_data/train_step2_V1.jsonl").read_text().splitlines() if ln.strip()]
            out_bundle["precompute_checks"] = run_mandatory_prechecks(tok, base, is_qwen, fp0, sample_tr)

        for spec_run in task["sft_runs"]:
            run_id = spec_run["run_id"]
            seed = int(spec_run["seed"])
            tr_rows = [json.loads(ln) for ln in (Path("/shared/formal_data") / spec_run["train_file"]).read_text().splitlines() if ln.strip()]
            dv_rows = [json.loads(ln) for ln in (Path("/shared/formal_data") / spec_run["dev_file"]).read_text().splitlines() if ln.strip()]
            enc_tr = [encode_sft_item(tok, is_qwen, r) for r in tr_rows]
            epochs = int(spec_run["epochs"])
            batches = build_stratified_batches(enc_tr, seed, epochs, batch_size=8)
            total_steps = len(batches)
            assert total_steps == int(spec_run["expected_steps"]), f"Steps {total_steps} != {spec_run['expected_steps']}"

            eval_steps = set(spec_run["eval_steps"])
            lr_max = float(spec_run.get("lr", 5e-5))
            warmup = int(spec_run.get("warmup_steps", 6))

            net = make_lora(base, seed)
            trainable = [p for p in net.parameters() if p.requires_grad]
            opt = torch.optim.AdamW(trainable, lr=lr_max, weight_decay=0.0)

            loss_trace = []
            dev_trace = []
            best_dev_pair = -1
            best_step = total_steps
            best_ckpt_path = Path(f"/scratch/best_{run_id}.safetensors")
            best_sha = ""
            final_sha = ""
            final_ckpt_path = Path("/shared/adapters") / f"{run_id}_step{total_steps}.safetensors"

            t_tr0 = time.time()
            for st_idx, batch_enc in enumerate(batches, 1):
                net.train()
                # LR schedule: linear warmup -> cosine decay to 10%
                if st_idx <= warmup:
                    cur_lr = lr_max * (st_idx / float(warmup))
                else:
                    prog = (st_idx - warmup) / float(max(1, total_steps - warmup))
                    cur_lr = lr_max * (0.1 + 0.9 * 0.5 * (1.0 + math.cos(math.pi * prog)))
                for pg in opt.param_groups:
                    pg["lr"] = cur_lr

                opt.zero_grad(set_to_none=True)
                lv, sup_toks = step_ce_backward(net, batch_enc, micro_bsz=1)
                torch.nn.utils.clip_grad_norm_(trainable, 1.0)
                opt.step()
                loss_trace.append({"step": st_idx, "loss": round(lv, 5), "sup_tokens": sup_toks, "lr": round(cur_lr, 8)})

                if st_idx in eval_steps:
                    dv_res = evaluate_items(tok, net, is_qwen, dv_rows, "bare", bsz=16)
                    # Compute dev pair both-correct out of 32 pairs
                    dv_pairs = {}
                    for d_it in dv_rows:
                        pid = d_it["custom_id"].rsplit("_", 1)[0]
                        side = d_it["custom_id"].rsplit("_", 1)[1]
                        dv_pairs.setdefault(pid, {})[side] = dv_res["predictions"][d_it["custom_id"]]["behav_ok"]
                    pair_hits = sum(1 for v in dv_pairs.values() if v.get("a") == 1 and v.get("b") == 1)
                    dev_trace.append({"step": st_idx, "dev_pair_hits": pair_hits, "dev_item_hits": dv_res["behav_hits"]})
                    print(f"[{task['worker_name']}] {run_id} step {st_idx}/{total_steps}: loss={lv:.4f}, dev_pairs={pair_hits}/{len(dv_pairs)}", flush=True)
                    if pair_hits > best_dev_pair:
                        best_dev_pair = pair_hits
                        best_step = st_idx
                        best_sha = save_adapter_state(net, best_ckpt_path)
                    if st_idx == total_steps:
                        final_sha = save_adapter_state(net, final_ckpt_path)

            tr_elapsed = round(time.time() - t_tr0, 2)
            # Primary evaluation AT FIXED FINAL STEP (`total_steps`)
            real_bare = evaluate_items(tok, net, is_qwen, confirm_real, "bare", bsz=16)
            run_record: Dict[str, Any] = {
                "run_id": run_id,
                "backbone_key": bkey,
                "seed": seed,
                "train_elapsed_sec": tr_elapsed,
                "total_steps": total_steps,
                "total_supervised_tokens": sum(x["sup_tokens"] for x in loss_trace),
                "total_prompt_tokens_epoch1": sum(x["prompt_tokens"] for x in enc_tr),
                "final_step_adapter_sha256": final_sha,
                "best_dev_step": best_step,
                "best_dev_adapter_sha256": best_sha,
                "loss_first": loss_trace[0]["loss"],
                "loss_final": loss_trace[-1]["loss"],
                "loss_trace": loss_trace,
                "dev_trace": dev_trace,
                "eval_fixed_real_bare": real_bare,
            }
            if spec_run.get("eval_fictional_regime"):
                f_items = confirm_fict_m1 if spec_run["eval_fictional_regime"] == "M1" else confirm_fict_m2
                run_record["eval_fixed_fictional_bare"] = evaluate_items(tok, net, is_qwen, f_items, "bare", bsz=16)

            if spec_run.get("eval_plus_doc"):
                run_record["eval_fixed_real_plus_doc"] = evaluate_items(tok, net, is_qwen, confirm_real, "plus_doc", bsz=16)

            if best_step != total_steps:
                load_adapter_into(net, best_ckpt_path, best_sha)
                run_record["eval_devsel_real_bare"] = evaluate_items(tok, net, is_qwen, confirm_real, "bare", bsz=16)
            else:
                run_record["eval_devsel_real_bare"] = None  # Identical to eval_fixed_real_bare!

            best_ckpt_path.unlink(missing_ok=True)
            net.unload()
            del net, opt
            gc.collect()
            torch.cuda.empty_cache()
            assert backbone_fingerprint(base) == fp0, f"Backbone weights drifted after {run_id}!"
            out_bundle["runs"][run_id] = run_record

    out_bundle["finished_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    gz = gzip.compress(json.dumps(out_bundle, ensure_ascii=False).encode("utf-8"), compresslevel=9)
    gz_sha = hashlib.sha256(gz).hexdigest()
    fast_write_bytes(Path("/shared/results") / task["phase"] / f"{task['worker_name']}.json.gz", gz)
    b64 = base64.b64encode(gz).decode("ascii")
    wname = task["worker_name"]
    for idx in range(0, len(b64), 48000):
        print(f"WORKER_BUNDLE_PART {wname} {idx // 48000} {b64[idx : idx + 48000]}", flush=True)
    print(f"WORKER_BUNDLE_END {wname} {gz_sha} {len(gz)}", flush=True)


if __name__ == "__main__":
    main()
