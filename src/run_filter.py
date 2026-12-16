"""Entrypoint for png-seed-filter CRS (supports both OSS-CRS env vars and standalone CLI)."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from png_seed_filter import FilterConfig, filter_seeds, write_report


def _default_input_dir() -> Path:
    fetch_dir = os.environ.get("OSS_CRS_FETCH_DIR")
    if fetch_dir:
        seeds_subdir = Path(fetch_dir) / "seeds"
        return seeds_subdir if seeds_subdir.exists() else Path(fetch_dir)
    return Path("testdata/corpus")


def _submit_via_libcrs(staged_dir: Path) -> None:
    libcrs = shutil.which("libCRS")
    if not libcrs:
        raise RuntimeError("OSS_CRS_SUBMIT_DIR is set but 'libCRS' is not available on PATH")
    for seed_file in sorted(staged_dir.iterdir()):
        if seed_file.is_file():
            subprocess.run([libcrs, "submit", "seed", str(seed_file)], check=True)


def main(argv: list[str] | None = None) -> int:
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
        default=None,
        help="Output/staging directory (defaults to results/filtered_seeds in standalone mode, or a temp staging dir when OSS_CRS_SUBMIT_DIR is set)",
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
    args = parser.parse_args(argv)

    submit_dir = os.environ.get("OSS_CRS_SUBMIT_DIR")
    input_files = list(args.input_dir.rglob("*")) if args.input_dir.exists() else []
    cfg = FilterConfig(max_output_seeds=args.max_output_seeds, mode=args.mode)

    if submit_dir and args.output_dir is None:
        with tempfile.TemporaryDirectory(prefix="png-seed-filter-stage-") as tmp_stage:
            stage_dir = Path(tmp_stage)
            report = filter_seeds(input_files, stage_dir, cfg, input_root=args.input_dir)
            write_report(report, args.report)
            try:
                _submit_via_libcrs(stage_dir)
            except (RuntimeError, subprocess.CalledProcessError) as exc:
                print(f"[png-seed-filter] ERROR: {exc}", file=sys.stderr)
                return 1
    else:
        out_dir = args.output_dir or Path("results/filtered_seeds")
        report = filter_seeds(input_files, out_dir, cfg, input_root=args.input_dir)
        write_report(report, args.report)
        if submit_dir:
            try:
                _submit_via_libcrs(out_dir)
            except (RuntimeError, subprocess.CalledProcessError) as exc:
                print(f"[png-seed-filter] ERROR: {exc}", file=sys.stderr)
                return 1

    print(
        f"[png-seed-filter] processed={report['input_count']} "
        f"retained={report['retained_count']} rejected={report['rejected_count']} "
        f"report={args.report}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
