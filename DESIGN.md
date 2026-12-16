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

## Architecture & Decision Diagrams

### Conservative Pass-Through Decision Tree
```mermaid
flowchart TD
    In["Input File"] --> Sym{"Symlink or Hidden?"}
    Sym -->|Yes| Skip["Skip (symlink_skipped / hidden_skipped)"]
    Sym -->|No| Empty{"Empty or > 1 MiB?"}
    Empty -->|Yes| Rej["Reject (empty_rejected / oversized_rejected)"]
    Empty -->|No| Hash{"Exact SHA-256 Seen?"}
    Hash -->|Yes| Dup["Reject (exact_duplicate)"]
    Hash -->|No| Parse{"Valid PNG Signature & Chunks?"}
    Parse -->|Yes| Ret["Retain + Score (retained)"]
    Parse -->|No| Pass["Conservative Pass-Through (parse_error / unsupported)"]
```

### 4-Arm Fair Comparison
```mermaid
flowchart LR
    Corp["Pinned libpng Corpus + --timeout"] --> A["Arm A: No Filter"]
    Corp --> B["Arm B: Exact-Dedup Only"]
    Corp --> C["Arm C: PNG-Aware Filter"]
    Corp --> D["Arm D: Atlantis (if feasible)"]
    A --> F["crs-libfuzzer (libpng_read_fuzzer, ASAN)"]
    B --> F
    C --> F
    D --> F
    F --> M["Matched Coverage, Execs, Crashes"]
```
