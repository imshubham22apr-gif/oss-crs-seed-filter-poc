"""Offline unit and fixture tests for png_seed_filter."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from png_seed_filter import (  # noqa: E402
    FilterConfig,
    PNG_SIGNATURE,
    extract_png_features,
    filter_seeds,
)


class TestPngSeedFilter(unittest.TestCase):
    def test_empty_and_oversized_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_dir = Path(tmp) / "in"
            out_dir = Path(tmp) / "out"
            in_dir.mkdir()
            (in_dir / "empty.png").write_bytes(b"")
            (in_dir / "big.png").write_bytes(b"A" * 2048)

            report = filter_seeds(
                list(in_dir.iterdir()),
                out_dir,
                FilterConfig(max_input_bytes=1024),
                input_root=in_dir,
            )
            self.assertEqual(report["input_count"], 2)
            self.assertEqual(report["retained_count"], 0)
            self.assertEqual(report["disposition_counts"]["empty_rejected"], 1)
            self.assertEqual(report["disposition_counts"]["oversized_rejected"], 1)

    def test_exact_dedup_and_passthrough(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_dir = Path(tmp) / "in"
            out_dir = Path(tmp) / "out"
            in_dir.mkdir()

            minimal = PNG_SIGNATURE + b"\x00\x00\x00\x00IEND\xaeB`\x82"
            (in_dir / "a.png").write_bytes(minimal)
            (in_dir / "b.png").write_bytes(minimal)
            (in_dir / "trunc.png").write_bytes(PNG_SIGNATURE + b"\x00\x00\x00\x10IDATabc")
            (in_dir / "noise.bin").write_bytes(b"NOT_PNG")
            (in_dir / ".hidden.png").write_bytes(minimal)

            report = filter_seeds(list(in_dir.iterdir()), out_dir, input_root=in_dir)
            self.assertEqual(report["input_count"], 4)
            self.assertEqual(report["retained_count"], 3)
            self.assertEqual(report["disposition_counts"]["exact_duplicate"], 1)
            self.assertEqual(report["disposition_counts"]["parse_error_passthrough"], 1)
            self.assertEqual(report["disposition_counts"]["unsupported_passthrough"], 1)
            self.assertEqual(report["disposition_counts"]["hidden_skipped"], 1)
            self.assertTrue((out_dir / "a.png").exists())
            self.assertTrue((out_dir / "trunc.png").exists())
            self.assertTrue((out_dir / "noise.bin").exists())

    def test_extract_features_handles_malformed(self) -> None:
        feats = extract_png_features("bad.bin", b"\xff\xfe\xfd\xfc")
        self.assertFalse(feats.has_png_signature)
        self.assertFalse(feats.parse_ok)
        self.assertEqual(feats.chunk_types, [])
        self.assertTrue(feats.is_truncated)


if __name__ == "__main__":
    unittest.main()
