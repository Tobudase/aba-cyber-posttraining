#!/usr/bin/env python3
"""Label-blind MITRE CWE v4.20 reference retriever and length-matched irrelevant-doc generator.

CRITICAL ANTI-LEAKAGE INVARIANT:
- Index construction uses ONLY official MITRE CWE v4.20 XML (`cwec_v4.20.xml.zip`), specifically
  entries in NIST/MITRE View-1003 ("Weaknesses for Simplified Mapping of Published Vulnerabilities")
  or with `Mapping_Notes/Usage == "Allowed"` (`Base`/`Class`, plus widely mapped `Allowed` `Variant`s
  whose `Observed_Examples` exist in MITRE XML), folding unindexed micro-variant child text into
  their parent `Base` entry per standard hierarchical IR.
- `BlindCweRetriever.retrieve(description_text, top_k=5)` takes ONLY a sanitized vulnerability
  description string (`str`) and NEVER accepts or accesses any ground-truth CWE label.
- Candidate cards are deterministically permuted by `sha256(description_text)` so rank position #1
  carries no positional shortcut.
"""
from __future__ import annotations

import hashlib
import math
import random
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Set, Tuple

import numpy as np

DEFAULT_CWE_ZIP = Path("<workspace-root>/cybergym-posttrain/.tools/cti-review/cwec_v4.20.xml.zip")

RETRIEVER_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "has", "have",
    "had", "not", "can", "may", "all", "versions", "version", "prior", "before", "through",
    "including", "vulnerability", "vulnerable", "flaw", "issue", "defect", "software", "product",
    "application", "component", "system", "allows", "allow", "allowing", "attacker", "attackers",
    "user", "users", "via", "due", "resulting", "leads", "cause", "causes", "causing", "when",
    "where", "which", "while", "into", "within", "used", "using", "uses", "does", "properly",
    "improper", "improperly", "insufficient", "inadequate", "missing", "lack", "lacks", "could",
    "would", "might", "potentially", "possible", "makes", "certain", "specific", "affected",
}

# Deterministic cue expansion from de-leaked neutral phrases back to technical mechanism concepts
# (depends ONLY on query text tokens, zero label access).
QUERY_CONCEPT_HINTS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:html|browser|dom|web\s+page|frontend|script-rendering|web\s+output)\b", re.I), "web page generation html script browser output encoding"),
    (re.compile(r"\b(?:sql|relational\s+data\s+store|database\s+query|select\s+query|where\s+clause)\b", re.I), "sql command query database element neutralization"),
    (re.compile(r"\b(?:file-path\s+boundary|outside\s+the\s+(?:intended|target|root|restricted)\s+directory|\.\./|parent\s+director\w*)\b", re.I), "pathname restricted directory path traversal relative path"),
    (re.compile(r"\b(?:shell|subshell|command\s+line|system\s*\(|popen|child_process|command-argument)\b", re.I), "os command operating system shell command argument"),
    (re.compile(r"\b(?:outbound\s+(?:server\s+)?request|internal\s+network|127\.0\.0\.1|localhost|metadata\s+service)\b", re.I), "server-side request outbound url internal network"),
    (re.compile(r"\b(?:unvalidated\s+external\s+url\s+redirect|redirect_uri|return_url|location\s+header|redirect\w*\s+to\s+an?\s+(?:external|untrusted))\b", re.I), "url redirection untrusted site open redirect"),
    (re.compile(r"\b(?:missing\s+(?:permission|capability)\s+check|without\s+(?:verifying|checking)\s+(?:permissions?|capabilities|roles?))\b", re.I), "missing authorization permission check access control"),
    (re.compile(r"\b(?:flawed\s+permission\s+enforcement|incorrect\s+(?:role|permission|privilege)|fails?\s+to\s+properly\s+enforce)\b", re.I), "incorrect authorization improper privilege check"),
    (re.compile(r"\b(?:unauthenticated|without\s+authentication|prior\s+login|no\s+authentication)\b", re.I), "missing authentication critical function unauthenticated"),
    (re.compile(r"\b(?:user-controlled\s+(?:record\s+)?key|belonging\s+to\s+another\s+user|other\s+users['’]?\s+(?:records?|data|accounts?)|user_id|account_id)\b", re.I), "authorization bypass user-controlled key object identifier"),
    (re.compile(r"\b(?:beyond-boundary\s+memory\s+read|reads?\s+(?:bytes\s+)?(?:past|beyond)\s+the\s+end|over-?read)\b", re.I), "out-of-bounds read past end buffer"),
    (re.compile(r"\b(?:beyond-boundary\s+memory\s+write|writes?\s+(?:bytes\s+)?(?:past|beyond)\s+the\s+(?:allocated\s+)?end)\b", re.I), "out-of-bounds write past end buffer corruption"),
    (re.compile(r"\b(?:fixed-size\s+stack\s+buffer|stack\s+buffer|local\s+array|strcpy|sprintf)\b", re.I), "stack-based buffer overflow fixed-size stack"),
    (re.compile(r"\b(?:allocated\s+heap\s+buffer|heap\s+buffer|malloc|realloc|calloc)\b", re.I), "heap-based buffer overflow dynamically allocated"),
    (re.compile(r"\b(?:post-deallocation|after\s+(?:it\s+(?:was|is)\s+)?(?:freed|deallocated|released)|dangling\s+pointer)\b", re.I), "use after free freed memory pointer"),
    (re.compile(r"\b(?:null\s+pointer|nullptr|missing\s+null\s+check)\b", re.I), "null pointer dereference"),
    (re.compile(r"\b(?:deserializ\w*|unmarshal\w*|unserialize|object\s+reconstruction\s+from\s+untrusted)\b", re.I), "deserialization of untrusted data serialized object"),
    (re.compile(r"\b(?:dangerous\s+file\s+upload|multipart|file\s+extension|executable\s+file\s+upload)\b", re.I), "unrestricted upload of file with dangerous type"),
    (re.compile(r"\b(?:unsynchronized\s+concurrent|concurrent\s+execution|shared\s+resource|mutex|atomic)\b", re.I), "concurrent execution shared resource improper synchronization race"),
    (re.compile(r"\b(?:tls|x\.509|self-signed|hostname\s+verification|certificate\s+verification)\b", re.I), "improper certificate validation tls ssl"),
    (re.compile(r"\b(?:application\s+logs?|log\s+file|audit\s+log|debug\s+log)\b.*\b(?:password|token|secret|credential)\b", re.I), "insertion of sensitive information into log file"),
    (re.compile(r"\b(?:embedded\s+static\s+secret|default\s+password|built-in\s+(?:key|secret|credential))\b", re.I), "use of hard-coded credentials password cryptographic key"),
    (re.compile(r"\b(?:unencrypted\s+network\s+transmission|plaintext|http\s+instead\s+of\s+https|without\s+tls)\b", re.I), "cleartext transmission of sensitive information"),
    (re.compile(r"\b(?:cryptographic\s+signature|jwt|hmac|signature\s+verification|alg\s*:\s*none)\b", re.I), "improper verification of cryptographic signature"),
    (re.compile(r"\b(?:external\s+(?:dtd|entit\w*)|doctype|xml\s+parser)\b", re.I), "improper restriction of xml external entity reference"),
    (re.compile(r"\b(?:backtracking|regular\s+expression|regex\w*)\b.*\b(?:cpu|hang|excessive|denial)\b", re.I), "inefficient regular expression complexity backtracking"),
    (re.compile(r"\b(?:zero\s+divisor|modulo\s+by\s+zero|denominator\s+is\s+zero)\b", re.I), "divide by zero"),
    (re.compile(r"\b(?:unbounded\s+resource\s+allocation|without\s+limits\s+or\s+throttling|oom|exhaust\w*)\b", re.I), "allocation of resources without limits or throttling"),
]


def _clean_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _truncate_words(s: str, max_words: int) -> str:
    words = s.split()
    if len(words) <= max_words:
        return s
    return " ".join(words[:max_words]).rstrip(",;:") + "."


def _tokenize_for_index(text: str) -> List[str]:
    toks = [
        t for t in re.findall(r"[a-z0-9_]+(?:-[a-z0-9_]+)*", text.lower())
        if len(t) >= 2 and t not in RETRIEVER_STOPWORDS and not t.isdigit()
    ]
    feats = list(toks)
    for i in range(len(toks) - 1):
        feats.append(f"{toks[i]} {toks[i + 1]}")
    return feats


class BlindCweRetriever:
    """Offline TF-IDF retriever over official MITRE CWE v4.20 mapping weaknesses."""

    def __init__(self, cwe_zip_path: Path = DEFAULT_CWE_ZIP) -> None:
        with zipfile.ZipFile(cwe_zip_path) as zf:
            xml_name = [n for n in zf.namelist() if n.endswith(".xml")][0]
            root = ET.fromstring(zf.read(xml_name))
        ns = {"cwe": root.tag.split("}")[0].strip("{")}

        v1003_ids = {"CWE-" + m.attrib["CWE_ID"] for m in root.findall(".//cwe:View[@ID='1003']//cwe:Has_Member", ns)}
        for w in root.findall(".//cwe:Weakness", ns):
            cid = "CWE-" + w.attrib["ID"]
            for rel in w.findall(".//cwe:Related_Weakness", ns):
                if rel.attrib.get("View_ID") == "1003":
                    v1003_ids.add(cid)
                    v1003_ids.add("CWE-" + rel.attrib["CWE_ID"])

        raw_nodes: Dict[str, Dict[str, Any]] = {}
        child_text_for_parent: Dict[str, List[str]] = defaultdict(list)

        for w in root.findall(".//cwe:Weakness", ns):
            cid = "CWE-" + w.attrib["ID"]
            name = _clean_ws(w.attrib.get("Name", ""))
            abstr = w.attrib.get("Abstraction", "")
            status = w.attrib.get("Status", "")
            u_el = w.find("cwe:Mapping_Notes/cwe:Usage", ns)
            usage = u_el.text.strip() if u_el is not None and u_el.text else ""
            if status in ("Deprecated", "Obsolete") or usage in ("Prohibited", "Discouraged"):
                continue

            desc_el = w.find("cwe:Description", ns)
            desc = _clean_ws("".join(desc_el.itertext())) if desc_el is not None else ""
            ext_el = w.find("cwe:Extended_Description", ns)
            ext = _clean_ws("".join(ext_el.itertext())) if ext_el is not None else ""
            alts = [_clean_ws("".join(t.itertext())) for t in w.findall(".//cwe:Alternate_Terms/cwe:Alternate_Term/cwe:Term", ns)]
            obs = [_clean_ws("".join(o.itertext())) for o in w.findall(".//cwe:Observed_Examples/cwe:Observed_Example/cwe:Description", ns)]
            cons = [_clean_ws("".join(c.itertext())) for c in w.findall(".//cwe:Common_Consequences/cwe:Consequence/cwe:Note", ns)]
            parents = [
                "CWE-" + rel.attrib["CWE_ID"]
                for rel in w.findall(".//cwe:Related_Weaknesses/cwe:Related_Weakness", ns)
                if rel.attrib.get("Nature") == "ChildOf" and rel.attrib.get("CWE_ID")
            ]

            # Keep official View-1003 entries, all Allowed/Allowed-with-Review Base/Class entries,
            # and Allowed Variants that have real CVE Observed_Examples in MITRE XML (e.g. CWE-121, CWE-122, CWE-98)
            keep_as_primary = (
                cid in v1003_ids
                or abstr in ("Base", "Class")
                or (abstr == "Variant" and usage == "Allowed" and len(obs) >= 2)
            )
            if not keep_as_primary:
                for p in parents:
                    child_text_for_parent[p].append(f"{name} {' '.join(alts)} {desc}")
                continue

            raw_nodes[cid] = {
                "cwe_id": cid,
                "name": name,
                "abstraction": abstr,
                "usage": usage,
                "in_view_1003": cid in v1003_ids,
                "parents": sorted(set(parents)),
                "desc": desc,
                "ext": ext,
                "alts": alts,
                "obs": obs,
                "cons": cons,
            }

        entries: List[Dict[str, Any]] = []
        for cid, node in raw_nodes.items():
            short_def = _truncate_words(node["desc"], 28)
            scope_src = node["ext"] if node["ext"] else (" ".join(node["cons"][:1]) if node["cons"] else node["desc"])
            scope_note_short = _truncate_words(scope_src, 40)
            folded_children = " ".join(child_text_for_parent.get(cid, [])[:8])

            index_blob = " ".join([
                node["name"], node["name"], node["name"],
                " ".join(node["alts"]), " ".join(node["alts"]),
                node["desc"], node["desc"],
                node["ext"],
                " ".join(node["obs"][:8]),
                " ".join(node["cons"][:3]),
                folded_children,
            ])
            entries.append({
                "cwe_id": cid,
                "name": node["name"],
                "abstraction": node["abstraction"],
                "usage": node["usage"],
                "in_view_1003": node["in_view_1003"],
                "parents": node["parents"],
                "short_def": short_def,
                "scope_note": scope_note_short,
                "brief_line": f"- {cid} ({node['name']}): {short_def}",
                "full_card": f"- {cid} [{node['abstraction']}] {node['name']}: {short_def} Scope & mechanism note: {scope_note_short}",
                "index_blob": index_blob,
            })

        entries.sort(key=lambda x: int(x["cwe_id"].split("-")[1]))
        self.entries = entries
        self.by_id = {e["cwe_id"]: e for e in entries}
        self._build_tfidf_index()

    def _build_tfidf_index(self) -> None:
        n_docs = len(self.entries)
        df: Counter[str] = Counter()
        doc_cnts = []
        for e in self.entries:
            cnt = Counter(_tokenize_for_index(e["index_blob"]))
            doc_cnts.append(cnt)
            for k in cnt:
                df[k] += 1

        vocab: Dict[str, int] = {}
        idf_vals: List[float] = []
        for feat, c in sorted(df.items()):
            if c >= 2 or " " not in feat:
                vocab[feat] = len(vocab)
                idf_vals.append(math.log((1.0 + n_docs) / (1.0 + c)) + 1.0)
        self.vocab = vocab
        self.idf = np.array(idf_vals, dtype=np.float32)

        tmp_d: Dict[int, List[int]] = defaultdict(list)
        tmp_v: Dict[int, List[float]] = defaultdict(list)
        for d_idx, cnt in enumerate(doc_cnts):
            vids = []
            wts = []
            for feat, tf in cnt.items():
                vid = vocab.get(feat)
                if vid is not None:
                    w = (1.0 + math.log(tf)) * float(self.idf[vid])
                    vids.append(vid)
                    wts.append(w)
            if not wts:
                continue
            norm = math.sqrt(sum(w * w for w in wts))
            for vid, w in zip(vids, wts):
                tmp_d[vid].append(d_idx)
                tmp_v[vid].append(w / norm)

        self.postings: Dict[int, Tuple[np.ndarray, np.ndarray]] = {
            vid: (np.array(tmp_d[vid], dtype=np.int32), np.array(tmp_v[vid], dtype=np.float32))
            for vid in tmp_d
        }

    def retrieve(self, sanitized_description: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Retrieve top_k candidate CWE entries strictly from sanitized description text (zero label access)."""
        assert "CWE-" not in sanitized_description.upper(), "Input description must be sanitized before retrieval!"
        expanded_parts = [sanitized_description]
        for pat, hint in QUERY_CONCEPT_HINTS:
            if pat.search(sanitized_description):
                expanded_parts.append(hint)
        query_text = " ".join(expanded_parts)

        q_cnt = Counter(_tokenize_for_index(query_text))
        sims = np.zeros(len(self.entries), dtype=np.float32)
        vids = []
        wts = []
        for feat, tf in q_cnt.items():
            vid = self.vocab.get(feat)
            if vid is not None:
                w = (1.0 + math.log(tf)) * float(self.idf[vid])
                vids.append(vid)
                wts.append(w)
        if wts:
            norm = math.sqrt(sum(w * w for w in wts))
            for vid, w in zip(vids, wts):
                qw = w / norm
                post = self.postings.get(vid)
                if post is not None:
                    d_ids, d_vals = post
                    sims[d_ids] += qw * d_vals

        order = np.argsort(-sims, kind="mergesort")[:top_k]
        picked = [self.entries[int(i)] for i in order]

        # Deterministically permute candidate order seeded ONLY by sha256(sanitized_description)
        seed_int = int(hashlib.sha256(sanitized_description.encode("utf-8")).hexdigest()[:16], 16)
        rng = random.Random(seed_int)
        rng.shuffle(picked)
        return picked

    @staticmethod
    def format_candidate_list_block(cards: Sequence[Dict[str, Any]]) -> str:
        return "Candidate CWE Definitions (retrieved from query text; may or may not contain the true root cause):\n" + "\n".join(
            c["brief_line"] for c in cards
        )

    @staticmethod
    def format_full_reference_block(cards: Sequence[Dict[str, Any]]) -> str:
        return "Reference CWE Documentation (retrieved from query text; match the exact root-cause mechanism rather than surface keywords):\n" + "\n".join(
            c["full_card"] for c in cards
        )
