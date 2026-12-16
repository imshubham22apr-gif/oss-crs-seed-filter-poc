# Evidence & Screenshot Guide

## Claim-to-Evidence Table

| Claim | Command | Output File |
|---|---|---|
| Upstream interface verified at pinned commit `39592dcb66b30df429c6446729f16a9def1fffc2` | `git -C _upstream/oss-crs rev-parse HEAD` | [RESEARCH.md](file:///c:/Users/dhara/Documents/Aashish/gittuf-hash-agility-poc/oss-crs-seed-filter-poc/RESEARCH.md) |
| Offline unit tests pass (3/3) | `python -m unittest discover -s tests -v` | Terminal output (0.043s, OK) |
| Seed filter reduces redundant/empty seeds (9 -> 5) while preserving 7/7 chunk types | `python src/run_filter.py --input-dir testdata/corpus --output-dir results/filtered_seeds --report results/filter_report.json` | [filter_report.json](file:///c:/Users/dhara/Documents/Aashish/gittuf-hash-agility-poc/oss-crs-seed-filter-poc/results/filter_report.json) |
| Docker/OSS-CRS integration blocked on current Windows host | `docker info --format '{{.ServerVersion}}'` | Daemon pipe unavailable (`//./pipe/dockerDesktopLinuxEngine`) |

## Terminal Screenshots to Capture (After Running on Linux/Docker)
1. `oss-crs prepare` & `oss-crs build-target` — proves the custom `png-seed-filter` CRS and `libpng` target build cleanly.
2. `oss-crs run --compose-file compose/baseline-libfuzzer.yaml ...` — proves baseline `crs-libfuzzer` execution under fixed `--timeout`.
3. `oss-crs run --compose-file compose/custom-seed-filter.yaml ...` — proves `png-seed-filter` + `crs-libfuzzer` composition via `PROCESSED_EXCHANGE_DIR`.
