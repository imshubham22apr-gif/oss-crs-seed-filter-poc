# Design Document: `png-seed-filter`

## Problem & Target Choice
- **Target**: `libpng` (OSS-Fuzz `projects/libpng`, harness `libpng_read_fuzzer`, C/C++, `address` sanitizer, `libfuzzer` engine).
- **Why `libpng`**: Widely used C image parser with a well-defined chunked binary format (8-byte signature + length/type/data/CRC chunks) and an existing OSS-Fuzz harness.

## Filter Rules & Safety Limits
- **Deterministic scoring** (`src/png_seed_filter.py`):
  - `+10.0` for valid 8-byte PNG signature (`\x89PNG\r\n\x1a\n`)
  - `+5.0` for valid `IHDR` chunk
  - `+2.0` per unique chunk type, `+1.5` per ancillary chunk type (`gAMA`, `sRGB`, `tEXt`, `tIME`, etc.)
  - `+3.0` for boundary lengths/dimensions (`0`, `1`, `0x7fffffff`, `0xffffffff`)
  - `+2.0` for truncated-but-parseable chunk sequences
- **Deduplication**: Exact `sha256` deduplication only; structural signatures are recorded for diversity accounting, not used to drop distinct files.
- **Clean output**: Each run clears the output directory before writing retained seeds so stale files cannot leak across runs.
- **Safety limits**: `max_input_bytes=1 MiB`, `max_chunks=256`, `max_output_seeds=100`, `max_total_output_bytes=2 MiB`. Never modifies the input corpus.

## Fairness Controls for Baseline Comparison
Both `compose/baseline-libfuzzer.yaml` and `compose/custom-seed-filter.yaml` use:
- Identical target (`libpng`), harness (`libpng_read_fuzzer`), sanitizer (`address`), and fuzzer budget (`cpuset: "4-7"`, `memory: "16G"`).
- Identical `--timeout` flag on `oss-crs run`.
