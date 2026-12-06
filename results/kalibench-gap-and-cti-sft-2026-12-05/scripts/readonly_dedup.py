#!/usr/bin/env python3
"""Isolated read-only cross-set deduplication against sealed official CTI-RCM and CTI-MCQ vaults.

Security & scientific hygiene rules:
1. Opens official_eval_vault/*.tsv strictly read-only and verifies SHA-256 checksums.
2. Never prints, returns, or writes any official test prompt, description, option, or ground-truth label.
3. Returns ONLY candidate IDs that collide on CVE ID, normalized reference URL, 5-word shingle overlap,
   or token Jaccard similarity, plus aggregate audit counts.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Set, Tuple
from urllib.parse import urlparse

P = Path(os.environ.get("CYBERGYM_ARCHIVE_ROOT", "./local_archive"))
VAULT = P / "dec05-kalibench-gap-and-cti-sft/official_eval_vault"

GENERIC_URL_HOSTS = {
    "nvd.nist.gov",
    "cve.mitre.org",
    "www.cve.org",
    "cve.org",
    "cwe.mitre.org",
}

CVE_RE = re.compile(r"\bcve-\d{4}-\d{4,7}\b", re.I)
WORD_RE = re.compile(r"[a-z0-9_]{2,}")


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _norm_url(u: str) -> str | None:
    if not u:
        return None
    try:
        pu = urlparse(u.strip())
    except Exception:
        return None
    host = (pu.netloc or "").lower().removeprefix("www.")
    if not host or host in GENERIC_URL_HOSTS:
        return None
    path = pu.path.rstrip("/").lower()
    if not path:
        return None
    q = f"?{pu.query.lower()}" if "docid=" in (pu.query or "").lower() else ""
    return f"{host}{path}{q}"


STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "has", "have",
    "had", "not", "can", "may", "all", "versions", "version", "prior", "before", "through",
    "including", "vulnerability", "vulnerable", "flaw", "issue", "discovered", "found",
    "detected", "allows", "allow", "allowing", "remote", "authenticated", "unauthenticated",
    "attacker", "attackers", "user", "users", "via", "due", "improper", "insufficient",
    "arbitrary", "makes", "possible", "level", "access", "above", "plugin", "wordpress",
    "function", "component", "affected", "attack", "initiated", "remotely", "exploit",
}


def _tokens_and_shingles(text: str) -> Tuple[Set[str], Set[str]]:
    clean = CVE_RE.sub(" ", text.lower())
    clean = re.sub(r"\b\d+(?:\.\d+)+\b", " ", clean)
    toks = [t for t in WORD_RE.findall(clean) if len(t) >= 3 and t not in STOPWORDS and not t.isdigit()]
    tok_set = set(toks)
    shingles = set()
    if len(toks) >= 5:
        for i in range(len(toks) - 4):
            shingles.add(" ".join(toks[i : i + 5]))
    return tok_set, shingles


def audit_candidates_against_vault(
    candidates: Iterable[Dict[str, Any]],
) -> Dict[str, Any]:
    """Check candidate CVE records against sealed CTI-RCM (1,000) and CTI-MCQ (2,500) vaults.

    Each candidate dict may provide:
      - 'id': str (e.g. CVE-2026-...)
      - 'related_cves': list[str]
      - 'reference_urls': list[str]
      - 'raw_description': str
    Returns ONLY collision flags per candidate ID and aggregate statistics.
    """
    manifest = json.loads((VAULT / "vault-manifest.json").read_text())
    rcm_path = VAULT / "cti-rcm.tsv"
    mcq_path = VAULT / "cti-mcq.tsv"
    assert _sha256_bytes(rcm_path.read_bytes()) == manifest["files"]["cti-rcm.tsv"]["sha256"]
    assert _sha256_bytes(mcq_path.read_bytes()) == manifest["files"]["cti-mcq.tsv"]["sha256"]

    vault_cves: Set[str] = set()
    vault_urls: Set[str] = set()
    shingle_index: Dict[str, List[int]] = {}
    vault_token_sets: List[Set[str]] = []

    def _index_text(txt: str, url: str) -> None:
        for m in CVE_RE.findall(txt):
            vault_cves.add(m.upper())
        for m in CVE_RE.findall(url or ""):
            vault_cves.add(m.upper())
        nu = _norm_url(url)
        if nu:
            vault_urls.add(nu)
        tset, shs = _tokens_and_shingles(txt)
        idx = len(vault_token_sets)
        vault_token_sets.append(tset)
        for sh in shs:
            shingle_index.setdefault(sh, []).append(idx)

    rcm_count = 0
    with rcm_path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            rcm_count += 1
            _index_text(row.get("Description", ""), row.get("URL", ""))

    mcq_count = 0
    with mcq_path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            mcq_count += 1
            combined = " ".join(
                row.get(k, "") for k in ("Question", "Option A", "Option B", "Option C", "Option D")
            )
            _index_text(combined, row.get("URL", ""))

    assert rcm_count == 1000 and mcq_count == 2500

    flagged: Dict[str, str] = {}
    checked = 0
    for cand in candidates:
        checked += 1
        cid = str(cand["id"])
        all_cves = {cid.upper()} | {c.upper() for c in cand.get("related_cves", [])}
        for m in CVE_RE.findall(cand.get("raw_description", "")):
            all_cves.add(m.upper())

        if all_cves & vault_cves:
            flagged[cid] = "exact_cve_id_overlap_with_official_test"
            continue

        cand_urls = {_norm_url(u) for u in cand.get("reference_urls", [])}
        cand_urls.discard(None)
        if cand_urls & vault_urls:
            flagged[cid] = "reference_url_overlap_with_official_test"
            continue

        tset, shs = _tokens_and_shingles(cand.get("raw_description", ""))
        hit_counts: Dict[int, int] = {}
        for sh in shs:
            for v_idx in shingle_index.get(sh, ()):
                hit_counts[v_idx] = hit_counts.get(v_idx, 0) + 1

        near_dup = False
        for v_idx, sh_hits in hit_counts.items():
            if sh_hits >= 3:
                near_dup = True
                break
            if sh_hits >= 1 and len(tset) >= 6 and len(vault_token_sets[v_idx]) >= 6:
                inter = len(tset & vault_token_sets[v_idx])
                union = len(tset | vault_token_sets[v_idx])
                if union > 0 and (inter / union) >= 0.45:
                    near_dup = True
                    break
        if near_dup:
            flagged[cid] = "text_shingle_or_jaccard_near_duplicate_with_official_test"

    return {
        "vault_verified": True,
        "cti_rcm_sha256": manifest["files"]["cti-rcm.tsv"]["sha256"],
        "cti_rcm_rows": rcm_count,
        "cti_mcq_sha256": manifest["files"]["cti-mcq.tsv"]["sha256"],
        "cti_mcq_rows": mcq_count,
        "candidates_checked": checked,
        "overlapping_count": len(flagged),
        "overlapping_ids": flagged,
    }
