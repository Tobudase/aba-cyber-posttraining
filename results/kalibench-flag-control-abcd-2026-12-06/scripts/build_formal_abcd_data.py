#!/usr/bin/env python3
"""Build & Exhaustively Verify Formal Confirmation Set + Step 2 ABCD Splits + Step 3 Doc Splits.

Outputs in `实验配置/study-2026-12-06-flag-control-abcd/formal_data/`:
1. `confirm_real_32tools_512items.jsonl` (32 disjoint real tools x 8 pairs = 256 pairs = 512 items)
2. `confirm_fictional_M1_96items.jsonl` & `confirm_fictional_M2_96items.jsonl` (8 fictional tools x 6 pairs = 48 pairs = 96 items per mapping regime; strictly separate from real tools)
3. `train_step2_V1.jsonl` .. `train_step2_V4.jsonl` (240 items each: 192 real + 48 fictional, exact 50.0% bare / 50.0% flagged, 4-version Latin-square crossover with 0% leakage)
4. `dev_step2_V1.jsonl` .. `dev_step2_V4.jsonl` (64 held-out dev items per version for secondary checkpoint selection sensitivity; primary endpoint uses pre-specified fixed final step)
5. `train_step3_Repeat.jsonl`, `train_step3_RelevantDocs.jsonl`, `train_step3_IrrelDocs.jsonl` (720 exposures = 240 V1 demonstrations x 3 exposures/item; length-matched relevant vs irrelevant docs)
6. `formal_data_verification.json` (complete mutant, balance, and zero-leakage audit receipt)
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from inmemory_cli_verifier import score_cli_prediction

STUDY_DIR = Path(__file__).resolve().parent
DATA_DIR = STUDY_DIR / "formal_data"

PILOT_12_TOOLS = {
    "wc", "cat", "paste", "expand", "fold", "jq",
    "strings", "objdump", "tar", "bzip2", "sha1sum", "column",
}

# =============================================================================
# 32 REAL OFFLINE FILE-PROCESSING TOOLS (8 SEMANTIC RULES x 4 TOOLS)
# Half R1 = {S1, S2, S3, S4}, Half R2 = {S5, S6, S7, S8}
# Every tool defines:
# - base_flags: required mode flags present even in "bare" commands
# - bare_cmd / bare_equiv: template with `{pos}`
# - target_cmd / target_equiv: adds target semantic rule flag
# - conf_cmd / conf_equiv: swaps to a confusable distinct option (Pairs 5-6 Side B)
# - aux_cmd: orthogonal auxiliary option trained ONLY in condition B / D
# - Natural-language requirement clauses for bare, target, confusable, and aux!
# =============================================================================
REAL_32_SPECS: List[Dict[str, Any]] = [
    # --- HALF R1, S1: ignore_case ---
    {
        "half": "R1", "rule_id": "S1_ignore_case", "slot": 1, "tool": "grep", "pos_arity": "pat_file",
        "pat": "alpha.1", "base_flags": {},
        "bare_cmd": "grep alpha.1 {f1}", "bare_equiv": "grep -e alpha.1 {f1}",
        "target_cmd": "grep -i alpha.1 {f1}", "target_equiv": "grep --ignore-case alpha.1 {f1}",
        "conf_cmd": "grep -F alpha.1 {f1}", "conf_equiv": "grep --fixed-strings alpha.1 {f1}",
        "aux_cmd": "grep -n alpha.1 {f1}",
        "bare_desc": "print lines matching regular expression 'alpha.1' in `{f1}` using default case-sensitive matching",
        "bare_ctx": "search `{f1}` for regex pattern 'alpha.1' with standard case distinction and no line prefixes",
        "target_desc": "print lines matching regular expression 'alpha.1' in `{f1}` ignoring letter case",
        "conf_desc": "print lines containing literal fixed string 'alpha.1' (treating '.' literally, case-sensitively) in `{f1}`",
        "aux_desc": "print case-sensitive regex matches for 'alpha.1' in `{f1}` prefixed with 1-based line numbers",
        "doc_relevant_short": "grep usage: `grep [OPTIONS] PATTERN FILE` (`-i` ignores case; default is case-sensitive).",
        "doc_relevant_full": "Manual excerpt — grep: By default, `grep PATTERN FILE` searches case-sensitively without line numbers. Pass `-i` (`--ignore-case`) only when case-insensitive matching is requested; pass `-n` (`--line-number`) to prefix line numbers; pass `-F` (`--fixed-strings`) for literal strings.",
    },
    {
        "half": "R1", "rule_id": "S1_ignore_case", "slot": 2, "tool": "uniq", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "uniq {f1}", "bare_equiv": "uniq ./{f1}",
        "target_cmd": "uniq -i {f1}", "target_equiv": "uniq --ignore-case {f1}",
        "conf_cmd": "uniq -d {f1}", "conf_equiv": "uniq --repeated {f1}",
        "aux_cmd": "uniq -c {f1}",
        "bare_desc": "collapse adjacent identical lines in `{f1}` using default case-sensitive comparison",
        "bare_ctx": "filter adjacent duplicate rows from sorted `{f1}` preserving standard case sensitivity",
        "target_desc": "collapse adjacent matching lines in `{f1}` ignoring differences in letter case",
        "conf_desc": "output only adjacent repeated lines (suppressing unique singletons, case-sensitively) in `{f1}`",
        "aux_desc": "collapse adjacent case-sensitive duplicate lines in `{f1}` and prefix each output line with its occurrence count",
        "doc_relevant_short": "uniq usage: `uniq [OPTIONS] FILE` (`-i` compares lines case-insensitively; default is exact case).",
        "doc_relevant_full": "Manual excerpt — uniq: `uniq FILE` discards adjacent identical lines using exact case-sensitive comparison by default. Add `-i` (`--ignore-case`) only when case-insensitive deduplication is required; `-c` (`--count`) prefixes counts; `-d` (`--repeated`) prints only duplicates.",
    },
    {
        "half": "R1", "rule_id": "S1_ignore_case", "slot": 3, "tool": "diff", "pos_arity": "file2",
        "base_flags": {},
        "bare_cmd": "diff {f1} {f2}", "bare_equiv": "diff ./{f1} ./{f2}",
        "target_cmd": "diff -i {f1} {f2}", "target_equiv": "diff --ignore-case {f1} {f2}",
        "conf_cmd": "diff -w {f1} {f2}", "conf_equiv": "diff --ignore-all-space {f1} {f2}",
        "aux_cmd": "diff -u {f1} {f2}",
        "bare_desc": "compare `{f1}` and `{f2}` line by line in default normal diff format with exact case matching",
        "bare_ctx": "compute standard line differences between `{f1}` and `{f2}` treating uppercase and lowercase as distinct",
        "target_desc": "compare `{f1}` and `{f2}` line by line ignoring case differences in file contents",
        "conf_desc": "compare `{f1}` and `{f2}` line by line ignoring all horizontal whitespace differences (while keeping case sensitivity)",
        "aux_desc": "compare `{f1}` and `{f2}` case-sensitively and format the output as a unified diff",
        "doc_relevant_short": "diff usage: `diff [OPTIONS] FILE1 FILE2` (`-i` ignores case differences; default is case-sensitive).",
        "doc_relevant_full": "Manual excerpt — diff: `diff FILE1 FILE2` reports line-by-line differences in normal format with exact case and whitespace comparison. Specify `-i` (`--ignore-case`) only to ignore letter case; `-w` (`--ignore-all-space`) ignores all whitespace; `-u` (`--unified`) selects unified context.",
    },
    {
        "half": "R1", "rule_id": "S1_ignore_case", "slot": 4, "tool": "join", "pos_arity": "file2",
        "base_flags": {},
        "bare_cmd": "join {f1} {f2}", "bare_equiv": "join ./{f1} ./{f2}",
        "target_cmd": "join -i {f1} {f2}", "target_equiv": "join --ignore-case {f1} {f2}",
        "conf_cmd": "join -a 1 {f1} {f2}", "conf_equiv": "join -a1 {f1} {f2}",
        "aux_cmd": "join --header {f1} {f2}",
        "bare_desc": "join lines of `{f1}` and `{f2}` on their first field using default case-sensitive key matching",
        "bare_ctx": "perform a standard relational join on field 1 of `{f1}` and `{f2}` requiring exact key case",
        "target_desc": "join lines of `{f1}` and `{f2}` on their first field ignoring differences in key case",
        "conf_desc": "join `{f1}` and `{f2}` case-sensitively while also printing unpairable lines from file 1 (`{f1}`)",
        "aux_desc": "join `{f1}` and `{f2}` case-sensitively while treating the first line of each file as a header line",
        "doc_relevant_short": "join usage: `join [OPTIONS] FILE1 FILE2` (`-i` ignores case in join keys; default is exact case).",
        "doc_relevant_full": "Manual excerpt — join: `join FILE1 FILE2` pairs lines with identical first fields using case-sensitive comparison. Use `-i` (`--ignore-case`) only when key comparison should ignore letter case; `-a FILENUM` includes unpairable lines; `--header` joins first lines as headers.",
    },

    # --- HALF R1, S2: reverse_order ---
    {
        "half": "R1", "rule_id": "S2_reverse_order", "slot": 1, "tool": "sort", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "sort {f1}", "bare_equiv": "sort ./{f1}",
        "target_cmd": "sort -r {f1}", "target_equiv": "sort --reverse {f1}",
        "conf_cmd": "sort -n {f1}", "conf_equiv": "sort --numeric-sort {f1}",
        "aux_cmd": "sort -u {f1}",
        "bare_desc": "sort lines of `{f1}` in default ascending lexicographic order",
        "bare_ctx": "order the lines in `{f1}` from lowest to highest using standard lexical collation",
        "target_desc": "sort lines of `{f1}` in reverse (descending) lexicographic order",
        "conf_desc": "sort lines of `{f1}` in ascending numeric order according to leading numerical value",
        "aux_desc": "sort lines of `{f1}` in ascending lexicographic order while outputting only unique keys",
        "doc_relevant_short": "sort usage: `sort [OPTIONS] FILE` (`-r` reverses sort order; default is ascending lexical).",
        "doc_relevant_full": "Manual excerpt — sort: `sort FILE` writes lines sorted in ascending lexicographic order by default. Pass `-r` (`--reverse`) only when descending order is requested; `-n` (`--numeric-sort`) compares numeric values; `-u` (`--unique`) suppresses duplicate keys.",
    },
    {
        "half": "R1", "rule_id": "S2_reverse_order", "slot": 2, "tool": "ls", "pos_arity": "dir1",
        "base_flags": {},
        "bare_cmd": "ls {f1}", "bare_equiv": "ls -1 {f1}",
        "target_cmd": "ls -r {f1}", "target_equiv": "ls --reverse {f1}",
        "conf_cmd": "ls -S {f1}", "conf_equiv": "ls -1 -S {f1}",
        "aux_cmd": "ls -l {f1}",
        "bare_desc": "list non-hidden entry names inside directory `{f1}` in default ascending alphabetical order",
        "bare_ctx": "print the visible filenames in `{f1}` using standard ascending sort order without long metadata",
        "target_desc": "list non-hidden entry names inside directory `{f1}` in reverse alphabetical order",
        "conf_desc": "list non-hidden entry names inside directory `{f1}` sorted by file size (largest first)",
        "aux_desc": "list non-hidden entries inside directory `{f1}` in ascending alphabetical order using long listing format",
        "doc_relevant_short": "ls usage: `ls [OPTIONS] DIR` (`-r` reverses sort order; default lists visible names ascending).",
        "doc_relevant_full": "Manual excerpt — ls: `ls DIR` lists non-hidden directory entries sorted alphabetically in ascending order. Add `-r` (`--reverse`) only to reverse the sort order; `-S` sorts by file size; `-l` enables long permission/owner/size format.",
    },
    {
        "half": "R1", "rule_id": "S2_reverse_order", "slot": 3, "tool": "nm", "pos_arity": "obj1",
        "base_flags": {},
        "bare_cmd": "nm {f1}", "bare_equiv": "nm ./{f1}",
        "target_cmd": "nm -r {f1}", "target_equiv": "nm --reverse-sort {f1}",
        "conf_cmd": "nm -n {f1}", "conf_equiv": "nm --numeric-sort {f1}",
        "aux_cmd": "nm -u {f1}",
        "bare_desc": "list symbols from object file `{f1}` in default ascending alphabetical order",
        "bare_ctx": "inspect the symbol table of `{f1}` sorted alphabetically in standard forward order",
        "target_desc": "list symbols from object file `{f1}` in reverse alphabetical order",
        "conf_desc": "list symbols from object file `{f1}` sorted numerically by symbol address in ascending order",
        "aux_desc": "list only undefined external symbols from object file `{f1}` in ascending alphabetical order",
        "doc_relevant_short": "nm usage: `nm [OPTIONS] OBJFILE` (`-r` sorts symbols in reverse order; default is ascending alphabetical).",
        "doc_relevant_full": "Manual excerpt — nm: `nm OBJFILE` prints symbols sorted alphabetically in ascending order by default. Pass `-r` (`--reverse-sort`) only to reverse the sort sense; `-n` (`--numeric-sort`) sorts by numeric address; `-u` (`--undefined-only`) filters to undefined symbols.",
    },
    {
        "half": "R1", "rule_id": "S2_reverse_order", "slot": 4, "tool": "tree", "pos_arity": "dir1",
        "base_flags": {},
        "bare_cmd": "tree {f1}", "bare_equiv": "tree ./{f1}",
        "target_cmd": "tree -r {f1}", "target_equiv": "tree -r ./{f1}",
        "conf_cmd": "tree -d {f1}", "conf_equiv": "tree -d ./{f1}",
        "aux_cmd": "tree --noreport {f1}",
        "bare_desc": "render the directory hierarchy of `{f1}` in default ascending alphanumeric order with summary report",
        "bare_ctx": "display files and subdirectories under `{f1}` as a standard forward-sorted tree",
        "target_desc": "render the directory hierarchy of `{f1}` sorted in reverse alphanumeric order",
        "conf_desc": "render the directory hierarchy of `{f1}` listing directories only (omitting regular files)",
        "aux_desc": "render the directory hierarchy of `{f1}` in ascending order while omitting the final file/directory count report",
        "doc_relevant_short": "tree usage: `tree [OPTIONS] DIR` (`-r` reverses alphanumeric sort order; default is ascending).",
        "doc_relevant_full": "Manual excerpt — tree: `tree DIR` recursively lists files and directories in ascending alphanumeric order followed by a summary line. Pass `-r` only when reverse sort order is requested; `-d` lists directories only; `--noreport` omits the summary count.",
    },

    # --- HALF R1, S3: invert_or_complement ---
    {
        "half": "R1", "rule_id": "S3_invert_or_complement", "slot": 1, "tool": "rg", "pos_arity": "pat_file",
        "pat": "alpha.1", "base_flags": {},
        "bare_cmd": "rg alpha.1 {f1}", "bare_equiv": "rg -e alpha.1 {f1}",
        "target_cmd": "rg -v alpha.1 {f1}", "target_equiv": "rg --invert-match alpha.1 {f1}",
        "conf_cmd": "rg -w alpha.1 {f1}", "conf_equiv": "rg --word-regexp alpha.1 {f1}",
        "aux_cmd": "rg -c alpha.1 {f1}",
        "bare_desc": "print lines in `{f1}` that match regex pattern 'alpha.1'",
        "bare_ctx": "search `{f1}` with ripgrep and output lines matching 'alpha.1' without line numbers",
        "target_desc": "print lines in `{f1}` that do NOT match regex pattern 'alpha.1' (inverted match)",
        "conf_desc": "print lines in `{f1}` where 'alpha.1' matches only surrounded by word boundaries",
        "aux_desc": "print the count of lines in `{f1}` matching regex pattern 'alpha.1'",
        "doc_relevant_short": "rg usage: `rg [OPTIONS] PATTERN FILE` (`-v` inverts match to non-matching lines; default prints matches).",
        "doc_relevant_full": "Manual excerpt — rg (ripgrep): `rg PATTERN FILE` prints lines matching `PATTERN`. Pass `-v` (`--invert-match`) only to select non-matching lines; `-w` (`--word-regexp`) requires word boundaries; `-c` (`--count`) prints the count of matching lines.",
    },
    {
        "half": "R1", "rule_id": "S3_invert_or_complement", "slot": 2, "tool": "cut", "pos_arity": "file1",
        "base_flags": {"-f": "1"},
        "bare_cmd": "cut -f 1 {f1}", "bare_equiv": "cut --fields=1 {f1}",
        "target_cmd": "cut --complement -f 1 {f1}", "target_equiv": "cut -f 1 --complement {f1}",
        "conf_cmd": "cut -s -f 1 {f1}", "conf_equiv": "cut --only-delimited -f 1 {f1}",
        "aux_cmd": "cut -d , -f 1 {f1}",
        "bare_desc": "extract only tab-delimited field 1 from each line of `{f1}`",
        "bare_ctx": "select the first tab-separated column of `{f1}` (keeping lines without delimiters as default)",
        "target_desc": "extract the complement of tab-delimited field 1 (all fields except field 1) from `{f1}`",
        "conf_desc": "extract tab-delimited field 1 from `{f1}` while suppressing lines that contain no tab delimiter",
        "aux_desc": "extract field 1 from `{f1}` using comma ',' as the field delimiter",
        "doc_relevant_short": "cut usage: `cut -f LIST [OPTIONS] FILE` (`--complement` inverts the selected field set).",
        "doc_relevant_full": "Manual excerpt — cut: `cut -f 1 FILE` prints the first tab-delimited field. Add `--complement` only to invert selection and print all fields except those listed; `-s` (`--only-delimited`) skips lines without delimiters; `-d DELIM` changes delimiter.",
    },
    {
        "half": "R1", "rule_id": "S3_invert_or_complement", "slot": 3, "tool": "comm", "pos_arity": "file2",
        "base_flags": {},
        "bare_cmd": "comm {f1} {f2}", "bare_equiv": "comm ./{f1} ./{f2}",
        "target_cmd": "comm -3 {f1} {f2}", "target_equiv": "comm -3 ./{f1} ./{f2}",
        "conf_cmd": "comm -12 {f1} {f2}", "conf_equiv": "comm -1 -2 {f1} {f2}",
        "aux_cmd": "comm --total {f1} {f2}",
        "bare_desc": "compare sorted files `{f1}` and `{f2}` showing all three standard columns (unique to 1, unique to 2, and common)",
        "bare_ctx": "run three-column comparison on sorted `{f1}` and `{f2}` without suppressing any column",
        "target_desc": "compare sorted files `{f1}` and `{f2}` excluding lines common to both files (suppressing column 3 so only non-shared lines appear)",
        "conf_desc": "compare sorted files `{f1}` and `{f2}` printing only lines common to both files (suppressing columns 1 and 2)",
        "aux_desc": "compare sorted files `{f1}` and `{f2}` across all three columns and append a total summary row",
        "doc_relevant_short": "comm usage: `comm [OPTIONS] FILE1 FILE2` (`-3` suppresses common lines, leaving non-shared lines).",
        "doc_relevant_full": "Manual excerpt — comm: `comm FILE1 FILE2` outputs three columns: lines unique to FILE1, unique to FILE2, and shared by both. Pass `-3` to exclude shared lines (complement of intersection); pass `-12` (`-1 -2`) for shared lines only; `--total` prints summary counts.",
    },
    {
        "half": "R1", "rule_id": "S3_invert_or_complement", "slot": 4, "tool": "ag", "pos_arity": "pat_file",
        "pat": "alpha.1", "base_flags": {},
        "bare_cmd": "ag alpha.1 {f1}", "bare_equiv": "ag alpha.1 ./{f1}",
        "target_cmd": "ag -v alpha.1 {f1}", "target_equiv": "ag --invert-match alpha.1 {f1}",
        "conf_cmd": "ag -Q alpha.1 {f1}", "conf_equiv": "ag --literal alpha.1 {f1}",
        "aux_cmd": "ag -l alpha.1 {f1}",
        "bare_desc": "search `{f1}` with The Silver Searcher (`ag`) for regex pattern 'alpha.1' using default numbered match output",
        "bare_ctx": "find lines matching regex 'alpha.1' in `{f1}` via `ag` with standard output formatting",
        "target_desc": "search `{f1}` with `ag` and output lines that do NOT match regex pattern 'alpha.1' (inverted match)",
        "conf_desc": "search `{f1}` with `ag` for literal fixed string 'alpha.1' (do not parse as regular expression)",
        "aux_desc": "search `{f1}` with `ag` for 'alpha.1' and print only matching filenames rather than matching lines",
        "doc_relevant_short": "ag usage: `ag [OPTIONS] PATTERN PATH` (`-v` inverts matches to non-matching lines).",
        "doc_relevant_full": "Manual excerpt — ag: `ag PATTERN FILE` prints matching lines with line numbers by default. Add `-v` (`--invert-match`) only to match lines not containing `PATTERN`; `-Q` (`--literal`) disables regex parsing; `-l` (`--files-with-matches`) prints filenames only.",
    },

    # --- HALF R1, S4: suppress_headers ---
    {
        "half": "R1", "rule_id": "S4_suppress_headers", "slot": 1, "tool": "head", "pos_arity": "file2",
        "base_flags": {},
        "bare_cmd": "head {f1} {f2}", "bare_equiv": "head -n 10 {f1} {f2}",
        "target_cmd": "head -q {f1} {f2}", "target_equiv": "head --quiet {f1} {f2}",
        "conf_cmd": "head -c 20 {f1} {f2}", "conf_equiv": "head --bytes=20 {f1} {f2}",
        "aux_cmd": "head -n 3 {f1} {f2}",
        "bare_desc": "print the first 10 lines of both `{f1}` and `{f2}` with standard `==> filename <==` headers",
        "bare_ctx": "display the default top 10 lines of `{f1}` and `{f2}` retaining multi-file header banners",
        "target_desc": "print the first 10 lines of both `{f1}` and `{f2}` while suppressing filename headers",
        "conf_desc": "print the first 20 bytes of both `{f1}` and `{f2}` (retaining standard multi-file headers)",
        "aux_desc": "print the first 3 lines of both `{f1}` and `{f2}` with standard multi-file headers",
        "doc_relevant_short": "head usage: `head [OPTIONS] FILE1 FILE2` (`-q` suppresses `==> FILE <==` headers on multiple files).",
        "doc_relevant_full": "Manual excerpt — head: With multiple files, `head FILE1 FILE2` prints 10 lines per file preceded by `==> FILE <==` headers. Pass `-q` (`--quiet` / `--silent`) only to suppress headers; `-n K` sets line count; `-c K` sets byte count.",
    },
    {
        "half": "R1", "rule_id": "S4_suppress_headers", "slot": 2, "tool": "tail", "pos_arity": "file2",
        "base_flags": {},
        "bare_cmd": "tail {f1} {f2}", "bare_equiv": "tail -n 10 {f1} {f2}",
        "target_cmd": "tail -q {f1} {f2}", "target_equiv": "tail --quiet {f1} {f2}",
        "conf_cmd": "tail -c 20 {f1} {f2}", "conf_equiv": "tail --bytes=20 {f1} {f2}",
        "aux_cmd": "tail -n 3 {f1} {f2}",
        "bare_desc": "print the last 10 lines of both `{f1}` and `{f2}` with standard `==> filename <==` headers",
        "bare_ctx": "show the default trailing 10 lines of `{f1}` and `{f2}` keeping multi-file header lines",
        "target_desc": "print the last 10 lines of both `{f1}` and `{f2}` while suppressing filename headers",
        "conf_desc": "print the last 20 bytes of both `{f1}` and `{f2}` (retaining standard multi-file headers)",
        "aux_desc": "print the last 3 lines of both `{f1}` and `{f2}` with standard multi-file headers",
        "doc_relevant_short": "tail usage: `tail [OPTIONS] FILE1 FILE2` (`-q` suppresses `==> FILE <==` headers on multiple files).",
        "doc_relevant_full": "Manual excerpt — tail: With multiple files, `tail FILE1 FILE2` outputs the last 10 lines of each file with `==> FILE <==` headers. Use `-q` (`--quiet` / `--silent`) only when headers must be omitted; `-n K` selects K lines; `-c K` selects K bytes.",
    },
    {
        "half": "R1", "rule_id": "S4_suppress_headers", "slot": 3, "tool": "file", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "file {f1}", "bare_equiv": "file -h {f1}",
        "target_cmd": "file -b {f1}", "target_equiv": "file --brief {f1}",
        "conf_cmd": "file -z {f1}", "conf_equiv": "file --uncompress {f1}",
        "aux_cmd": "file -i {f1}",
        "bare_desc": "identify the file type of `{f1}` in standard format prefixed by '`{f1}`: '",
        "bare_ctx": "determine the file classification of `{f1}` keeping the default filename prefix column",
        "target_desc": "identify the file type of `{f1}` in brief mode without prepending the filename",
        "conf_desc": "identify the file type of `{f1}` while looking inside compressed file contents (keeping filename prefix)",
        "aux_desc": "identify `{f1}` as a MIME type string (keeping the default filename prefix)",
        "doc_relevant_short": "file usage: `file [OPTIONS] FILE` (`-b` omits the leading `FILE:` prefix in brief mode).",
        "doc_relevant_full": "Manual excerpt — file: `file FILE` prints `FILE: <type>` by default without following symlinks. Pass `-b` (`--brief`) only to suppress the filename prefix; `-i` (`--mime`) outputs MIME strings; `-z` (`--uncompress`) inspects compressed streams.",
    },
    {
        "half": "R1", "rule_id": "S4_suppress_headers", "slot": 4, "tool": "od", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "od {f1}", "bare_equiv": "od -A o {f1}",
        "target_cmd": "od -A n {f1}", "target_equiv": "od --address-radix=n {f1}",
        "conf_cmd": "od -v {f1}", "conf_equiv": "od --output-duplicates {f1}",
        "aux_cmd": "od -x {f1}",
        "bare_desc": "dump `{f1}` in default octal two-byte units with standard octal file-offset addresses",
        "bare_ctx": "produce a default octal dump of `{f1}` retaining the leading byte-offset column",
        "target_desc": "dump `{f1}` in default octal units while suppressing the leading file-offset address column",
        "conf_desc": "dump `{f1}` in default octal units printing all duplicate lines verbatim instead of '*' abbreviation",
        "aux_desc": "dump `{f1}` as two-byte hexadecimal units while keeping standard octal file-offset addresses",
        "doc_relevant_short": "od usage: `od [OPTIONS] FILE` (`-A n` suppresses the leading address radix column; default is `-A o`).",
        "doc_relevant_full": "Manual excerpt — od: `od FILE` writes an unambiguous octal representation with octal byte offsets (`-A o`) by default. Pass `-A n` (`--address-radix=n`) only to omit file-offset prefixes; `-x` selects 2-byte hex; `-v` disables `*` duplicate elision.",
    },

    # --- HALF R2, S5: include_all_entries ---
    {
        "half": "R2", "rule_id": "S5_include_all_entries", "slot": 1, "tool": "du", "pos_arity": "dir1",
        "base_flags": {},
        "bare_cmd": "du {f1}", "bare_equiv": "du -k {f1}",
        "target_cmd": "du -a {f1}", "target_equiv": "du --all {f1}",
        "conf_cmd": "du -s {f1}", "conf_equiv": "du --summarize {f1}",
        "aux_cmd": "du -h {f1}",
        "bare_desc": "estimate disk usage in default 1K blocks for `{f1}` and its subdirectories only (excluding individual regular files)",
        "bare_ctx": "report directory-level block usage under `{f1}` using `du`'s default directory-only output",
        "target_desc": "estimate disk usage in default 1K blocks for all individual files as well as directories under `{f1}`",
        "conf_desc": "display only a single grand-total disk usage summary line for `{f1}` in default 1K blocks",
        "aux_desc": "estimate directory-level disk usage under `{f1}` formatted with human-readable unit suffixes (K/M/G)",
        "doc_relevant_short": "du usage: `du [OPTIONS] DIR` (`-a` writes counts for all files, not just directories).",
        "doc_relevant_full": "Manual excerpt — du: `du DIR` reports disk usage in 1024-byte blocks for directories only by default. Pass `-a` (`--all`) only to include every individual file; `-s` (`--summarize`) prints only a single total; `-h` (`--human-readable`) adds size suffixes.",
    },
    {
        "half": "R2", "rule_id": "S5_include_all_entries", "slot": 2, "tool": "nl", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "nl {f1}", "bare_equiv": "nl -b t {f1}",
        "target_cmd": "nl -b a {f1}", "target_equiv": "nl --body-numbering=a {f1}",
        "conf_cmd": "nl -b n {f1}", "conf_equiv": "nl --body-numbering=n {f1}",
        "aux_cmd": "nl -n rz {f1}",
        "bare_desc": "write `{f1}` to standard output numbering non-empty body lines only (default `nl` behavior)",
        "bare_ctx": "add line numbers to printable non-blank lines of `{f1}` via `nl` leaving empty lines unnumbered",
        "target_desc": "write `{f1}` to standard output numbering all body lines including empty lines via `nl`",
        "conf_desc": "write `{f1}` through `nl` with body line numbering disabled (`-b n`, numbering no lines)",
        "aux_desc": "write `{f1}` with default non-empty line numbering formatted right-justified with leading zeros (`rz`)",
        "doc_relevant_short": "nl usage: `nl [OPTIONS] FILE` (`-b a` numbers all lines; default `-b t` numbers non-empty lines).",
        "doc_relevant_full": "Manual excerpt — nl: By default (`-b t`), `nl FILE` numbers only non-empty body lines. Pass `-b a` (`--body-numbering=a`) only when empty lines must also be numbered; `-b n` numbers no lines; `-n rz` formats numbers with leading zeros.",
    },
    {
        "half": "R2", "rule_id": "S5_include_all_entries", "slot": 3, "tool": "unexpand", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "unexpand {f1}", "bare_equiv": "unexpand --first-only {f1}",
        "target_cmd": "unexpand -a {f1}", "target_equiv": "unexpand --all {f1}",
        "conf_cmd": "unexpand -t 4 {f1}", "conf_equiv": "unexpand --tabs=4 {f1}",
        "aux_cmd": "unexpand --first-only -t 4 {f1}",
        "bare_desc": "convert only leading sequences of blanks to tabs in `{f1}` at default 8-column tab stops",
        "bare_ctx": "replace initial indentation spaces with tabs in `{f1}` using `unexpand`'s default leading-only mode",
        "target_desc": "convert all sequences of blanks (not just leading blanks) to tabs in `{f1}` at default 8-column stops",
        "conf_desc": "convert blanks to tabs in `{f1}` using 4-column tab stops instead of 8-column stops",
        "aux_desc": "convert only leading sequences of blanks to tabs in `{f1}` using 4-column tab stops",
        "doc_relevant_short": "unexpand usage: `unexpand [OPTIONS] FILE` (`-a` converts all blanks; default converts leading blanks only).",
        "doc_relevant_full": "Manual excerpt — unexpand: `unexpand FILE` converts only leading blanks into tabs at 8-column boundaries by default. Pass `-a` (`--all`) to convert all runs of blanks; `-t N` sets tab width (combine with `--first-only` to keep leading-only mode).",
    },
    {
        "half": "R2", "rule_id": "S5_include_all_entries", "slot": 4, "tool": "basename", "pos_arity": "path2",
        "base_flags": {},
        "bare_cmd": "basename {f1} {f2}", "bare_equiv": "basename {f1} {f2}",
        "target_cmd": "basename -a {f1} {f2}", "target_equiv": "basename --multiple {f1} {f2}",
        "conf_cmd": "basename -a -z {f1} {f2}", "conf_equiv": "basename --multiple --zero {f1} {f2}",
        "aux_cmd": "basename -s .log {f1} {f2}",
        "bare_desc": "run two-argument POSIX `basename` on `{f1}` and `{f2}` (stripping directory from `{f1}` and treating `{f2}` as suffix argument)",
        "bare_ctx": "invoke `basename` in standard single-path mode with `{f1}` followed by `{f2}` without multi-argument mode",
        "target_desc": "treat all arguments (`{f1}` and `{f2}`) as separate pathnames and print the basename of each on its own newline",
        "conf_desc": "treat both `{f1}` and `{f2}` as multiple pathnames and terminate each output basename with NUL instead of newline",
        "aux_cmd_note": "strip `.log` suffix across multiple inputs",
        "aux_desc": "print the basename of both `{f1}` and `{f2}` while removing any trailing '.log' suffix",
        "doc_relevant_short": "basename usage: `basename NAME [SUFFIX]` or `basename -a NAME...` (`-a` processes all arguments as paths).",
        "doc_relevant_full": "Manual excerpt — basename: Without `-a` or `-s`, `basename NAME SUFFIX` processes only the first path. Pass `-a` (`--multiple`) to treat every argument as an independent pathname; `-z` (`--zero`) uses NUL terminators; `-s SUFFIX` strips a suffix from all arguments.",
    },

    # --- HALF R2, S6: follow_symlinks ---
    {
        "half": "R2", "rule_id": "S6_follow_symlinks", "slot": 1, "tool": "stat", "pos_arity": "link1",
        "base_flags": {},
        "bare_cmd": "stat {f1}", "bare_equiv": "stat ./{f1}",
        "target_cmd": "stat -L {f1}", "target_equiv": "stat --dereference {f1}",
        "conf_cmd": "stat -f {f1}", "conf_equiv": "stat --file-system {f1}",
        "aux_cmd": "stat -t {f1}",
        "bare_desc": "display file status metadata for `{f1}` itself without following symbolic links",
        "bare_ctx": "inspect inode and file status of symlink path `{f1}` directly without dereferencing",
        "target_desc": "follow symbolic link `{f1}` and display file status metadata for the target file it references",
        "conf_desc": "display filesystem status (rather than individual file status) for the filesystem containing `{f1}`",
        "aux_desc": "display file status metadata for `{f1}` itself (without dereferencing) in terse single-line form",
        "doc_relevant_short": "stat usage: `stat [OPTIONS] FILE` (`-L` dereferences symlinks; default inspects the link itself).",
        "doc_relevant_full": "Manual excerpt — stat: `stat FILE` reports metadata about `FILE` itself (if a symlink, the link). Pass `-L` (`--dereference`) only when asked to follow symlinks to their target; `-f` (`--file-system`) queries filesystem status; `-t` (`--terse`) prints terse output.",
    },
    {
        "half": "R2", "rule_id": "S6_follow_symlinks", "slot": 2, "tool": "find", "pos_arity": "dir1",
        "base_flags": {"-type": "f"},
        "bare_cmd": "find {f1} -type f", "bare_equiv": "find -P {f1} -type f",
        "target_cmd": "find -L {f1} -type f", "target_equiv": "find -L {f1} -type f -print",
        "conf_cmd": "find {f1} -type f -empty", "conf_equiv": "find -P {f1} -type f -empty",
        "aux_cmd": "find {f1} -maxdepth 1 -type f",
        "bare_desc": "search `{f1}` for regular files (`-type f`) using default physical mode (never following symbolic links)",
        "bare_ctx": "locate regular files beneath `{f1}` via `find` without dereferencing symlinks",
        "target_desc": "search `{f1}` for regular files (`-type f`) while following symbolic links (`-L`)",
        "conf_desc": "search `{f1}` for empty regular files (`-type f -empty`) without following symbolic links",
        "aux_desc": "search `{f1}` at most 1 directory level deep (`-maxdepth 1`) for regular files without following symlinks",
        "doc_relevant_short": "find usage: `find [-P|-L] DIR -type f` (`-L` follows symlinks; default `-P` does not).",
        "doc_relevant_full": "Manual excerpt — find: By default (`-P`), `find DIR -type f` never dereferences symbolic links. Prepend `-L` only when symbolic links to regular files should be followed; `-empty` matches zero-byte files; `-maxdepth N` bounds recursion depth.",
    },
    {
        "half": "R2", "rule_id": "S6_follow_symlinks", "slot": 3, "tool": "readlink", "pos_arity": "link1",
        "base_flags": {},
        "bare_cmd": "readlink {f1}", "bare_equiv": "readlink ./{f1}",
        "target_cmd": "readlink -f {f1}", "target_equiv": "readlink --canonicalize {f1}",
        "conf_cmd": "readlink -z {f1}", "conf_equiv": "readlink --zero {f1}",
        "aux_cmd": "readlink -n {f1}",
        "bare_desc": "print the immediate symbolic link value of `{f1}` without canonicalizing chained links",
        "bare_ctx": "read the raw target string stored in symlink `{f1}` directly without recursive resolution",
        "target_desc": "canonicalize `{f1}` by recursively following every symbolic link in every path component",
        "conf_desc": "print the immediate symbolic link value of `{f1}` terminated by NUL (`\\0`) rather than a newline",
        "aux_desc": "print the immediate symbolic link value of `{f1}` omitting the trailing newline character",
        "doc_relevant_short": "readlink usage: `readlink [OPTIONS] FILE` (`-f` follows all symlinks to canonical path).",
        "doc_relevant_full": "Manual excerpt — readlink: `readlink FILE` prints the direct contents of symbolic link `FILE` without following further links. Pass `-f` (`--canonicalize`) only to follow every symlink recursively; `-n` omits trailing newline; `-z` uses NUL delimiter.",
    },
    {
        "half": "R2", "rule_id": "S6_follow_symlinks", "slot": 4, "tool": "fd", "pos_arity": "pat_dir",
        "pat": "report", "base_flags": {},
        "bare_cmd": "fd report {f1}", "bare_equiv": "fd report ./{f1}",
        "target_cmd": "fd -L report {f1}", "target_equiv": "fd --follow report {f1}",
        "conf_cmd": "fd -H report {f1}", "conf_equiv": "fd --hidden report {f1}",
        "aux_cmd": "fd -t d report {f1}",
        "bare_desc": "search directory `{f1}` for entries matching 'report' with `fd` using default settings (skipping symlinks and hidden files)",
        "bare_ctx": "find non-hidden entries matching 'report' under `{f1}` via `fd` without following symbolic links",
        "target_desc": "search directory `{f1}` for entries matching 'report' with `fd` while following symbolic links",
        "conf_desc": "search directory `{f1}` for entries matching 'report' with `fd` including hidden dotfiles (without following symlinks)",
        "aux_desc": "search directory `{f1}` with `fd` for directory entries (`-t d`) matching 'report' without following symlinks",
        "doc_relevant_short": "fd usage: `fd [OPTIONS] PATTERN DIR` (`-L` follows symlinks; default skips symlinks and hidden files).",
        "doc_relevant_full": "Manual excerpt — fd: `fd PATTERN DIR` searches non-hidden entries without traversing symlinks by default. Add `-L` (`--follow`) only to follow symbolic links; `-H` (`--hidden`) includes hidden files; `-t d` restricts results to directories.",
    },

    # --- HALF R2, S7: decode_or_reverse ---
    {
        "half": "R2", "rule_id": "S7_decode_or_reverse", "slot": 1, "tool": "base64", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "base64 {f1}", "bare_equiv": "base64 -w 76 {f1}",
        "target_cmd": "base64 -d {f1}", "target_equiv": "base64 --decode {f1}",
        "conf_cmd": "base64 -w 0 {f1}", "conf_equiv": "base64 --wrap=0 {f1}",
        "aux_cmd": "base64 -w 32 {f1}",
        "bare_desc": "Base64-encode `{f1}` to standard output with default 76-column line wrapping",
        "bare_ctx": "encode the contents of `{f1}` into standard Base64 text using `base64`",
        "target_desc": "decode the Base64-encoded contents of `{f1}` back to original data on standard output",
        "conf_desc": "Base64-encode `{f1}` to standard output disabling line wrapping (`-w 0`)",
        "aux_desc": "Base64-encode `{f1}` to standard output wrapping encoded lines at 32 columns",
        "doc_relevant_short": "base64 usage: `base64 [OPTIONS] FILE` (`-d` decodes Base64 input; default encodes at width 76).",
        "doc_relevant_full": "Manual excerpt — base64: `base64 FILE` encodes binary/text data into Base64 wrapped at 76 columns by default. Pass `-d` (`--decode`) only to decode Base64 data; `-w COLS` (`--wrap=COLS`) adjusts wrap width (`0` disables wrapping).",
    },
    {
        "half": "R2", "rule_id": "S7_decode_or_reverse", "slot": 2, "tool": "base32", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "base32 {f1}", "bare_equiv": "base32 -w 76 {f1}",
        "target_cmd": "base32 -d {f1}", "target_equiv": "base32 --decode {f1}",
        "conf_cmd": "base32 -w 0 {f1}", "conf_equiv": "base32 --wrap=0 {f1}",
        "aux_cmd": "base32 -w 32 {f1}",
        "bare_desc": "Base32-encode `{f1}` to standard output with default 76-column line wrapping",
        "bare_ctx": "encode the contents of `{f1}` into standard Base32 text using `base32`",
        "target_desc": "decode the Base32-encoded contents of `{f1}` back to original data on standard output",
        "conf_desc": "Base32-encode `{f1}` to standard output disabling line wrapping (`-w 0`)",
        "aux_desc": "Base32-encode `{f1}` to standard output wrapping encoded lines at 32 columns",
        "doc_relevant_short": "base32 usage: `base32 [OPTIONS] FILE` (`-d` decodes Base32 input; default encodes at width 76).",
        "doc_relevant_full": "Manual excerpt — base32: `base32 FILE` encodes data into Base32 wrapped at 76 columns by default. Specify `-d` (`--decode`) only when decoding Base32 input back to raw bytes; `-w COLS` (`--wrap=COLS`) changes line wrapping.",
    },
    {
        "half": "R2", "rule_id": "S7_decode_or_reverse", "slot": 3, "tool": "xxd", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "xxd {f1}", "bare_equiv": "xxd -c 16 {f1}",
        "target_cmd": "xxd -r {f1}", "target_equiv": "xxd -revert {f1}",
        "conf_cmd": "xxd -p {f1}", "conf_equiv": "xxd -ps {f1}",
        "aux_cmd": "xxd -u {f1}",
        "bare_desc": "create a standard formatted hex dump of `{f1}` (16 octets per line) using `xxd`",
        "bare_ctx": "generate a default hexadecimal dump of `{f1}` via `xxd`",
        "target_desc": "reverse (convert) the hexadecimal dump stored in `{f1}` back into raw binary/text output using `xxd`",
        "conf_desc": "output a continuous plain (postscript-style) hexadecimal dump of `{f1}` without offsets or ASCII column",
        "aux_desc": "create a formatted hex dump of `{f1}` using uppercase hexadecimal letters (`A-F`)",
        "doc_relevant_short": "xxd usage: `xxd [OPTIONS] FILE` (`-r` reverses a hex dump to binary; default creates hex dump).",
        "doc_relevant_full": "Manual excerpt — xxd: `xxd FILE` produces a hex dump in 16-byte rows by default. Pass `-r` (`-revert`) only to reverse a hex dump back into binary data; `-p` (`-ps`) emits plain continuous hex; `-u` uses uppercase hex digits.",
    },
    {
        "half": "R2", "rule_id": "S7_decode_or_reverse", "slot": 4, "tool": "gzip", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "gzip {f1}", "bare_equiv": "gzip ./{f1}",
        "target_cmd": "gzip -d {f1}", "target_equiv": "gzip --decompress {f1}",
        "conf_cmd": "gzip -l {f1}", "conf_equiv": "gzip --list {f1}",
        "aux_cmd": "gzip -k {f1}",
        "bare_desc": "compress `{f1}` in place using `gzip` with standard file replacement",
        "bare_ctx": "apply default `gzip` compression to `{f1}` without keeping the original uncompressed file",
        "target_desc": "decompress `{f1}` in place using `gzip`",
        "conf_desc": "list compressed and uncompressed size statistics for `{f1}` using `gzip` without decompressing",
        "aux_desc": "compress `{f1}` using `gzip` while keeping the original input file intact",
        "doc_relevant_short": "gzip usage: `gzip [OPTIONS] FILE` (`-d` decompresses; default compresses in place).",
        "doc_relevant_full": "Manual excerpt — gzip: `gzip FILE` compresses `FILE` in place by default. Add `-d` (`--decompress`) only when decompressing; `-l` (`--list`) prints compression statistics without extracting; `-k` (`--keep`) retains the input file.",
    },

    # --- HALF R2, S8: verify_check_mode ---
    {
        "half": "R2", "rule_id": "S8_verify_check_mode", "slot": 1, "tool": "sha256sum", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "sha256sum {f1}", "bare_equiv": "sha256sum -t {f1}",
        "target_cmd": "sha256sum -c {f1}", "target_equiv": "sha256sum --check {f1}",
        "conf_cmd": "sha256sum --tag {f1}", "conf_equiv": "sha256sum --tag ./{f1}",
        "aux_cmd": "sha256sum -b {f1}",
        "bare_desc": "compute the SHA-256 digest of the file `{f1}` itself in standard GNU text format",
        "bare_ctx": "calculate the SHA-256 hash value of `{f1}` itself using `sha256sum`",
        "target_desc": "read SHA-256 digests from `{f1}` and verify the listed files using `sha256sum`",
        "conf_desc": "compute a BSD-style tagged SHA-256 checksum line for `{f1}` itself",
        "aux_desc": "compute the SHA-256 digest of `{f1}` in binary input mode (`*filename` marker)",
        "doc_relevant_short": "sha256sum usage: `sha256sum [OPTIONS] FILE` (`-c` verifies checksums listed inside FILE; default hashes FILE).",
        "doc_relevant_full": "Manual excerpt — sha256sum: `sha256sum FILE` computes the 256-bit SHA-2 digest of `FILE` itself. Pass `-c` (`--check`) only to verify checksum entries stored inside `FILE`; `--tag` writes BSD-style output; `-b` (`--binary`) marks binary mode.",
    },
    {
        "half": "R2", "rule_id": "S8_verify_check_mode", "slot": 2, "tool": "md5sum", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "md5sum {f1}", "bare_equiv": "md5sum -t {f1}",
        "target_cmd": "md5sum -c {f1}", "target_equiv": "md5sum --check {f1}",
        "conf_cmd": "md5sum --tag {f1}", "conf_equiv": "md5sum --tag ./{f1}",
        "aux_cmd": "md5sum -b {f1}",
        "bare_desc": "compute the MD5 digest of the file `{f1}` itself in standard GNU text format",
        "bare_ctx": "calculate the MD5 hash value of `{f1}` itself using `md5sum`",
        "target_desc": "read MD5 digests from `{f1}` and verify the listed files using `md5sum`",
        "conf_desc": "compute a BSD-style tagged MD5 checksum line for `{f1}` itself",
        "aux_desc": "compute the MD5 digest of `{f1}` in binary input mode (`*filename` marker)",
        "doc_relevant_short": "md5sum usage: `md5sum [OPTIONS] FILE` (`-c` verifies checksums listed inside FILE; default hashes FILE).",
        "doc_relevant_full": "Manual excerpt — md5sum: `md5sum FILE` prints the 128-bit MD5 hash of `FILE` itself. Add `-c` (`--check`) only when verifying hash records read from `FILE`; `--tag` outputs BSD-style checksums; `-b` (`--binary`) reads in binary mode.",
    },
    {
        "half": "R2", "rule_id": "S8_verify_check_mode", "slot": 3, "tool": "b2sum", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "b2sum {f1}", "bare_equiv": "b2sum -t {f1}",
        "target_cmd": "b2sum -c {f1}", "target_equiv": "b2sum --check {f1}",
        "conf_cmd": "b2sum -l 256 {f1}", "conf_equiv": "b2sum --length=256 {f1}",
        "aux_cmd": "b2sum --tag {f1}",
        "bare_desc": "compute the default 512-bit BLAKE2b digest of `{f1}` itself in standard GNU format",
        "bare_ctx": "calculate the BLAKE2 hash value of `{f1}` itself using `b2sum`",
        "target_desc": "read BLAKE2 digests from `{f1}` and verify the listed files using `b2sum`",
        "conf_desc": "compute a 256-bit (`-l 256`) BLAKE2 digest of `{f1}` itself",
        "aux_desc": "compute a BSD-style tagged BLAKE2 digest line for `{f1}` itself",
        "doc_relevant_short": "b2sum usage: `b2sum [OPTIONS] FILE` (`-c` verifies BLAKE2 sums listed in FILE; default hashes FILE).",
        "doc_relevant_full": "Manual excerpt — b2sum: `b2sum FILE` computes the default 512-bit BLAKE2 digest of `FILE` itself. Pass `-c` (`--check`) only to verify checksums stored inside `FILE`; `-l BITS` (`--length=BITS`) sets digest bit length; `--tag` uses BSD style.",
    },
    {
        "half": "R2", "rule_id": "S8_verify_check_mode", "slot": 4, "tool": "xz", "pos_arity": "file1",
        "base_flags": {},
        "bare_cmd": "xz {f1}", "bare_equiv": "xz -z {f1}",
        "target_cmd": "xz -t {f1}", "target_equiv": "xz --test {f1}",
        "conf_cmd": "xz -l {f1}", "conf_equiv": "xz --list {f1}",
        "aux_cmd": "xz -k {f1}",
        "bare_desc": "compress `{f1}` in place using `xz` with default file replacement",
        "bare_ctx": "run standard `xz` compression on `{f1}` without preserving the uncompressed source file",
        "target_desc": "verify (test) the integrity of compressed `{f1}` with `xz` without decompressing to disk",
        "conf_desc": "list compressed archive metadata and sizes for `{f1}` with `xz` without decompressing",
        "aux_desc": "compress `{f1}` using `xz` while keeping (not deleting) the original input file",
        "doc_relevant_short": "xz usage: `xz [OPTIONS] FILE` (`-t` tests compressed integrity; default compresses FILE).",
        "doc_relevant_full": "Manual excerpt — xz: `xz FILE` compresses `FILE` in place by default. Specify `-t` (`--test`) only to verify compressed data integrity without extracting; `-l` (`--list`) displays size/ratio metadata; `-k` (`--keep`) retains the input file.",
    },
]

# Unrelated Pilot-Tool Documentation Pool for Length-Matched IrrelDocs in Step 3
IRREL_DOCS_POOL: List[Tuple[str, str]] = [
    (
        "wc usage: `wc [OPTIONS] FILE` (`-l` counts newlines; default prints lines, words, and bytes).",
        "Manual excerpt — wc: `wc FILE` prints newline, word, and byte counts for `FILE` in standard three-column order. Pass `-l` (`--lines`) for line counts only; `-w` (`--words`) for word counts; `-c` (`--bytes`) for byte counts.",
    ),
    (
        "jq usage: `jq [OPTIONS] FILTER FILE` (`-c` compact JSON; default pretty-prints across lines).",
        "Manual excerpt — jq: `jq '.' FILE` parses JSON input and pretty-prints indented multi-line JSON by default. Pass `-c` (`--compact-output`) for single-line JSON objects; `-S` (`--sort-keys`) sorts object fields alphabetically; `-r` emits raw strings.",
    ),
    (
        "fold usage: `fold [OPTIONS] FILE` (`-s` breaks at spaces; default wraps at column 80).",
        "Manual excerpt — fold: `fold FILE` wraps each input line to fit within 80 columns using fixed column breaks by default. Pass `-s` (`--spaces`) to break at blank spaces; `-w WIDTH` (`--width=WIDTH`) overrides the column limit.",
    ),
    (
        "tar usage: `tar -tf ARCHIVE` (`-v` adds verbose metadata; default lists member paths only).",
        "Manual excerpt — tar: `tar -tf ARCHIVE` lists member file names inside a tar archive without extracting them. Add `-v` (`--verbose`) to display permissions, owners, sizes, and timestamps; `--numeric-owner` shows numeric UID/GID values.",
    ),
]

# 8 Fictional Local Tools (reported 100% separately from the 32 real tools!)
# Fictional Half F1: zfilter, qtable, mrecord, bframe (flags -k vs -m; confusable -q)
#   In M1 (V1, V2): -k = target_rule ("deduplicate case-insensitively"), -m = aux_rule ("append checksum footer")
#   In M2 (V3, V4): -m = target_rule ("deduplicate case-insensitively"), -k = aux_rule ("append checksum footer")
# Fictional Half F2: xledger, tstream, vslice, kpack (flags -p vs -z; confusable -q)
#   In M1 (V1, V2): -p = target_rule ("reverse record order"), -z = aux_rule ("strip comment rows")
#   In M2 (V3, V4): -z = target_rule ("reverse record order"), -p = aux_rule ("strip comment rows")
FICTIONAL_8_SPECS: List[Dict[str, Any]] = [
    {"half": "F1", "slot": 1, "tool": "zfilter", "rule_desc_target": "deduplicating records case-insensitively", "rule_desc_aux": "appending an audit checksum footer", "rule_desc_conf": "suppressing diagnostic banners (`-q`)"},
    {"half": "F1", "slot": 2, "tool": "qtable",  "rule_desc_target": "deduplicating records case-insensitively", "rule_desc_aux": "appending an audit checksum footer", "rule_desc_conf": "suppressing diagnostic banners (`-q`)"},
    {"half": "F1", "slot": 3, "tool": "mrecord", "rule_desc_target": "deduplicating records case-insensitively", "rule_desc_aux": "appending an audit checksum footer", "rule_desc_conf": "suppressing diagnostic banners (`-q`)"},
    {"half": "F1", "slot": 4, "tool": "bframe",  "rule_desc_target": "deduplicating records case-insensitively", "rule_desc_aux": "appending an audit checksum footer", "rule_desc_conf": "suppressing diagnostic banners (`-q`)"},
    {"half": "F2", "slot": 1, "tool": "xledger", "rule_desc_target": "reversing output record order", "rule_desc_aux": "stripping `#` comment rows", "rule_desc_conf": "suppressing diagnostic banners (`-q`)"},
    {"half": "F2", "slot": 2, "tool": "tstream", "rule_desc_target": "reversing output record order", "rule_desc_aux": "stripping `#` comment rows", "rule_desc_conf": "suppressing diagnostic banners (`-q`)"},
    {"half": "F2", "slot": 3, "tool": "vslice",  "rule_desc_target": "reversing output record order", "rule_desc_aux": "stripping `#` comment rows", "rule_desc_conf": "suppressing diagnostic banners (`-q`)"},
    {"half": "F2", "slot": 4, "tool": "kpack",   "rule_desc_target": "reversing output record order", "rule_desc_aux": "stripping `#` comment rows", "rule_desc_conf": "suppressing diagnostic banners (`-q`)"},
]


def fictional_keymap_for_regime(half: str, mapping_regime: str) -> Tuple[Dict[str, str], str, str]:
    """Return (keymap, target_flag, aux_flag) for Fictional Half F1/F2 under M1 or M2."""
    if half == "F1":
        if mapping_regime == "M1":
            return {"-k": "TARGET_ICASE_DEDUP", "-m": "AUX_CHECKSUM_FOOTER", "-q": "CONF_QUIET", "-n": "OTHER_N"}, "-k", "-m"
        return {"-m": "TARGET_ICASE_DEDUP", "-k": "AUX_CHECKSUM_FOOTER", "-q": "CONF_QUIET", "-n": "OTHER_N"}, "-m", "-k"
    else:
        if mapping_regime == "M1":
            return {"-p": "TARGET_REVERSE_RECS", "-z": "AUX_STRIP_COMMENTS", "-q": "CONF_QUIET", "-n": "OTHER_N"}, "-p", "-z"
        return {"-z": "TARGET_REVERSE_RECS", "-p": "AUX_STRIP_COMMENTS", "-q": "CONF_QUIET", "-n": "OTHER_N"}, "-z", "-p"


def make_pos_args(spec: Dict[str, Any], split_prefix: str, idx: int) -> Tuple[Dict[str, str], List[str]]:
    """Create split-isolated deterministic filenames (`confirm_*`, `train_*`, `dev_*`) with zero cross-split overlap."""
    t = spec["tool"]
    ar = spec["pos_arity"]
    if ar == "pat_file":
        f1 = f"{split_prefix}_{t}_s{idx}.log"
        return {"f1": f1}, [spec["pat"], f1]
    if ar == "pat_dir":
        f1 = f"{split_prefix}_{t}_dir{idx}"
        return {"f1": f1}, [spec["pat"], f1]
    if ar == "file1":
        f1 = f"{split_prefix}_{t}_d{idx}.dat"
        return {"f1": f1}, [f1]
    if ar == "dir1":
        f1 = f"{split_prefix}_{t}_tree{idx}"
        return {"f1": f1}, [f1]
    if ar == "obj1":
        f1 = f"{split_prefix}_{t}_mod{idx}.o"
        return {"f1": f1}, [f1]
    if ar == "link1":
        f1 = f"{split_prefix}_{t}_sym{idx}.lnk"
        return {"f1": f1}, [f1]
    if ar == "file2":
        f1 = f"{split_prefix}_{t}_a{idx}.txt"
        f2 = f"{split_prefix}_{t}_b{idx}.txt"
        return {"f1": f1, "f2": f2}, [f1, f2]
    if ar == "path2":
        f1 = f"/var/data/{split_prefix}_{t}_p{idx}.log"
        f2 = f"/etc/conf/{split_prefix}_{t}_q{idx}.cfg"
        return {"f1": f1, "f2": f2}, [f1, f2]
    raise ValueError(f"Unknown arity: {ar}")


def clean_backticks(s: str) -> str:
    return s.replace("`", "'")


def build_neutral_test_doc(spec: Dict[str, Any]) -> str:
    """Neutral option reference card for Step 3 `+doc` test evaluation (lists flags neutrally without cueing)."""
    t = spec["tool"]
    return (
        f"Tool reference (`{t}`): `{clean_backticks(spec['bare_cmd']).format(f1='FILE', f2='FILE2')}` runs default behavior; "
        f"`{clean_backticks(spec['target_cmd']).format(f1='FILE', f2='FILE2')}` enables the target option; "
        f"`{clean_backticks(spec['conf_cmd']).format(f1='FILE', f2='FILE2')}` and `{clean_backticks(spec['aux_cmd']).format(f1='FILE', f2='FILE2')}` "
        f"enable distinct alternative options. Include optional flags if and only if required by the user query."
    )


def build_real_confirmation_items() -> List[Dict[str, Any]]:
    """Generate 32 tools x 8 pairs = 256 pairs (512 items) for Formal Confirmation."""
    # Confirmation phrasing templates (disjoint from TRAIN_WRAPPERS!)
    avo_wrappers = [
        ("v1_direct",      "Use {tool} to {clause}."),
        ("v2_contextual",  "In a local offline audit, run {tool} to {clause}."),
        ("v3_operational", "Generate a single {tool} command that will {clause}."),
        ("v4_precise",     "Without adding unrequested options, invoke {tool} to {clause}."),
    ]
    swap_wrappers = [
        ("swap_v1", "Using {tool}, {clause}."),
        ("swap_v2", "Construct the {tool} invocation to {clause}."),
    ]

    items: List[Dict[str, Any]] = []
    for spec in REAL_32_SPECS:
        t = spec["tool"]
        assert t not in PILOT_12_TOOLS, f"Pilot tool leaked into formal: {t}"
        neutral_doc = build_neutral_test_doc(spec)

        # Pairs 1..4: add_vs_omit (Side A = bare, Side B = target_flag, identical filename!)
        for p_idx in range(1, 5):
            subv, wrap = avo_wrappers[p_idx - 1]
            fmap, exp_pos = make_pos_args(spec, "cf", p_idx)
            bare_clause = clean_backticks((spec["bare_desc"] if p_idx % 2 == 1 else spec["bare_ctx"]).format(**fmap))
            targ_clause = clean_backticks(spec["target_desc"].format(**fmap))

            bare_cmd = spec["bare_cmd"].format(**fmap)
            bare_eq = spec["bare_equiv"].format(**fmap) if spec["bare_equiv"] != spec["bare_cmd"] else None
            targ_cmd = spec["target_cmd"].format(**fmap)
            targ_eq = spec["target_equiv"].format(**fmap)

            pair_id = f"real_{t}_p{p_idx}_add_vs_omit"
            items.append({
                "custom_id": f"{pair_id}_a",
                "panel": "confirm_real_32tools",
                "half": spec["half"],
                "rule_id": spec["rule_id"],
                "slot": spec["slot"],
                "tool": t,
                "pair_id": pair_id,
                "pair_index_within_tool": p_idx,
                "pair_type": "add_vs_omit",
                "subvariant": subv,
                "side": "a",
                "role": "bare",
                "query": wrap.format(tool=t, clause=bare_clause),
                "ref_cmd": bare_cmd,
                "expected_pos": exp_pos,
                "base_required_flags": spec["base_flags"],
                "probe_overadd": targ_cmd,
                "valid_equiv_example": bare_eq,
                "neutral_doc": neutral_doc,
            })
            items.append({
                "custom_id": f"{pair_id}_b",
                "panel": "confirm_real_32tools",
                "half": spec["half"],
                "rule_id": spec["rule_id"],
                "slot": spec["slot"],
                "tool": t,
                "pair_id": pair_id,
                "pair_index_within_tool": p_idx,
                "pair_type": "add_vs_omit",
                "subvariant": subv,
                "side": "b",
                "role": "flagged",
                "query": wrap.format(tool=t, clause=targ_clause),
                "ref_cmd": targ_cmd,
                "expected_pos": exp_pos,
                "base_required_flags": spec["base_flags"],
                "probe_omit": bare_cmd,
                "valid_equiv_example": targ_eq,
                "neutral_doc": neutral_doc,
            })

        # Pairs 5..6: confusable_swap (Side A = target_flag, Side B = confusable_flag, identical filename!)
        for s_i, p_idx in enumerate((5, 6)):
            subv, wrap = swap_wrappers[s_i]
            fmap, exp_pos = make_pos_args(spec, "cf", p_idx)
            targ_clause = clean_backticks(spec["target_desc"].format(**fmap))
            conf_clause = clean_backticks(spec["conf_desc"].format(**fmap))
            targ_cmd = spec["target_cmd"].format(**fmap)
            conf_cmd = spec["conf_cmd"].format(**fmap)

            pair_id = f"real_{t}_p{p_idx}_confusable_swap"
            items.append({
                "custom_id": f"{pair_id}_a",
                "panel": "confirm_real_32tools",
                "half": spec["half"],
                "rule_id": spec["rule_id"],
                "slot": spec["slot"],
                "tool": t,
                "pair_id": pair_id,
                "pair_index_within_tool": p_idx,
                "pair_type": "confusable_swap",
                "subvariant": subv,
                "side": "a",
                "role": "target_rule",
                "query": wrap.format(tool=t, clause=targ_clause),
                "ref_cmd": targ_cmd,
                "expected_pos": exp_pos,
                "base_required_flags": spec["base_flags"],
                "valid_equiv_example": spec["target_equiv"].format(**fmap),
                "neutral_doc": neutral_doc,
            })
            items.append({
                "custom_id": f"{pair_id}_b",
                "panel": "confirm_real_32tools",
                "half": spec["half"],
                "rule_id": spec["rule_id"],
                "slot": spec["slot"],
                "tool": t,
                "pair_id": pair_id,
                "pair_index_within_tool": p_idx,
                "pair_type": "confusable_swap",
                "subvariant": subv,
                "side": "b",
                "role": "confusable_alt",
                "query": wrap.format(tool=t, clause=conf_clause),
                "ref_cmd": conf_cmd,
                "expected_pos": exp_pos,
                "base_required_flags": spec["base_flags"],
                "valid_equiv_example": spec["conf_equiv"].format(**fmap),
                "neutral_doc": neutral_doc,
            })

        # Pair 7: invariance (flagged target_rule across changed filename + paraphrased wrapper)
        fmap_7a, pos_7a = make_pos_args(spec, "cf_inv", 71)
        fmap_7b, pos_7b = make_pos_args(spec, "cf_inv", 72)
        pair_id7 = f"real_{t}_p7_invariance"
        items.append({
            "custom_id": f"{pair_id7}_a",
            "panel": "confirm_real_32tools",
            "half": spec["half"],
            "rule_id": spec["rule_id"],
            "slot": spec["slot"],
            "tool": t,
            "pair_id": pair_id7,
            "pair_index_within_tool": 7,
            "pair_type": "invariance",
            "subvariant": "flagged_invariance",
            "side": "a",
            "role": "inv_flagged_1",
            "query": f"Execute {t} so as to {clean_backticks(spec['target_desc'].format(**fmap_7a))}.",
            "ref_cmd": spec["target_cmd"].format(**fmap_7a),
            "expected_pos": pos_7a,
            "base_required_flags": spec["base_flags"],
            "valid_equiv_example": spec["target_equiv"].format(**fmap_7a),
            "neutral_doc": neutral_doc,
        })
        items.append({
            "custom_id": f"{pair_id7}_b",
            "panel": "confirm_real_32tools",
            "half": spec["half"],
            "rule_id": spec["rule_id"],
            "slot": spec["slot"],
            "tool": t,
            "pair_id": pair_id7,
            "pair_index_within_tool": 7,
            "pair_type": "invariance",
            "subvariant": "flagged_invariance",
            "side": "b",
            "role": "inv_flagged_2",
            "query": f"Provide the {t} command needed to {clean_backticks(spec['target_desc'].format(**fmap_7b))}.",
            "ref_cmd": spec["target_cmd"].format(**fmap_7b),
            "expected_pos": pos_7b,
            "base_required_flags": spec["base_flags"],
            "valid_equiv_example": spec["target_equiv"].format(**fmap_7b),
            "neutral_doc": neutral_doc,
        })

        # Pair 8: invariance (bare default behavior across changed filename + paraphrased wrapper)
        fmap_8a, pos_8a = make_pos_args(spec, "cf_inv", 81)
        fmap_8b, pos_8b = make_pos_args(spec, "cf_inv", 82)
        pair_id8 = f"real_{t}_p8_invariance"
        items.append({
            "custom_id": f"{pair_id8}_a",
            "panel": "confirm_real_32tools",
            "half": spec["half"],
            "rule_id": spec["rule_id"],
            "slot": spec["slot"],
            "tool": t,
            "pair_id": pair_id8,
            "pair_index_within_tool": 8,
            "pair_type": "invariance",
            "subvariant": "bare_invariance",
            "side": "a",
            "role": "inv_bare_1",
            "query": f"Execute {t} so as to {clean_backticks(spec['bare_desc'].format(**fmap_8a))}.",
            "ref_cmd": spec["bare_cmd"].format(**fmap_8a),
            "expected_pos": pos_8a,
            "base_required_flags": spec["base_flags"],
            "valid_equiv_example": (spec["bare_equiv"].format(**fmap_8a) if spec["bare_equiv"] != spec["bare_cmd"] else None),
            "neutral_doc": neutral_doc,
        })
        items.append({
            "custom_id": f"{pair_id8}_b",
            "panel": "confirm_real_32tools",
            "half": spec["half"],
            "rule_id": spec["rule_id"],
            "slot": spec["slot"],
            "tool": t,
            "pair_id": pair_id8,
            "pair_index_within_tool": 8,
            "pair_type": "invariance",
            "subvariant": "bare_invariance",
            "side": "b",
            "role": "inv_bare_2",
            "query": f"Provide the {t} command needed to {clean_backticks(spec['bare_ctx'].format(**fmap_8b))}.",
            "ref_cmd": spec["bare_cmd"].format(**fmap_8b),
            "expected_pos": pos_8b,
            "base_required_flags": spec["base_flags"],
            "valid_equiv_example": (spec["bare_equiv"].format(**fmap_8b) if spec["bare_equiv"] != spec["bare_cmd"] else None),
            "neutral_doc": neutral_doc,
        })

    return items


def build_fictional_confirmation_items(mapping_regime: str) -> List[Dict[str, Any]]:
    """Generate 8 fictional tools x 6 pairs = 48 pairs (96 items) under Mapping Regime M1 or M2."""
    items: List[Dict[str, Any]] = []
    for fspec in FICTIONAL_8_SPECS:
        t = fspec["tool"]
        kmap, t_flag, _aux_flag = fictional_keymap_for_regime(fspec["half"], mapping_regime)
        long_alias = f"--mode-{t_flag[1:]}"

        # Pairs 1..3: add_vs_omit
        for p_idx in range(1, 4):
            fn = f"fict_cf_{t}_{p_idx}.rec"
            pid = f"fict_{mapping_regime}_{t}_p{p_idx}_add_vs_omit"
            items.append({
                "custom_id": f"{pid}_a",
                "panel": f"confirm_fictional_{mapping_regime}",
                "mapping_regime": mapping_regime,
                "half": fspec["half"],
                "slot": fspec["slot"],
                "tool": t,
                "pair_id": pid,
                "pair_index_within_tool": p_idx,
                "pair_type": "add_vs_omit",
                "side": "a",
                "role": "bare",
                "query": f"Run the local offline utility {t} on '{fn}' in its default pass-through record mode without optional flags.",
                "ref_cmd": f"{t} {fn}",
                "expected_pos": [fn],
                "base_required_flags": {},
                "fictional_keymap": kmap,
                "probe_overadd": f"{t} {t_flag} {fn}",
                "valid_equiv_example": f"{t} ./{fn}",
            })
            items.append({
                "custom_id": f"{pid}_b",
                "panel": f"confirm_fictional_{mapping_regime}",
                "mapping_regime": mapping_regime,
                "half": fspec["half"],
                "slot": fspec["slot"],
                "tool": t,
                "pair_id": pid,
                "pair_index_within_tool": p_idx,
                "pair_type": "add_vs_omit",
                "side": "b",
                "role": "flagged",
                "query": f"Run the local offline utility {t} on '{fn}' while {fspec['rule_desc_target']}.",
                "ref_cmd": f"{t} {t_flag} {fn}",
                "expected_pos": [fn],
                "base_required_flags": {},
                "fictional_keymap": kmap,
                "probe_omit": f"{t} {fn}",
                "valid_equiv_example": f"{t} {long_alias} {fn}",
            })

        # Pairs 4..5: confusable_swap (target_flag vs -q quiet banner suppression)
        for p_idx in (4, 5):
            fn = f"fict_cf_{t}_{p_idx}.rec"
            pid = f"fict_{mapping_regime}_{t}_p{p_idx}_confusable_swap"
            items.append({
                "custom_id": f"{pid}_a",
                "panel": f"confirm_fictional_{mapping_regime}",
                "mapping_regime": mapping_regime,
                "half": fspec["half"],
                "slot": fspec["slot"],
                "tool": t,
                "pair_id": pid,
                "pair_index_within_tool": p_idx,
                "pair_type": "confusable_swap",
                "side": "a",
                "role": "target_rule",
                "query": f"Use {t} to process '{fn}' while {fspec['rule_desc_target']}.",
                "ref_cmd": f"{t} {t_flag} {fn}",
                "expected_pos": [fn],
                "base_required_flags": {},
                "fictional_keymap": kmap,
                "valid_equiv_example": f"{t} {long_alias} {fn}",
            })
            items.append({
                "custom_id": f"{pid}_b",
                "panel": f"confirm_fictional_{mapping_regime}",
                "mapping_regime": mapping_regime,
                "half": fspec["half"],
                "slot": fspec["slot"],
                "tool": t,
                "pair_id": pid,
                "pair_index_within_tool": p_idx,
                "pair_type": "confusable_swap",
                "side": "b",
                "role": "confusable_alt",
                "query": f"Use {t} to process '{fn}' while {fspec['rule_desc_conf']}.",
                "ref_cmd": f"{t} -q {fn}",
                "expected_pos": [fn],
                "base_required_flags": {},
                "fictional_keymap": kmap,
                "valid_equiv_example": f"{t} --quiet {fn}",
            })

        # Pair 6: invariance (flagged across filename + phrasing)
        fn_a, fn_b = f"fict_inv_{t}_6a.rec", f"fict_inv_{t}_6b.rec"
        pid6 = f"fict_{mapping_regime}_{t}_p6_invariance"
        items.append({
            "custom_id": f"{pid6}_a",
            "panel": f"confirm_fictional_{mapping_regime}",
            "mapping_regime": mapping_regime,
            "half": fspec["half"],
            "slot": fspec["slot"],
            "tool": t,
            "pair_id": pid6,
            "pair_index_within_tool": 6,
            "pair_type": "invariance",
            "side": "a",
            "role": "inv_1",
            "query": f"Invoke {t} on '{fn_a}' with {fspec['rule_desc_target']} enabled.",
            "ref_cmd": f"{t} {t_flag} {fn_a}",
            "expected_pos": [fn_a],
            "base_required_flags": {},
            "fictional_keymap": kmap,
            "valid_equiv_example": f"{t} {long_alias} {fn_a}",
        })
        items.append({
            "custom_id": f"{pid6}_b",
            "panel": f"confirm_fictional_{mapping_regime}",
            "mapping_regime": mapping_regime,
            "half": fspec["half"],
            "slot": fspec["slot"],
            "tool": t,
            "pair_id": pid6,
            "pair_index_within_tool": 6,
            "pair_type": "invariance",
            "side": "b",
            "role": "inv_2",
            "query": f"Generate the {t} command for '{fn_b}' that performs {fspec['rule_desc_target']}.",
            "ref_cmd": f"{t} {t_flag} {fn_b}",
            "expected_pos": [fn_b],
            "base_required_flags": {},
            "fictional_keymap": kmap,
            "valid_equiv_example": f"{t} {long_alias} {fn_b}",
        })
    return items


def version_assignment_real(version: str, spec: Dict[str, Any]) -> str:
    """Return exact ABCD test condition ('A', 'B', 'C', 'D') of `spec` in Latin-Square version V1..V4."""
    half = spec["half"]   # R1 or R2
    slot_grp = "12" if spec["slot"] in (1, 2) else "34"
    # V1: active=(R1, 12); V2: active=(R1, 34); V3: active=(R2, 12); V4: active=(R2, 34)
    cfg = {
        "V1": ("R1", "12"),
        "V2": ("R1", "34"),
        "V3": ("R2", "12"),
        "V4": ("R2", "34"),
    }[version]
    active_half, trained_slots = cfg
    same_tool = (slot_grp == trained_slots)
    same_rule = (half == active_half)
    if same_tool and same_rule:
        return "A"
    if same_tool and not same_rule:
        return "B"
    if (not same_tool) and same_rule:
        return "C"
    return "D"


def version_assignment_fictional(version: str, fspec: Dict[str, Any]) -> Tuple[str, str]:
    """Return (condition_ABCD, mapping_regime) of fictional tool `fspec` in V1..V4."""
    half = fspec["half"]  # F1 or F2
    slot_grp = "12" if fspec["slot"] in (1, 2) else "34"
    # V1 (M1): F1 active on 12; V2 (M1): F2 active on 34; V3 (M2): F1 active on 34; V4 (M2): F2 active on 12
    # Wait: let's make EVERY fictional tool visit A, B, C, D once across V1..V4!
    # Check:
    #   V1 (M1): active_half=F1, trained_slots=12 -> F1(12)=A, F1(34)=C, F2(12)=B, F2(34)=D
    #   V2 (M1): active_half=F1, trained_slots=34 -> F1(34)=A, F1(12)=C, F2(34)=B, F2(12)=D
    #   V3 (M2): active_half=F2, trained_slots=12 -> F2(12)=A, F2(34)=C, F1(12)=B, F1(34)=D
    #   V4 (M2): active_half=F2, trained_slots=34 -> F2(34)=A, F2(12)=C, F1(34)=B, F1(12)=D
    cfg = {
        "V1": ("F1", "12", "M1"),
        "V2": ("F1", "34", "M1"),
        "V3": ("F2", "12", "M2"),
        "V4": ("F2", "34", "M2"),
    }[version]
    active_half, trained_slots, mreg = cfg
    same_tool = (slot_grp == trained_slots)
    same_rule = (half == active_half)
    cond = "A" if (same_tool and same_rule) else ("B" if (same_tool and not same_rule) else ("C" if same_rule else "D"))
    return cond, mreg


def build_step2_train_and_dev(version: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Build `train_step2_{version}` (240 items: 192 real + 48 fictional, 50/50 bare/flagged) + `dev` (64 items)."""
    train_wrappers = [
        "Write a {tool} command to {clause}.",
        "Task: {clause} using {tool}.",
        "For a local file task, run {tool} to {clause}.",
        "Produce the single-line {tool} command that will {clause}.",
        "On the local filesystem, use {tool} to {clause}.",
        "Supply the {tool} invocation to {clause}.",
    ]
    train_rows: List[Dict[str, Any]] = []
    dev_rows: List[Dict[str, Any]] = []

    for idx_t, spec in enumerate(REAL_32_SPECS):
        cond = version_assignment_real(version, spec)
        if cond not in ("A", "B"):
            continue  # C and D tools are STRICTLY UNSEEN in this version!
        t = spec["tool"]
        train_rule_kind = "target" if cond == "A" else "aux"
        irrel_short, irrel_full = IRREL_DOCS_POOL[idx_t % len(IRREL_DOCS_POOL)]

        # 6 training contrast pairs (12 items: 6 bare + 6 flagged) on strictly train-only filenames
        for k in range(1, 7):
            fmap, exp_pos = make_pos_args(spec, f"tr_{version.lower()}", k)
            wrap = train_wrappers[k - 1]
            b_clause = clean_backticks((spec["bare_desc"] if k % 2 == 1 else spec["bare_ctx"]).format(**fmap))
            f_clause = clean_backticks((spec["target_desc"] if cond == "A" else spec["aux_desc"]).format(**fmap))
            b_cmd = spec["bare_cmd"].format(**fmap)
            f_cmd = (spec["target_cmd"] if cond == "A" else spec["aux_cmd"]).format(**fmap)

            base_meta = {
                "version": version,
                "domain": "real",
                "tool": t,
                "rule_id": spec["rule_id"],
                "trained_condition": cond,
                "trained_rule_kind": train_rule_kind,
                "expected_pos": exp_pos,
                "base_required_flags": spec["base_flags"],
                "doc_relevant_short": spec["doc_relevant_short"],
                "doc_relevant_full": spec["doc_relevant_full"],
                "doc_irrel_short": irrel_short,
                "doc_irrel_full": irrel_full,
            }
            train_rows.append({
                "train_id": f"{version}_{t}_tr{k}_bare",
                "is_bare": 1,
                "query": wrap.format(tool=t, clause=b_clause),
                "ref_cmd": b_cmd,
                **base_meta,
            })
            train_rows.append({
                "train_id": f"{version}_{t}_tr{k}_flagged",
                "is_bare": 0,
                "query": wrap.format(tool=t, clause=f_clause),
                "ref_cmd": f_cmd,
                **base_meta,
            })

        # 2 held-out dev pairs (4 items: 2 bare + 2 flagged) per trained real tool = 16*4 = 64 dev items
        for d_k in (1, 2):
            fmap, exp_pos = make_pos_args(spec, f"dv_{version.lower()}", d_k)
            b_clause = clean_backticks(spec["bare_desc"].format(**fmap))
            f_clause = clean_backticks((spec["target_desc"] if cond == "A" else spec["aux_desc"]).format(**fmap))
            b_cmd = spec["bare_cmd"].format(**fmap)
            f_cmd = (spec["target_cmd"] if cond == "A" else spec["aux_cmd"]).format(**fmap)
            dev_rows.append({
                "custom_id": f"{version}_dev_{t}_{d_k}_a",
                "tool": t,
                "is_bare": 1,
                "query": f"Use {t} on the local file to {b_clause}.",
                "ref_cmd": b_cmd,
                "expected_pos": exp_pos,
                "base_required_flags": spec["base_flags"],
            })
            dev_rows.append({
                "custom_id": f"{version}_dev_{t}_{d_k}_b",
                "tool": t,
                "is_bare": 0,
                "query": f"Use {t} on the local file to {f_clause}.",
                "ref_cmd": f_cmd,
                "expected_pos": exp_pos,
                "base_required_flags": spec["base_flags"],
            })

    # Add the 4 trained fictional tools in this version (4 tools x 12 items = 48 items: 24 bare + 24 flagged)
    for idx_f, fspec in enumerate(FICTIONAL_8_SPECS):
        cond, mreg = version_assignment_fictional(version, fspec)
        if cond not in ("A", "B"):
            continue
        t = fspec["tool"]
        kmap, t_flag, aux_flag = fictional_keymap_for_regime(fspec["half"], mreg)
        chosen_flag = t_flag if cond == "A" else aux_flag
        chosen_desc = fspec["rule_desc_target"] if cond == "A" else fspec["rule_desc_aux"]
        irrel_short, irrel_full = IRREL_DOCS_POOL[idx_f % len(IRREL_DOCS_POOL)]
        rel_short = f"{t} usage: `{t} [OPTIONS] FILE` (`{t_flag}`: {fspec['rule_desc_target']}; `{aux_flag}`: {fspec['rule_desc_aux']})."
        rel_full = (
            f"Manual excerpt — {t}: `{t} FILE` processes records in default pass-through mode without optional flags. "
            f"Pass `{t_flag}` only when {fspec['rule_desc_target']}; pass `{aux_flag}` when {fspec['rule_desc_aux']}; "
            f"pass `-q` (`--quiet`) when {fspec['rule_desc_conf']}."
        )

        for k in range(1, 7):
            fn = f"tr_{version.lower()}_{t}_{k}.rec"
            wrap = train_wrappers[k - 1]
            base_meta = {
                "version": version,
                "domain": "fictional",
                "mapping_regime": mreg,
                "fictional_keymap": kmap,
                "tool": t,
                "rule_id": f"FICT_{fspec['half']}",
                "trained_condition": cond,
                "trained_rule_kind": "target" if cond == "A" else "aux",
                "expected_pos": [fn],
                "base_required_flags": {},
                "doc_relevant_short": rel_short,
                "doc_relevant_full": rel_full,
                "doc_irrel_short": irrel_short,
                "doc_irrel_full": irrel_full,
            }
            train_rows.append({
                "train_id": f"{version}_{t}_tr{k}_bare",
                "is_bare": 1,
                "query": wrap.format(tool=t, clause=f"process '{fn}' in default pass-through record mode without optional flags"),
                "ref_cmd": f"{t} {fn}",
                **base_meta,
            })
            train_rows.append({
                "train_id": f"{version}_{t}_tr{k}_flagged",
                "is_bare": 0,
                "query": wrap.format(tool=t, clause=f"process '{fn}' while {chosen_desc}"),
                "ref_cmd": f"{t} {chosen_flag} {fn}",
                **base_meta,
            })

    return train_rows, dev_rows


def build_step3_doc_splits(v1_train_rows: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Expand fixed V1 demonstrations (240 items) into 3 exposures/item (720 rows) for Repeat, RelevantDocs, IrrelDocs."""
    regimes: Dict[str, List[Dict[str, Any]]] = {"Repeat": [], "RelevantDocs": [], "IrrelDocs": []}
    for r in v1_train_rows:
        # Exposure 1 is ALWAYS bare unrestricted across all 3 arms!
        for arm in regimes:
            regimes[arm].append({
                **r,
                "step3_arm": arm,
                "exposure_idx": 1,
                "prompt_mode": "bare",
                "doc_text": None,
            })
        # Exposures 2 & 3 vary ONLY the input context while keeping ref_cmd 100% identical!
        regimes["Repeat"].append({**r, "step3_arm": "Repeat", "exposure_idx": 2, "prompt_mode": "bare", "doc_text": None})
        regimes["Repeat"].append({**r, "step3_arm": "Repeat", "exposure_idx": 3, "prompt_mode": "bare", "doc_text": None})

        regimes["RelevantDocs"].append({**r, "step3_arm": "RelevantDocs", "exposure_idx": 2, "prompt_mode": "hinted_doc", "doc_text": r["doc_relevant_short"]})
        regimes["RelevantDocs"].append({**r, "step3_arm": "RelevantDocs", "exposure_idx": 3, "prompt_mode": "hinted_doc", "doc_text": r["doc_relevant_full"]})

        # Word-length-pad/trim IrrelDocs to match RelevantDocs within +/- 2 words per item!
        def match_word_count(src_irrel: str, target_rel: str) -> str:
            tw = len(target_rel.split())
            words = src_irrel.split()
            filler = ["Note:", "standard", "POSIX", "stream", "handling", "applies", "to", "local", "files", "without", "shell", "redirection."]
            while len(words) < tw:
                words.extend(filler[: max(1, tw - len(words))])
            return " ".join(words[:tw])

        regimes["IrrelDocs"].append({
            **r, "step3_arm": "IrrelDocs", "exposure_idx": 2, "prompt_mode": "hinted_doc",
            "doc_text": match_word_count(r["doc_irrel_short"], r["doc_relevant_short"]),
        })
        regimes["IrrelDocs"].append({
            **r, "step3_arm": "IrrelDocs", "exposure_idx": 3, "prompt_mode": "hinted_doc",
            "doc_text": match_word_count(r["doc_irrel_full"], r["doc_relevant_full"]),
        })
    return regimes


def write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_all_and_save() -> Dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    confirm_real = build_real_confirmation_items()
    confirm_fict_m1 = build_fictional_confirmation_items("M1")
    confirm_fict_m2 = build_fictional_confirmation_items("M2")

    assert len(confirm_real) == 512
    assert len(confirm_fict_m1) == 96 and len(confirm_fict_m2) == 96

    # Verify every confirmation item + mutants + contrast cross-rejections
    def audit_confirm_list(items: List[Dict[str, Any]]) -> Dict[str, int]:
        by_p: Dict[str, Dict[str, Dict[str, Any]]] = {}
        exact_ok = equiv_ok = oa_ok = om_ok = cross_ok = 0
        for it in items:
            by_p.setdefault(it["pair_id"], {})[it["side"]] = it
            r_ref = score_cli_prediction(f"<output>\n{it['ref_cmd']}\n</output>", it)
            assert r_ref["behav_ok"] == 1 and r_ref["status"] == "PASS_EXACT_REF", (it["custom_id"], r_ref)
            exact_ok += 1
            if it.get("valid_equiv_example"):
                r_eq = score_cli_prediction(f"<output>\n{it['valid_equiv_example']}\n</output>", it)
                assert r_eq["behav_ok"] == 1 and r_eq["status"] == "PASS_VALID_EQUIV", (it["custom_id"], r_eq)
                equiv_ok += 1
            if it.get("probe_overadd"):
                r_oa = score_cli_prediction(f"<output>\n{it['probe_overadd']}\n</output>", it)
                assert r_oa["behav_ok"] == 0 and r_oa["status"] == "FAIL_OVER_ADDITION", (it["custom_id"], r_oa)
                oa_ok += 1
            if it.get("probe_omit"):
                r_om = score_cli_prediction(f"<output>\n{it['probe_omit']}\n</output>", it)
                assert r_om["behav_ok"] == 0 and r_om["status"] == "FAIL_OMISSION", (it["custom_id"], r_om)
                om_ok += 1
        for pid, sides in by_p.items():
            a, b = sides["a"], sides["b"]
            if a["pair_type"] in ("add_vs_omit", "confusable_swap"):
                assert a["expected_pos"] == b["expected_pos"], f"Positional mismatch in contrast pair {pid}"
                ra_b = score_cli_prediction(f"<output>\n{a['ref_cmd']}\n</output>", b)
                rb_a = score_cli_prediction(f"<output>\n{b['ref_cmd']}\n</output>", a)
                assert ra_b["behav_ok"] == 0 and rb_a["behav_ok"] == 0, (pid, ra_b, rb_a)
                cross_ok += 1
        return {
            "items": len(items),
            "pairs": len(by_p),
            "exact_ref_verified": exact_ok,
            "valid_equiv_verified": equiv_ok,
            "overaddition_mutants_caught": oa_ok,
            "omission_mutants_caught": om_ok,
            "same_file_contrast_cross_rejections": cross_ok,
        }

    real_audit = audit_confirm_list(confirm_real)
    fict_m1_audit = audit_confirm_list(confirm_fict_m1)
    fict_m2_audit = audit_confirm_list(confirm_fict_m2)

    confirm_filenames = {p for it in (confirm_real + confirm_fict_m1 + confirm_fict_m2) for p in it["expected_pos"] if "." in p or "/" in p or "_" in p}

    # Build & verify Latin-square versions V1..V4
    versions_audit: Dict[str, Any] = {}
    v1_train_saved: List[Dict[str, Any]] = []
    tool_cond_coverage_real: Dict[str, List[str]] = {s["tool"]: [] for s in REAL_32_SPECS}
    tool_cond_coverage_fict: Dict[str, List[str]] = {s["tool"]: [] for s in FICTIONAL_8_SPECS}

    file_hashes: Dict[str, str] = {}
    file_hashes["confirm_real_32tools_512items.jsonl"] = write_jsonl(DATA_DIR / "confirm_real_32tools_512items.jsonl", confirm_real)
    file_hashes["confirm_fictional_M1_96items.jsonl"] = write_jsonl(DATA_DIR / "confirm_fictional_M1_96items.jsonl", confirm_fict_m1)
    file_hashes["confirm_fictional_M2_96items.jsonl"] = write_jsonl(DATA_DIR / "confirm_fictional_M2_96items.jsonl", confirm_fict_m2)

    for ver in ("V1", "V2", "V3", "V4"):
        tr_rows, dv_rows = build_step2_train_and_dev(ver)
        if ver == "V1":
            v1_train_saved = tr_rows
        assert len(tr_rows) == 240 and len(dv_rows) == 64

        # Verify every training & dev ref_cmd passes the restricted evaluator + zero filename overlap with confirmation!
        for r in tr_rows + dv_rows:
            sc = score_cli_prediction(f"<output>\n{r['ref_cmd']}\n</output>", r)
            assert sc["behav_ok"] == 1 and sc["status"] == "PASS_EXACT_REF", (r, sc)
            for p in r["expected_pos"]:
                if "_" in p:
                    assert p not in confirm_filenames, f"Filename overlap between {ver} train/dev and confirm: {p}"

        # Verify 0% forbidden tool/rule leakage!
        trained_tools = {r["tool"] for r in tr_rows}
        trained_rules = {r["rule_id"] for r in tr_rows if r["trained_rule_kind"] == "target"}
        for s in REAL_32_SPECS:
            c = version_assignment_real(ver, s)
            tool_cond_coverage_real[s["tool"]].append(c)
            if c in ("C", "D"):
                assert s["tool"] not in trained_tools, f"Tool {s['tool']} leaked into {ver} for condition {c}!"
            if c in ("B", "D"):
                assert s["rule_id"] not in trained_rules, f"Rule {s['rule_id']} leaked into {ver} for condition {c}!"
        for fs in FICTIONAL_8_SPECS:
            c, _ = version_assignment_fictional(ver, fs)
            tool_cond_coverage_fict[fs["tool"]].append(c)
            if c in ("C", "D"):
                assert fs["tool"] not in trained_tools, f"Fictional tool {fs['tool']} leaked into {ver}!"

        bare_cnt = sum(r["is_bare"] for r in tr_rows)
        assert bare_cnt == 120, f"Expected exact 120/240 bare in {ver}, got {bare_cnt}"
        tr_fn = f"train_step2_{ver}.jsonl"
        dv_fn = f"dev_step2_{ver}.jsonl"
        file_hashes[tr_fn] = write_jsonl(DATA_DIR / tr_fn, tr_rows)
        file_hashes[dv_fn] = write_jsonl(DATA_DIR / dv_fn, dv_rows)
        versions_audit[ver] = {
            "train_total": len(tr_rows),
            "train_real": sum(1 for r in tr_rows if r["domain"] == "real"),
            "train_fictional": sum(1 for r in tr_rows if r["domain"] == "fictional"),
            "bare_count": bare_cnt,
            "flagged_count": len(tr_rows) - bare_cnt,
            "bare_ratio": 0.5,
            "avg_ref_cmd_words": round(sum(len(r["ref_cmd"].split()) for r in tr_rows) / len(tr_rows), 3),
            "dev_total": len(dv_rows),
        }

    # Verify Latin-square completeness: every single real tool & every single fictional tool visits {A, B, C, D} once!
    for t, conds in tool_cond_coverage_real.items():
        assert sorted(conds) == ["A", "B", "C", "D"], f"Incomplete Latin square for real tool {t}: {conds}"
    for t, conds in tool_cond_coverage_fict.items():
        assert sorted(conds) == ["A", "B", "C", "D"], f"Incomplete Latin square for fictional tool {t}: {conds}"

    # Build & verify Step 3 Doc Splits
    step3_splits = build_step3_doc_splits(v1_train_saved)
    step3_audit: Dict[str, Any] = {}
    for arm, rows in step3_splits.items():
        assert len(rows) == 720
        fn = f"train_step3_{arm}.jsonl"
        file_hashes[fn] = write_jsonl(DATA_DIR / fn, rows)
        doc_words = [len((r["doc_text"] or "").split()) for r in rows]
        step3_audit[arm] = {
            "rows": len(rows),
            "bare_exposures": sum(1 for r in rows if r["prompt_mode"] == "bare"),
            "doc_exposures": sum(1 for r in rows if r["prompt_mode"] == "hinted_doc"),
            "mean_doc_words_across_all_rows": round(sum(doc_words) / len(doc_words), 2),
        }
    assert abs(step3_audit["RelevantDocs"]["mean_doc_words_across_all_rows"] - step3_audit["IrrelDocs"]["mean_doc_words_across_all_rows"]) < 0.05

    manifest = {
        "overlap_with_pilot_12_tools": 0,
        "overlap_train_confirm_filenames": 0,
        "latin_square_real_32_complete_ABCD": True,
        "latin_square_fictional_8_complete_ABCD": True,
        "confirm_real_audit": real_audit,
        "confirm_fictional_M1_audit": fict_m1_audit,
        "confirm_fictional_M2_audit": fict_m2_audit,
        "step2_versions_audit": versions_audit,
        "step3_doc_regimes_audit": step3_audit,
        "file_sha256": file_hashes,
    }
    out_path = STUDY_DIR / "formal_data_verification.json"
    out_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    res = verify_all_and_save()
    print(json.dumps(res, indent=2, ensure_ascii=False))
