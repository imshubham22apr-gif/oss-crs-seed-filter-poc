"""Entrypoint for png-seed-filter CRS (supports both OSS-CRS env vars and standalone CLI)."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess

from png_seed_filter import FilterConfig, filter_seeds, write_report


def _default_input_dir() -> Path:
    fetch_dir = os.environ.get("OSS_CRS_FETCH_DIR")
    if fetch_dir:
        seeds_subdir = Path(fetch_dir) / "seeds"
        return seeds_subdir if seeds_subdir.exists() else Path(fetch_dir)
    return Path("testdata/corpus")


def _default_output_dir() -> Path:
    submit_dir = os.environ.get("OSS_CRS_SUBMIT_DIR")
    if submit_dir:
        return Path(submit_dir) / "seeds"
    return Path("results/filtered_seeds")


def _submit_via_libcrs(output_dir: Path) -> None:
    if not os.environ.get("OSS_CRS_SUBMIT_DIR"):
        return
    libcrs = shutil.which("libCRS")
    if not libcrs:
        return
    for seed_file in sorted(output_dir.iterdir()):
        if seed_file.is_file():
            subprocess.run([libcrs, "submit", "seed", str(seed_file)], check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run PNG structure-aware seed filter.")
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=_default_input_dir(),
        help="Input seed directory (defaults to OSS_CRS_FETCH_DIR/seeds or testdata/corpus)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=_default_output_dir(),
        help="Output seed directory (defaults to OSS_CRS_SUBMIT_DIR/seeds or results/filtered_seeds)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path(os.environ.get("OSS_CRS_LOG_DIR", "results")) / "filter_report.json",
        help="Path to write JSON filter report",
    )
    parser.add_argument("--max-output-seeds", type=int, default=100)
    parser.add_argument(
        "--mode",
        choices=["png-aware", "exact-dedup-only"],
        default="png-aware",
        help="Filtering mode: png-aware (default) or exact-dedup-only",
    )
    args = parser.parse_args()

    input_files = list(args.input_dir.rglob("*")) if args.input_dir.exists() else []
    cfg = FilterConfig(max_output_seeds=args.max_output_seeds, mode=args.mode)
    report = filter_seeds(input_files, args.output_dir, cfg, input_root=args.input_dir)
    write_report(report, args.report)
    _submit_via_libcrs(args.output_dir)
    print(
        f"[png-seed-filter] processed={report['input_count']} "
        f"retained={report['retained_count']} rejected={report['rejected_count']} "
        f"report={args.report}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
