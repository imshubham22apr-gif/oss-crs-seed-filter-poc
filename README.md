# OSS-CRS Mentorship-Preparation POC: `png-seed-filter`

> **Disclaimer**: This is a mentorship-preparation proof of concept (POC) to demonstrate a careful, reproducible approach. It is **not** the complete mentorship project, and it is **not** a security audit or a claim that `libpng` is currently vulnerable.

## 1. What OSS-CRS Does
[OSS-CRS](https://github.com/ossf/oss-crs) is a standard orchestration framework for building, composing, and running Cyber Reasoning Systems (CRSs) against [OSS-Fuzz](https://github.com/google/oss-fuzz)-compatible targets using Docker Compose and `libCRS`.

## 2. Question This POC Tests
Can a lightweight, deterministic, structure-aware `seed-filter` CRS for PNG inputs (`libpng` / `libpng_read_fuzzer`) reduce redundant/empty seeds while preserving chunk-type diversity before passing seeds to `crs-libfuzzer`?

## 3. How This Differs from a Cross-CRS Handoff POC
Unlike a separate POC that used a toy C XML parser, a static pattern scanner, a verifier agent, and a custom SQLite bug-candidate store, this POC uses:
- An **OSS-CRS-native `seed-filter` CRS** (`oss-crs/crs.yaml`, `EXCHANGE_DIR` -> `PROCESSED_EXCHANGE_DIR`)
- A **real OSS-Fuzz-compatible C image-parser target** (`libpng`)
- **Controlled baseline comparison** against upstream `crs-libfuzzer`

## 4. Architecture & Data Flow

```mermaid
flowchart LR
    Target["OSS-Fuzz libpng + Initial Corpus"] --> Baseline["Baseline: crs-libfuzzer"]
    Target --> Filter["Custom: png-seed-filter (seed-filter)"]
    Filter -->|"PROCESSED_EXCHANGE_DIR"| CustomFuzzer["Downstream: crs-libfuzzer"]
    Baseline --> Report["Reproducible Findings & Coverage Report"]
    CustomFuzzer --> Report
```

## 5. How the Seed Filter Works
`src/png_seed_filter.py` parses PNG signatures, `IHDR` dimensions/color-type/bit-depth, chunk sequences, boundary lengths (`0`, `1`, `0x7fffffff`, `0xffffffff`), and truncation state.
- **Example**: Given 4 identical minimal PNGs (`minimal_0..3.png`), 1 empty file (`empty.bin`), 1 rich ancillary PNG (`rich_ancillary.png` with `gAMA`, `sRGB`, `tEXt`, `tIME`), 1 zero-width boundary PNG, 1 truncated `IDAT` PNG, and 1 non-PNG noise file, the filter rejects `empty.bin` and 3 exact duplicates while retaining all 5 structurally distinct seeds.

## 6. Prerequisites & Verified Tool Versions
- **OS**: Windows 11 (Docker Desktop Linux engine daemon not running in this environment)
- **Python**: `3.11.9`
- **Git**: `2.51.0.windows.1`
- **Docker CLI**: `29.6.2` (daemon unavailable)
- **Pinned `ossf/oss-crs` commit**: `39592dcb66b30df429c6446729f16a9def1fffc2`

## 7. Clean Setup & Exact Commands
```bash
python -m unittest discover -s tests -v
python scripts/generate_testdata.py
python src/run_filter.py --input-dir testdata/corpus --output-dir results/filtered_seeds --report results/filter_report.json
```

## 8. Offline Tests vs. Docker/Framework Integration
- **Offline tests**: Run directly in Python 3.11+ without Docker or external APIs (`tests/test_png_seed_filter.py`, `src/run_filter.py`).
- **Docker/OSS-CRS integration**: **Blocked** on this host because the Docker Linux engine daemon (`//./pipe/dockerDesktopLinuxEngine`) is not running.

## 9. Baseline & Custom Run Procedures (Linux/Docker)
```bash
# Baseline
uv run oss-crs prepare --compose-file compose/baseline-libfuzzer.yaml
uv run oss-crs build-target --compose-file compose/baseline-libfuzzer.yaml --fuzz-proj-path <oss-fuzz>/projects/libpng
uv run oss-crs run --compose-file compose/baseline-libfuzzer.yaml --fuzz-proj-path <oss-fuzz>/projects/libpng --target-harness libpng_read_fuzzer --timeout 300

# Custom (png-seed-filter + crs-libfuzzer)
uv run oss-crs prepare --compose-file compose/custom-seed-filter.yaml
uv run oss-crs build-target --compose-file compose/custom-seed-filter.yaml --fuzz-proj-path <oss-fuzz>/projects/libpng
uv run oss-crs run --compose-file compose/custom-seed-filter.yaml --fuzz-proj-path <oss-fuzz>/projects/libpng --target-harness libpng_read_fuzzer --timeout 300
```

## 10. Measured Results (2026-12-16)
- **Unit tests**: `5/5` passed (`python -m unittest discover -s tests -v`).
- **Offline synthetic-fixture seed-filter run** (`results/filter_report.json`; not a fuzzing-coverage result):
  - Initial seeds: `9` (`567` bytes)
  - Retained seeds: `5` (`360` bytes)
  - Rejected seeds: `4` (`1` empty, `3` exact duplicates)
  - Unique chunk types: `7` before -> `7` after (`IDAT`, `IEND`, `IHDR`, `gAMA`, `sRGB`, `tEXt`, `tIME`)
  - Unique structural signatures: `4` before -> `4` after
- **OSS-CRS / libFuzzer baseline comparison**: **Planned / not run (blocked)** — Docker Desktop Linux engine daemon unavailable on this Windows host.

## 11. Interpreting the Report
`results/filter_report.json` records `input_count`, `retained_count`, `rejected_count`, `disposition_counts` (`retained`, `exact_duplicate`, `empty_rejected`, `oversized_rejected`, `symlink_skipped`, `hidden_skipped`, `unsupported_passthrough`, `parse_error_passthrough`, `budget_limit`), `dispositions` (per-file `rel_path`, `sha256`, and `disposition`), `diversity_before`, `diversity_after`, and per-seed `score` and `structure_key`. Supports `--mode png-aware` (default) and `--mode exact-dedup-only`.

## 12. Known Limits & Next Steps
- Full `oss-crs` container execution and `libpng_read_fuzzer` coverage/crash comparison require running the compose files on a Linux/Docker host.
- Future evaluation can use `CRSBench` once Docker/Linux is available.

## 13. References
- Upstream framework: `https://github.com/ossf/oss-crs` (pinned `39592dcb66b30df429c6446729f16a9def1fffc2`)
- Target project: `https://github.com/google/oss-fuzz/tree/master/projects/libpng`
- Research notes: [RESEARCH.md](file:///c:/Users/dhara/Documents/Aashish/gittuf-hash-agility-poc/oss-crs-seed-filter-poc/RESEARCH.md)
- Design doc: [DESIGN.md](file:///c:/Users/dhara/Documents/Aashish/gittuf-hash-agility-poc/oss-crs-seed-filter-poc/DESIGN.md)
- Evidence & screenshot guide: [docs/evidence/README.md](file:///c:/Users/dhara/Documents/Aashish/gittuf-hash-agility-poc/oss-crs-seed-filter-poc/docs/evidence/README.md)
- Security policy: [SECURITY.md](file:///c:/Users/dhara/Documents/Aashish/gittuf-hash-agility-poc/oss-crs-seed-filter-poc/SECURITY.md)

## 14. Security Notice
This POC is for mentorship preparation and reproducible engineering evaluation only; it is not a security audit of `libpng`.
