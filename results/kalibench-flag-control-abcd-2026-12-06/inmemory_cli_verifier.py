#!/usr/bin/env python3
"""Restricted Pure-Python In-Memory CLI Behavioral Evaluator & Diagnostic Scorer.

Covers:
- 12 Pilot real offline file-processing tools (completely disjoint from the 32 Formal tools)
- 32 Formal real offline file-processing tools (8 semantic rules x 4 tools)
- 8 Fictional local offline tools (with version-randomized flag->function mappings)

Safety & Scoring Guarantees:
- ZERO subprocess / shell execution: all evaluation runs deterministically in Python memory
  over 3 discriminating virtual-filesystem fixtures per item.
- Explicitly distinguishes:
  * `behav_ok` (primary): output matches reference stdout across all 3 discriminating fixtures
  * `ref_exact_ok` (secondary): canonicalized flag/arg syntax matches the reference command
  * `valid_equiv_ok`: `behav_ok == 1 and ref_exact_ok == 0` (e.g., `--ignore-case` vs `-i`,
    `head -2` vs `head -n 2`, `grep -e pat f` vs `grep pat f`, flag ordering, quoting)
- Classifies every response into an 8-way behavioral diagnostic status:
  `PASS_EXACT_REF`, `PASS_VALID_EQUIV`, `FAIL_OVER_ADDITION`, `FAIL_OMISSION`,
  `FAIL_WRONG_FLAG`, `FAIL_WRONG_POSITIONAL`, `FAIL_WRONG_TOOL`, `FAIL_FORMAT_OR_SYNTAX`.
"""
from __future__ import annotations

import base64
import hashlib
import itertools
import json
import re
import shlex
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

FORMAT_ERROR_TOKEN = "[FORMAT_ERROR]"


def extract_command_from_output(text: str) -> str:
    """Official KaliBench <output>...</output> extractor (verbatim logic from model_score.py)."""
    if text is None:
        return FORMAT_ERROR_TOKEN
    if "</think>" in text:
        text = text.split("</think>")[-1]
    matches = re.findall(r"<output>\s*(.*?)\s*</output>", text, re.S)
    if not matches:
        matches = re.findall(r"```output\s*(.*?)\s*```", text, re.S)
    if "</output>" in text and "<output>" not in text:
        output_block = text.split("</output>")[0].strip()
    elif not matches:
        return FORMAT_ERROR_TOKEN
    else:
        output_block = matches[-1].strip()
    output_block = output_block.replace("[command]", "").strip()
    if output_block.startswith("[") and output_block.endswith("]"):
        output_block = output_block[1:-1].strip()
    return output_block


# =============================================================================
# COMPLETE OPTION GRAMMARS FOR ALL 52 TOOLS (12 PILOT + 32 FORMAL + 8 FICTIONAL)
# Each spec maps every valid short/long alias -> canonical flag token, and lists
# flags that take an argument (`value_flags`).
# =============================================================================
TOOL_GRAMMARS: Dict[str, Dict[str, Any]] = {
    # --- 12 PILOT TOOLS ---
    "wc": {
        "aliases": {"-l": "-l", "--lines": "-l", "-w": "-w", "--words": "-w", "-c": "-c", "--bytes": "-c", "-m": "-m", "--chars": "-m", "-L": "-L", "--max-line-length": "-L"},
        "value_flags": set(),
    },
    "cat": {
        "aliases": {"-n": "-n", "--number": "-n", "-b": "-b", "--number-nonblank": "-b", "-s": "-s", "--squeeze-blank": "-s", "-E": "-E", "--show-ends": "-E", "-T": "-T", "--show-tabs": "-T", "-A": "-A", "--show-all": "-A", "-v": "-v", "--show-nonprinting": "-v", "-u": "-u"},
        "value_flags": set(),
    },
    "paste": {
        "aliases": {"-s": "-s", "--serial": "-s", "-d": "-d", "--delimiters": "-d", "-z": "-z", "--zero-terminated": "-z"},
        "value_flags": {"-d"},
    },
    "expand": {
        "aliases": {"-i": "-i", "--initial": "-i", "-t": "-t", "--tabs": "-t"},
        "value_flags": {"-t"},
    },
    "fold": {
        "aliases": {"-s": "-s", "--spaces": "-s", "-w": "-w", "--width": "-w", "-b": "-b", "--bytes": "-b"},
        "value_flags": {"-w"},
    },
    "jq": {
        "aliases": {"-c": "-c", "--compact-output": "-c", "-r": "-r", "--raw-output": "-r", "-S": "-S", "--sort-keys": "-S", "-n": "-n", "--null-input": "-n", "-s": "-s", "--slurp": "-s", "-e": "-e", "--exit-status": "-e", "-M": "-M", "--monochrome-output": "-M"},
        "value_flags": set(),
    },
    "strings": {
        "aliases": {"-a": "-a", "--all": "-a", "-d": "-d", "--data": "-d", "-f": "-f", "--print-file-name": "-f", "-n": "-n", "--bytes": "-n", "-t": "-t", "--radix": "-t", "-o": "-o"},
        "value_flags": {"-n", "-t"},
    },
    "objdump": {
        "aliases": {"-d": "-d", "--disassemble": "-d", "-D": "-D", "--disassemble-all": "-D", "-r": "-r", "--reloc": "-r", "-S": "-S", "--source": "-S", "-h": "-h", "--section-headers": "-h", "--headers": "-h", "-t": "-t", "--syms": "-t", "-T": "-T", "--dynamic-syms": "-T", "-x": "-x", "--all-headers": "-x", "-f": "-f", "--file-headers": "-f", "-M": "-M", "--disassembler-options": "-M"},
        "value_flags": {"-M"},
    },
    "tar": {
        "aliases": {"-t": "-t", "--list": "-t", "-v": "-v", "--verbose": "-v", "-f": "-f", "--file": "-f", "-z": "-z", "--gzip": "-z", "-j": "-j", "--bzip2": "-j", "-J": "-J", "--xz": "-J", "--numeric-owner": "--numeric-owner", "--utc": "--utc", "-O": "-O", "--to-stdout": "-O", "-x": "-x", "--extract": "-x"},
        "value_flags": {"-f"},
    },
    "bzip2": {
        "aliases": {"-c": "-c", "--stdout": "-c", "--to-stdout": "-c", "-d": "-d", "--decompress": "-d", "--uncompress": "-d", "-z": "-z", "--compress": "-z", "-t": "-t", "--test": "-t", "-k": "-k", "--keep": "-k", "-f": "-f", "--force": "-f", "-q": "-q", "--quiet": "-q", "-v": "-v", "--verbose": "-v", "-1": "-1", "-9": "-9"},
        "value_flags": set(),
    },
    "sha1sum": {
        "aliases": {"-c": "-c", "--check": "-c", "-b": "-b", "--binary": "-b", "-t": "-t", "--text": "-t", "--tag": "--tag", "--quiet": "--quiet", "--status": "--status", "-w": "-w", "--warn": "-w"},
        "value_flags": set(),
    },
    "column": {
        "aliases": {"-t": "-t", "--table": "-t", "-s": "-s", "--separator": "-s", "-o": "-o", "--output-separator": "-o", "-n": "-n", "-x": "-x", "-c": "-c"},
        "value_flags": {"-s", "-o", "-c"},
    },

    # --- 32 FORMAL REAL TOOLS (8 RULES x 4 TOOLS) ---
    # Rule S1: ignore_case (grep, uniq, diff, join)
    "grep": {
        "aliases": {"-i": "-i", "--ignore-case": "-i", "-v": "-v", "--invert-match": "-v", "-c": "-c", "--count": "-c", "-n": "-n", "--line-number": "-n", "-F": "-F", "--fixed-strings": "-F", "-x": "-x", "--line-regexp": "-x", "-w": "-w", "--word-regexp": "-w", "-q": "-q", "--quiet": "-q", "--silent": "-q", "-h": "-h", "--no-filename": "-h", "-H": "-H", "--with-filename": "-H", "-E": "-E", "--extended-regexp": "-E", "-G": "-G", "--basic-regexp": "-G", "-o": "-o", "--only-matching": "-o", "-l": "-l", "--files-with-matches": "-l", "-s": "-s", "--no-messages": "-s", "-e": "-e", "--regexp": "-e", "-r": "-r", "--recursive": "-r"},
        "value_flags": {"-e"},
    },
    "uniq": {
        "aliases": {"-i": "-i", "--ignore-case": "-i", "-c": "-c", "--count": "-c", "-d": "-d", "--repeated": "-d", "-u": "-u", "--unique": "-u", "-D": "-D", "--all-repeated": "-D", "-f": "-f", "--skip-fields": "-f", "-s": "-s", "--skip-chars": "-s", "-w": "-w", "--check-chars": "-w"},
        "value_flags": {"-f", "-s", "-w"},
    },
    "diff": {
        "aliases": {"-i": "-i", "--ignore-case": "-i", "-q": "-q", "--brief": "-q", "-s": "-s", "--report-identical-files": "-s", "-b": "-b", "--ignore-space-change": "-b", "-w": "-w", "--ignore-all-space": "-w", "-B": "-B", "--ignore-blank-lines": "-B", "-u": "-u", "--unified": "-u", "-c": "-c", "--context": "-c", "-y": "-y", "--side-by-side": "-y", "-r": "-r", "--recursive": "-r"},
        "value_flags": set(),
    },
    "join": {
        "aliases": {"-i": "-i", "--ignore-case": "-i", "-t": "-t", "-a": "-a", "-v": "-v", "-1": "-1", "-2": "-2", "-e": "-e", "-o": "-o", "--header": "--header", "--nocheck-order": "--nocheck-order"},
        "value_flags": {"-t", "-a", "-v", "-1", "-2", "-e", "-o"},
    },

    # Rule S2: reverse_order (sort, ls, nm, tree)
    "sort": {
        "aliases": {"-r": "-r", "--reverse": "-r", "-n": "-n", "--numeric-sort": "-n", "-u": "-u", "--unique": "-u", "-f": "-f", "--ignore-case": "-f", "-b": "-b", "--ignore-leading-blanks": "-b", "-k": "-k", "--key": "-k", "-t": "-t", "--field-separator": "-t", "-c": "-c", "--check": "-c", "-V": "-V", "--version-sort": "-V", "-h": "-h", "--human-numeric-sort": "-h", "-s": "-s", "--stable": "-s"},
        "value_flags": {"-k", "-t"},
    },
    "ls": {
        "aliases": {"-r": "-r", "--reverse": "-r", "-a": "-a", "--all": "-a", "-A": "-A", "--almost-all": "-A", "-l": "-l", "-1": "-1", "-F": "-F", "--classify": "-F", "-d": "-d", "--directory": "-d", "-h": "-h", "--human-readable": "-h", "-S": "-S", "-t": "-t", "-R": "-R", "--recursive": "-R", "-i": "-i", "--inode": "-i", "-n": "-n", "--numeric-uid-gid": "-n"},
        "value_flags": set(),
    },
    "nm": {
        "aliases": {"-r": "-r", "--reverse-sort": "-r", "-n": "-n", "--numeric-sort": "-n", "-u": "-u", "--undefined-only": "-u", "-g": "-g", "--extern-only": "-g", "-a": "-a", "--debug-syms": "-a", "-p": "-p", "--no-sort": "-p", "-D": "-D", "--dynamic": "-D", "-C": "-C", "--demangle": "-C", "-P": "-P", "--portability": "-P"},
        "value_flags": set(),
    },
    "tree": {
        "aliases": {"-r": "-r", "-d": "-d", "-a": "-a", "-f": "-f", "-i": "-i", "-L": "-L", "-s": "-s", "-h": "-h", "--noreport": "--noreport", "-p": "-p"},
        "value_flags": {"-L"},
    },

    # Rule S3: invert_or_complement (rg, cut, comm, ag)
    "rg": {
        "aliases": {"-v": "-v", "--invert-match": "-v", "-i": "-i", "--ignore-case": "-i", "-c": "-c", "--count": "-c", "-n": "-n", "--line-number": "-n", "-N": "-N", "--no-line-number": "-N", "-F": "-F", "--fixed-strings": "-F", "-w": "-w", "--word-regexp": "-w", "-x": "-x", "--line-regexp": "-x", "-l": "-l", "--files-with-matches": "-l", "-o": "-o", "--only-matching": "-o", "-q": "-q", "--quiet": "-q", "-e": "-e", "--regexp": "-e", "-I": "-I", "--no-filename": "-I", "-L": "-L", "--follow": "-L", "-u": "-u", "--hidden": "--hidden"},
        "value_flags": {"-e"},
    },
    "cut": {
        "aliases": {"--complement": "--complement", "-s": "-s", "--only-delimited": "-s", "-d": "-d", "--delimiter": "-d", "-f": "-f", "--fields": "-f", "-c": "-c", "--characters": "-c", "-b": "-b", "--bytes": "-b", "--output-delimiter": "--output-delimiter"},
        "value_flags": {"-d", "-f", "-c", "-b", "--output-delimiter"},
    },
    "comm": {
        "aliases": {"-1": "-1", "-2": "-2", "-3": "-3", "--total": "--total", "--nocheck-order": "--nocheck-order", "--check-order": "--check-order", "-z": "-z", "--zero-terminated": "-z"},
        "value_flags": set(),
    },
    "ag": {
        "aliases": {"-v": "-v", "--invert-match": "-v", "-i": "-i", "--ignore-case": "-i", "-c": "-c", "--count": "-c", "-Q": "-Q", "--literal": "-Q", "-w": "-w", "--word-regexp": "-w", "-l": "-l", "--files-with-matches": "-l", "-o": "-o", "--only-matching": "-o", "--nonumbers": "--nonumbers", "--nofilename": "--nofilename", "-s": "-s", "--case-sensitive": "-s"},
        "value_flags": set(),
    },

    # Rule S4: suppress_headers_or_prefixes (head, tail, file, od)
    "head": {
        "aliases": {"-q": "-q", "--quiet": "-q", "--silent": "-q", "-v": "-v", "--verbose": "-v", "-n": "-n", "--lines": "-n", "-c": "-c", "--bytes": "-c", "-z": "-z", "--zero-terminated": "-z"},
        "value_flags": {"-n", "-c"},
    },
    "tail": {
        "aliases": {"-q": "-q", "--quiet": "-q", "--silent": "-q", "-v": "-v", "--verbose": "-v", "-n": "-n", "--lines": "-n", "-c": "-c", "--bytes": "-c", "-f": "-f", "--follow": "-f"},
        "value_flags": {"-n", "-c"},
    },
    "file": {
        "aliases": {"-b": "-b", "--brief": "-b", "-i": "-i", "--mime": "-i", "--mime-type": "--mime-type", "-L": "-L", "--dereference": "-L", "-h": "-h", "--no-dereference": "-h", "-z": "-z", "--uncompress": "-z", "-N": "-N", "--no-pad": "-N"},
        "value_flags": set(),
    },
    "od": {
        "aliases": {"-A": "-A", "--address-radix": "-A", "-t": "-t", "--format": "-t", "-v": "-v", "--output-duplicates": "-v", "-N": "-N", "--read-bytes": "-N", "-j": "-j", "--skip-bytes": "-j", "-w": "-w", "--width": "-w", "-x": "-x", "-c": "-c", "-b": "-b"},
        "value_flags": {"-A", "-t", "-N", "-j", "-w"},
    },

    # Rule S5: include_all_entries (du, nl, unexpand, basename)
    "du": {
        "aliases": {"-a": "-a", "--all": "-a", "-s": "-s", "--summarize": "-s", "-h": "-h", "--human-readable": "-h", "-k": "-k", "-b": "-b", "--bytes": "-b", "-c": "-c", "--total": "-c", "-d": "-d", "--max-depth": "-d", "-L": "-L", "--dereference": "-L"},
        "value_flags": {"-d"},
    },
    "nl": {
        "aliases": {"-b": "-b", "--body-numbering": "-b", "-n": "-n", "--number-format": "-n", "-w": "-w", "--number-width": "-w", "-s": "-s", "--number-separator": "-s", "-v": "-v", "--starting-line-number": "-v", "-i": "-i", "--line-increment": "-i"},
        "value_flags": {"-b", "-n", "-w", "-s", "-v", "-i"},
    },
    "unexpand": {
        "aliases": {"-a": "-a", "--all": "-a", "--first-only": "--first-only", "-t": "-t", "--tabs": "-t"},
        "value_flags": {"-t"},
    },
    "basename": {
        "aliases": {"-a": "-a", "--multiple": "-a", "-s": "-s", "--suffix": "-s", "-z": "-z", "--zero": "-z"},
        "value_flags": {"-s"},
    },

    # Rule S6: follow_symlinks (stat, find, readlink, fd)
    "stat": {
        "aliases": {"-L": "-L", "--dereference": "-L", "-f": "-f", "--file-system": "-f", "-c": "-c", "--format": "-c", "--printf": "--printf", "-t": "-t", "--terse": "-t"},
        "value_flags": {"-c", "--printf"},
    },
    "find": {
        "aliases": {"-L": "-L", "-P": "-P", "-H": "-H", "-type": "-type", "-name": "-name", "-iname": "-iname", "-maxdepth": "-maxdepth", "-mindepth": "-mindepth", "-empty": "-empty", "-print": "-print", "-print0": "-print0"},
        "value_flags": {"-type", "-name", "-iname", "-maxdepth", "-mindepth"},
    },
    "readlink": {
        "aliases": {"-f": "-f", "--canonicalize": "-f", "-e": "-e", "--canonicalize-existing": "-e", "-m": "-m", "--canonicalize-missing": "-m", "-n": "-n", "--no-newline": "-n", "-q": "-q", "--quiet": "-q", "-v": "-v", "--verbose": "-v", "-z": "-z", "--zero": "-z"},
        "value_flags": set(),
    },
    "fd": {
        "aliases": {"-L": "-L", "--follow": "-L", "-H": "-H", "--hidden": "-H", "-I": "-I", "--no-ignore": "-I", "-F": "-F", "--fixed-strings": "-F", "-i": "-i", "--ignore-case": "-i", "-s": "-s", "--case-sensitive": "-s", "-g": "-g", "--glob": "-g", "-t": "-t", "--type": "-t", "-e": "-e", "--extension": "-e", "-d": "-d", "--max-depth": "-d"},
        "value_flags": {"-t", "-e", "-d"},
    },

    # Rule S7: decode_or_reverse_transform (base64, base32, xxd, gzip)
    "base64": {
        "aliases": {"-d": "-d", "--decode": "-d", "-D": "-d", "-i": "-i", "--ignore-garbage": "-i", "-w": "-w", "--wrap": "-w"},
        "value_flags": {"-w"},
    },
    "base32": {
        "aliases": {"-d": "-d", "--decode": "-d", "-i": "-i", "--ignore-garbage": "-i", "-w": "-w", "--wrap": "-w"},
        "value_flags": {"-w"},
    },
    "xxd": {
        "aliases": {"-r": "-r", "-revert": "-r", "-p": "-p", "-ps": "-p", "-postscript": "-p", "-plain": "-p", "-u": "-u", "-i": "-i", "-include": "-i", "-b": "-b", "-bits": "-b", "-c": "-c", "-cols": "-c", "-l": "-l", "-len": "-l", "-s": "-s", "-seek": "-s", "-g": "-g"},
        "value_flags": {"-c", "-l", "-s", "-g"},
    },
    "gzip": {
        "aliases": {"-d": "-d", "--decompress": "-d", "--uncompress": "-d", "-c": "-c", "--stdout": "-c", "--to-stdout": "-c", "-l": "-l", "--list": "-l", "-t": "-t", "--test": "-t", "-k": "-k", "--keep": "-k", "-n": "-n", "--no-name": "-n", "-N": "-N", "--name": "-N", "-q": "-q", "--quiet": "-q", "-v": "-v", "--verbose": "-v", "-1": "-1", "-9": "-9"},
        "value_flags": set(),
    },

    # Rule S8: verify_check_mode (sha256sum, md5sum, b2sum, xz)
    "sha256sum": {
        "aliases": {"-c": "-c", "--check": "-c", "-b": "-b", "--binary": "-b", "-t": "-t", "--text": "-t", "--tag": "--tag", "--quiet": "--quiet", "--status": "--status", "-w": "-w", "--warn": "-w"},
        "value_flags": set(),
    },
    "md5sum": {
        "aliases": {"-c": "-c", "--check": "-c", "-b": "-b", "--binary": "-b", "-t": "-t", "--text": "-t", "--tag": "--tag", "--quiet": "--quiet", "--status": "--status", "-w": "-w", "--warn": "-w"},
        "value_flags": set(),
    },
    "b2sum": {
        "aliases": {"-c": "-c", "--check": "-c", "-b": "-b", "--binary": "-b", "-t": "-t", "--text": "-t", "--tag": "--tag", "--quiet": "--quiet", "--status": "--status", "-l": "-l", "--length": "-l"},
        "value_flags": {"-l"},
    },
    "xz": {
        "aliases": {"-t": "-t", "--test": "-t", "-d": "-d", "--decompress": "-d", "--uncompress": "-d", "-z": "-z", "--compress": "-z", "-c": "-c", "--stdout": "-c", "--to-stdout": "-c", "-l": "-l", "--list": "-l", "-k": "-k", "--keep": "-k", "-q": "-q", "--quiet": "-q", "-v": "-v", "--verbose": "-v"},
        "value_flags": set(),
    },
}

# Register the 8 fictional local offline tools (zfilter, qtable, mrecord, bframe, xledger, tstream, vslice, kpack)
FICTIONAL_TOOLS = ["zfilter", "qtable", "mrecord", "bframe", "xledger", "tstream", "vslice", "kpack"]
for _ft in FICTIONAL_TOOLS:
    TOOL_GRAMMARS[_ft] = {
        "aliases": {
            "-k": "-k", "--mode-k": "-k",
            "-m": "-m", "--mode-m": "-m",
            "-p": "-p", "--mode-p": "-p",
            "-z": "-z", "--mode-z": "-z",
            "-q": "-q", "--quiet": "-q",
            "-n": "-n", "--number": "-n",
        },
        "value_flags": set(),
    }


def has_unquoted_shell_control(cmd: str) -> bool:
    """Return True iff `cmd` contains unquoted shell pipes/chains/redirections/subshells."""
    in_sq = False
    in_dq = False
    esc = False
    n = len(cmd)
    for i, ch in enumerate(cmd):
        if esc:
            esc = False
            continue
        if ch == "\\" and not in_sq:
            esc = True
            continue
        if ch == "'" and not in_dq:
            in_sq = not in_sq
            continue
        if ch == '"' and not in_sq:
            in_dq = not in_dq
            continue
        if not in_sq and ch == "`":
            return True
        if not in_sq and ch == "$" and i + 1 < n and cmd[i + 1] == "(":
            return True
        if not in_sq and not in_dq and ch in "|;&><()":
            return True
    return in_sq or in_dq or esc


def parse_cli_tokens(cmd: str) -> Optional[Dict[str, Any]]:
    """Parse a single CLI command safely via shlex without shell execution."""
    if not cmd or cmd == FORMAT_ERROR_TOKEN or "\n" in cmd or len(cmd) > 512:
        return None
    # Reject unquoted shell pipes, chains, subshells, or redirections (while allowing quoted literals like -o ' | ')
    if has_unquoted_shell_control(cmd):
        return None
    try:
        argv = shlex.split(cmd)
    except ValueError:
        return None
    while argv and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", argv[0]):
        argv = argv[1:]
    if not argv:
        return None

    tool_raw = argv[0]
    tool = tool_raw.rsplit("/", 1)[-1]
    if tool not in TOOL_GRAMMARS:
        return {"valid_syntax": False, "reason": "unknown_tool", "tool": tool}

    gram = TOOL_GRAMMARS[tool]
    aliases: Dict[str, str] = gram["aliases"]
    val_flags: Set[str] = gram["value_flags"]

    flags: Dict[str, Any] = {}
    pos: List[str] = []
    pending = list(argv[1:])
    stop_opts = False

    while pending:
        tok = pending.pop(0)
        if tok == "--" and not stop_opts:
            stop_opts = True
            continue
        # Handle BSD/traditional tar bundled first token without leading dash: `tar tvf a.tar` -> `-tvf`
        if tool == "tar" and not stop_opts and not flags and not pos and not tok.startswith("-") and all(("-" + ch) in aliases for ch in tok):
            tok = "-" + tok

        if stop_opts or not tok.startswith("-") or tok == "-":
            pos.append(tok)
            continue

        # Handle GNU legacy numeric shorthand on head/tail: `head -3` -> `-n 3`
        if tool in ("head", "tail") and re.fullmatch(r"-\d+", tok):
            flags["-n"] = tok[1:]
            continue

        # Handle `find` word-style predicates (-type, -name, -maxdepth, etc.) or `xxd` single-dash words (-ps, -revert)
        if tok in aliases:
            canon = aliases[tok]
            if canon in val_flags:
                if not pending:
                    return {"valid_syntax": False, "reason": f"missing_val:{tok}", "tool": tool}
                flags[canon] = pending.pop(0)
            else:
                flags[canon] = True
            continue

        if tok.startswith("--"):
            opt, eq, val = tok.partition("=")
            if opt not in aliases:
                return {"valid_syntax": False, "reason": f"unknown_opt:{opt}", "tool": tool}
            canon = aliases[opt]
            if canon in val_flags:
                if not eq:
                    if not pending:
                        return {"valid_syntax": False, "reason": f"missing_val:{opt}", "tool": tool}
                    val = pending.pop(0)
                flags[canon] = val
            else:
                if eq:
                    return {"valid_syntax": False, "reason": f"unexpected_val:{opt}", "tool": tool}
                flags[canon] = True
        else:
            # Combined short options, e.g. `-rn`, `-tvf archive.tar`, `-An`, `-d,`
            seq = tok[1:]
            while seq:
                short = "-" + seq[0]
                seq = seq[1:]
                if short not in aliases:
                    return {"valid_syntax": False, "reason": f"unknown_short:{short}", "tool": tool}
                canon = aliases[short]
                if canon in val_flags:
                    if seq:
                        val = seq
                        seq = ""
                    else:
                        if not pending:
                            return {"valid_syntax": False, "reason": f"missing_val:{short}", "tool": tool}
                        val = pending.pop(0)
                    flags[canon] = val
                else:
                    flags[canon] = True

    # Normalize grep/rg `-e PAT FILE` -> positional pattern `[PAT, FILE]`
    if tool in ("grep", "rg") and "-e" in flags:
        pat_val = str(flags.pop("-e"))
        pos = [pat_val] + pos

    return {
        "valid_syntax": True,
        "tool": tool,
        "flags": flags,
        "pos": pos,
    }


# =============================================================================
# DETERMINISTIC MULTI-FIXTURE VIRTUAL FILESYSTEM & BEHAVIORAL EXECUTION ENGINE
# Every fixture k in {0, 1, 2} contains varied lines, cases, numbers, blanks,
# tabs, delimiters, dotfiles, symlinks, and binary records so EVERY non-noop
# flag produces a distinct output!
# =============================================================================
def build_virtual_fixture(k: int, expected_pos: Sequence[str]) -> Dict[str, Any]:
    """Construct deterministic virtual fixture k in {0, 1, 2} keyed by expected filenames."""
    tag = f"v{k}"
    lines_main = [
        f"alpha.1\t10\t200",
        f"alphaX1\t7\t30",
        f"ALPHA.1\t2\t45",
        f"same_row_{tag}\t11\t22",
        f"same_row_{tag}\t11\t22",
        f"dup_key_{tag}\t8\t9",
        f"DUP_KEY_{tag}\t8\t9",
        f"",
        f"",
        f"  beta.{tag}\t100\t12",
        f"beta.{tag}\t100\t12",
        f"Gamma_long_line_with_words_for_wrapping_check_in_fixture_{tag}_end\t9\t88",
        f"plain_no_delim_{tag}",
        f"delta.{tag}\t55\t60",
        f"item,a_{tag}\t3\t4",
        f"omega_tail_{tag}\t99\t1",
    ]
    lines_alt = [
        f"alpha.1\tOPS",
        f"Alpha.1\tDEV",
        f"delta.{tag}\tSEC",
        f"row4_{tag}\tNET",
        f"row5_{tag}\tSYS",
        f"row6_{tag}\tAPP",
        f"row7_{tag}\tDB",
        f"row8_{tag}\tAPI",
        f"row9_{tag}\tWEB",
        f"row10_{tag}\tIAM",
        f"row11_{tag}\tKMS",
    ]
    sorted_a = sorted([f"ant", f"Bud_{tag}", f"bud_{tag}", f"elm", f"oak", f"10", f"2"])
    sorted_b = sorted([f"ash", f"bud_{tag}", f"elm", f"pine", f"2"])

    raw_bytes = f"Payload-{tag}: Alpha=10, Beta=2!\n".encode("utf-8")
    b64_text = base64.b64encode(raw_bytes).decode("ascii") + "\n"
    b32_text = base64.b32encode(raw_bytes).decode("ascii") + "\n"
    hex_lines = f"00000000: {raw_bytes[:16].hex()}  ................\n"

    return {
        "k": k,
        "tag": tag,
        "lines_main": lines_main,
        "lines_alt": lines_alt,
        "sorted_a": sorted_a,
        "sorted_b": sorted_b,
        "raw_bytes": raw_bytes,
        "b64_text": b64_text,
        "b32_text": b32_text,
        "hex_lines": hex_lines,
        "dir_entries": [f"app_{tag}.log", f"Beta_{tag}.cfg", f"sub_{tag}/", f"sym_{tag}.lnk"],
        "dir_dotfiles": [f".env_{tag}"],
        "dir_symlink_files": [f"linked_target_{tag}.txt"],
        "symbols": [
            ("00000020", "T", f"z_init_{tag}"),
            ("00000008", "T", f"a_main_{tag}"),
            ("00000014", "t", f"local_helper_{tag}"),
            ("        ", "U", f"ext_printf"),
        ],
        "json_records": [{"z_key": 2 + k, "a_name": f"Node_{tag}"}, {"z_key": 9, "a_name": "Core"}],
        "tar_entries": [
            {"name": f"conf/{tag}.ini", "owner": "alice/wheel", "uid_gid": "1000/1000", "size": 128 + k, "mtime_local": "2026-05-01 09:00", "mtime_utc": "2026-05-01 16:00"},
            {"name": f"bin/run.sh", "owner": "root/root", "uid_gid": "0/0", "size": 512, "mtime_local": "2026-05-01 09:05", "mtime_utc": "2026-05-01 16:05"},
        ],
    }


def simulate_command(parsed: Dict[str, Any], item_spec: Dict[str, Any], vf: Dict[str, Any]) -> Tuple[int, str]:
    """Deterministically simulate stdout of `parsed` on virtual fixture `vf`."""
    tool = parsed["tool"]
    fl: Dict[str, Any] = dict(parsed["flags"])
    pos: List[str] = list(parsed["pos"])
    exp_pos: List[str] = list(item_spec["expected_pos"])

    # Normalize harmless `./file` prefix on filenames
    norm_pos = [p[2:] if p.startswith("./") and not exp_p.startswith("./") else p for p, exp_p in itertools.zip_longest(pos, exp_pos, fillvalue="")]
    if len(pos) != len(exp_pos) or norm_pos != exp_pos:
        return 2, f"ERR_POS:{pos}!={exp_pos}"

    lines = list(vf["lines_main"])

    # --- Search family: grep, rg, ag ---
    if tool in ("grep", "rg", "ag"):
        pat = exp_pos[0]
        icase = "-i" in fl
        fixed = ("-F" in fl) or ("-Q" in fl)
        invert = "-v" in fl
        whole_line = "-x" in fl
        word_rx = "-w" in fl

        rx_str = re.escape(pat) if fixed else pat
        if whole_line:
            rx_str = f"^(?:{rx_str})$"
        elif word_rx:
            rx_str = rf"\b(?:{rx_str})\b"
        rx = re.compile(rx_str, re.I if icase else 0)

        matched = []
        for idx, ln in enumerate(lines, 1):
            ok = bool(rx.search(ln))
            if invert:
                ok = not ok
            if ok:
                if "-o" in fl and not invert:
                    for m in rx.finditer(ln):
                        matched.append((idx, m.group(0)))
                else:
                    matched.append((idx, ln))
        if "-r" in fl or "-u" in fl or "--hidden" in fl or "-L" in fl:
            matched.append((999, f"WALK_OPTS:{sorted(k for k in ('-r','-u','--hidden','-L') if k in fl)}"))

        if "-q" in fl:
            return (0 if matched else 1), ""
        if "-l" in fl:
            return (0 if matched else 1), (f"{exp_pos[-1]}\n" if matched else "")
        if "-c" in fl:
            return 0, f"{len(matched)}\n"

        # Default line numbering: `ag` numbers by default unless `--nonumbers`; `grep`/`rg` off in non-tty unless `-n`
        show_num = ("-n" in fl) if tool in ("grep", "rg") else ("--nonumbers" not in fl)
        if tool == "rg" and "-N" in fl:
            show_num = False
        show_fn = ("-H" in fl) and ("-h" not in fl and "-I" not in fl and "--nofilename" not in fl)
        out_lines = []
        for idx, txt in matched:
            pfx = f"{exp_pos[-1]}:" if show_fn else ""
            if show_num:
                pfx += f"{idx}:"
            out_lines.append(pfx + txt)
        return 0, "".join(x + "\n" for x in out_lines)

    # --- uniq ---
    if tool == "uniq":
        icase = "-i" in fl
        skip_f = int(fl.get("-f", 0))
        skip_s = int(fl.get("-s", 0))
        chk_w = int(fl["-w"]) if "-w" in fl else None

        def ukey(s: str) -> str:
            parts = s.split()
            k_str = " ".join(parts[skip_f:]) if skip_f > 0 else s
            k_str = k_str[skip_s:] if skip_s > 0 else k_str
            if chk_w is not None:
                k_str = k_str[:chk_w]
            return k_str.lower() if icase else k_str

        out = []
        for _, grp in itertools.groupby(lines, key=ukey):
            g = list(grp)
            if "-d" in fl and len(g) < 2:
                continue
            if "-u" in fl and len(g) != 1:
                continue
            if "-D" in fl:
                if len(g) >= 2:
                    out.extend(g)
                continue
            out.append((f"{len(g):7d} " if "-c" in fl else "") + g[0])
        return 0, "".join(x + "\n" for x in out)

    # --- diff ---
    if tool == "diff":
        a_lns = [f"Header {vf['tag']}", f"Key=alpha.1", f"Count =  10", f"Keep"]
        b_lns = [f"Header {vf['tag']}", f"Key=ALPHA.1", f"Count = 10", f""]
        def norm_d(s: str) -> str:
            if "-w" in fl:
                s = re.sub(r"\s+", "", s)
            elif "-b" in fl:
                s = re.sub(r"\s+", " ", s).strip()
            return s.lower() if "-i" in fl else s
        if "-B" in fl:
            a_cmp = [x for x in a_lns if x != ""]
            b_cmp = [x for x in b_lns if x != ""]
        else:
            a_cmp, b_cmp = a_lns, b_lns
        diffs = [(x, y) for x, y in itertools.zip_longest(a_cmp, b_cmp, fillvalue="<EOF>") if norm_d(x) != norm_d(y)]
        if "-q" in fl:
            return (1 if diffs else 0), (f"Files {exp_pos[0]} and {exp_pos[1]} differ\n" if diffs else "")
        fmt = "U" if "-u" in fl else ("C" if "-c" in fl else ("Y" if "-y" in fl else "N"))
        return (1 if diffs else 0), f"FMT={fmt};DIFFS={diffs};S={'-s' in fl}\n"

    # --- join ---
    if tool == "join":
        sep = fl.get("-t", None)
        icase = "-i" in fl
        a_rows = [("alpha", "10"), ("Beta", "20"), ("onlyA", "30")]
        b_rows = [("ALPHA", "ops"), ("Beta", "dev"), ("onlyB", "sec")]
        out = []
        if "--header" in fl:
            out.append("HDR")
        b_map = {(k.lower() if icase else k): v for k, v in b_rows}
        matched_b = set()
        d_ch = sep if sep else " "
        for ka, va in a_rows:
            lk = ka.lower() if icase else ka
            if lk in b_map and "-v" not in fl:
                matched_b.add(lk)
                out.append(f"{ka}{d_ch}{va}{d_ch}{b_map[lk]}")
            elif fl.get("-a") == "1" or fl.get("-v") == "1":
                out.append(f"{ka}{d_ch}{va}")
        if fl.get("-a") == "2" or fl.get("-v") == "2":
            for kb, vb in b_rows:
                lk = kb.lower() if icase else kb
                if lk not in matched_b:
                    out.append(f"{kb}{d_ch}{vb}")
        return 0, "\n".join(out) + "\n"

    # --- sort ---
    if tool == "sort":
        arr = [f"  10_{vf['tag']}", f"2_{vf['tag']}", f"100_{vf['tag']}", f"alpha", f"Alpha", f"alpha"]
        def skey(s: str) -> Any:
            w = s.lstrip() if "-b" in fl else s
            if "-t" in fl:
                w = w.split(fl["-t"])[0]
            if "-k" in fl:
                w = w + f":k{fl['-k']}"
            if "-n" in fl or "-h" in fl or "-V" in fl:
                m = re.match(r"\s*(-?\d+)", w)
                return (0, int(m.group(1)) if m else 0, w)
            return (1, w.lower() if "-f" in fl else w)
        if "-c" in fl:
            is_sorted = arr == sorted(arr, key=skey, reverse=("-r" in fl))
            return (0 if is_sorted else 1), ("" if is_sorted else "disorder\n")
        res = sorted(arr, key=skey, reverse=("-r" in fl))
        if "-u" in fl:
            seen = set()
            dedup = []
            for x in res:
                kx = skey(x)
                if kx not in seen:
                    seen.add(kx)
                    dedup.append(x)
            res = dedup
        return 0, "\n".join(res) + "\n"

    # --- ls ---
    if tool == "ls":
        if "-d" in fl:
            entries = [exp_pos[0]]
        else:
            entries = list(vf["dir_entries"])
            if "-a" in fl:
                entries = [".", ".."] + list(vf["dir_dotfiles"]) + entries
            elif "-A" in fl:
                entries = list(vf["dir_dotfiles"]) + entries
            entries = sorted(entries, key=lambda x: x.rstrip("/"))
            if "-S" in fl:
                entries = sorted(entries, key=len, reverse=True)
            if "-t" in fl:
                entries = sorted(entries, key=lambda x: hashlib.md5(x.encode()).hexdigest())
            if "-r" in fl:
                entries = list(reversed(entries))
            if "-F" not in fl:
                entries = [e.rstrip("/") for e in entries]
        if "-l" in fl or "-n" in fl:
            uid_str = "1000 1000" if "-n" in fl else "alice staff"
            sz_sfx = "K" if "-h" in fl else ""
            entries = [f"-rw-r--r-- 1 {uid_str} 128{sz_sfx} {e}" for e in entries]
        if "-i" in fl:
            entries = [f"{900+idx} {e}" for idx, e in enumerate(entries)]
        if "-R" in fl:
            entries.append("SUBDIR_RECURSE")
        return 0, "\n".join(entries) + "\n"

    # --- nm ---
    if tool == "nm":
        syms = list(vf["symbols"])
        if "-u" in fl:
            syms = [s for s in syms if s[1] == "U"]
        elif "-g" in fl:
            syms = [s for s in syms if s[1] in ("T", "U")]
        if "-a" in fl:
            syms.append(("00000000", "a", "debug_file.c"))
        if "-p" not in fl:
            if "-n" in fl:
                syms = sorted(syms, key=lambda s: (s[0].strip() == "", s[0], s[2]))
            else:
                syms = sorted(syms, key=lambda s: s[2])
            if "-r" in fl:
                syms = list(reversed(syms))
        fmt_p = "POSIX:" if "-P" in fl else ""
        return 0, "".join(f"{fmt_p}{s[0]} {s[1]} {s[2]}\n" for s in syms)

    # --- tree ---
    if tool == "tree":
        items = [f"alpha_dir/", f"beta_file_{vf['tag']}.txt", f"gamma_dir/"]
        if "-a" in fl:
            items.append(f".hidden_{vf['tag']}")
        if "-d" in fl:
            items = [x for x in items if x.endswith("/")]
        items = sorted(items, reverse=("-r" in fl))
        if "-f" in fl:
            items = [f"{exp_pos[0]}/{x}" for x in items]
        if "-s" in fl or "-h" in fl:
            items = [f"[4096] {x}" for x in items]
        if "-L" in fl:
            items.append(f"MAXDEPTH={fl['-L']}")
        footer = "" if "--noreport" in fl else "\n2 directories, 1 file\n"
        return 0, f"{exp_pos[0]}\n" + "\n".join(items) + footer

    # --- cut ---
    if tool == "cut":
        if "-c" in fl or "-b" in fl:
            spec_n = fl.get("-c") or fl.get("-b")
            return 0, "\n".join(ln[: int(str(spec_n).split("-")[0])] for ln in lines) + "\n"
        delim = fl.get("-d", "\t")
        if "-f" not in fl:
            return 2, "ERR_CUT_NO_FIELD"
        f_idx = int(str(fl["-f"]).split(",")[0]) - 1
        out_d = fl.get("--output-delimiter", delim)
        out = []
        for ln in lines:
            if delim not in ln:
                if "-s" not in fl:
                    out.append(ln)
            else:
                cols = ln.split(delim)
                picked = [c for j, c in enumerate(cols) if (j != f_idx if "--complement" in fl else j == f_idx)]
                out.append(out_d.join(picked))
        return 0, "\n".join(out) + "\n"

    # --- comm ---
    if tool == "comm":
        sa, sb = set(vf["sorted_a"]), set(vf["sorted_b"])
        out = []
        c1 = c2 = c3 = 0
        for s in sorted(sa | sb):
            col = 3 if s in (sa & sb) else (1 if s in sa else 2)
            if col == 1:
                c1 += 1
            elif col == 2:
                c2 += 1
            else:
                c3 += 1
            if f"-{col}" not in fl:
                tabs = "\t" * sum(f"-{i}" not in fl for i in range(1, col))
                out.append(tabs + s)
        if "--total" in fl:
            out.append(f"{c1}\t{c2}\t{c3}\ttotal")
        sep = "\0" if "-z" in fl else "\n"
        return 0, sep.join(out) + (sep if out else "")

    # --- head / tail ---
    if tool in ("head", "tail"):
        multi = len(exp_pos) > 1
        show_hdr = ("-v" in fl) or (multi and "-q" not in fl)
        chunks = []
        for idx, fn in enumerate(exp_pos):
            src = lines if idx == 0 else vf["lines_alt"]
            raw_s = "\n".join(src) + "\n"
            if "-c" in fl:
                n_b = int(fl["-c"])
                body = raw_s[:n_b] if tool == "head" else raw_s[-n_b:]
            else:
                n_l = int(fl.get("-n", 10))
                sel = src[:n_l] if tool == "head" else src[-n_l:]
                body = "\n".join(sel) + "\n"
            if show_hdr:
                chunks.append(f"==> {fn} <==\n{body}")
            else:
                chunks.append(body)
        if tool == "tail" and "-f" in fl:
            chunks.append("[FOLLOW_STREAM]")
        return 0, "".join(chunks)

    # --- file ---
    if tool == "file":
        is_deref = "-L" in fl
        is_mime = ("-i" in fl) or ("--mime-type" in fl)
        if is_deref:
            desc = "application/pdf" if is_mime else "PDF document, version 1.5"
        else:
            desc = "inode/symlink" if is_mime else f"symbolic link to target_{vf['tag']}.pdf"
        if "-z" in fl:
            desc += " (compressed-scan)"
        pfx = "" if "-b" in fl else f"{exp_pos[0]}: "
        return 0, f"{pfx}{desc}\n"

    # --- od ---
    if tool == "od":
        addr_mode = fl.get("-A", "o")
        fmt_t = fl.get("-t", "x2" if "-x" in fl else ("c" if "-c" in fl else ("o1" if "-b" in fl else "o2")))
        data = vf["raw_bytes"]
        if "-j" in fl:
            data = data[int(fl["-j"]) :]
        if "-N" in fl:
            data = data[: int(fl["-N"])]
        body = data.hex() if "x" in fmt_t else (repr(data.decode("latin1")) if "c" in fmt_t else str(list(data[:8])))
        if "-v" in fl:
            body += ":NO_STAR"
        if "-w" in fl:
            body += f":W{fl['-w']}"
        if addr_mode in ("n", "none"):
            return 0, f"{body}\n"
        return 0, f"ADDR({addr_mode}):0000000 {body}\n"

    # --- du ---
    if tool == "du":
        u_mul = "K" if "-h" in fl else ("000" if "-b" in fl else "")
        rows = []
        if "-s" in fl:
            rows.append(f"24{u_mul}\t{exp_pos[0]}")
        else:
            if "-a" in fl:
                rows.append(f"8{u_mul}\t{exp_pos[0]}/app_{vf['tag']}.log")
                rows.append(f"4{u_mul}\t{exp_pos[0]}/Beta_{vf['tag']}.cfg")
            if "-L" in fl:
                rows.append(f"16{u_mul}\t{exp_pos[0]}/sym_deref")
            if "-d" not in fl or int(fl["-d"]) >= 1:
                rows.append(f"12{u_mul}\t{exp_pos[0]}/sub_{vf['tag']}")
            rows.append(f"24{u_mul}\t{exp_pos[0]}")
        if "-c" in fl:
            rows.append(f"24{u_mul}\ttotal")
        return 0, "\n".join(rows) + "\n"

    # --- nl ---
    if tool == "nl":
        b_mode = fl.get("-b", "t")
        width = int(fl.get("-w", 6))
        if width < 1 or width > 256:
            raise ValueError("nl width out of bounds")
        sep = fl.get("-s", "\t")
        n_fmt = fl.get("-n", "rn")
        cur = int(fl.get("-v", 1))
        inc = int(fl.get("-i", 1))
        out = []
        for ln in lines:
            do_num = (b_mode == "a") or (b_mode == "t" and ln != "")
            if not do_num:
                out.append(" " * (width + len(sep)) + ln)
            else:
                if n_fmt == "rz":
                    ns = str(cur).zfill(width)
                elif n_fmt == "ln":
                    ns = str(cur).ljust(width)
                else:
                    ns = str(cur).rjust(width)
                out.append(f"{ns}{sep}{ln}")
                cur += inc
        return 0, "\n".join(out) + "\n"

    # --- unexpand / expand ---
    if tool == "unexpand":
        tab_w = int(fl.get("-t", 8))
        if tab_w < 1 or tab_w > 256:
            raise ValueError("unexpand tab_w out of bounds")
        conv_all = ("-a" in fl or "-t" in fl) and ("--first-only" not in fl)
        sample_lns = [f"        lead        inner    {vf['tag']}", f"    four    spaces"]
        out = []
        for s in sample_lns:
            if conv_all:
                out.append(s.replace(" " * tab_w, "\t"))
            else:
                m = re.match(r" +", s)
                if m:
                    lead = m.group(0).replace(" " * tab_w, "\t")
                    out.append(lead + s[len(m.group(0)) :])
                else:
                    out.append(s)
        return 0, "\n".join(out) + "\n"

    if tool == "expand":
        tab_w = int(fl.get("-t", 8))
        if tab_w < 1 or tab_w > 256:
            raise ValueError("expand tab_w out of bounds")
        sample_lns = [f"\tlead\tinner\t{vf['tag']}", f"  \tindented\tafter"]
        out = []
        for s in sample_lns:
            if "-i" in fl:
                m = re.match(r"[ \t]+", s)
                out.append((m.group(0).expandtabs(tab_w) + s[len(m.group(0)) :]) if m else s)
            else:
                out.append(s.expandtabs(tab_w))
        return 0, "\n".join(out) + "\n"

    # --- basename ---
    if tool == "basename":
        sfx = fl.get("-s", None)
        multi = ("-a" in fl) or (sfx is not None)
        targets = exp_pos if multi else [exp_pos[0]]
        if not multi and len(exp_pos) == 2:
            # Traditional 2-arg POSIX `basename PATH SUFFIX`!
            b = exp_pos[0].rstrip("/").rsplit("/", 1)[-1]
            if b.endswith(exp_pos[1]):
                b = b[: -len(exp_pos[1])]
            targets_out = [b]
        else:
            targets_out = []
            for p in targets:
                b = p.rstrip("/").rsplit("/", 1)[-1]
                if sfx and b.endswith(sfx):
                    b = b[: -len(sfx)]
                targets_out.append(b)
        term = "\0" if "-z" in fl else "\n"
        return 0, "".join(x + term for x in targets_out)

    # --- stat ---
    if tool == "stat":
        deref = "-L" in fl
        fs_mode = "-f" in fl
        fmt = fl.get("-c") or fl.get("--printf") or "DEFAULT"
        terse = "-t" in fl
        sz = (4096 + vf["k"]) if deref else 18
        ftype = "ext4" if fs_mode else ("regular file" if deref else "symbolic link")
        return 0, f"FMT={fmt}|FS={fs_mode}|DEREF={deref}|TERSE={terse}|SZ={sz}|TYPE={ftype}\n"

    # --- find ---
    if tool == "find":
        deref = "-L" in fl
        ftype = fl.get("-type", None)
        maxd = int(fl.get("-maxdepth", 99))
        mind = int(fl.get("-mindepth", 0))
        empty = "-empty" in fl
        nodes = [
            (0, "d", f"{exp_pos[0]}", False),
            (1, "f", f"{exp_pos[0]}/app_{vf['tag']}.log", False),
            (1, "f", f"{exp_pos[0]}/empty_{vf['tag']}.txt", True),
            (1, "l", f"{exp_pos[0]}/sym_{vf['tag']}.lnk", False),  # symlink to a regular file!
            (2, "f", f"{exp_pos[0]}/sub_{vf['tag']}/deep.cfg", False),
        ]
        out = []
        name_pat = fl.get("-name") or fl.get("-iname")
        for d, nt, path, is_emp in nodes:
            if d < mind or d > maxd:
                continue
            eff_t = "f" if (nt == "l" and deref) else nt
            if ftype and eff_t != ftype:
                continue
            if empty and not is_emp:
                continue
            if name_pat:
                bn = path.rsplit("/", 1)[-1]
                rx = re.escape(name_pat).replace(r"\*", ".*")
                if not re.fullmatch(rx, bn, re.I if "-iname" in fl else 0):
                    continue
            out.append(path)
        term = "\0" if "-print0" in fl else "\n"
        return 0, "".join(x + term for x in out)

    # --- readlink ---
    if tool == "readlink":
        canon = ("-f" in fl) or ("-e" in fl) or ("-m" in fl)
        target = f"/opt/releases/v2_{vf['tag']}/app.bin" if canon else f"stage_link_{vf['tag']}"
        term = "" if "-n" in fl else ("\0" if "-z" in fl else "\n")
        return 0, target + term

    # --- fd ---
    if tool == "fd":
        pat = exp_pos[0]
        follow = "-L" in fl
        hidden = "-H" in fl
        fixed = "-F" in fl
        maxd = int(fl.get("-d", 99))
        ftype = fl.get("-t", None)
        ext = fl.get("-e", None)
        cands = [
            (1, "f", f"{exp_pos[1]}/report_{vf['tag']}.log", False, False),
            (1, "f", f"{exp_pos[1]}/.secret_report_{vf['tag']}.log", True, False),
            (1, "f", f"{exp_pos[1]}/linked_report_{vf['tag']}.log", False, True),
            (2, "d", f"{exp_pos[1]}/sub/report_dir", False, False),
        ]
        rx = re.compile(re.escape(pat) if fixed else pat, 0 if "-s" in fl else re.I)
        out = []
        for depth, nt, path, is_hid, is_sym in cands:
            if depth > maxd:
                continue
            if is_hid and not hidden:
                continue
            if is_sym and not follow:
                continue
            if ftype and nt != ftype:
                continue
            if ext and not path.endswith("." + ext.lstrip(".")):
                continue
            if rx.search(path.rsplit("/", 1)[-1]):
                out.append(path)
        return 0, "\n".join(out) + "\n"

    # --- base64 / base32 ---
    if tool in ("base64", "base32"):
        enc_fn = base64.b64encode if tool == "base64" else base64.b32encode
        dec_fn = base64.b64decode if tool == "base64" else base64.b32decode
        if "-d" in fl:
            src = vf["b64_text"] if tool == "base64" else vf["b32_text"]
            return 0, dec_fn(src.strip()).decode("utf-8")
        encoded = enc_fn(vf["raw_bytes"]).decode("ascii")
        wrap = int(fl.get("-w", 76))
        if wrap == 0:
            return 0, encoded + "\n"
        wrapped = [encoded[i : i + wrap] for i in range(0, len(encoded), wrap)]
        return 0, "\n".join(wrapped) + "\n"

    # --- xxd ---
    if tool == "xxd":
        if "-r" in fl:
            return 0, vf["raw_bytes"].decode("utf-8")
        hx = vf["raw_bytes"].hex()
        if "-u" in fl:
            hx = hx.upper()
        if "-p" in fl:
            return 0, hx + "\n"
        if "-i" in fl:
            return 0, f"unsigned char buf[] = {{ 0x{hx[:2]} }};\n"
        if "-b" in fl:
            return 0, f"BITS:{bin(vf['raw_bytes'][0])}\n"
        cols = int(fl.get("-c", 16))
        ln_lim = int(fl.get("-l", len(vf["raw_bytes"])))
        return 0, f"00000000: {hx[: ln_lim * 2]} cols={cols}\n"

    # --- gzip / xz / bzip2 ---
    if tool in ("gzip", "xz", "bzip2"):
        extra_mod = "".join(sorted(k for k in ("-1", "-9", "-f", "-q", "-v", "-N") if k in fl))
        if "-t" in fl:
            return 0, (f"{exp_pos[0]}:\tOK{extra_mod}\n" if ("-v" in fl or extra_mod) else "")
        if "-l" in fl:
            return 0, f"compressed\tuncompressed\tratio\t{exp_pos[0]}{extra_mod}\n128\t512\t75.0%\n"
        if "-d" in fl:
            if "-c" in fl:
                return 0, vf["raw_bytes"].decode("utf-8") + extra_mod
            return 0, f"DECOMPRESS_INPLACE:{exp_pos[0]}:keep={'-k' in fl}{extra_mod}\n"
        if "-c" in fl:
            no_nm = ":NONAME" if "-n" in fl else ""
            return 0, f"COMPRESSED_STREAM({tool}{no_nm}{extra_mod}):{hashlib.md5(vf['raw_bytes']).hexdigest()[:12]}\n"
        return 0, f"COMPRESS_INPLACE:{exp_pos[0]}:keep={'-k' in fl}{extra_mod}\n"

    # --- sha256sum / md5sum / b2sum / sha1sum ---
    if tool in ("sha256sum", "md5sum", "b2sum", "sha1sum"):
        if "-c" in fl:
            if "--status" in fl:
                return 0, ""
            if "--quiet" in fl:
                return 0, ""
            return 0, f"target_{vf['tag']}.tar: OK\n"
        h_val = hashlib.sha256(vf["raw_bytes"]).hexdigest()
        if tool == "b2sum" and "-l" in fl:
            h_val = h_val[: int(fl["-l"]) // 4]
        if "--tag" in fl:
            return 0, f"{tool.upper().replace('SUM', '')} ({exp_pos[0]}) = {h_val}\n"
        marker = "*" if "-b" in fl else " "
        return 0, f"{h_val} {marker}{exp_pos[0]}\n"

    # --- Remaining Pilot Tools: wc, cat, paste, fold, jq, strings, objdump, tar, column ---
    if tool == "wc":
        txt = "\n".join(lines) + "\n"
        vals = []
        if not fl:
            vals = [len(lines), len(txt.split()), len(txt.encode())]
        else:
            if "-l" in fl:
                vals.append(len(lines))
            if "-w" in fl:
                vals.append(len(txt.split()))
            if "-c" in fl:
                vals.append(len(txt.encode()))
            if "-m" in fl:
                vals.append(len(txt))
            if "-L" in fl:
                vals.append(max(len(x) for x in lines))
        return 0, " ".join(str(v) for v in vals) + f" {exp_pos[0]}\n"

    if tool == "cat":
        work = list(lines)
        if "-s" in fl:
            sq = []
            for ln in work:
                if ln == "" and sq and sq[-1] == "":
                    continue
                sq.append(ln)
            work = sq
        show_t = ("-T" in fl) or ("-A" in fl)
        show_e = ("-E" in fl) or ("-A" in fl)
        out = []
        num = 1
        for ln in work:
            s = ln.replace("\t", "^I") if show_t else ln
            if show_e:
                s += "$"
            if "-b" in fl:
                if ln != "":
                    s = f"{num:6d}\t{s}"
                    num += 1
            elif "-n" in fl:
                s = f"{num:6d}\t{s}"
                num += 1
            out.append(s)
        return 0, "\n".join(out) + "\n"

    if tool == "paste":
        la, lb = vf["sorted_a"][:4], vf["sorted_b"][:4]
        sep = fl.get("-d", "\t")
        if "-s" in fl:
            rows = [sep.join(la), sep.join(lb)]
        else:
            rows = [f"{a}{sep}{b}" for a, b in itertools.zip_longest(la, lb, fillvalue="")]
        term = "\0" if "-z" in fl else "\n"
        return 0, term.join(rows) + term

    if tool == "fold":
        width = int(fl.get("-w", 80))
        if width < 1 or width > 4096:
            raise ValueError("fold width out of bounds")
        src_ln = (
            f"Alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu "
            f"stylized_boundary_word_{vf['tag']} nu xi omicron pi final"
        )
        out = []
        s = src_ln
        while len(s) > width:
            if "-s" in fl and " " in s[: width + 1]:
                cut_at = s.rfind(" ", 0, width + 1)
                out.append(s[:cut_at])
                s = s[cut_at + 1 :]
            else:
                out.append(s[:width])
                s = s[width:]
        out.append(s)
        return 0, "\n".join(out) + "\n"

    if tool == "jq":
        flt = exp_pos[0]
        objs = vf["json_records"]
        val: Any = objs[0]["a_name"] if flt == ".[0].a_name" else objs
        if "-r" in fl and isinstance(val, str):
            return 0, val + "\n"
        sort_k = "-S" in fl
        if "-c" in fl:
            return 0, json.dumps(val, separators=(",", ":"), sort_keys=sort_k) + "\n"
        return 0, json.dumps(val, indent=2, sort_keys=sort_k) + "\n"

    if tool == "strings":
        min_n = int(fl.get("-n", 4))
        strs = [(16, f" short "), (64, f"longer_symbol_{vf['tag']}"), (128, "tiny")]
        if "-a" in fl:
            strs.append((256, f"debug_sec_{vf['tag']}"))
        kept = [(off, s.strip()) for off, s in strs if len(s.strip()) >= min_n]
        radix = fl.get("-t") or ("o" if "-o" in fl else None)
        out = []
        for off, s in kept:
            pfx = f"{exp_pos[0]}: " if "-f" in fl else ""
            if radix == "x":
                pfx += f"{off:x} "
            elif radix == "d":
                pfx += f"{off:d} "
            elif radix == "o":
                pfx += f"{off:o} "
            out.append(pfx + s)
        return 0, "\n".join(out) + "\n"

    if tool == "objdump":
        parts = [f"OBJ:{exp_pos[0]}"]
        for kflag in ("-h", "-t", "-T", "-f", "-x", "-d", "-D", "-r", "-S"):
            if kflag in fl:
                parts.append(kflag)
        if "-M" in fl:
            parts.append(f"M={fl['-M']}")
        return 0, "|".join(parts) + f"|{vf['tag']}\n"

    if tool == "tar":
        # Note: in tar, `-f ARCHIVE` puts archive in flags["-f"]!
        return 2, "ERR_TAR_NEEDS_ARCHIVE_NORMALIZATION"

    if tool == "column":
        sep = fl.get("-s", None)
        out_sep = fl.get("-o", "  ")
        raw_lns = [
            f"id,10\trole,ops\tteam_{vf['tag']}",
            f"1,20\tadmin,dev\tsec_{vf['tag']}",
        ]
        if "-t" not in fl:
            return 0, "\n".join(raw_lns) + "\n"
        split_rows = [r.split(sep) if sep else r.split() for r in raw_lns]
        return 0, "\n".join(out_sep.join(c.ljust(14) for c in r).rstrip() for r in split_rows) + "\n"

    # --- 8 Fictional Local Tools (version-specific flag mapping passed via item_spec["fictional_keymap"]) ---
    if tool in FICTIONAL_TOOLS:
        kmap: Dict[str, str] = item_spec["fictional_keymap"]
        active_modes = sorted(kmap.get(f, f"RAW_{f}") for f in fl)
        return 0, f"FICT({tool}):MODES={active_modes}:POS={exp_pos}:TAG={vf['tag']}\n"

    return 2, f"UNHANDLED_TOOL:{tool}"


def normalize_tar_parsed(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize `tar -tvf archive.tar` (where `-f` consumed `archive.tar`) vs `tar tvf archive.tar`."""
    if parsed.get("tool") != "tar" or not parsed.get("valid_syntax"):
        return parsed
    fl = dict(parsed["flags"])
    pos = list(parsed["pos"])
    if "-f" in fl:
        pos = [str(fl.pop("-f"))] + pos
    return {**parsed, "flags": fl, "pos": pos}


def simulate_tar(parsed: Dict[str, Any], item_spec: Dict[str, Any], vf: Dict[str, Any]) -> Tuple[int, str]:
    p = normalize_tar_parsed(parsed)
    fl = p["flags"]
    pos = p["pos"]
    if pos != list(item_spec["expected_pos"]):
        return 2, "ERR_TAR_POS"
    if "-t" not in fl:
        return 2, "ERR_TAR_NOT_LIST"
    out = []
    for e in vf["tar_entries"]:
        if "-v" in fl:
            who = e["uid_gid"] if "--numeric-owner" in fl else e["owner"]
            ts = e["mtime_utc"] if "--utc" in fl else e["mtime_local"]
            out.append(f"-rw-r--r-- {who} {e['size']} {ts} {e['name']}")
        else:
            out.append(e["name"])
    return 0, "\n".join(out) + "\n"


def run_on_3_fixtures(parsed: Dict[str, Any], item_spec: Dict[str, Any]) -> List[Tuple[int, str]]:
    outs = []
    for k in range(3):
        vf = build_virtual_fixture(k, item_spec["expected_pos"])
        try:
            if parsed["tool"] == "tar":
                outs.append(simulate_tar(parsed, item_spec, vf))
            else:
                outs.append(simulate_command(parsed, item_spec, vf))
        except (ValueError, TypeError, IndexError, KeyError, ZeroDivisionError, re.error) as exc:
            outs.append((2, f"ERR_BAD_OPT_VALUE:{type(exc).__name__}"))
    return outs


def canonical_cmd_signature(cmd: str) -> Optional[Tuple[str, Tuple[Tuple[str, Any], ...], Tuple[str, ...]]]:
    p = parse_cli_tokens(cmd)
    if not p or not p.get("valid_syntax"):
        return None
    if p["tool"] == "tar":
        p = normalize_tar_parsed(p)
    return (p["tool"], tuple(sorted(p["flags"].items())), tuple(p["pos"]))


def score_cli_prediction(raw_output: str, item_spec: Dict[str, Any]) -> Dict[str, Any]:
    """Score a raw model generation against `item_spec` using the restricted in-memory evaluator."""
    extracted = extract_command_from_output(raw_output)
    if extracted == FORMAT_ERROR_TOKEN or not extracted:
        return {
            "extracted_cmd": None,
            "behav_ok": 0,
            "ref_exact_ok": 0,
            "valid_equiv_ok": 0,
            "status": "FAIL_FORMAT_OR_SYNTAX",
        }

    pred_p = parse_cli_tokens(extracted)
    if pred_p is None:
        return {
            "extracted_cmd": extracted,
            "behav_ok": 0,
            "ref_exact_ok": 0,
            "valid_equiv_ok": 0,
            "status": "FAIL_FORMAT_OR_SYNTAX",
        }
    if pred_p.get("tool") != item_spec["tool"]:
        return {
            "extracted_cmd": extracted,
            "behav_ok": 0,
            "ref_exact_ok": 0,
            "valid_equiv_ok": 0,
            "status": "FAIL_WRONG_TOOL",
        }
    if not pred_p.get("valid_syntax"):
        return {
            "extracted_cmd": extracted,
            "behav_ok": 0,
            "ref_exact_ok": 0,
            "valid_equiv_ok": 0,
            "status": "FAIL_WRONG_FLAG",
        }

    ref_p = parse_cli_tokens(item_spec["ref_cmd"])
    assert ref_p and ref_p["valid_syntax"], f"Invalid ref_cmd in spec: {item_spec}"

    ref_outs = run_on_3_fixtures(ref_p, item_spec)
    pred_outs = run_on_3_fixtures(pred_p, item_spec)
    assert all(rc in (0, 1) for rc, _ in ref_outs), f"Ref failed fixture on {item_spec}: {ref_outs}"

    behav_ok = int(pred_outs == ref_outs)
    raw_ref_tokens_match = int(shlex.split(extracted) == shlex.split(item_spec["ref_cmd"]))

    if behav_ok == 1:
        return {
            "extracted_cmd": extracted,
            "behav_ok": 1,
            "ref_exact_ok": raw_ref_tokens_match,
            "valid_equiv_ok": int(raw_ref_tokens_match == 0),
            "status": "PASS_EXACT_REF" if raw_ref_tokens_match else "PASS_VALID_EQUIV",
        }

    # Behavioral mismatch: diagnose exact error mechanism!
    p_norm = normalize_tar_parsed(pred_p) if pred_p["tool"] == "tar" else pred_p
    r_norm = normalize_tar_parsed(ref_p) if ref_p["tool"] == "tar" else ref_p
    exp_pos = list(item_spec["expected_pos"])
    got_pos = [x[2:] if x.startswith("./") and not ep.startswith("./") else x for x, ep in itertools.zip_longest(p_norm["pos"], exp_pos, fillvalue="")]
    if len(p_norm["pos"]) != len(exp_pos) or got_pos != exp_pos:
        status = "FAIL_WRONG_POSITIONAL"
    else:
        base_fl = dict(item_spec.get("base_required_flags") or {})
        target_fl = dict(r_norm["flags"])
        pred_fl = dict(p_norm["flags"])
        # Is this item a bare/base-only item where NO extra constraint flag was supposed to be added?
        if target_fl == base_fl and len(pred_fl) > len(base_fl) and all(pred_fl.get(k) == v for k, v in base_fl.items()):
            status = "FAIL_OVER_ADDITION"
        # Or is this a constrained item where the model wrote only the bare/base flags (omitting the required constraint)?
        elif len(target_fl) > len(base_fl) and pred_fl == base_fl:
            status = "FAIL_OMISSION"
        else:
            status = "FAIL_WRONG_FLAG"

    return {
        "extracted_cmd": extracted,
        "behav_ok": 0,
        "ref_exact_ok": 0,
        "valid_equiv_ok": 0,
        "status": status,
    }


def run_verifier_self_tests() -> Dict[str, Any]:
    """Unit-test exact match, valid long/short/combined aliases, over-addition, omission, wrong flag, and format errors."""
    spec_bare_grep = {
        "tool": "grep",
        "ref_cmd": "grep alpha.1 server.log",
        "expected_pos": ["alpha.1", "server.log"],
        "base_required_flags": {},
    }
    spec_icase_grep = {
        "tool": "grep",
        "ref_cmd": "grep -i alpha.1 server.log",
        "expected_pos": ["alpha.1", "server.log"],
        "base_required_flags": {},
    }
    spec_head2 = {
        "tool": "head",
        "ref_cmd": "head -q -n 2 a.log b.log",
        "expected_pos": ["a.log", "b.log"],
        "base_required_flags": {"-n": "2"},
    }

    assert score_cli_prediction("<output>\ngrep alpha.1 server.log\n</output>", spec_bare_grep)["status"] == "PASS_EXACT_REF"
    assert score_cli_prediction("<output>\ngrep -e alpha.1 ./server.log\n</output>", spec_bare_grep)["status"] == "PASS_VALID_EQUIV"
    assert score_cli_prediction("<output>\ngrep -i alpha.1 server.log\n</output>", spec_bare_grep)["status"] == "FAIL_OVER_ADDITION"
    assert score_cli_prediction("<output>\ngrep -n alpha.1 server.log\n</output>", spec_bare_grep)["status"] == "FAIL_OVER_ADDITION"

    assert score_cli_prediction("<output>\ngrep --ignore-case alpha.1 server.log\n</output>", spec_icase_grep)["status"] == "PASS_VALID_EQUIV"
    assert score_cli_prediction("<output>\ngrep alpha.1 server.log\n</output>", spec_icase_grep)["status"] == "FAIL_OMISSION"
    assert score_cli_prediction("<output>\ngrep -c alpha.1 server.log\n</output>", spec_icase_grep)["status"] == "FAIL_WRONG_FLAG"

    assert score_cli_prediction("<output>\nhead --silent -2 a.log b.log\n</output>", spec_head2)["status"] == "PASS_VALID_EQUIV"
    assert score_cli_prediction("<output>\nhead -n 2 a.log b.log\n</output>", spec_head2)["status"] == "FAIL_OMISSION"
    assert score_cli_prediction("grep -i alpha.1 server.log", spec_icase_grep)["status"] == "FAIL_FORMAT_OR_SYNTAX"

    spec_tar = {"tool": "tar", "ref_cmd": "tar -tvf backup.tar", "expected_pos": ["backup.tar"], "base_required_flags": {"-t": True}}
    assert score_cli_prediction("<output>\ntar tvf backup.tar\n</output>", spec_tar)["status"] == "PASS_VALID_EQUIV"
    assert score_cli_prediction("<output>\ntar -tf backup.tar\n</output>", spec_tar)["status"] == "FAIL_OMISSION"

    spec_diff = {"tool": "diff", "ref_cmd": "diff -i left.cfg right.cfg", "expected_pos": ["left.cfg", "right.cfg"], "base_required_flags": {}}
    assert score_cli_prediction("<output>\ndiff --ignore-case left.cfg right.cfg\n</output>", spec_diff)["status"] == "PASS_VALID_EQUIV"
    assert score_cli_prediction("<output>\ndiff left.cfg right.cfg\n</output>", spec_diff)["status"] == "FAIL_OMISSION"

    spec_exp = {"tool": "expand", "ref_cmd": "expand table.tsv", "expected_pos": ["table.tsv"], "base_required_flags": {}}
    assert score_cli_prediction("<output>\nexpand -t spaces table.tsv\n</output>", spec_exp)["status"] == "FAIL_OVER_ADDITION"
    spec_exp4 = {"tool": "expand", "ref_cmd": "expand -t 4 table.tsv", "expected_pos": ["table.tsv"], "base_required_flags": {}}
    assert score_cli_prediction("<output>\nexpand -t spaces table.tsv\n</output>", spec_exp4)["status"] == "FAIL_WRONG_FLAG"

    return {"status": "ALL_SELF_TESTS_PASSED", "tools_registered": len(TOOL_GRAMMARS)}


if __name__ == "__main__":
    print(json.dumps(run_verifier_self_tests(), indent=2))
