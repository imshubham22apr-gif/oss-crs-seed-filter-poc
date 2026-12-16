"""Deterministic, structure-aware PNG seed filter for OSS-CRS.

Inspects PNG signatures, chunk sequences, IHDR properties, and boundary/truncation
features to rank and deduplicate seeds for downstream libFuzzer (e.g., libpng).
Malformed, truncated, and non-PNG inputs are conservatively passed through by default.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
import hashlib
import json
import os
from pathlib import Path
import struct
from typing import Iterable

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CRITICAL_CHUNKS = {"IHDR", "PLTE", "IDAT", "IEND"}
BOUNDARY_LENGTHS = {0, 1, 2, 4, 8, 13, 16, 255, 256, 65535, 65536, 0x7FFFFFFF}

DEFAULT_MAX_INPUT_BYTES = 1024 * 1024  # 1 MiB per seed
DEFAULT_MAX_CHUNKS = 256
DEFAULT_MAX_OUTPUT_SEEDS = 100
DEFAULT_MAX_TOTAL_OUTPUT_BYTES = 2 * 1024 * 1024  # 2 MiB total


@dataclass(frozen=True)
class FilterConfig:
    max_input_bytes: int = DEFAULT_MAX_INPUT_BYTES
    max_chunks: int = DEFAULT_MAX_CHUNKS
    max_output_seeds: int = DEFAULT_MAX_OUTPUT_SEEDS
    max_total_output_bytes: int = DEFAULT_MAX_TOTAL_OUTPUT_BYTES
    drop_empty: bool = True
    passthrough_malformed: bool = True
    mode: str = "png-aware"  # "png-aware" or "exact-dedup-only"


@dataclass
class SeedFeatures:
    rel_path: str
    size_bytes: int
    sha256: str
    has_png_signature: bool
    parse_ok: bool
    chunk_types: list[str]
    unique_chunk_types: list[str]
    has_ihdr: bool
    ihdr_width: int | None
    ihdr_height: int | None
    ihdr_bit_depth: int | None
    ihdr_color_type: int | None
    ihdr_interlace: int | None
    has_boundary_length: bool
    is_truncated: bool
    score: float
    structure_key: str


def _is_valid_chunk_type(raw_type: bytes) -> bool:
    return len(raw_type) == 4 and all(
        (65 <= b <= 90) or (97 <= b <= 122) for b in raw_type
    )


def extract_png_features(
    rel_path: str, data: bytes, max_chunks: int = DEFAULT_MAX_CHUNKS
) -> SeedFeatures:
    """Safely extract structural features from a candidate PNG seed."""
    size = len(data)
    digest = hashlib.sha256(data).hexdigest()
    has_sig = data.startswith(PNG_SIGNATURE)

    chunk_types: list[str] = []
    has_ihdr = False
    ihdr_width = ihdr_height = ihdr_bit_depth = ihdr_color_type = ihdr_interlace = None
    has_boundary_length = False
    is_truncated = False
    parse_ok = has_sig

    offset = 8 if has_sig else 0
    if not has_sig and size > 0:
        is_truncated = size < 8

    chunks_parsed = 0
    while offset + 8 <= size and chunks_parsed < max_chunks:
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        raw_type = data[offset + 4 : offset + 8]
        if not _is_valid_chunk_type(raw_type):
            parse_ok = False
            break

        ctype = raw_type.decode("ascii")
        chunk_types.append(ctype)
        chunks_parsed += 1

        if length in BOUNDARY_LENGTHS:
            has_boundary_length = True

        data_start = offset + 8
        data_end = data_start + length
        crc_end = data_end + 4

        if ctype == "IHDR" and data_start + 13 <= size:
            has_ihdr = True
            ihdr_width, ihdr_height = struct.unpack(">II", data[data_start : data_start + 8])
            ihdr_bit_depth = data[data_start + 8]
            ihdr_color_type = data[data_start + 9]
            ihdr_interlace = data[data_start + 12]
            if ihdr_width in (0, 1, 0xFFFFFFFF) or ihdr_height in (0, 1, 0xFFFFFFFF):
                has_boundary_length = True

        if crc_end > size:
            is_truncated = True
            parse_ok = False
            break

        offset = crc_end
        if ctype == "IEND":
            break

    unique_types = sorted(set(chunk_types))
    ancillary_count = sum(1 for t in unique_types if t not in CRITICAL_CHUNKS)

    score = 0.0
    if has_sig:
        score += 10.0
    if has_ihdr:
        score += 5.0
    score += len(unique_types) * 2.0
    score += ancillary_count * 1.5
    if has_boundary_length:
        score += 3.0
    if is_truncated and len(chunk_types) > 0:
        score += 2.0
    score -= min(size, 65536) / 65536.0

    structure_key = (
        f"sig={int(has_sig)}|types={','.join(unique_types)}|"
        f"ct={ihdr_color_type}|bd={ihdr_bit_depth}|trunc={int(is_truncated)}"
    )

    return SeedFeatures(
        rel_path=rel_path,
        size_bytes=size,
        sha256=digest,
        has_png_signature=has_sig,
        parse_ok=parse_ok,
        chunk_types=chunk_types,
        unique_chunk_types=unique_types,
        has_ihdr=has_ihdr,
        ihdr_width=ihdr_width,
        ihdr_height=ihdr_height,
        ihdr_bit_depth=ihdr_bit_depth,
        ihdr_color_type=ihdr_color_type,
        ihdr_interlace=ihdr_interlace,
        has_boundary_length=has_boundary_length,
        is_truncated=is_truncated,
        score=round(score, 4),
        structure_key=structure_key,
    )


def _atomic_write(dest: Path, data: bytes) -> None:
    tmp = dest.with_name(f".{dest.name}.tmp.{os.getpid()}")
    tmp.write_bytes(data)
    tmp.replace(dest)


def filter_seeds(
    input_files: Iterable[Path],
    output_dir: Path,
    config: FilterConfig | None = None,
    input_root: Path | None = None,
) -> dict:
    """Filter and rank candidate seeds into output_dir, returning a deterministic report."""
    cfg = config or FilterConfig()
    out_root = output_dir.resolve()
    if input_root is not None:
        in_root = input_root.resolve()
        if out_root == in_root or out_root.is_relative_to(in_root) or in_root.is_relative_to(out_root):
            raise ValueError(f"Input and output directories must not overlap: {in_root} vs {out_root}")
    output_dir.mkdir(parents=True, exist_ok=True)
    for existing in output_dir.iterdir():
        if existing.is_file() or existing.is_symlink():
            existing.unlink()

    seen_hashes: dict[str, str] = {}
    candidates: list[tuple[SeedFeatures, bytes, str]] = []
    dispositions: list[dict] = []
    counts = {
        "retained": 0,
        "exact_duplicate": 0,
        "empty_rejected": 0,
        "oversized_rejected": 0,
        "symlink_skipped": 0,
        "hidden_skipped": 0,
        "unsupported_passthrough": 0,
        "parse_error_passthrough": 0,
        "budget_limit": 0,
    }

    input_count = 0
    input_total_bytes = 0
    all_chunk_types_before: set[str] = set()
    all_structures_before: set[str] = set()

    def _rel(p: Path) -> str:
        if input_root is not None:
            try:
                return p.resolve().relative_to(input_root.resolve()).as_posix()
            except ValueError:
                pass
        return p.name

    for path in sorted(input_files, key=lambda p: p.as_posix()):
        if path.is_symlink():
            counts["symlink_skipped"] += 1
            dispositions.append({"rel_path": path.name, "disposition": "symlink_skipped"})
            continue
        if path.name.startswith("."):
            counts["hidden_skipped"] += 1
            dispositions.append({"rel_path": path.name, "disposition": "hidden_skipped"})
            continue
        if not path.is_file():
            continue

        rel_path = _rel(path)
        input_count += 1
        size = path.stat().st_size
        input_total_bytes += size

        if size == 0 and cfg.drop_empty:
            counts["empty_rejected"] += 1
            dispositions.append({"rel_path": rel_path, "size_bytes": 0, "disposition": "empty_rejected"})
            continue
        if size > cfg.max_input_bytes:
            counts["oversized_rejected"] += 1
            dispositions.append({"rel_path": rel_path, "size_bytes": size, "disposition": "oversized_rejected"})
            continue

        data = path.read_bytes()
        feats = extract_png_features(rel_path, data, max_chunks=cfg.max_chunks)
        all_chunk_types_before.update(feats.unique_chunk_types)
        all_structures_before.add(feats.structure_key)

        if feats.sha256 in seen_hashes:
            counts["exact_duplicate"] += 1
            dispositions.append({
                "rel_path": rel_path,
                "sha256": feats.sha256,
                "disposition": "exact_duplicate",
                "duplicate_of": seen_hashes[feats.sha256],
            })
            continue
        seen_hashes[feats.sha256] = rel_path

        if not feats.has_png_signature:
            disp = "unsupported_passthrough"
        elif not feats.parse_ok:
            disp = "parse_error_passthrough"
        else:
            disp = "retained"

        candidates.append((feats, data, disp))

    if cfg.mode == "png-aware":
        candidates.sort(key=lambda item: (-item[0].score, item[0].rel_path))
    else:
        candidates.sort(key=lambda item: item[0].rel_path)

    retained: list[SeedFeatures] = []
    retained_total_bytes = 0
    all_chunk_types_after: set[str] = set()
    all_structures_after: set[str] = set()
    used_names: set[str] = set()

    for feats, data, disp in candidates:
        if len(retained) >= cfg.max_output_seeds or (
            retained_total_bytes + feats.size_bytes > cfg.max_total_output_bytes
        ):
            counts["budget_limit"] += 1
            dispositions.append({
                "rel_path": feats.rel_path,
                "sha256": feats.sha256,
                "disposition": "budget_limit",
            })
            continue

        base_name = Path(feats.rel_path).name
        out_name = base_name if base_name not in used_names else f"{feats.sha256[:8]}_{base_name}"
        used_names.add(out_name)
        dest_path = (out_root / out_name).resolve()
        if not dest_path.is_relative_to(out_root):
            raise ValueError(f"Output path escape detected: {dest_path}")

        _atomic_write(dest_path, data)
        retained.append(feats)
        retained_total_bytes += feats.size_bytes
        all_chunk_types_after.update(feats.unique_chunk_types)
        all_structures_after.add(feats.structure_key)
        counts[disp] += 1
        dispositions.append({
            "rel_path": feats.rel_path,
            "out_name": out_name,
            "sha256": feats.sha256,
            "disposition": disp,
        })

    return {
        "config": asdict(cfg),
        "input_count": input_count,
        "input_total_bytes": input_total_bytes,
        "retained_count": len(retained),
        "retained_total_bytes": retained_total_bytes,
        "rejected_count": input_count - len(retained),
        "disposition_counts": counts,
        "diversity_before": {
            "unique_chunk_types": sorted(all_chunk_types_before),
            "unique_chunk_type_count": len(all_chunk_types_before),
            "unique_structure_count": len(all_structures_before),
        },
        "diversity_after": {
            "unique_chunk_types": sorted(all_chunk_types_after),
            "unique_chunk_type_count": len(all_chunk_types_after),
            "unique_structure_count": len(all_structures_after),
        },
        "dispositions": sorted(dispositions, key=lambda d: d["rel_path"]),
        "retained_seeds": [asdict(f) for f in retained],
    }


def write_report(report: dict, report_path: Path) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
