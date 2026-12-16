"""Generate small, benign synthetic PNG fixtures for offline testing."""

from __future__ import annotations

from pathlib import Path
import struct
import zlib

PNG_SIG = b"\x89PNG\r\n\x1a\n"


def make_chunk(ctype: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)


def make_ihdr(width: int, height: int, bit_depth: int = 8, color_type: int = 2) -> bytes:
    data = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, 0)
    return make_chunk(b"IHDR", data)


def main() -> None:
    out = Path("testdata/corpus")
    out.mkdir(parents=True, exist_ok=True)

    minimal_idat = make_chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
    iend = make_chunk(b"IEND", b"")

    # 1. Minimal valid PNG (and 3 exact/structural duplicates)
    minimal_png = PNG_SIG + make_ihdr(1, 1) + minimal_idat + iend
    for i in range(4):
        (out / f"minimal_{i}.png").write_bytes(minimal_png)

    # 2. Rich ancillary-chunk PNG (tEXt, gAMA, sRGB, tIME)
    rich_png = (
        PNG_SIG
        + make_ihdr(16, 16, 8, 6)
        + make_chunk(b"gAMA", struct.pack(">I", 45455))
        + make_chunk(b"sRGB", b"\x00")
        + make_chunk(b"tEXt", b"Software\x00oss-crs-poc")
        + make_chunk(b"tIME", struct.pack(">HBBBBB", 2026, 12, 16, 12, 0, 0))
        + minimal_idat
        + iend
    )
    (out / "rich_ancillary.png").write_bytes(rich_png)

    # 3. Boundary-dimension PNG (0x1)
    boundary_png = PNG_SIG + make_ihdr(0, 1) + minimal_idat + iend
    (out / "boundary_zero_width.png").write_bytes(boundary_png)

    # 4. Truncated PNG (cut mid-IDAT: remove 12-byte IEND + last 4 bytes of IDAT)
    (out / "truncated_idat.png").write_bytes(minimal_png[:-16])

    # 5. Empty and non-PNG noise
    (out / "empty.bin").write_bytes(b"")
    (out / "random_noise.bin").write_bytes(b"NOT_A_PNG_FILE_12345")

    print(f"Generated {len(list(out.iterdir()))} fixtures in {out}")


if __name__ == "__main__":
    main()
