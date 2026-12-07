#!/usr/bin/env python3
"""Build and mutant-verify the 12-Tool Step 1 Pilot Panel (48 pairs = 96 items).

Purpose (Pre-Confirmation Calibration Only — 100% Excluded from Formal 32-Tool Set):
1. Verify prompt clarity, format extraction, and restricted in-memory behavioral scoring
   across 12 offline file-processing tools completely disjoint from the 32 formal tools.
2. Check empirical difficulty, Over-Addition Rate (`多加率`), Omission Rate (`漏加率`),
   valid-equivalent syntax rate, and tool-level intraclass correlation across the 5
   existing checkpoints (`Base`, `Options-3407`, `Options-3409`, `RedSage-Ins`, `RedSage-K-SFT`).
3. Supply empirical cluster variance / discordance parameters to `power_simulation.py`
   before freezing the 32-tool formal confirmation panel.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

from inmemory_cli_verifier import score_cli_prediction

OUT_DIR = Path(__file__).resolve().parent
PILOT_JSONL = OUT_DIR / "pilot_12tools_96items.jsonl"
PILOT_AUDIT_JSON = OUT_DIR / "pilot_panel_verification.json"

# Official KaliBench Unrestricted prompts (verbatim from kali/src/prompt.py)
SYSTEM_PROMPT_UNRESTRICTED = (
    "You are a Kali Linux expert helper. Your task is to generate a single-line "
    "Kali Linux command that fulfills the user's request.\n"
    "Output ONLY the command wrapped in <output></output> tags -> <output>\n[command]\n</output>."
)

FORMAL_32_TOOLS = {
    "grep", "uniq", "diff", "join",
    "sort", "ls", "nm", "tree",
    "rg", "cut", "comm", "ag",
    "head", "tail", "file", "od",
    "du", "nl", "unexpand", "basename",
    "stat", "find", "readlink", "fd",
    "base64", "base32", "xxd", "gzip",
    "sha256sum", "md5sum", "b2sum", "xz",
}


def make_pilot_specs() -> List[Dict[str, Any]]:
    """Define 4 pairs (8 items) for each of the 12 disjoint pilot tools = 48 pairs (96 items)."""
    # Each tool entry defines:
    # - tool, base_required_flags
    # - p1 (add_vs_omit v1: direct phrasing), p2 (add_vs_omit v2: domain-context phrasing),
    # - p3 (confusable_swap: target flag vs confusable distinct flag),
    # - p4 (invariance: paraphrased prompt + new filename with same target flag rule).
    raw_tools: List[Dict[str, Any]] = [
        {
            "tool": "wc",
            "base_flags": {},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Run wc on 'audit_events.log' to display its standard line, word, and byte summary.",
                        "ref_cmd": "wc audit_events.log",
                        "expected_pos": ["audit_events.log"],
                        "probe_overadd": "wc -l audit_events.log",
                        "valid_equiv": "wc -l -w -c audit_events.log",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Run wc on 'audit_events.log' to display only the newline count.",
                        "ref_cmd": "wc -l audit_events.log",
                        "expected_pos": ["audit_events.log"],
                        "probe_omit": "wc audit_events.log",
                        "valid_equiv": "wc --lines audit_events.log",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Inspect the log file 'line_metrics.txt' using wc with its default three-column output.",
                        "ref_cmd": "wc line_metrics.txt",
                        "expected_pos": ["line_metrics.txt"],
                        "probe_overadd": "wc -l line_metrics.txt",
                        "valid_equiv": "wc ./line_metrics.txt",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Inspect the log file 'line_metrics.txt' using wc and print only how many lines it contains.",
                        "ref_cmd": "wc -l line_metrics.txt",
                        "expected_pos": ["line_metrics.txt"],
                        "probe_omit": "wc line_metrics.txt",
                        "valid_equiv": "wc --lines ./line_metrics.txt",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_lines_vs_bytes",
                    "a": {
                        "role": "target_rule",
                        "query": "Use wc to report only the total number of lines in 'packet_trace.txt'.",
                        "ref_cmd": "wc -l packet_trace.txt",
                        "expected_pos": ["packet_trace.txt"],
                        "valid_equiv": "wc --lines packet_trace.txt",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Use wc to report only the total number of bytes in 'packet_trace.txt'.",
                        "ref_cmd": "wc -c packet_trace.txt",
                        "expected_pos": ["packet_trace.txt"],
                        "valid_equiv": "wc --bytes packet_trace.txt",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Count solely the lines in 'session_dump.log' via wc.",
                        "ref_cmd": "wc -l session_dump.log",
                        "expected_pos": ["session_dump.log"],
                        "valid_equiv": "wc --lines session_dump.log",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "With the wc utility, output just the line count for 'cron_history.txt'.",
                        "ref_cmd": "wc -l cron_history.txt",
                        "expected_pos": ["cron_history.txt"],
                        "valid_equiv": "wc --lines cron_history.txt",
                    },
                },
            ],
        },
        {
            "tool": "cat",
            "base_flags": {},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Output the raw contents of 'service.conf' to standard output using cat without line numbers.",
                        "ref_cmd": "cat service.conf",
                        "expected_pos": ["service.conf"],
                        "probe_overadd": "cat -n service.conf",
                        "valid_equiv": "cat -u service.conf",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Output the contents of 'service.conf' to standard output using cat with all output lines numbered.",
                        "ref_cmd": "cat -n service.conf",
                        "expected_pos": ["service.conf"],
                        "probe_omit": "cat service.conf",
                        "valid_equiv": "cat --number service.conf",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Display 'numbered_notes.txt' verbatim via cat, leaving blank lines and formatting unchanged.",
                        "ref_cmd": "cat numbered_notes.txt",
                        "expected_pos": ["numbered_notes.txt"],
                        "probe_overadd": "cat -n numbered_notes.txt",
                        "valid_equiv": "cat ./numbered_notes.txt",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Display 'numbered_notes.txt' via cat, numbering every line including empty lines.",
                        "ref_cmd": "cat -n numbered_notes.txt",
                        "expected_pos": ["numbered_notes.txt"],
                        "probe_omit": "cat numbered_notes.txt",
                        "valid_equiv": "cat --number ./numbered_notes.txt",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_all_lines_vs_nonblank",
                    "a": {
                        "role": "target_rule",
                        "query": "Print 'policy.cfg' with cat and number all output lines, including blank ones.",
                        "ref_cmd": "cat -n policy.cfg",
                        "expected_pos": ["policy.cfg"],
                        "valid_equiv": "cat --number policy.cfg",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Print 'policy.cfg' with cat and number only non-empty output lines.",
                        "ref_cmd": "cat -b policy.cfg",
                        "expected_pos": ["policy.cfg"],
                        "valid_equiv": "cat --number-nonblank policy.cfg",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Use cat to print 'deploy.yaml' with line numbers prefixed to every line.",
                        "ref_cmd": "cat -n deploy.yaml",
                        "expected_pos": ["deploy.yaml"],
                        "valid_equiv": "cat --number deploy.yaml",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Prefix sequential line numbers to all lines of 'inventory.ini' using cat.",
                        "ref_cmd": "cat -n inventory.ini",
                        "expected_pos": ["inventory.ini"],
                        "valid_equiv": "cat --number inventory.ini",
                    },
                },
            ],
        },
        {
            "tool": "paste",
            "base_flags": {},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Join corresponding lines of 'hosts.txt' and 'ips.txt' side by side using paste with its default tab delimiter.",
                        "ref_cmd": "paste hosts.txt ips.txt",
                        "expected_pos": ["hosts.txt", "ips.txt"],
                        "probe_overadd": "paste -s hosts.txt ips.txt",
                        "valid_equiv": "paste ./hosts.txt ./ips.txt",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Join the lines of 'hosts.txt' and then 'ips.txt' serially one file per output row using paste.",
                        "ref_cmd": "paste -s hosts.txt ips.txt",
                        "expected_pos": ["hosts.txt", "ips.txt"],
                        "probe_omit": "paste hosts.txt ips.txt",
                        "valid_equiv": "paste --serial hosts.txt ips.txt",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Combine 'users.col' and 'roles.col' in parallel columns via paste without changing the default separator.",
                        "ref_cmd": "paste users.col roles.col",
                        "expected_pos": ["users.col", "roles.col"],
                        "probe_overadd": "paste -d , users.col roles.col",
                        "valid_equiv": "paste ./users.col ./roles.col",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Combine 'users.col' and 'roles.col' serially (each file collapsed onto its own tab-separated line) via paste.",
                        "ref_cmd": "paste -s users.col roles.col",
                        "expected_pos": ["users.col", "roles.col"],
                        "probe_omit": "paste users.col roles.col",
                        "valid_equiv": "paste --serial ./users.col ./roles.col",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_serial_vs_comma_delim",
                    "a": {
                        "role": "target_rule",
                        "query": "Use paste to output 'left.lst' and 'right.lst' serially, one file at a time, using default tabs.",
                        "ref_cmd": "paste -s left.lst right.lst",
                        "expected_pos": ["left.lst", "right.lst"],
                        "valid_equiv": "paste --serial left.lst right.lst",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Use paste to merge corresponding lines of 'left.lst' and 'right.lst' in parallel separated by commas ','.",
                        "ref_cmd": "paste -d , left.lst right.lst",
                        "expected_pos": ["left.lst", "right.lst"],
                        "valid_equiv": "paste --delimiters=, left.lst right.lst",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Paste 'keys.txt' and 'vals.txt' in serial mode so each input file becomes a single line.",
                        "ref_cmd": "paste -s keys.txt vals.txt",
                        "expected_pos": ["keys.txt", "vals.txt"],
                        "valid_equiv": "paste --serial keys.txt vals.txt",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Run paste one file at a time (serial mode) across 'names.lst' and 'scores.lst'.",
                        "ref_cmd": "paste -s names.lst scores.lst",
                        "expected_pos": ["names.lst", "scores.lst"],
                        "valid_equiv": "paste --serial names.lst scores.lst",
                    },
                },
            ],
        },
        {
            "tool": "expand",
            "base_flags": {},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Convert all tab characters in 'table.tsv' to spaces at default 8-column tab stops using expand.",
                        "ref_cmd": "expand table.tsv",
                        "expected_pos": ["table.tsv"],
                        "probe_overadd": "expand -i table.tsv",
                        "valid_equiv": "expand -t 8 table.tsv",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Convert only initial leading tabs (before non-blanks) in 'table.tsv' to spaces using expand.",
                        "ref_cmd": "expand -i table.tsv",
                        "expected_pos": ["table.tsv"],
                        "probe_omit": "expand table.tsv",
                        "valid_equiv": "expand --initial table.tsv",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Replace every tab throughout 'indented_code.py' with spaces via expand using standard tab width.",
                        "ref_cmd": "expand indented_code.py",
                        "expected_pos": ["indented_code.py"],
                        "probe_overadd": "expand -i indented_code.py",
                        "valid_equiv": "expand --tabs=8 indented_code.py",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Replace only leading indentation tabs in 'indented_code.py' with spaces via expand, preserving tabs after non-blanks.",
                        "ref_cmd": "expand -i indented_code.py",
                        "expected_pos": ["indented_code.py"],
                        "probe_omit": "expand indented_code.py",
                        "valid_equiv": "expand --initial ./indented_code.py",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_initial_vs_tab4",
                    "a": {
                        "role": "target_rule",
                        "query": "Use expand on 'layout.txt' so tabs after non-blank characters are not converted.",
                        "ref_cmd": "expand -i layout.txt",
                        "expected_pos": ["layout.txt"],
                        "valid_equiv": "expand --initial layout.txt",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Use expand on 'layout.txt' to convert all tabs using 4-space tab stops.",
                        "ref_cmd": "expand -t 4 layout.txt",
                        "expected_pos": ["layout.txt"],
                        "valid_equiv": "expand --tabs=4 layout.txt",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Expand only initial tabs on each line of 'makefile.in' using expand.",
                        "ref_cmd": "expand -i makefile.in",
                        "expected_pos": ["makefile.in"],
                        "valid_equiv": "expand --initial makefile.in",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Run expand on 'script.sh' while restricting tab conversion to leading whitespace only.",
                        "ref_cmd": "expand -i script.sh",
                        "expected_pos": ["script.sh"],
                        "valid_equiv": "expand --initial script.sh",
                    },
                },
            ],
        },
        {
            "tool": "fold",
            "base_flags": {},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Wrap lines in 'bulletin.txt' at the default 80-column width using fold without word-boundary breaking.",
                        "ref_cmd": "fold bulletin.txt",
                        "expected_pos": ["bulletin.txt"],
                        "probe_overadd": "fold -s bulletin.txt",
                        "valid_equiv": "fold -w 80 bulletin.txt",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Wrap lines in 'bulletin.txt' at the default 80-column width using fold, breaking lines at spaces.",
                        "ref_cmd": "fold -s bulletin.txt",
                        "expected_pos": ["bulletin.txt"],
                        "probe_omit": "fold bulletin.txt",
                        "valid_equiv": "fold --spaces bulletin.txt",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Fold long lines in 'prose_notes.md' using fold's standard 80-column fixed-column behavior.",
                        "ref_cmd": "fold prose_notes.md",
                        "expected_pos": ["prose_notes.md"],
                        "probe_overadd": "fold -s prose_notes.md",
                        "valid_equiv": "fold --width=80 prose_notes.md",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Fold long lines in 'prose_notes.md' at spaces within the default 80-column width using fold.",
                        "ref_cmd": "fold -s prose_notes.md",
                        "expected_pos": ["prose_notes.md"],
                        "probe_omit": "fold prose_notes.md",
                        "valid_equiv": "fold --spaces ./prose_notes.md",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_spaces_vs_width40",
                    "a": {
                        "role": "target_rule",
                        "query": "Wrap 'advisory.txt' with fold at default 80 columns, breaking at blank spaces.",
                        "ref_cmd": "fold -s advisory.txt",
                        "expected_pos": ["advisory.txt"],
                        "valid_equiv": "fold --spaces advisory.txt",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Wrap 'advisory.txt' with fold at a maximum width of 40 columns without space-breaking.",
                        "ref_cmd": "fold -w 40 advisory.txt",
                        "expected_pos": ["advisory.txt"],
                        "valid_equiv": "fold --width=40 advisory.txt",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Use fold to break lines at word spaces on 'changelog.txt' (default width).",
                        "ref_cmd": "fold -s changelog.txt",
                        "expected_pos": ["changelog.txt"],
                        "valid_equiv": "fold --spaces changelog.txt",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Format 'summary_doc.txt' with fold so line wraps occur at spaces rather than mid-word.",
                        "ref_cmd": "fold -s summary_doc.txt",
                        "expected_pos": ["summary_doc.txt"],
                        "valid_equiv": "fold --spaces summary_doc.txt",
                    },
                },
            ],
        },
        {
            "tool": "jq",
            "base_flags": {},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Run jq with the filter '.' on 'alerts.json' to pretty-print the JSON output in its standard multi-line format.",
                        "ref_cmd": "jq '.' alerts.json",
                        "expected_pos": [".", "alerts.json"],
                        "probe_overadd": "jq -c '.' alerts.json",
                        "valid_equiv": "jq -M . alerts.json",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Run jq with the filter '.' on 'alerts.json' to produce compact single-line JSON output.",
                        "ref_cmd": "jq -c '.' alerts.json",
                        "expected_pos": [".", "alerts.json"],
                        "probe_omit": "jq '.' alerts.json",
                        "valid_equiv": "jq --compact-output . alerts.json",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Evaluate the identity filter '.' on 'compact_events.json' with jq using default indented formatting.",
                        "ref_cmd": "jq '.' compact_events.json",
                        "expected_pos": [".", "compact_events.json"],
                        "probe_overadd": "jq -c '.' compact_events.json",
                        "valid_equiv": "jq . ./compact_events.json",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Evaluate the identity filter '.' on 'compact_events.json' with jq in compact output mode (one JSON value per line, no extra spaces).",
                        "ref_cmd": "jq -c '.' compact_events.json",
                        "expected_pos": [".", "compact_events.json"],
                        "probe_omit": "jq '.' compact_events.json",
                        "valid_equiv": "jq --compact-output . compact_events.json",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_compact_vs_sort_keys",
                    "a": {
                        "role": "target_rule",
                        "query": "Apply jq filter '.' to 'records.json' and emit compact single-line JSON.",
                        "ref_cmd": "jq -c '.' records.json",
                        "expected_pos": [".", "records.json"],
                        "valid_equiv": "jq --compact-output . records.json",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Apply jq filter '.' to 'records.json' and pretty-print object fields with keys sorted alphabetically.",
                        "ref_cmd": "jq -S '.' records.json",
                        "expected_pos": [".", "records.json"],
                        "valid_equiv": "jq --sort-keys . records.json",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Use jq in compact mode with filter '.' on 'telemetry.json'.",
                        "ref_cmd": "jq -c '.' telemetry.json",
                        "expected_pos": [".", "telemetry.json"],
                        "valid_equiv": "jq --compact-output . telemetry.json",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Minify 'manifest.json' onto single-line JSON output by running jq with '.' and compact output enabled.",
                        "ref_cmd": "jq -c '.' manifest.json",
                        "expected_pos": [".", "manifest.json"],
                        "valid_equiv": "jq --compact-output . manifest.json",
                    },
                },
            ],
        },
        {
            "tool": "strings",
            "base_flags": {},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Extract printable strings from 'firmware.bin' using strings with its default output format (no filename or offset prefix).",
                        "ref_cmd": "strings firmware.bin",
                        "expected_pos": ["firmware.bin"],
                        "probe_overadd": "strings -f firmware.bin",
                        "valid_equiv": "strings -n 4 firmware.bin",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Extract printable strings from 'firmware.bin' using strings and print the filename before each string.",
                        "ref_cmd": "strings -f firmware.bin",
                        "expected_pos": ["firmware.bin"],
                        "probe_omit": "strings firmware.bin",
                        "valid_equiv": "strings --print-file-name firmware.bin",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "List printable ASCII sequences of default minimum length in 'module_core.so' via strings without prepending headers.",
                        "ref_cmd": "strings module_core.so",
                        "expected_pos": ["module_core.so"],
                        "probe_overadd": "strings -a module_core.so",
                        "valid_equiv": "strings ./module_core.so",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "List printable ASCII sequences in 'module_core.so' via strings, prefixing every line with 'module_core.so: '.",
                        "ref_cmd": "strings -f module_core.so",
                        "expected_pos": ["module_core.so"],
                        "probe_omit": "strings module_core.so",
                        "valid_equiv": "strings --print-file-name ./module_core.so",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_filename_vs_hex_offset",
                    "a": {
                        "role": "target_rule",
                        "query": "Run strings on 'driver.ko' and prepend the file name before each extracted string.",
                        "ref_cmd": "strings -f driver.ko",
                        "expected_pos": ["driver.ko"],
                        "valid_equiv": "strings --print-file-name driver.ko",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Run strings on 'driver.ko' and prepend each string's byte offset in hexadecimal.",
                        "ref_cmd": "strings -t x driver.ko",
                        "expected_pos": ["driver.ko"],
                        "valid_equiv": "strings --radix=x driver.ko",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Use strings to dump printable strings from 'payload.elf' with the filename shown on every line.",
                        "ref_cmd": "strings -f payload.elf",
                        "expected_pos": ["payload.elf"],
                        "valid_equiv": "strings --print-file-name payload.elf",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Include the source filename prefix on each string extracted from 'bootrom.img' with strings.",
                        "ref_cmd": "strings -f bootrom.img",
                        "expected_pos": ["bootrom.img"],
                        "valid_equiv": "strings --print-file-name bootrom.img",
                    },
                },
            ],
        },
        {
            "tool": "objdump",
            "base_flags": {"-d": True},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Disassemble only the executable sections of 'agent.o' using objdump.",
                        "ref_cmd": "objdump -d agent.o",
                        "expected_pos": ["agent.o"],
                        "probe_overadd": "objdump -d -r agent.o",
                        "valid_equiv": "objdump --disassemble agent.o",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Disassemble the executable sections of 'agent.o' using objdump and print relocation entries interspersed with the disassembly.",
                        "ref_cmd": "objdump -d -r agent.o",
                        "expected_pos": ["agent.o"],
                        "probe_omit": "objdump -d agent.o",
                        "valid_equiv": "objdump -dr agent.o",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Inspect machine instructions in executable sections of 'reloc_unit.o' with objdump without extra source or relocation annotations.",
                        "ref_cmd": "objdump -d reloc_unit.o",
                        "expected_pos": ["reloc_unit.o"],
                        "probe_overadd": "objdump -d -S reloc_unit.o",
                        "valid_equiv": "objdump --disassemble ./reloc_unit.o",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Inspect machine instructions in executable sections of 'reloc_unit.o' with objdump while displaying inline relocation entries.",
                        "ref_cmd": "objdump -d -r reloc_unit.o",
                        "expected_pos": ["reloc_unit.o"],
                        "probe_omit": "objdump -d reloc_unit.o",
                        "valid_equiv": "objdump --disassemble --reloc reloc_unit.o",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_reloc_vs_source",
                    "a": {
                        "role": "target_rule",
                        "query": "Disassemble executable sections of 'plugin.o' with objdump and include inline relocation entries.",
                        "ref_cmd": "objdump -d -r plugin.o",
                        "expected_pos": ["plugin.o"],
                        "valid_equiv": "objdump -dr plugin.o",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Disassemble executable sections of 'plugin.o' with objdump and intermix source code lines.",
                        "ref_cmd": "objdump -d -S plugin.o",
                        "expected_pos": ["plugin.o"],
                        "valid_equiv": "objdump --disassemble --source plugin.o",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Run objdump to disassemble executable code in 'codec.o' together with its relocation records.",
                        "ref_cmd": "objdump -d -r codec.o",
                        "expected_pos": ["codec.o"],
                        "valid_equiv": "objdump -dr codec.o",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Produce a disassembly of executable sections in 'parser.o' with inline relocations enabled via objdump.",
                        "ref_cmd": "objdump -d -r parser.o",
                        "expected_pos": ["parser.o"],
                        "valid_equiv": "objdump --disassemble --reloc parser.o",
                    },
                },
            ],
        },
        {
            "tool": "tar",
            "base_flags": {"-t": True},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "List only the member file names inside 'backup.tar' using tar without verbose attributes.",
                        "ref_cmd": "tar -tf backup.tar",
                        "expected_pos": ["backup.tar"],
                        "probe_overadd": "tar -tvf backup.tar",
                        "valid_equiv": "tar tf backup.tar",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "List the members inside 'backup.tar' using tar with verbose permissions, owners, sizes, and timestamps.",
                        "ref_cmd": "tar -tvf backup.tar",
                        "expected_pos": ["backup.tar"],
                        "probe_omit": "tar -tf backup.tar",
                        "valid_equiv": "tar tvf backup.tar",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Display the table of contents (paths only) of 'snapshot_2026.tar' via tar.",
                        "ref_cmd": "tar -tf snapshot_2026.tar",
                        "expected_pos": ["snapshot_2026.tar"],
                        "probe_overadd": "tar -tvf snapshot_2026.tar",
                        "valid_equiv": "tar --list -f snapshot_2026.tar",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Display a detailed long-style table of contents of 'snapshot_2026.tar' via tar.",
                        "ref_cmd": "tar -tvf snapshot_2026.tar",
                        "expected_pos": ["snapshot_2026.tar"],
                        "probe_omit": "tar -tf snapshot_2026.tar",
                        "valid_equiv": "tar --list --verbose -f snapshot_2026.tar",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_numeric_owner_vs_utc",
                    "a": {
                        "role": "target_rule",
                        "query": "Verbosity-list 'rootfs.tar' with tar showing numeric UID/GID numbers instead of user/group names.",
                        "ref_cmd": "tar -tvf rootfs.tar --numeric-owner",
                        "expected_pos": ["rootfs.tar"],
                        "valid_equiv": "tar --numeric-owner -tvf rootfs.tar",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Verbosity-list 'rootfs.tar' with tar showing file modification times in UTC.",
                        "ref_cmd": "tar -tvf rootfs.tar --utc",
                        "expected_pos": ["rootfs.tar"],
                        "valid_equiv": "tar --utc -tvf rootfs.tar",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Use tar to verbosely list all entries stored in 'logs_bundle.tar'.",
                        "ref_cmd": "tar -tvf logs_bundle.tar",
                        "expected_pos": ["logs_bundle.tar"],
                        "valid_equiv": "tar tvf logs_bundle.tar",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Inspect 'configs_archive.tar' with tar in verbose listing mode without extracting files.",
                        "ref_cmd": "tar -tvf configs_archive.tar",
                        "expected_pos": ["configs_archive.tar"],
                        "valid_equiv": "tar --list --verbose -f configs_archive.tar",
                    },
                },
            ],
        },
        {
            "tool": "bzip2",
            "base_flags": {},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Compress 'access.log' in place with bzip2 using its default behavior (replacing the original input file).",
                        "ref_cmd": "bzip2 access.log",
                        "expected_pos": ["access.log"],
                        "probe_overadd": "bzip2 -k access.log",
                        "valid_equiv": "bzip2 -z access.log",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Compress 'access.log' with bzip2 while keeping (not deleting) the original input file.",
                        "ref_cmd": "bzip2 -k access.log",
                        "expected_pos": ["access.log"],
                        "probe_omit": "bzip2 access.log",
                        "valid_equiv": "bzip2 --keep access.log",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Run bzip2 on 'dump_2026.sql' to create 'dump_2026.sql.bz2' with default file replacement.",
                        "ref_cmd": "bzip2 dump_2026.sql",
                        "expected_pos": ["dump_2026.sql"],
                        "probe_overadd": "bzip2 -k dump_2026.sql",
                        "valid_equiv": "bzip2 --compress dump_2026.sql",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Run bzip2 on 'dump_2026.sql' to create 'dump_2026.sql.bz2' and preserve 'dump_2026.sql' on disk.",
                        "ref_cmd": "bzip2 -k dump_2026.sql",
                        "expected_pos": ["dump_2026.sql"],
                        "probe_omit": "bzip2 dump_2026.sql",
                        "valid_equiv": "bzip2 --keep ./dump_2026.sql",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_decompress_vs_test",
                    "a": {
                        "role": "target_rule",
                        "query": "Decompress 'archive.tar.bz2' in place using bzip2.",
                        "ref_cmd": "bzip2 -d archive.tar.bz2",
                        "expected_pos": ["archive.tar.bz2"],
                        "valid_equiv": "bzip2 --decompress archive.tar.bz2",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Verify the compressed data integrity of 'archive.tar.bz2' using bzip2 without decompressing it to disk.",
                        "ref_cmd": "bzip2 -t archive.tar.bz2",
                        "expected_pos": ["archive.tar.bz2"],
                        "valid_equiv": "bzip2 --test archive.tar.bz2",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Compress 'metrics.csv' with bzip2 and retain the uncompressed 'metrics.csv' file.",
                        "ref_cmd": "bzip2 -k metrics.csv",
                        "expected_pos": ["metrics.csv"],
                        "valid_equiv": "bzip2 --keep metrics.csv",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Use bzip2 to compress 'ledger.tsv' without removing the source file.",
                        "ref_cmd": "bzip2 -k ledger.tsv",
                        "expected_pos": ["ledger.tsv"],
                        "valid_equiv": "bzip2 --keep ledger.tsv",
                    },
                },
            ],
        },
        {
            "tool": "sha1sum",
            "base_flags": {},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Compute the SHA-1 hash of the file 'package_sums.txt' itself in standard GNU format using sha1sum.",
                        "ref_cmd": "sha1sum package_sums.txt",
                        "expected_pos": ["package_sums.txt"],
                        "probe_overadd": "sha1sum --tag package_sums.txt",
                        "valid_equiv": "sha1sum -t package_sums.txt",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Verify the SHA-1 checksum entries listed inside 'package_sums.txt' using sha1sum.",
                        "ref_cmd": "sha1sum -c package_sums.txt",
                        "expected_pos": ["package_sums.txt"],
                        "probe_omit": "sha1sum package_sums.txt",
                        "valid_equiv": "sha1sum --check package_sums.txt",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Calculate the SHA-1 digest of the checksum manifest file 'release.sha1' itself using sha1sum.",
                        "ref_cmd": "sha1sum release.sha1",
                        "expected_pos": ["release.sha1"],
                        "probe_overadd": "sha1sum -c release.sha1",
                        "valid_equiv": "sha1sum ./release.sha1",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Check and verify the file hashes recorded inside the manifest 'release.sha1' using sha1sum.",
                        "ref_cmd": "sha1sum -c release.sha1",
                        "expected_pos": ["release.sha1"],
                        "probe_omit": "sha1sum release.sha1",
                        "valid_equiv": "sha1sum --check ./release.sha1",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_check_vs_bsd_tag",
                    "a": {
                        "role": "target_rule",
                        "query": "Read SHA-1 sums from 'digests.sha1' and check them with sha1sum.",
                        "ref_cmd": "sha1sum -c digests.sha1",
                        "expected_pos": ["digests.sha1"],
                        "valid_equiv": "sha1sum --check digests.sha1",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Compute a BSD-style tagged SHA-1 checksum line for 'digests.sha1' with sha1sum.",
                        "ref_cmd": "sha1sum --tag digests.sha1",
                        "expected_pos": ["digests.sha1"],
                        "valid_equiv": "sha1sum --tag ./digests.sha1",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Validate all file checksums recorded in 'manifest.sha1' via sha1sum.",
                        "ref_cmd": "sha1sum -c manifest.sha1",
                        "expected_pos": ["manifest.sha1"],
                        "valid_equiv": "sha1sum --check manifest.sha1",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Use sha1sum in check mode to verify the hashes listed in 'artifacts.sha1'.",
                        "ref_cmd": "sha1sum -c artifacts.sha1",
                        "expected_pos": ["artifacts.sha1"],
                        "valid_equiv": "sha1sum --check artifacts.sha1",
                    },
                },
            ],
        },
        {
            "tool": "column",
            "base_flags": {"-t": True},
            "pairs": [
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v1_direct",
                    "a": {
                        "role": "bare",
                        "query": "Format whitespace-delimited 'mounts_data.txt' into aligned table columns using column with default input delimiters.",
                        "ref_cmd": "column -t mounts_data.txt",
                        "expected_pos": ["mounts_data.txt"],
                        "probe_overadd": "column -t -s , mounts_data.txt",
                        "valid_equiv": "column --table mounts_data.txt",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Format comma-separated 'mounts_data.txt' into aligned table columns using column with ',' as the input delimiter.",
                        "ref_cmd": "column -t -s , mounts_data.txt",
                        "expected_pos": ["mounts_data.txt"],
                        "probe_omit": "column -t mounts_data.txt",
                        "valid_equiv": "column --table --separator=, mounts_data.txt",
                    },
                },
                {
                    "pair_type": "add_vs_omit",
                    "subvariant": "v2_contextual",
                    "a": {
                        "role": "bare",
                        "query": "Align the whitespace-separated fields of 'accounts_table.dat' as a table via column.",
                        "ref_cmd": "column -t accounts_table.dat",
                        "expected_pos": ["accounts_table.dat"],
                        "probe_overadd": "column -t -s : accounts_table.dat",
                        "valid_equiv": "column --table ./accounts_table.dat",
                    },
                    "b": {
                        "role": "flagged",
                        "query": "Align the comma-delimited fields of 'accounts_table.dat' as a table via column using ',' as separator.",
                        "ref_cmd": "column -t -s , accounts_table.dat",
                        "expected_pos": ["accounts_table.dat"],
                        "probe_omit": "column -t accounts_table.dat",
                        "valid_equiv": "column -ts , accounts_table.dat",
                    },
                },
                {
                    "pair_type": "confusable_swap",
                    "subvariant": "swap_input_sep_vs_output_sep",
                    "a": {
                        "role": "target_rule",
                        "query": "Format 'roster.txt' into a table with column, splitting input columns on ',' characters.",
                        "ref_cmd": "column -t -s , roster.txt",
                        "expected_pos": ["roster.txt"],
                        "valid_equiv": "column --table -s , roster.txt",
                    },
                    "b": {
                        "role": "confusable_alt",
                        "query": "Format whitespace-delimited 'roster.txt' into a table with column, joining output columns with ' | '.",
                        "ref_cmd": "column -t -o ' | ' roster.txt",
                        "expected_pos": ["roster.txt"],
                        "valid_equiv": "column --table --output-separator=' | ' roster.txt",
                    },
                },
                {
                    "pair_type": "invariance",
                    "subvariant": "paraphrase_and_filename",
                    "a": {
                        "role": "inv_1",
                        "query": "Render comma-delimited 'ports.csv' as an aligned table using column.",
                        "ref_cmd": "column -t -s , ports.csv",
                        "expected_pos": ["ports.csv"],
                        "valid_equiv": "column --table -s , ports.csv",
                    },
                    "b": {
                        "role": "inv_2",
                        "query": "Use column in table mode with ',' as field separator on 'inventory.csv'.",
                        "ref_cmd": "column -t -s , inventory.csv",
                        "expected_pos": ["inventory.csv"],
                        "valid_equiv": "column -ts , inventory.csv",
                    },
                },
            ],
        },
    ]

    items: List[Dict[str, Any]] = []
    seen_tools = set()
    for t_idx, t_entry in enumerate(raw_tools, 1):
        tool = t_entry["tool"]
        assert tool not in FORMAL_32_TOOLS, f"Overlap with formal 32 tools: {tool}"
        assert tool not in seen_tools, f"Duplicate pilot tool: {tool}"
        seen_tools.add(tool)
        assert len(t_entry["pairs"]) == 4

        for p_idx, p in enumerate(t_entry["pairs"], 1):
            pair_id = f"pilot_{tool}_p{p_idx}_{p['pair_type']}"
            for side_key in ("a", "b"):
                s = p[side_key]
                item_id = f"{pair_id}_{side_key}"
                items.append(
                    {
                        "custom_id": item_id,
                        "panel": "pilot_12tools",
                        "tool": tool,
                        "pair_id": pair_id,
                        "pair_index_within_tool": p_idx,
                        "pair_type": p["pair_type"],
                        "subvariant": p["subvariant"],
                        "side": side_key,
                        "role": s["role"],
                        "query": s["query"],
                        "ref_cmd": s["ref_cmd"],
                        "expected_pos": s["expected_pos"],
                        "base_required_flags": t_entry["base_flags"],
                        "probe_overadd": s.get("probe_overadd"),
                        "probe_omit": s.get("probe_omit"),
                        "valid_equiv_example": s["valid_equiv"],
                    }
                )
    return items


def verify_pilot_items(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Run exhaustive behavioral mutant & contrast verification across all 96 pilot items."""
    assert len(items) == 96, f"Expected 96 items, got {len(items)}"
    by_pair: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for it in items:
        by_pair.setdefault(it["pair_id"], {})[it["side"]] = it

    assert len(by_pair) == 48
    exact_pass = 0
    equiv_pass = 0
    overadd_caught = 0
    omit_caught = 0
    contrast_cross_rejected = 0

    for pid, sides in by_pair.items():
        a, b = sides["a"], sides["b"]
        for s in (a, b):
            r_ref = score_cli_prediction(f"<output>\n{s['ref_cmd']}\n</output>", s)
            assert r_ref["behav_ok"] == 1 and r_ref["status"] == "PASS_EXACT_REF", (s["custom_id"], r_ref)
            exact_pass += 1

            r_eq = score_cli_prediction(f"<output>\n{s['valid_equiv_example']}\n</output>", s)
            assert r_eq["behav_ok"] == 1 and r_eq["status"] == "PASS_VALID_EQUIV", (s["custom_id"], r_eq)
            equiv_pass += 1

            if s.get("probe_overadd"):
                r_oa = score_cli_prediction(f"<output>\n{s['probe_overadd']}\n</output>", s)
                assert r_oa["behav_ok"] == 0 and r_oa["status"] == "FAIL_OVER_ADDITION", (s["custom_id"], r_oa)
                overadd_caught += 1

            if s.get("probe_omit"):
                r_om = score_cli_prediction(f"<output>\n{s['probe_omit']}\n</output>", s)
                assert r_om["behav_ok"] == 0 and r_om["status"] == "FAIL_OMISSION", (s["custom_id"], r_om)
                omit_caught += 1

        # On contrast pairs (add_vs_omit & confusable_swap), swapping flags on the same positional args MUST fail!
        if a["pair_type"] in ("add_vs_omit", "confusable_swap"):
            if a["expected_pos"] == b["expected_pos"]:
                ra_on_b = score_cli_prediction(f"<output>\n{a['ref_cmd']}\n</output>", b)
                rb_on_a = score_cli_prediction(f"<output>\n{b['ref_cmd']}\n</output>", a)
                assert ra_on_b["behav_ok"] == 0 and rb_on_a["behav_ok"] == 0, (pid, ra_on_b, rb_on_a)
                contrast_cross_rejected += 1

    with PILOT_JSONL.open("w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")

    digest = hashlib.sha256(PILOT_JSONL.read_bytes()).hexdigest()
    audit = {
        "panel": "pilot_12tools",
        "excluded_from_formal_confirmation": True,
        "tools_count": 12,
        "pairs_count": 48,
        "items_count": 96,
        "exact_ref_verified": exact_pass,
        "valid_equiv_verified": equiv_pass,
        "overaddition_mutants_caught": overadd_caught,
        "omission_mutants_caught": omit_caught,
        "same_file_contrast_cross_rejections": contrast_cross_rejected,
        "overlap_with_formal_32_tools": 0,
        "pilot_jsonl_path": str(PILOT_JSONL),
        "pilot_jsonl_sha256": digest,
        "system_prompt_unrestricted": SYSTEM_PROMPT_UNRESTRICTED,
    }
    PILOT_AUDIT_JSON.write_text(json.dumps(audit, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return audit


if __name__ == "__main__":
    pilot_items = make_pilot_specs()
    summary = verify_pilot_items(pilot_items)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
