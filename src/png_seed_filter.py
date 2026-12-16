"""Deterministic, structure-aware PNG seed filter for OSS-CRS.

Inspects PNG signatures, chunk sequences, IHDR properties, and boundary/truncation
features to rank and deduplicate seeds for downstream libFuzzer (e.g., libpng).
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
import hashlib
import json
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
DEFAULT_MAX_PER_STRUCTURE = 2


@dataclass(frozen=True)
class FilterConfig:
    max_input_bytes: int = DEFAULT_MAX_INPUT_BYTES
    max_chunks: int = DEFAULT_MAX_CHUNKS
    max_output_seeds: int = DEFAULT_MAX_OUTPUT_SEEDS
    max_total_output_bytes: int = DEFAULT_MAX_TOTAL_OUTPUT_BYTES
    max_per_structure: int = DEFAULT_MAX_PER_STRUCTURE


@dataclass
class SeedFeatures:
    filename: str
    size_bytes: int
    sha256: str
    has_png_signature: bool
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


def extract_png_features(filename: str, data: bytes, max_chunks: int = DEFAULT_MAX_CHUNKS) -> SeedFeatures:
    """Safely extract structural features from a candidate PNG seed."""
    size = len(data)
    digest = hashlib.sha256(data).hexdigest()
    has_sig = data.startswith(PNG_SIGNATURE)

    chunk_types: list[str] = []
    has_ihdr = False
    ihdr_width = ihdr_height = ihdr_bit_depth = ihdr_color_type = ihdr_interlace = None
    has_boundary_length = False
    is_truncated = False

    offset = 8 if has_sig else 0
    if not has_sig and size > 0:
        # Check if it's a partial PNG signature
        is_truncated = size < 8

    chunks_parsed = 0
    while offset + 8 <= size and chunks_parsed < max_chunks:
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        raw_type = data[offset + 4 : offset + 8]
        if not _is_valid_chunk_type(raw_type):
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
            break

        offset = crc_end
        if ctype == "IEND":
            break

    unique_types = sorted(set(chunk_types))
    ancillary_count = sum(1 for t in unique_types if t not in CRITICAL_CHUNKS)

    # Deterministic scoring: reward signature, chunk diversity, IHDR, boundary lengths, and truncation edge cases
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
    # Slight preference for compact seeds when scores tie
    score -= min(size, 65536) / 65536.0

    structure_key = (
        f"sig={int(has_sig)}|types={','.join(unique_types)}|"
        f"ct={ihdr_color_type}|bd={ihdr_bit_depth}|trunc={int(is_truncated)}"
    )

    return SeedFeatures(
        filename=filename,
        size_bytes=size,
        sha256=digest,
        has_png_signature=has_sig,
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


def filter_seeds(
    input_files: Iterable[Path],
    output_dir: Path,
    config: FilterConfig | None = None,
) -> dict:
    """Filter and rank candidate seeds into output_dir, returning a machine-readable report."""
    cfg = config or FilterConfig()
    output_dir.mkdir(parents=True, exist_ok=True)

    seen_hashes: set[str] = set()
    candidates: list[tuple[SeedFeatures, Path]] = []
    rejection_reasons: dict[str, int] = {
        "empty": 0,
        "oversized": 0,
        "exact_duplicate": 0,
        "structural_duplicate_cap": 0,
        "budget_limit": 0,
    }

    input_count = 0
    input_total_bytes = 0
    all_chunk_types_before: set[str] = set()
    all_structures_before: set[str] = set()

    for path in sorted(input_files, key=lambda p: p.name):
        if not path.is_file():
            continue
        input_count += 1
        size = path.stat().st_size
        input_total_bytes += size

        if size == 0:
            rejection_reasons["empty"] += 1
            continue
        if size > cfg.max_input_bytes:
            rejection_reasons["oversized"] += 1
            continue

        data = path.read_bytes()
        feats = extract_png_features(path.name, data, max_chunks=cfg.max_chunks)
        all_chunk_types_before.update(feats.unique_chunk_types)
        all_structures_before.add(feats.structure_key)

        if feats.sha256 in seen_hashes:
            rejection_reasons["exact_duplicate"] += 1
            continue
        seen_hashes.add(feats.sha256)
        candidates.append((feats, path))

    # Deterministic ranking: highest score first, then filename
    candidates.sort(key=lambda item: (-item[0].score, item[0].filename))

    retained: list[SeedFeatures] = []
    structure_counts: dict[str, int] = {}
    retained_total_bytes = 0
    all_chunk_types_after: set[str] = set()
    all_structures_after: set[str] = set()

    for feats, src_path in candidates:
        if len(retained) >= cfg.max_output_seeds:
            rejection_reasons["budget_limit"] += 1
            continue
        if retained_total_bytes + feats.size_bytes > cfg.max_total_output_bytes:
            rejection_reasons["budget_limit"] += 1
            continue
        count_for_struct = structure_counts.get(feats.structure_key, 0)
        if count_for_struct >= cfg.max_per_structure:
            rejection_reasons["structural_duplicate_cap"] += 1
            continue

        structure_counts[feats.structure_key] = count_for_struct + 1
        dest_path = output_dir / src_path.name
        dest_path.write_bytes(src_path.read_bytes())
        retained.append(feats)
        retained_total_bytes += feats.size_bytes
        all_chunk_types_after.update(feats.unique_chunk_types)
        all_structures_after.add(feats.structure_key)

    return {
        "config": asdict(cfg),
        "input_count": input_count,
        "input_total_bytes": input_total_bytes,
        "retained_count": len(retained),
        "retained_total_bytes": retained_total_bytes,
        "rejected_count": input_count - len(retained),
        "rejection_reasons": rejection_reasons,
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
        "retained_seeds": [asdict(f) for f in retained],
    }


def write_report(report: dict, report_path: Path) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
