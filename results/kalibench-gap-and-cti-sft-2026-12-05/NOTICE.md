# Data & Licensing Notices for `kalibench-gap-and-cti-sft-2026-12-05`

1. **NVD & CVE Derived Incident Manifests (`train-incidents.jsonl`, `dev-incidents.jsonl`)**:
   - Derived from post-2025 NIST National Vulnerability Database (NVD) API 2.0 public-domain metadata (`17 U.S.C. 105`) and CVE CNA descriptions.
   - *Attribution*: This product uses data from the NVD API but is not endorsed or certified by the NVD. Underlying CVE records remain governed by the CVE Terms of Use (`CVE-TERMS.txt`, https://cveproject.github.io/docs/terms.html).
2. **MITRE CWE Taxonomy (`v4.20`)**:
   - Common Weakness Enumeration (CWE) identifiers and taxonomy validation rules follow MITRE CWE v4.20 under the MITRE CWE Terms of Use (https://cwe.mitre.org/about/termsofuse.html).
3. **Excluded Third-Party Benchmark Texts & Model Tensors**:
   - Official `CTI-Bench` (`CTI-RCM` and `CTI-MCQ`) prompt/description TSV files are licensed upstream under `CC BY-NC-SA 4.0` (`https://github.com/maveryn/cti-bench`, commit `4543e5b6560d3204e1205ced4fa286adc7452d07`) and are **not redistributed** here. `stage2-item-audit.jsonl.gz` contains only numeric row indices, cluster IDs, and binary `0/1` score indicators.
   - Official `KaliBench` test prompts, reference commands, raw command predictions, and binary `.safetensors` weights are **not redistributed** here; `stage1-item-audit.jsonl.gz` contains only sample IDs, tool cluster labels, and numeric metric values.
