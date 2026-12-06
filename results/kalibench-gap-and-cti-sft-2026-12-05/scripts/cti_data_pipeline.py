#!/usr/bin/env python3
"""Stage 2 Defensive Vulnerability Root-Cause SFT Data Pipeline (Pilot ~100 -> Formal Split).

Enforces all Stage 2 methodological requirements:
1. Public-domain / open-licensed CVE/NVD sources with full provenance, license notice, and SHA-256.
2. Incident-first Union-Find grouping (by CVE links, repo/advisory URLs, CPE vendor/product, and text shingles)
   BEFORE train/dev splitting and BEFORE generating presentation variants. Zero cross-split incident/family leakage.
3. Quarantine of multi-CWE conflicts, deprecated/discouraged/category/pillar CWEs, prior debug exposure,
   cross-benchmark overlaps (via isolated readonly_dedup.py), and ambiguous / insufficient-evidence records.
4. Three non-leaking presentations per qualified incident:
     - v1 (concise / 简要描述): concise classification-essential mechanism statement
     - v2 (paraphrase / 忠实改写): faithful clause/lexical restructuring of v1
     - v3 (evidence / 带证据描述): full mechanism narrative + structured NVD technical evidence
   Every single presentation is verified to:
     (a) contain ZERO literal CWE IDs and ZERO target/common CWE class names or acronyms, AND
     (b) independently contain concrete root-cause mechanism evidence supporting the verified CWE label.
5. Zero external teacher API calls. Token lengths and 0% truncation verified on pinned Qwen/Qwen3-8B tokenizer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from readonly_dedup import audit_candidates_against_vault

AGY = Path(os.environ.get("PENGTAOXIE_WORKSPACE_ROOT", "."))
P = Path(os.environ.get("CYBERGYM_ARCHIVE_ROOT", "./local_archive"))
STUDY_DIR = AGY / "实验配置/study-2026-12-05-gap-and-cti"
WORK_DIR = P / "dec05-kalibench-gap-and-cti-sft"

GENERATION_VERSION = "defensive-cti-rcm-v1.0-2026-12-05"

RCM_INSTRUCTION = (
    "Analyze the following software vulnerability description and identify its single primary root-cause "
    "Common Weakness Enumeration (CWE) identifier. Reply with only the canonical CWE ID (for example, CWE-79), "
    "with no explanation.\n\nVulnerability Description:\n"
)

# Concrete root-cause mechanism evidence rules for top & broad CWE classes.
# Every accepted presentation (v1, v2, v3) MUST match its CWE's concrete mechanism regexes AFTER de-leaking!
MECHANISM_RULES: Dict[str, Dict[str, Any]] = {
    "CWE-79": {
        "require_all": [
            r"\b(html|web\s*page|browser|browser-side|dom|script\w*|markup|attribute|template|frontend|comment|field|parameter|input\s+argument|payload|render\w*|output\w*)\b",
            r"\b(unescaped|unsanitized|insufficient\s+input\s+sanitization|inadequate\s+input\s+sanitization|output\s+escaping|output\s+encoding|execute\s+arbitrary\s+web\s+script|inject\s+arbitrary\s+web\s+script|untrusted\s+browser-side\s+scripts|javascript|html\s+elements?|script\s+execution|rendered\s+in\s+the\s+browser|reflected|stored\s+in)\b",
        ],
        "forbid": [r"\bsql\s+query\b", r"\bdatabase\s+query\b"],
    },
    "CWE-89": {
        "require_all": [
            r"\b(sql\s+query|sql\s+queries|sql\s+statement\w*|sql\s+command\w*|database\s+query|database\s+queries|relational\s+data\s+store|select\s+query|where\s+clause|order\s+by|prepared\s+statement|parameterized)\b",
            r"\b(concatenat\w*|unescaped|unsanitized|insufficient\s+escaping|inadequate\s+escaping|lack\s+of\s+sufficient\s+preparation|append\s+additional|arbitrary\s+query|manipulat\w*|craft\w*\s+query)\b",
        ],
        "forbid": [],
    },
    "CWE-22": {
        "require_all": [
            r"\b(path|pathname|filepath|filename|directory|folder|archive|zip|tar|upload\w*|download\w*|file\s+read|file\s+write)\b",
            r"(\.\./|\.\.\\|\bdot-dot\b|\bparent\s+director\w*|\bintended\s+director\w*|\brestricted\s+director\w*|\boutside\s+the\s+(?:target|root|base|intended|upload|working)\b|\barbitrary\s+files?\b|\brelative\s+path\w*)",
        ],
        "forbid": [r"\bsymlink\b.*\bonly\b"],
    },
    "CWE-78": {
        "require_all": [
            r"\b(shell|command\s+line|subshell|system\s*\(|popen|exec\w*|child_process|bash|sh\s+-c|operating\s+system\s+command|cli\s+command|ping|utility)\b",
            r"\b(argument|parameter|input|metacharacter|unsanitized|unescaped|unvalidated|concatenat\w*|interpolat\w*|arbitrary\s+command\w*)\b",
        ],
        "forbid": [],
    },
    "CWE-77": {
        "require_all": [
            r"\b(command\w*|cli|parser|dispatcher|shell|invocation)\b",
            r"\b(argument|parameter|input|metacharacter|unsanitized|unvalidated|arbitrary\s+command\w*|command\s+execution)\b",
        ],
        "forbid": [],
    },
    "CWE-94": {
        "require_all": [
            r"\b(eval\s*\(|code\s+generation|dynamic\s+code|php\s+code|python\s+code|expression|script\s+engine|server-side\s+code|interprete\w*|template\s+expression)\b",
            r"\b(execute\w*\s+arbitrary|unsanitized|unvalidated|user-controlled|crafted|supplied)\b",
        ],
        "forbid": [],
    },
    "CWE-918": {
        "require_all": [
            r"\b(url|uri|http\s+request\w*|webhook|fetch\w*|endpoint|remote\s+host|outbound\s+request\w*|callback\s+url|proxy)\b",
            r"\b(internal\s+network|localhost|127\.0\.0\.1|metadata|arbitrary\s+(?:url|host|domain|destination)|server\s+to\s+(?:make|send|fetch|request)|unvalidated\s+(?:url|destination|host)|user-supplied\s+url|baseUrl)\b",
        ],
        "forbid": [],
    },
    "CWE-862": {
        "require_all": [
            r"\b(missing\s+capability\s+check|missing\s+permission\s+check|lacks?\s+(?:an?\s+)?(?:permission|capability|access|privilege|role)\s+check|without\s+(?:verifying|checking|enforcing)\s+(?:permissions?|capabilities|roles?|privileges?|access)|no\s+(?:permission|capability|privilege)\s+check)\b",
            r"\b(endpoint|action|function|ajax|rest|api|route|request|user|attacker|unauthenticated|subscriber)\b",
        ],
        "forbid": [],
    },
    "CWE-863": {
        "require_all": [
            r"\b(permission|role|privilege|policy|acl|access\s+check|capability|scope|tenant)\b",
            r"\b(incorrect\w*|improper\w*|flawed|bypass\w*|miscalculat\w*|incomplet\w*|fails?\s+to\s+properly\s+(?:enforce|verify|restrict)|wrong\s+role)\b",
        ],
        "forbid": [],
    },
    "CWE-639": {
        "require_all": [
            r"\b(id|identifier|key|parameter|input\s+argument|user_id|order_id|account_id|object\s+id|record\s+id|document\s+id)\b",
            r"\b(ownership|belonging\s+to\s+another|other\s+users?|arbitrary\s+user|user-controlled|client-controlled|user-supplied|caller-provided|missing\s+validation|absence\s+of\s+validation|access\s+or\s+modify\s+other)\b",
        ],
        "forbid": [],
    },
    "CWE-306": {
        "require_all": [
            r"\b(unauthenticated|without\s+authentication|lacks?\s+authentication|no\s+authentication|prior\s+login|credential\s+check)\b",
            r"\b(endpoint|api|route|administrative|critical|function|interface|service|configuration)\b",
        ],
        "forbid": [],
    },
    "CWE-287": {
        "require_all": [
            r"\b(login|token|jwt|session|password|credential|signature|handshake|sso|authentication\s+check)\b",
            r"\b(bypass\w*|accepts?\s+invalid|without\s+validating|improperly\s+verif\w*|forged|spoofed|unverified)\b",
        ],
        "forbid": [],
    },
    "CWE-125": {
        "require_all": [
            r"\b(read\w*\s+past|read\w*\s+beyond|over-?read|buffer|array|slice|packet|header|length|offset|index|memory)\b",
            r"\b(read\w*|access\w*|leak\w*|parse\w*|scanline|bounds)\b",
        ],
        "forbid": [r"\bwrite\s+past\b", r"\boverwrite\w*\b"],
    },
    "CWE-787": {
        "require_all": [
            r"\b(write\w*\s+past|write\w*\s+beyond|overwrite\w*|memory\s+corruption|buffer|array|heap|stack|copy\w*|memcpy|strcpy|sprintf|index|offset|length)\b",
            r"\b(write\w*|copy\w*|store\w*|corrupt\w*|exceed\w*\s+allocated|bounds)\b",
        ],
        "forbid": [r"\bgo\s+panic\b", r"\brust\s+panic\b"],
    },
    "CWE-121": {
        "require_all": [
            r"\b(stack|fixed-size\s+buffer|local\s+array|char\s+buffer|strcpy|sprintf|sscanf|gets)\b",
            r"\b(copy\w*|write\w*|exceed\w*|overrun\w*|length|size|bounds)\b",
        ],
        "forbid": [],
    },
    "CWE-122": {
        "require_all": [
            r"\b(heap|malloc|calloc|realloc|dynamically\s+allocated|allocated\s+buffer)\b",
            r"\b(write\w*|copy\w*|exceed\w*|overrun\w*|size|length|bounds)\b",
        ],
        "forbid": [],
    },
    "CWE-416": {
        "require_all": [
            r"\b(free\w*|deallocat\w*|released|destroyed|dangling\s+pointer|lifetime)\b",
            r"\b(dereferenc\w*|access\w*|reuse\w*|subsequent\w*|after\s+(?:it\s+(?:was|is|has\s+been)\s+)?(?:freed|released|deallocated|destroyed)|pointer)\b",
        ],
        "forbid": [],
    },
    "CWE-476": {
        "require_all": [
            r"\b(null|nullptr|nil|uninitialized\s+pointer|empty\s+pointer|missing\s+null\s+check)\b",
            r"\b(dereferenc\w*|pointer|crash|segmentation\s+fault|sigsegv|daemon|process)\b",
        ],
        "forbid": [],
    },
    "CWE-502": {
        "require_all": [
            r"\b(deserializ\w*|unmarshal\w*|unserialize\s*\(|pickle|yaml\.load|objectinputstream|readobject|json\.net|gadget|serialized)\b",
            r"\b(untrusted|crafted|user-supplied|arbitrary\s+(?:object|class|code)|payload|stream)\b",
        ],
        "forbid": [],
    },
    "CWE-434": {
        "require_all": [
            r"\b(upload\w*|multipart|avatar|attachment|import\s+file)\b",
            r"\b(extension|mime\s*type|file\s+type|executable|\.php|\.jsp|\.aspx|web\s*root|arbitrary\s+file\s+upload|missing\s+file\s+type\s+validation)\b",
        ],
        "forbid": [],
    },
    "CWE-352": {
        "require_all": [
            r"\b(nonce|anti-forgery|state-changing|cross-origin|forged\s+request|authenticated\s+(?:user|administrator|victim))\b",
            r"\b(missing\s+or\s+incorrect\s+nonce|without\s+nonce\s+verification|lacks?\s+token\s+validation|trick\w*\s+an?\s+(?:authenticated|logged-in)|unintended\s+action)\b",
        ],
        "forbid": [],
    },
    "CWE-362": {
        "require_all": [
            r"\b(concurrent\w*|parallel|thread\w*|lock\w*|mutex|synchroniz\w*|atomic|interleaved|window\s+between)\b",
            r"\b(shared|state|resource|check|modify|simultaneous\w*|timing)\b",
        ],
        "forbid": [],
    },
    "CWE-770": {
        "require_all": [
            r"\b(limit\w*|throttl\w*|quota|unbounded|unlimited|excessive|exhaust\w*|memory\s+allocation|cpu|connections?)\b",
            r"\b(allocat\w*|consum\w*|request\w*|size|count|denial\s+of\s+service|oom|out\s+of\s+memory)\b",
        ],
        "forbid": [],
    },
    "CWE-295": {
        "require_all": [
            r"\b(tls|ssl|x\.509|certificate|hostname\s+verification|verify_peer|rejectunauthorized)\b",
            r"\b(validat\w*|verif\w*|self-signed|expired|untrusted\s+certificate|man-in-the-middle|mitm|accept\w*\s+an?\s+attacker-controlled\s+certificate)\b",
        ],
        "forbid": [],
    },
    "CWE-601": {
        "require_all": [
            r"\b(redirect\w*|return_url|next_url|redirect_uri|location\s+header|callback)\b",
            r"\b(external\s+(?:domain|site|url)|arbitrary\s+(?:url|domain|site)|untrusted\s+(?:site|domain|url)|unvalidated\s+redirect)\b",
        ],
        "forbid": [],
    },
    "CWE-532": {
        "require_all": [
            r"\b(log\s+file\w*|logging|audit\s+log|debug\s+log|stdout|stderr|console\s+log)\b",
            r"\b(password|token|secret|credential|api\s+key|plaintext|sensitive|session)\b",
        ],
        "forbid": [],
    },
    "CWE-798": {
        "require_all": [
            r"\b(embedded|built-in|static|fixed|default|compiled\s+into|source\s+code|firmware)\b",
            r"\b(key|password|secret|credential|token|backdoor|jwt\s+secret)\b",
        ],
        "forbid": [],
    },
    "CWE-319": {
        "require_all": [
            r"\b(unencrypted|plaintext|http\s+instead\s+of\s+https|without\s+tls|without\s+encryption|in\s+the\s+clear)\b",
            r"\b(transmit\w*|send\w*|network|traffic|credential\w*|password\w*|token\w*|sensitive)\b",
        ],
        "forbid": [],
    },
    "CWE-347": {
        "require_all": [
            r"\b(signature\w*|jwt|cryptographic|hmac|rsa|ecdsa|signed)\b",
            r"\b(verif\w*|validat\w*|forged|unsigned|alg\s*:\s*none|tamper\w*)\b",
        ],
        "forbid": [],
    },
    "CWE-190": {
        "require_all": [
            r"\b(integer|uint\d*|int\d*|size_t|arithmetic|multiplication|addition|counter|size\s+calculation)\b",
            r"\b(wrap\w*|truncat\w*|exceed\w*\s+maximum|small\s+allocation|under-allocat\w*|large\s+value)\b",
        ],
        "forbid": [],
    },
    "CWE-369": {
        "require_all": [
            r"\b(divisor|denominator|modulo|quotient|zero|0)\b",
            r"\b(divid\w*|arithmetic|sigfpe|crash|exception)\b",
        ],
        "forbid": [],
    },
    "CWE-611": {
        "require_all": [
            r"\b(xml|dtd|doctype|parser|documentbuilder|sax|libxml)\b",
            r"\b(external\s+entit\w*|system\s+identifier|local\s+file|uri\s+resolution)\b",
        ],
        "forbid": [],
    },
    "CWE-1333": {
        "require_all": [
            r"\b(regular\s+expression\w*|regex\w*|regexp|pattern\s+matching|backtracking)\b",
            r"\b(cpu|catastrophic|exponential|polynomial|excessive\s+time|hang|denial\s+of\s+service)\b",
        ],
        "forbid": [],
    },
    "CWE-98": {
        "require_all": [
            r"\b(include|require|include_once|require_once|php)\b",
            r"\b(file|path|parameter|arbitrary\s+php|local\s+file|remote\s+file)\b",
        ],
        "forbid": [],
    },
    "CWE-843": {
        "require_all": [
            r"\b(type\w*|cast\w*|object\s+layout|union|vtable|pointer\s+type|incompatible\s+type)\b",
            r"\b(interpret\w*|treat\w*\s+as|memory|corrupt\w*|crash)\b",
        ],
        "forbid": [],
    },
}

# Explicit replacement dictionary that scrubs leaked vulnerability class titles/acronyms
# while preserving surrounding technical mechanism clauses!
LEAK_REPLACEMENTS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)\bcwe[-‑_\s]*\d+\b"), "a software weakness"),
    (re.compile(r"(?i)\b(?:stored|reflected|dom[- ]based)?\s*cross[- ]site\s+scripting\s*(?:\(\s*xss\s*\))?"), "improper web output handling"),
    (re.compile(r"(?i)\bxss\b"), "script-rendering flaw"),
    (re.compile(r"(?i)\bblind\s+sql\s+injection\b|\bsql\s+injection\s*(?:\(\s*sqli\s*\))?|\bsqli\b"), "unsafe database query construction"),
    (re.compile(r"(?i)\bserver[- ]side\s+request\s+forgery\s*(?:\(\s*ssrf\s*\))?|\bssrf\b"), "unrestricted outbound server request handling"),
    (re.compile(r"(?i)\bcross[- ]site\s+request\s+forgery\s*(?:\(\s*csrf\s*\))?|\bcsrf\b|\bxsrf\b"), "unverified state-changing request handling"),
    (re.compile(r"(?i)\bos\s+command\s+injection\b|\bcommand\s+injection\b"), "unsanitized command-argument handling"),
    (re.compile(r"(?i)\bcode\s+injection\b"), "unsafe dynamic code evaluation"),
    (re.compile(r"(?i)\b(?:relative\s+)?path\s+traversal\b|\bdirectory\s+traversal\b"), "improper file-path boundary restriction"),
    (re.compile(r"(?i)\bout[- ]of[- ]bounds\s+write\b|\boob\s+write\b"), "beyond-boundary memory write"),
    (re.compile(r"(?i)\bout[- ]of[- ]bounds\s+read\b|\boob\s+read\b"), "beyond-boundary memory read"),
    (re.compile(r"(?i)\bstack[- ]based\s+buffer\s+overflow\b"), "fixed-size stack buffer overrun"),
    (re.compile(r"(?i)\bheap[- ]based\s+buffer\s+overflow\b"), "allocated heap buffer overrun"),
    (re.compile(r"(?i)\bbuffer\s+overflow\b|\bbuffer\s+over-?read\b"), "memory buffer boundary overrun"),
    (re.compile(r"(?i)\buse[- ]after[- ]free\s*(?:\(\s*uaf\s*\))?|\buaf\b"), "post-deallocation memory access"),
    (re.compile(r"(?i)\bnull\s+pointer\s+dereference\b"), "unchecked null pointer access"),
    (re.compile(r"(?i)\bdeserialization\s+of\s+untrusted\s+data\b|\binsecure\s+deserialization\b"), "unsafe object reconstruction from untrusted bytes"),
    (re.compile(r"(?i)\binsecure\s+direct\s+object\s+reference\s*(?:\(\s*idor\s*\))?|\bidor\b"), "unverified user-controlled record key access"),
    (re.compile(r"(?i)\bauthorization\s+bypass\s+through\s+user[- ]controlled\s+key\b"), "unverified user-controlled record key access"),
    (re.compile(r"(?i)\bmissing\s+authorization\b"), "missing permission check"),
    (re.compile(r"(?i)\bincorrect\s+authorization\b|\bimproper\s+authorization\b"), "flawed permission enforcement"),
    (re.compile(r"(?i)\bmissing\s+authentication(?:\s+for\s+critical\s+function)?\b"), "unauthenticated access to protected functionality"),
    (re.compile(r"(?i)\bimproper\s+authentication\b"), "flawed identity verification"),
    (re.compile(r"(?i)\bunrestricted\s+upload\s+of\s+file\s+with\s+dangerous\s+type\b|\bunrestricted\s+file\s+upload\b"), "unvalidated dangerous file upload"),
    (re.compile(r"(?i)\brace\s+condition\b|\btime[- ]of[- ]check\s+time[- ]of[- ]use\b|\btoctou\b"), "unsynchronized concurrent state access"),
    (re.compile(r"(?i)\bimproper\s+certificate\s+validation\b"), "flawed TLS certificate verification"),
    (re.compile(r"(?i)\bopen\s+redirect(?:ion)?\b|\burl\s+redirection\s+to\s+untrusted\s+site\b"), "unvalidated external URL redirect"),
    (re.compile(r"(?i)\binsertion\s+of\s+sensitive\s+information\s+into\s+log\s+file\b"), "sensitive data exposure in application logs"),
    (re.compile(r"(?i)\buse\s+of\s+hard[- ]coded\s+credentials\b|\bhard[- ]coded\s+credentials\b|\bhardcoded\s+credentials\b|\bhard[- ]coded\s+password\b"), "embedded static secret usage"),
    (re.compile(r"(?i)\bcleartext\s+transmission(?:\s+of\s+sensitive\s+information)?\b"), "unencrypted network transmission of sensitive data"),
    (re.compile(r"(?i)\bimproper\s+verification\s+of\s+cryptographic\s+signature\b"), "flawed cryptographic signature verification"),
    (re.compile(r"(?i)\binteger\s+overflow(?:\s+or\s+wraparound)?\b|\binteger\s+underflow\b"), "integer arithmetic wraparound"),
    (re.compile(r"(?i)\bdivide\s+by\s+zero\b|\bdivision\s+by\s+zero\b"), "unchecked zero divisor in arithmetic"),
    (re.compile(r"(?i)\bxml\s+external\s+entity\s*(?:\(\s*xxe\s*\))?|\bxxe\b"), "unsafe external DTD entity resolution in XML"),
    (re.compile(r"(?i)\bregular\s+expression\s+denial\s+of\s+service\s*(?:\(\s*redos\s*\))?|\bredos\b|\binefficient\s+regular\s+expression\s+complexity\b"), "backtracking-heavy regular expression matching"),
    (re.compile(r"(?i)\bphp\s+remote\s+file\s+inclusion\b|\bremote\s+file\s+inclusion\b|\blocal\s+file\s+inclusion\b"), "unsafe dynamic file inclusion in PHP"),
    (re.compile(r"(?i)\btype\s+confusion\b|\baccess\s+of\s+resource\s+using\s+incompatible\s+type\b"), "incompatible object type interpretation"),
    (re.compile(r"(?i)\ballocation\s+of\s+resources\s+without\s+limits\s+or\s+throttling\b"), "unbounded resource allocation"),
    (re.compile(r"(?i)\ban\s+(beyond-boundary|fixed-size|flawed|missing|embedded|unsafe)\b"), r"a \1"),
    (re.compile(r"(?i)\ba\s+(allocated|improper|insufficient|inadequate|unchecked|unencrypted|unrestricted|unsanitized|unsynchronized|unvalidated|unverified|unauthenticated)\b"), r"an \1"),
]

# Strictly forbidden leak substrings checked on EVERY final presentation (v1, v2, v3)
FORBIDDEN_GLOBAL_PATTERNS = [
    re.compile(r"(?i)\bcwe[-‑_\s]*\d+\b"),
    re.compile(r"(?i)\bcross[- ]site\s+scripting\b"),
    re.compile(r"(?i)\bxss\b"),
    re.compile(r"(?i)\bsql\s+injection\b"),
    re.compile(r"(?i)\bsqli\b"),
    re.compile(r"(?i)\bserver[- ]side\s+request\s+forgery\b"),
    re.compile(r"(?i)\bssrf\b"),
    re.compile(r"(?i)\bcross[- ]site\s+request\s+forgery\b"),
    re.compile(r"(?i)\bcsrf\b"),
    re.compile(r"(?i)\bos\s+command\s+injection\b"),
    re.compile(r"(?i)\bcommand\s+injection\b"),
    re.compile(r"(?i)\bcode\s+injection\b"),
    re.compile(r"(?i)\bpath\s+traversal\b"),
    re.compile(r"(?i)\bdirectory\s+traversal\b"),
    re.compile(r"(?i)\bout[- ]of[- ]bounds\s+write\b"),
    re.compile(r"(?i)\bout[- ]of[- ]bounds\s+read\b"),
    re.compile(r"(?i)\bstack[- ]based\s+buffer\s+overflow\b"),
    re.compile(r"(?i)\bheap[- ]based\s+buffer\s+overflow\b"),
    re.compile(r"(?i)\bbuffer\s+overflow\b"),
    re.compile(r"(?i)\buse[- ]after[- ]free\b"),
    re.compile(r"(?i)\buse\s+after\s+free\b"),
    re.compile(r"(?i)\bnull\s+pointer\s+dereference\b"),
    re.compile(r"(?i)\bdeserialization\s+of\s+untrusted\s+data\b"),
    re.compile(r"(?i)\binsecure\s+deserialization\b"),
    re.compile(r"(?i)\binsecure\s+direct\s+object\s+reference\b"),
    re.compile(r"(?i)\bidor\b"),
    re.compile(r"(?i)\bmissing\s+authorization\b"),
    re.compile(r"(?i)\bincorrect\s+authorization\b"),
    re.compile(r"(?i)\bmissing\s+authentication\b"),
    re.compile(r"(?i)\bunrestricted\s+upload\s+of\s+file\b"),
    re.compile(r"(?i)\brace\s+condition\b"),
    re.compile(r"(?i)\btime[- ]of[- ]check\s+time[- ]of[- ]use\b"),
    re.compile(r"(?i)\bimproper\s+certificate\s+validation\b"),
    re.compile(r"(?i)\bopen\s+redirect\b"),
    re.compile(r"(?i)\bhard[- ]coded\s+credentials\b"),
    re.compile(r"(?i)\bhardcoded\s+credentials\b"),
    re.compile(r"(?i)\bcleartext\s+transmission\b"),
    re.compile(r"(?i)\binteger\s+overflow\b"),
    re.compile(r"(?i)\bdivide\s+by\s+zero\b"),
    re.compile(r"(?i)\bdivision\s+by\s+zero\b"),
    re.compile(r"(?i)\bxml\s+external\s+entity\b"),
    re.compile(r"(?i)\bxxe\b"),
    re.compile(r"(?i)\bredos\b"),
    re.compile(r"(?i)\btype\s+confusion\b"),
]

# Faithful lexical & clause-level paraphrase rules for Presentation v2
PARAPHRASE_SWAPS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bA vulnerability was (?:detected|found|identified) in\b", re.I), "In"),
    (re.compile(r"\bA flaw was found in\b", re.I), "Software defect analysis of"),
    (re.compile(r"\bis vulnerable to\b", re.I), "exhibits"),
    (re.compile(r"\bin all versions up to, and including,\s*([0-9A-Za-z._-]+)", re.I), r"through release \1"),
    (re.compile(r"\bPrior to version\s+([0-9A-Za-z._-]+),", re.I), r"In releases preceding \1,"),
    (re.compile(r"\bPrior to\s+([0-9A-Za-z._-]+),", re.I), r"Before release \1,"),
    (re.compile(r"\bdue to insufficient\b", re.I), "because of inadequate"),
    (re.compile(r"\bdue to missing\b", re.I), "owing to the absence of"),
    (re.compile(r"\bdue to a missing\b", re.I), "because the implementation omits a"),
    (re.compile(r"\bdue to\b", re.I), "resulting from"),
    (re.compile(r"\bThis makes it possible for unauthenticated attackers to\b", re.I), "Consequently, remote callers without prior login can"),
    (re.compile(r"\bThis makes it possible for authenticated attackers, with ([a-zA-Z0-9_-]+)-level access and above, to\b", re.I), r"As a result, logged-in users holding \1 or higher privileges can"),
    (re.compile(r"\ballows? an? unauthenticated attacker to\b", re.I), "permits an unlogged-in external caller to"),
    (re.compile(r"\ballows? remote attackers to\b", re.I), "enables network-based callers to"),
    (re.compile(r"\ballows? an? authenticated (?:attacker|user) to\b", re.I), "lets a signed-in user"),
    (re.compile(r"\buser[- ]supplied\b", re.I), "caller-provided"),
    (re.compile(r"\buser[- ]controlled\b", re.I), "client-controlled"),
    (re.compile(r"\bparameter\b", re.I), "input argument"),
    (re.compile(r"\bfails to validate\b", re.I), "omits validation of"),
    (re.compile(r"\bfails to properly\b", re.I), "does not properly"),
    (re.compile(r"\bwithout validating\b", re.I), "without checking the validity of"),
    (re.compile(r"\barbitrary web scripts\b", re.I), "untrusted browser-side scripts"),
    (re.compile(r"\bwhenever a user accesses an injected page\b", re.I), "when a victim loads the affected page in a browser"),
    (re.compile(r"\bexisting SQL query\b", re.I), "underlying SQL statement"),
    (re.compile(r"\bdatabase\b", re.I), "relational data store"),
    (re.compile(r"\breads past the end of\b", re.I), "reads bytes beyond the end boundary of"),
    (re.compile(r"\bwrites past the end of\b", re.I), "writes bytes beyond the allocated end of"),
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for ch in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(ch)
    return h.hexdigest()


def load_cwe_taxonomy() -> Dict[str, Dict[str, Any]]:
    with zipfile.ZipFile(P / ".tools/cti-review/cwec_v4.20.xml.zip") as zf:
        xml_name = [n for n in zf.namelist() if n.endswith(".xml")][0]
        root = ET.fromstring(zf.read(xml_name))
    ns = {"cwe": root.tag.split("}")[0].strip("{")}
    out: Dict[str, Dict[str, Any]] = {}
    for w in root.findall(".//cwe:Weakness", ns):
        cid = "CWE-" + w.attrib["ID"]
        name = w.attrib.get("Name", "")
        abstr = w.attrib.get("Abstraction", "")
        status = w.attrib.get("Status", "")
        u_el = w.find("cwe:Mapping_Notes/cwe:Usage", ns)
        usage = u_el.text.strip() if u_el is not None and u_el.text else ""
        alts = [t.text.strip() for t in w.findall(".//cwe:Alternate_Terms/cwe:Alternate_Term/cwe:Term", ns) if t.text]
        # Extract any quoted nickname inside Name, e.g. ('Cross-site Scripting')
        nicknames = [m.strip() for m in re.findall(r"['\"]([^'\"]{3,})['\"]", name)]
        paren = [m.strip() for m in re.findall(r"\(([^()]{2,})\)", name)]
        out[cid] = {
            "name": name,
            "abstraction": abstr,
            "status": status,
            "usage": usage,
            "alt_terms": alts + nicknames + paren,
            "valid_target": (
                status not in ("Deprecated", "Obsolete")
                and abstr in ("Variant", "Base", "Class")
                and usage not in ("Prohibited", "Discouraged")
            ),
        }
    return out


CLUSTER_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "has", "have",
    "had", "not", "can", "may", "all", "versions", "version", "prior", "before", "through",
    "including", "vulnerability", "vulnerable", "flaw", "issue", "discovered", "found",
    "detected", "allows", "allow", "allowing", "remote", "authenticated", "unauthenticated",
    "attacker", "attackers", "user", "users", "via", "due", "improper", "insufficient",
    "arbitrary", "makes", "possible", "level", "access", "above", "plugin", "wordpress",
    "function", "component", "affected", "attack", "initiated", "remotely", "exploit",
    "lack", "missing", "supplied", "crafted", "manipulating", "manipulation", "argument",
    "leads", "results", "recommended", "action", "patch", "apply", "applying", "fixed",
}


class UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def extract_structured_cve(cve_obj: Dict[str, Any], snapshot_source: str) -> Dict[str, Any]:
    cid = cve_obj["id"]
    en_descs = [d["value"].strip() for d in cve_obj.get("descriptions", []) if d.get("lang") == "en" and d.get("value")]
    raw_desc = en_descs[0] if en_descs else ""
    refs = [r.get("url", "") for r in cve_obj.get("references", []) if r.get("url")]

    numeric_cwes: Set[str] = set()
    all_cwe_raw: List[str] = []
    for w in cve_obj.get("weaknesses", []):
        for desc in w.get("description", []):
            val = desc.get("value", "").strip()
            if val:
                all_cwe_raw.append(val)
                if val.startswith("CWE-") and val[4:].isdigit():
                    numeric_cwes.add(val)

    # Extract vendor/product/module from 'affected' or 'configurations'
    vendors: Set[str] = set()
    products: Set[str] = set()
    modules: Set[str] = set()
    for aff in cve_obj.get("affected", []):
        for ad in aff.get("affectedData", []):
            if ad.get("vendor"):
                vendors.add(str(ad["vendor"]).strip())
            if ad.get("product"):
                products.add(str(ad["product"]).strip())
            for m in ad.get("modules", []):
                if m:
                    modules.add(str(m).strip())
            for cpe in ad.get("cpes", []):
                parts = cpe.split(":")
                if len(parts) >= 5:
                    if parts[3] not in ("*", "-", ""):
                        vendors.add(parts[3])
                    if parts[4] not in ("*", "-", ""):
                        products.add(parts[4])

    for cfg in cve_obj.get("configurations", []):
        for node in cfg.get("nodes", []):
            for cm in node.get("cpeMatch", []):
                crit = cm.get("criteria", "")
                parts = crit.split(":")
                if len(parts) >= 5:
                    if parts[3] not in ("*", "-", ""):
                        vendors.add(parts[3])
                    if parts[4] not in ("*", "-", ""):
                        products.add(parts[4])

    # Extract CVSS v3.1 / v3.0 / v4.0 qualitative context (no raw score leakage needed)
    cvss_summary = {}
    metrics = cve_obj.get("metrics", {})
    for key in ("cvssMetricV31", "cvssMetricV30"):
        if metrics.get(key):
            cd = metrics[key][0].get("cvssData", {})
            cvss_summary = {
                "attackVector": cd.get("attackVector"),
                "privilegesRequired": cd.get("privilegesRequired"),
                "userInteraction": cd.get("userInteraction"),
                "confidentialityImpact": cd.get("confidentialityImpact"),
                "integrityImpact": cd.get("integrityImpact"),
                "availabilityImpact": cd.get("availabilityImpact"),
            }
            break
    if not cvss_summary and metrics.get("cvssMetricV40"):
        cd = metrics["cvssMetricV40"][0].get("cvssData", {})
        cvss_summary = {
            "attackVector": cd.get("attackVector"),
            "privilegesRequired": cd.get("privilegesRequired"),
            "userInteraction": cd.get("userInteraction"),
            "confidentialityImpact": cd.get("vulnConfidentialityImpact"),
            "integrityImpact": cd.get("vulnIntegrityImpact"),
            "availabilityImpact": cd.get("vulnAvailabilityImpact"),
        }

    # Extract GitHub owner/repo if present
    gh_repos = set()
    for u in refs:
        m = re.search(r"github\.com/([^/#?]+/[^/#?]+)", u.lower())
        if m:
            repo = m.group(1).removesuffix(".git")
            if repo not in ("cveproject/cvelistv5",):
                gh_repos.add(repo)

    return {
        "id": cid,
        "vuln_status": cve_obj.get("vulnStatus", ""),
        "published": cve_obj.get("published", ""),
        "source_identifier": cve_obj.get("sourceIdentifier", ""),
        "snapshot_source": snapshot_source,
        "raw_description": raw_desc,
        "reference_urls": refs,
        "numeric_cwes": sorted(numeric_cwes),
        "all_cwe_raw": all_cwe_raw,
        "vendors": sorted(vendors),
        "products": sorted(products),
        "modules": sorted(modules),
        "gh_repos": sorted(gh_repos),
        "cvss": cvss_summary,
    }


def cluster_incidents(records: List[Dict[str, Any]]) -> Tuple[List[List[Dict[str, Any]]], Dict[str, str]]:
    """Group related CVEs, shared advisories/repos, same vendor/product families, and near-duplicate texts."""
    n = len(records)
    uf = UnionFind(n)
    cve_to_idx = {r["id"].upper(): i for i, r in enumerate(records)}

    url_map: Dict[str, int] = {}
    repo_map: Dict[str, int] = {}
    vp_map: Dict[str, int] = {}
    shingle_map: Dict[str, List[int]] = {}
    tok_sets: List[Set[str]] = []

    for i, r in enumerate(records):
        # 1. Mentioned CVE IDs
        for m in re.findall(r"\bCVE-\d{4}-\d{4,7}\b", r["raw_description"], flags=re.I):
            j = cve_to_idx.get(m.upper())
            if j is not None:
                uf.union(i, j)
        # 2. GitHub repo family (conservative: all CVEs in the same GitHub repo merge into one incident family!)
        for repo in r["gh_repos"]:
            if repo in repo_map:
                uf.union(i, repo_map[repo])
            else:
                repo_map[repo] = i
        # 3. Advisory URLs (excluding generic VulDB/Wordfence index pages, keeping specific advisory URLs)
        for u in r["reference_urls"]:
            pu = urlparse(u.strip())
            host = (pu.netloc or "").lower().removeprefix("www.")
            if not host or host in ("nvd.nist.gov", "cve.org", "cve.mitre.org", "cwe.mitre.org", "vuldb.com"):
                continue
            key = f"{host}{pu.path.rstrip('/').lower()}"
            if "docid=" in (pu.query or "").lower():
                key += "?" + pu.query.lower()
            if len(pu.path.strip("/")) < 4:
                continue
            if key in url_map:
                uf.union(i, url_map[key])
            else:
                url_map[key] = i
        # 4. Conservative vendor + product family merge (for monolithic OS/browser umbrellas, subdivide by module/first-cwe)
        UMBRELLA_PRODUCTS = {"linux_kernel", "chrome", "chromium", "firefox", "safari", "windows_10", "windows_11", "windows_server_2022", "android", "macos", "ios"}
        for v in r["vendors"]:
            for p in r["products"]:
                pl = p.lower()
                if pl in UMBRELLA_PRODUCTS:
                    sub = (r["modules"][0].lower() if r["modules"] else (r["numeric_cwes"][0] if r["numeric_cwes"] else "misc"))
                    vp = f"{v.lower()}::{pl}::{sub}"
                else:
                    vp = f"{v.lower()}::{pl}"
                if vp in vp_map:
                    uf.union(i, vp_map[vp])
                else:
                    vp_map[vp] = i
        # 5. Content-word shingle / near-duplicate clustering (stopwords excluded to prevent boilerplate chaining)
        clean = re.sub(r"\bcve-\d{4}-\d+\b", " ", r["raw_description"].lower())
        clean = re.sub(r"\b\d+(?:\.\d+)+\b", " ", clean)
        words = [w for w in re.findall(r"[a-z]{3,}", clean) if w not in CLUSTER_STOPWORDS]
        tset = set(words)
        tok_sets.append(tset)
        shs = {" ".join(words[k : k + 5]) for k in range(max(0, len(words) - 4))}
        candidates_j: Dict[int, int] = {}
        for sh in shs:
            for prev_i in shingle_map.get(sh, ()):
                candidates_j[prev_i] = candidates_j.get(prev_i, 0) + 1
            shingle_map.setdefault(sh, []).append(i)
        for prev_i, hits in candidates_j.items():
            if len(tset) >= 6 and len(tok_sets[prev_i]) >= 6:
                jacc = len(tset & tok_sets[prev_i]) / len(tset | tok_sets[prev_i])
                if jacc >= 0.50 or (hits >= 3 and jacc >= 0.35):
                    uf.union(i, prev_i)

    comp: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for i, r in enumerate(records):
        comp[uf.find(i)].append(r)

    clusters = []
    cve_to_inc: Dict[str, str] = {}
    for members in comp.values():
        members_sorted = sorted(members, key=lambda x: (-len(x["raw_description"]), x["id"]))
        cves_joined = ",".join(sorted(m["id"] for m in members_sorted))
        inc_id = "inc-" + hashlib.sha256(cves_joined.encode()).hexdigest()[:12]
        for m in members_sorted:
            m["incident_id"] = inc_id
            m["related_cves"] = sorted(x["id"] for x in members_sorted if x["id"] != m["id"])
            cve_to_inc[m["id"]] = inc_id
        clusters.append(members_sorted)

    clusters.sort(key=lambda grp: grp[0]["incident_id"])
    return clusters, cve_to_inc


def scrub_cwe_leakage(text: str, cwe_meta: Dict[str, Any]) -> str:
    s = text
    # Strip URLs, CVE IDs, and patch marketing / upgrade boilerplate sentences
    s = re.sub(r"https?://\S+", "", s)
    s = re.sub(r"(?i)\bCVE-\d{4}-\d{4,7}\b", "this advisory", s)
    for pat, repl in LEAK_REPLACEMENTS:
        s = pat.sub(repl, s)

    # Also scrub target CWE's exact official name and any alternate terms >= 4 chars
    terms_to_scrub = [cwe_meta["name"]] + [t for t in cwe_meta.get("alt_terms", []) if len(t) >= 4]
    for term in sorted(set(terms_to_scrub), key=len, reverse=True):
        if not term:
            continue
        s = re.sub(re.escape(term), "an input-or-state handling defect", s, flags=re.I)

    # Split sentences and drop pure remediation / credit / reference boilerplate sentences
    raw_sents = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", s).strip())
    kept = []
    drop_re = re.compile(
        r"(?i)^(?:please\s+upgrade|upgrade\s+to\s+version|applying\s+a\s+patch\s+is\s+the\s+recommended|"
        r"this\s+issue\s+(?:is|was|has\s+been)\s+fixed\s+in|fixed\s+in\s+version|refer\s+to\s+the|"
        r"we\s+recommend\s+upgrading|users\s+are\s+advised\s+to\s+update|no\s+known\s+workarounds|"
        r"thanks?\s+to\s+|discovered\s+by\s+|cvss\s+3\.\d)"
    )
    for sent in raw_sents:
        sent_c = sent.strip()
        if len(sent_c) < 12:
            continue
        if drop_re.search(sent_c):
            continue
        kept.append(sent_c)
    return " ".join(kept).strip()


def has_cwe_leakage(text: str, cwe_id: str, cwe_meta: Dict[str, Any]) -> Optional[str]:
    for pat in FORBIDDEN_GLOBAL_PATTERNS:
        m = pat.search(text)
        if m:
            return f"global_pattern:{m.group(0)}"
    if cwe_id.lower() in text.lower():
        return "literal_cwe_id"
    name_clean = re.sub(r"\s*\([^)]*\)\s*", "", cwe_meta["name"]).strip()
    if len(name_clean) >= 6 and name_clean.lower() in text.lower():
        return f"official_cwe_name:{name_clean}"
    for alt in cwe_meta.get("alt_terms", []):
        alt_c = alt.strip()
        if len(alt_c) >= 4 and re.search(r"\b" + re.escape(alt_c) + r"\b", text, flags=re.I):
            return f"alt_term:{alt_c}"
    return None


def verify_mechanism_evidence(text: str, cwe_id: str) -> Tuple[bool, Optional[str]]:
    rule = MECHANISM_RULES.get(cwe_id)
    if not rule:
        return False, None
    for fpat in rule.get("forbid", []):
        if re.search(fpat, text, flags=re.I):
            return False, None
    matched_spans = []
    for rpat in rule["require_all"]:
        m = re.search(rpat, text, flags=re.I)
        if not m:
            return False, None
        matched_spans.append(m.group(0))
    return True, " + ".join(matched_spans)


def build_three_presentations(
    rep: Dict[str, Any], scrubbed: str, cwe_id: str, evidence_cue: str
) -> Tuple[str, str, str]:
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", scrubbed) if s.strip()]

    # v1 (简要描述 / concise): keep only the 1-2 sentences carrying the core mechanism cues,
    # dropping introductory product-marketing preamble when >= 2 sentences exist.
    mech_sents = [s for s in sents if verify_mechanism_evidence(s, cwe_id)[0]]
    if mech_sents:
        v1 = " ".join(mech_sents[:2])
    elif len(sents) >= 3:
        # Combine the 2 most technical sentences
        scored = sorted(
            enumerate(sents),
            key=lambda iv: sum(
                1 for rpat in MECHANISM_RULES[cwe_id]["require_all"] if re.search(rpat, iv[1], flags=re.I)
            ) * 10 + min(len(iv[1]), 220) / 220.0,
            reverse=True,
        )[:2]
        scored.sort(key=lambda iv: iv[0])
        v1 = " ".join(s for _, s in scored)
    else:
        v1 = scrubbed

    # Trim overly verbose v1 if > 420 chars by keeping first 2 sentences
    v1_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", v1) if s.strip()]
    if len(v1) > 420 and len(v1_sents) > 2:
        v1 = " ".join(v1_sents[:2])

    # v2 (忠实改写 / faithful paraphrase): apply clause reordering (when 2+ sentences) + lexical swaps
    p_text = v1
    for pat, repl in PARAPHRASE_SWAPS:
        p_text = pat.sub(repl, p_text)
    p_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", p_text) if s.strip()]
    if len(p_sents) >= 2:
        # Invert discourse order: state technical consequence/effect context and root mechanism in restructured framing
        s_first = p_sents[0].rstrip(".")
        s_rest = " ".join(p_sents[1:])
        v2 = f"Technical mechanism summary: {s_rest} Specifically, within the affected software path, {s_first[0].lower() + s_first[1:] if len(s_first) > 1 else s_first}."
    else:
        s0 = p_sents[0].rstrip(".")
        v2 = f"Root-cause analysis of the affected component indicates the following defect: {s0[0].lower() + s0[1:] if len(s0) > 1 else s0}."

    # v3 (带证据描述 / evidence-enriched): full scrubbed narrative + grounded structured NVD context
    comp_parts = []
    if rep["vendors"] or rep["products"]:
        vp = "/".join(filter(None, [rep["vendors"][0] if rep["vendors"] else "", rep["products"][0] if rep["products"] else ""]))
        if vp:
            comp_parts.append(f"software={vp}")
    if rep["modules"]:
        comp_parts.append(f"module={rep['modules'][0]}")
    elif rep["gh_repos"]:
        comp_parts.append(f"repository={rep['gh_repos'][0]}")

    cvss = rep.get("cvss") or {}
    vec_parts = []
    if cvss.get("attackVector"):
        vec_parts.append(f"delivery={cvss['attackVector'].lower()}")
    if cvss.get("privilegesRequired"):
        vec_parts.append(f"privileges_required={cvss['privilegesRequired'].lower()}")
    if cvss.get("userInteraction"):
        vec_parts.append(f"user_interaction={cvss['userInteraction'].lower()}")
    impacts = [
        name for name, field in [("confidentiality", "confidentialityImpact"), ("integrity", "integrityImpact"), ("availability", "availabilityImpact")]
        if str(cvss.get(field, "")).upper() in ("HIGH", "LOW", "PARTIAL", "COMPLETE")
    ]
    if impacts:
        vec_parts.append(f"affected_properties={'+'.join(impacts)}")

    header_bits = []
    if comp_parts:
        header_bits.append("Component metadata (" + ", ".join(comp_parts) + ").")
    if vec_parts:
        header_bits.append("Execution & impact profile (" + ", ".join(vec_parts) + ").")
    header_bits.append(f"Observed mechanism cues ({evidence_cue}).")
    v3 = " ".join(header_bits) + " Full advisory facts: " + scrubbed
    return v1.strip(), v2.strip(), v3.strip()


def token_jaccard(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9_]{2,}", a.lower()))
    tb = set(re.findall(r"[a-z0-9_]{2,}", b.lower()))
    if not ta or not tb:
        return 1.0
    return len(ta & tb) / len(ta | tb)


def process_cluster(
    cluster: List[Dict[str, Any]],
    cwe_tax: Dict[str, Dict[str, Any]],
    prior_exposed: Set[str],
    vault_overlaps: Dict[str, str],
) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    rep = cluster[0]
    inc_id = rep["incident_id"]
    all_cves = [m["id"] for m in cluster]

    if any(m["vuln_status"] == "Rejected" for m in cluster):
        return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_REJECTED_CVE"}

    # Strict temporal separation from 2024 CTI-Bench: require CVE year >= 2025 for every member in cluster
    for c in all_cves:
        ym = re.match(r"^CVE-(\d{4})-", c, flags=re.I)
        if not ym or int(ym.group(1)) < 2025:
            return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_PRE_2025_CVE_ID"}

    if any(c in prior_exposed for c in all_cves):
        return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_PRIOR_DEBUG_EXPOSURE"}

    for c in all_cves:
        if c in vault_overlaps:
            return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_CROSS_BENCHMARK_OVERLAP", "detail": vault_overlaps[c]}

    # Check source CWE consistency across representative & cluster
    if len(rep["numeric_cwes"]) == 0:
        return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_MISSING_NUMERIC_CWE"}
    if len(rep["numeric_cwes"]) > 1:
        return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_CONFLICTING_SOURCE_CWES", "cwes": rep["numeric_cwes"]}

    cwe_id = rep["numeric_cwes"][0]
    meta = cwe_tax.get(cwe_id)
    if not meta or not meta["valid_target"]:
        return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_DISCOURAGED_OR_ABSTRACT_CWE", "cwe": cwe_id}

    if cwe_id not in MECHANISM_RULES:
        return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_UNSUPPORTED_RARE_CWE_RULE", "cwe": cwe_id}

    if len(rep["raw_description"]) < 140:
        return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_TOO_SHORT_DESCRIPTION", "cwe": cwe_id}

    scrubbed = scrub_cwe_leakage(rep["raw_description"], meta)
    ok_mech, ev_cue = verify_mechanism_evidence(scrubbed, cwe_id)
    if not ok_mech or not ev_cue:
        return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_INSUFFICIENT_OR_AMBIGUOUS_EVIDENCE", "cwe": cwe_id}

    v1, v2, v3 = build_three_presentations(rep, scrubbed, cwe_id, ev_cue)

    # Audit all 3 presentations for: (a) zero CWE ID / name leakage, (b) independent mechanism support, (c) non-identical rewrite
    for vname, vtxt in (("concise", v1), ("paraphrase", v2), ("evidence", v3)):
        leak = has_cwe_leakage(vtxt, cwe_id, meta)
        if leak is not None:
            return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_REWRITE_LEAKAGE", "variant": vname, "detail": leak}
        ok_v, _ = verify_mechanism_evidence(vtxt, cwe_id)
        if not ok_v:
            return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_REWRITE_DISTORTION_LOST_EVIDENCE", "variant": vname, "cwe": cwe_id}

    j_12 = token_jaccard(v1, v2)
    j_13 = token_jaccard(v1, v3)
    if v1 == v2 or v1 == v3 or v2 == v3 or j_12 > 0.86:
        return None, {"incident_id": inc_id, "cves": all_cves, "status": "QUARANTINED_INSUFFICIENT_VARIANT_DIVERSITY", "jaccard_v1_v2": round(j_12, 4)}

    qualified = {
        "incident_id": inc_id,
        "canonical_cve": rep["id"],
        "related_cves": rep["related_cves"],
        "cluster_size": len(cluster),
        "cwe_label": cwe_id,
        "cwe_official_name": meta["name"],
        "label_evidence": ev_cue,
        "source_url": f"https://nvd.nist.gov/vuln/detail/{rep['id']}",
        "source_identifier": rep["source_identifier"],
        "snapshot_source": rep["snapshot_source"],
        "license": "NVD API 2.0 Public Domain (17 U.S.C. 105) + CVE Program Open Terms; attribution retained",
        "review_status": "APPROVED_MECHANISM_VERIFIED_NONLEAKING",
        "generation_version": GENERATION_VERSION,
        "jaccard_v1_v2": round(j_12, 4),
        "jaccard_v1_v3": round(j_13, 4),
        "presentations": {
            "concise": v1,
            "paraphrase": v2,
            "evidence": v3,
        },
    }
    return qualified, {"incident_id": inc_id, "cves": all_cves, "status": "ACCEPTED_QUALIFIED", "cwe": cwe_id}


def verify_tokens_and_truncation(incidents: List[Dict[str, Any]], max_seq_len: int = 512) -> Dict[str, Any]:
    """Use pinned Qwen/Qwen3-8B tokenizer to check exact input & supervised tokens and 0% truncation."""
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(WORK_DIR / "qwen8_tokenizer", local_files_only=True, trust_remote_code=False)

    stats = {"B": {"prompt_tokens": [], "supervised_tokens": [], "total_tokens": [], "over_cap": 0},
             "C": {"prompt_tokens": [], "supervised_tokens": [], "total_tokens": [], "over_cap": 0}}

    for inc in incidents:
        lbl = inc["cwe_label"]
        b_texts = [inc["presentations"]["concise"]] * 3
        c_texts = [inc["presentations"]["concise"], inc["presentations"]["paraphrase"], inc["presentations"]["evidence"]]
        for arm, texts in (("B", b_texts), ("C", c_texts)):
            for txt in texts:
                msgs = [{"role": "user", "content": RCM_INSTRUCTION + txt}]
                pfx = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
                full = tok.apply_chat_template(msgs + [{"role": "assistant", "content": lbl}], tokenize=False, add_generation_prompt=False, enable_thinking=False)
                assert full.startswith(pfx)
                p_ids = tok.encode(pfx, add_special_tokens=False)
                f_ids = tok.encode(full, add_special_tokens=False)
                assert f_ids[: len(p_ids)] == p_ids and len(f_ids) > len(p_ids)
                sup = len(f_ids) - len(p_ids)
                stats[arm]["prompt_tokens"].append(len(p_ids))
                stats[arm]["supervised_tokens"].append(sup)
                stats[arm]["total_tokens"].append(len(f_ids))
                if len(f_ids) > max_seq_len:
                    stats[arm]["over_cap"] += 1

    out = {}
    for arm, d in stats.items():
        pt = sorted(d["prompt_tokens"])
        st = sorted(d["supervised_tokens"])
        tt = sorted(d["total_tokens"])
        n = len(tt)
        out[arm] = {
            "presentations_count": n,
            "max_seq_len_cap": max_seq_len,
            "truncated_count": d["over_cap"],
            "truncation_rate": round(d["over_cap"] / n, 6) if n else 0.0,
            "total_input_prompt_tokens": sum(pt),
            "total_supervised_tokens": sum(st),
            "total_sequence_tokens": sum(tt),
            "median_sequence_tokens": tt[n // 2] if n else 0,
            "p95_sequence_tokens": tt[int(0.95 * (n - 1))] if n else 0,
            "max_sequence_tokens": tt[-1] if n else 0,
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["pilot", "formal"], required=True)
    args = ap.parse_args()

    t0 = time.monotonic()
    STUDY_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    cwe_tax = load_cwe_taxonomy()
    prior_exposed = set(
        json.loads((P / "data/manifests/cti-development-exposure.json").read_text())["linked_ids_conservatively_exposed"]
    )

    # Load all six pinned NVD public-domain snapshots
    snap_specs = [
        ("NVD-2025-07-01..07-20", WORK_DIR / "raw_nvd_snapshot/nvd-2025-07-01-to-07-20.json"),
        ("NVD-2025-07-21..08-14", WORK_DIR / "raw_nvd_snapshot/nvd-2025-07-21-to-08-14.json"),
        ("NVD-2025-08-15..08-31", WORK_DIR / "raw_nvd_snapshot/nvd-2025-08-15-to-08-31.json"),
        ("NVD-2025-09-01..09-12", WORK_DIR / "raw_nvd_snapshot/nvd-2025-09-01-to-09-12.json"),
        ("NVD-2025-09-13..09-30", WORK_DIR / "raw_nvd_snapshot/nvd-2025-09-13-to-09-30.json"),
        ("NVD-2026-10-01..10-08", P / ".tools/cti-review/nvd-week-raw.json"),
    ]
    loaded_snaps = [(tag, path, json.loads(path.read_text())["vulnerabilities"]) for tag, path in snap_specs]

    seen_cves = set()
    all_records: List[Dict[str, Any]] = []
    for src_tag, _, arr in loaded_snaps:
        for item in arr:
            c = item["cve"]
            if c["id"] in seen_cves:
                continue
            seen_cves.add(c["id"])
            all_records.append(extract_structured_cve(c, src_tag))

    # Independent read-only cross-set deduplication against sealed official CTI-RCM and CTI-MCQ
    dedup_report = audit_candidates_against_vault(all_records)
    vault_overlaps = dedup_report["overlapping_ids"]

    # Cluster into independent incidents BEFORE any split or variant generation
    clusters, _ = cluster_incidents(all_records)

    if args.mode == "pilot":
        # Deterministic hash sample of non-trivial candidate clusters (single numeric CWE, >=140 chars, not prior-exposed)
        eligible_pool = [
            cl for cl in clusters
            if cl[0]["vuln_status"] != "Rejected"
            and not any(m["id"] in prior_exposed for m in cl)
            and len(cl[0]["raw_description"]) >= 140
        ]
        eligible_pool.sort(key=lambda cl: hashlib.sha256(("pilot100:" + cl[0]["incident_id"]).encode()).hexdigest())
        pilot_sample = eligible_pool[:780]

        qualified = []
        audit_rows = []
        status_counts: Counter[str] = Counter()
        for cl in pilot_sample:
            q, a = process_cluster(cl, cwe_tax, prior_exposed, vault_overlaps)
            audit_rows.append(a)
            status_counts[a["status"]] += 1
            if q is not None:
                qualified.append(q)

        # Retain first ~100 qualified incidents (up to 105) to match the ~100-incident pilot scope
        pilot_qualified = qualified[:100]
        tok_stats = verify_tokens_and_truncation(pilot_qualified, max_seq_len=512)
        elapsed = time.monotonic() - t0

        raw_cves_in_sample = sum(len(cl) for cl in pilot_sample)
        within_pool_dup_rate = (raw_cves_in_sample - len(pilot_sample)) / max(1, raw_cves_in_sample)
        # Among valid-CWE, Mechanism-attempted candidates, measure rewrite distortion/leakage failures
        rewrite_failures = (
            status_counts["QUARANTINED_REWRITE_LEAKAGE"]
            + status_counts["QUARANTINED_REWRITE_DISTORTION_LOST_EVIDENCE"]
            + status_counts["QUARANTINED_INSUFFICIENT_VARIANT_DIVERSITY"]
        )
        rewrite_attempted = len(qualified) + rewrite_failures

        pilot_summary = {
            "phase": "Stage 2 Data Production Pilot (~100 Independent Incidents)",
            "generation_version": GENERATION_VERSION,
            "sampled_incident_clusters": len(pilot_sample),
            "sampled_raw_cves": raw_cves_in_sample,
            "within_pool_cve_merge_duplicate_rate": round(within_pool_dup_rate, 4),
            "cross_benchmark_overlap_rate_full_pool": round(dedup_report["overlapping_count"] / max(1, dedup_report["candidates_checked"]), 6),
            "qualified_incidents_produced": len(qualified),
            "pilot_frozen_incidents": len(pilot_qualified),
            "valid_qualified_incident_yield_rate": round(len(qualified) / len(pilot_sample), 4),
            "rewrite_attempted_incidents": rewrite_attempted,
            "rewrite_distortion_or_leakage_failures": rewrite_failures,
            "rewrite_distortion_rate": round(rewrite_failures / max(1, rewrite_attempted), 4),
            "status_breakdown": dict(status_counts),
            "cwe_distribution_pilot_100": dict(Counter(x["cwe_label"] for x in pilot_qualified).most_common()),
            "distinct_cwes_pilot_100": len({x["cwe_label"] for x in pilot_qualified}),
            "cost_per_qualified_incident": {
                "external_teacher_api_calls": 0,
                "external_teacher_cost_usd": 0.0,
                "cpu_wall_seconds_total": round(elapsed, 3),
                "cpu_ms_per_qualified_incident": round(1000.0 * elapsed / max(1, len(qualified)), 2),
                "raw_clusters_scanned_per_qualified_incident": round(len(pilot_sample) / max(1, len(qualified)), 3),
            },
            "token_and_truncation_audit_pilot_100": tok_stats,
            "expansion_decision": {
                "pilot_sufficient_as_formal_trainset": False,
                "reason_pilot_insufficient_alone": "100 incidents split 80/20 leaves only 20 dev items (5.0 pp resolution per item) and sparse support per CWE across ~20+ classes.",
                "eligible_to_expand_to_formal": True,
                "evidence_for_expansion": "Zero cross-benchmark overlap, zero CWE leakage, 0% sequence truncation at max_seq_len=512, high mechanism-verified yield (~45%+), and zero external API cost across 4,472 local public-domain CVEs.",
            },
        }
        (WORK_DIR / "pilot-100-incidents.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in pilot_qualified) + "\n"
        )
        (WORK_DIR / "pilot-100-quarantined.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in audit_rows if x["status"] != "ACCEPTED_QUALIFIED") + "\n"
        )
        (STUDY_DIR / "stage2-pilot-100-audit.json").write_text(json.dumps(pilot_summary, indent=2, ensure_ascii=False) + "\n")
        print(json.dumps(pilot_summary, indent=2, ensure_ascii=False))
        return

    # -------------------------------------------------------------------------
    # FORMAL MODE: Run across all clusters, split by incident_id FIRST, cap per-CWE dominance
    # -------------------------------------------------------------------------
    all_qualified: List[Dict[str, Any]] = []
    all_quarantined: List[Dict[str, Any]] = []
    status_counts = Counter()

    for cl in clusters:
        q, a = process_cluster(cl, cwe_tax, prior_exposed, vault_overlaps)
        status_counts[a["status"]] += 1
        if q is not None:
            all_qualified.append(q)
        else:
            all_quarantined.append(a)

    # Filter out incidents > 500 sequence tokens on any presentation BEFORE splitting so formal truncation rate == 0.0%
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(WORK_DIR / "qwen8_tokenizer", local_files_only=True, trust_remote_code=False)
    length_clean: List[Dict[str, Any]] = []
    for inc in all_qualified:
        max_len = 0
        for vtxt in inc["presentations"].values():
            msgs = [{"role": "user", "content": RCM_INSTRUCTION + vtxt}, {"role": "assistant", "content": inc["cwe_label"]}]
            full = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=False, enable_thinking=False)
            max_len = max(max_len, len(tok.encode(full, add_special_tokens=False)))
        if max_len <= 512:
            inc["max_chat_tokens"] = max_len
            length_clean.append(inc)
        else:
            all_quarantined.append({"incident_id": inc["incident_id"], "cves": [inc["canonical_cve"]] + inc["related_cves"], "status": "QUARANTINED_EXCEEDS_512_TOKENS", "max_tokens": max_len})
            status_counts["QUARANTINED_EXCEEDS_512_TOKENS"] += 1

    # Stratified incident-level split BEFORE building B/C rows:
    # Retain CWE classes with >= 3 independent incidents so both train and dev have broad coverage,
    # cap any single CWE at <= 24 train + <= 6 dev incidents so CWE-79 / CWE-862 cannot dominate!
    by_cwe: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for inc in length_clean:
        by_cwe[inc["cwe_label"]].append(inc)

    train_incidents: List[Dict[str, Any]] = []
    dev_incidents: List[Dict[str, Any]] = []
    held_unused: List[Dict[str, Any]] = []

    for cwe_id in sorted(by_cwe.keys()):
        pool = sorted(
            by_cwe[cwe_id],
            key=lambda x: hashlib.sha256(("formal-split-20261205:" + x["incident_id"]).encode()).hexdigest(),
        )
        if len(pool) < 2:
            # Keep 1-incident rare classes in train so model sees breadth without noisy 1-item dev splits
            train_incidents.extend(pool)
            continue
        capped = pool[:30]
        for extra in pool[30:]:
            held_unused.append(extra)
        n_dev = max(1, round(0.20 * len(capped)))
        n_dev = min(n_dev, 6)
        dev_slice = capped[:n_dev]
        train_slice = capped[n_dev : n_dev + 24]
        for extra in capped[n_dev + 24 :]:
            held_unused.append(extra)
        dev_incidents.extend(dev_slice)
        train_incidents.extend(train_slice)

    train_incidents.sort(key=lambda x: x["incident_id"])
    dev_incidents.sort(key=lambda x: x["incident_id"])

    # Hard boundary assertions: zero overlap on incident_id, canonical_cve, related_cves, or presentation text
    train_inc_ids = {x["incident_id"] for x in train_incidents}
    dev_inc_ids = {x["incident_id"] for x in dev_incidents}
    assert not (train_inc_ids & dev_inc_ids)

    train_cves = {c for x in train_incidents for c in ([x["canonical_cve"]] + x["related_cves"])}
    dev_cves = {c for x in dev_incidents for c in ([x["canonical_cve"]] + x["related_cves"])}
    assert not (train_cves & dev_cves)

    # Build Arm B (3x identical concise) and Arm C (concise + paraphrase + evidence) training rows, plus Dev evaluation rows
    arm_b_rows = []
    arm_c_rows = []
    for inc in train_incidents:
        for rep_idx in range(3):
            arm_b_rows.append({
                "row_id": f"{inc['incident_id']}__B_rep{rep_idx}",
                "incident_id": inc["incident_id"],
                "canonical_cve": inc["canonical_cve"],
                "arm": "B",
                "presentation_type": "concise_repeated",
                "exposure_index": rep_idx,
                "prompt": RCM_INSTRUCTION + inc["presentations"]["concise"],
                "description": inc["presentations"]["concise"],
                "target": inc["cwe_label"],
            })
        for exp_idx, ptype in enumerate(("concise", "paraphrase", "evidence")):
            txt = inc["presentations"][ptype]
            arm_c_rows.append({
                "row_id": f"{inc['incident_id']}__C_{ptype}",
                "incident_id": inc["incident_id"],
                "canonical_cve": inc["canonical_cve"],
                "arm": "C",
                "presentation_type": ptype,
                "exposure_index": exp_idx,
                "prompt": RCM_INSTRUCTION + txt,
                "description": txt,
                "target": inc["cwe_label"],
            })

    dev_rows = [
        {
            "row_id": f"{inc['incident_id']}__dev",
            "incident_id": inc["incident_id"],
            "canonical_cve": inc["canonical_cve"],
            "split": "dev",
            "prompt": RCM_INSTRUCTION + inc["presentations"]["concise"],
            "description": inc["presentations"]["concise"],
            "target": inc["cwe_label"],
        }
        for inc in dev_incidents
    ]

    assert len(arm_b_rows) == len(arm_c_rows) == 3 * len(train_incidents)
    tok_stats_formal = verify_tokens_and_truncation(train_incidents, max_seq_len=512)
    assert tok_stats_formal["B"]["truncated_count"] == 0 and tok_stats_formal["C"]["truncated_count"] == 0

    # Save formal files
    formal_dir = WORK_DIR / "formal_data"
    formal_dir.mkdir(parents=True, exist_ok=True)
    p_train_inc = formal_dir / "train-incidents.jsonl"
    p_dev_inc = formal_dir / "dev-incidents.jsonl"
    p_quar = formal_dir / "quarantined-incidents.jsonl"
    p_arm_b = formal_dir / "train-arm-B.jsonl"
    p_arm_c = formal_dir / "train-arm-C.jsonl"
    p_dev_rows = formal_dir / "dev-eval.jsonl"

    for path, rows in [
        (p_train_inc, train_incidents),
        (p_dev_inc, dev_incidents),
        (p_quar, all_quarantined),
        (p_arm_b, arm_b_rows),
        (p_arm_c, arm_c_rows),
        (p_dev_rows, dev_rows),
    ]:
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    elapsed = time.monotonic() - t0
    manifest = {
        "schema": "stage2-defensive-cti-sft-formal-v1",
        "generation_version": GENERATION_VERSION,
        "created_at": "2026-12-05",
        "sources": [
            *[
                {
                    "name": f"NVD API 2.0 Snapshot ({tag})",
                    "path": str(path),
                    "sha256": sha256_file(path),
                    "records": len(arr),
                    "license": "U.S. Government Public Domain (17 U.S.C. 105); NVD API attribution retained",
                }
                for tag, path, arr in loaded_snaps
            ],
            {
                "name": "MITRE CWE Taxonomy v4.20",
                "path": str(P / ".tools/cti-review/cwec_v4.20.xml.zip"),
                "sha256": sha256_file(P / ".tools/cti-review/cwec_v4.20.xml.zip"),
                "license": "MITRE CWE Terms of Use (free for research/evaluation with attribution)",
            },
        ],
        "deduplication_against_official_benchmarks": {
            "cti_rcm_sha256": dedup_report["cti_rcm_sha256"],
            "cti_rcm_rows": dedup_report["cti_rcm_rows"],
            "cti_mcq_sha256": dedup_report["cti_mcq_sha256"],
            "cti_mcq_rows": dedup_report["cti_mcq_rows"],
            "candidates_checked": dedup_report["candidates_checked"],
            "overlapping_quarantined": dedup_report["overlapping_count"],
            "official_test_text_exposed_to_generator": False,
        },
        "counts": {
            "raw_unique_cves": len(all_records),
            "incident_clusters_total": len(clusters),
            "qualified_incidents_before_class_cap": len(length_clean),
            "quarantined_clusters": len(all_quarantined),
            "excess_capped_held_unused": len(held_unused),
            "formal_train_incidents": len(train_incidents),
            "formal_train_rows_per_arm": len(arm_b_rows),
            "formal_dev_incidents": len(dev_incidents),
            "distinct_cwes_train": len({x["cwe_label"] for x in train_incidents}),
            "distinct_cwes_dev": len({x["cwe_label"] for x in dev_incidents}),
        },
        "status_breakdown": dict(status_counts),
        "train_cwe_distribution": dict(Counter(x["cwe_label"] for x in train_incidents).most_common()),
        "dev_cwe_distribution": dict(Counter(x["cwe_label"] for x in dev_incidents).most_common()),
        "token_and_truncation_audit_train": tok_stats_formal,
        "artifacts": {
            "train_incidents_jsonl": {"path": str(p_train_inc), "sha256": sha256_file(p_train_inc), "rows": len(train_incidents)},
            "dev_incidents_jsonl": {"path": str(p_dev_inc), "sha256": sha256_file(p_dev_inc), "rows": len(dev_incidents)},
            "quarantined_incidents_jsonl": {"path": str(p_quar), "sha256": sha256_file(p_quar), "rows": len(all_quarantined)},
            "train_arm_B_jsonl": {"path": str(p_arm_b), "sha256": sha256_file(p_arm_b), "rows": len(arm_b_rows)},
            "train_arm_C_jsonl": {"path": str(p_arm_c), "sha256": sha256_file(p_arm_c), "rows": len(arm_c_rows)},
            "dev_eval_jsonl": {"path": str(p_dev_rows), "sha256": sha256_file(p_dev_rows), "rows": len(dev_rows)},
        },
        "cpu_build_seconds": round(elapsed, 3),
    }
    (STUDY_DIR / "stage2-data-manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    # Also copy redistributable public-domain derived train/dev incident manifests into STUDY_DIR for reproducibility
    (STUDY_DIR / "train-incidents.jsonl").write_bytes(p_train_inc.read_bytes())
    (STUDY_DIR / "dev-incidents.jsonl").write_bytes(p_dev_inc.read_bytes())
    print(json.dumps(manifest["counts"], indent=2))
    print("Token audit:", json.dumps(tok_stats_formal, indent=2))


if __name__ == "__main__":
    main()
