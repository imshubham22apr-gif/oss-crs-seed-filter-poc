# Upstream Research: `ossf/oss-crs`

- **Upstream Repository**: `https://github.com/ossf/oss-crs`
- **Pinned Commit SHA**: `39592dcb66b30df429c6446729f16a9def1fffc2`
- **Inspected Date**: 2026-12-16

## Inspected Documentation & Source Paths

- `README.md` — Prerequisites (`Python >= 3.10`, `Docker`, `Git`, `uv`), OSS-Fuzz target preparation, `oss-crs list-harnesses`, `oss-crs prepare`, `oss-crs build-target`, `oss-crs run`.
- `docs/config/crs.md` — `crs.yaml` schema (`oss-crs/crs.yaml` in CRS repositories), `CRSType` enumeration including `seed-filter`, `prepare_phase`, `target_build_phase`, `crs_run_phase`, `supported_target`.
- `docs/config/crs-compose.md` — `crs-compose.yaml` schema (`run_env: local`, `docker_registry: local`, `oss_crs_infra`, `llm_config: null` / omitted, per-CRS `cpuset`, `memory`, `source.local_path`).
- `docs/design/libCRS.md` — `libCRS` CLI and environment variables (`OSS_CRS_FETCH_DIR`, `OSS_CRS_SUBMIT_DIR`, `OSS_CRS_LOG_DIR`, `OSS_CRS_FUZZ_PROJ`, `OSS_CRS_TARGET_SOURCE`).
- `example/crs-libfuzzer/compose.yaml` — Baseline `crs-libfuzzer` compose configuration.
- `oss_crs/src/config/crs.py` — `CRSType.SEED_FILTER = "seed-filter"`.
- `oss_crs/src/templates/renderer.py` — `_has_post_processor`, `_processed_data_types`, `_get_fetch_dir_mounts` (routes `seed` from `PROCESSED_EXCHANGE_DIR` to downstream CRSs when a `seed-filter` CRS is present).
- `oss_crs/src/workdir.py` — `get_processed_exchange_dir` (`<sanitizer>/runs/<run_id>/PROCESSED_EXCHANGE_DIR/<target_key>/<harness>/`).
- `oss_crs/src/cli/crs_compose.py` — `--timeout` flag for fixed time-budget enforcement.

## Verified `seed-filter` Interface

1. **CRS Definition (`oss-crs/crs.yaml`)**:
   - `type`: `[seed-filter]`
   - `prepare_phase.hcl`: HCL build file (e.g. `oss-crs/build.hcl`)
   - `target_build_phase`: Optional/empty or minimal if the filter only inspects seeds
   - `crs_run_phase`: Defines the container (`dockerfile`) that runs the seed filter
   - `supported_target`: `mode: [full]`, `language: [c, c++]`, `sanitizer: [address]`, `architecture: [x86_64]`, `fuzzing_engine: [libfuzzer]`

2. **Artifact Exchange (`libCRS` / `EXCHANGE_DIR` -> `PROCESSED_EXCHANGE_DIR`)**:
   - A `seed-filter` CRS reads raw seeds from `OSS_CRS_FETCH_DIR` (or via `libCRS fetch seed <dest>`).
   - It writes filtered/prioritized seeds to `OSS_CRS_SUBMIT_DIR` (or via `libCRS submit seed <file>` / `libCRS register-submit-dir seed <dir>`).
   - When a `seed-filter` CRS is included in `crs-compose.yaml` alongside a downstream bug-finding CRS (such as `crs-libfuzzer`), `oss-crs` automatically mounts `PROCESSED_EXCHANGE_DIR` as the downstream CRS's `FETCH_DIR` for `seed`.

3. **CLI Commands**:
   ```bash
   uv run oss-crs prepare --compose-file <compose.yaml>
   uv run oss-crs build-target --compose-file <compose.yaml> --fuzz-proj-path <oss-fuzz-proj>
   uv run oss-crs run --compose-file <compose.yaml> --fuzz-proj-path <oss-fuzz-proj> --target-harness <harness> --timeout <seconds>
   ```

4. **Environment & Platform Caveats**:
   - Full `oss-crs` execution requires Linux/Docker (`docker` daemon running) and `uv`.
   - In the current Windows environment, Docker Desktop's Linux engine daemon is not running (`//./pipe/dockerDesktopLinuxEngine` unavailable), so full container execution is blocked unless run on Linux/WSL2/Docker Desktop.
   - Offline unit/fixture tests and deterministic seed-filter evaluation can run directly in Python 3.11+ without Docker or external LLM APIs.
   - `CRSBench` is referenced in `oss_crs/src/crs_compose.py` and `site/src/pages/crsbench.js` as the official full-pipeline evaluation framework; this local POC does not require CRSBench or paid LLM APIs.
