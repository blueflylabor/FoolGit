#!/usr/bin/env python3
"""Generate a valid macOS .icns file from a square PNG using sips + pure Python."""

import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ICON_SLOTS = [
    (b"icp4", 16),
    (b"icp5", 32),
    (b"ic11", 32),
    (b"ic12", 64),
    (b"ic07", 128),
    (b"ic13", 256),
    (b"ic08", 256),
    (b"ic14", 512),
    (b"ic09", 512),
    (b"ic10", 1024),
]


def build_icns(src_png: str, dst_icns: str) -> None:
    src = Path(src_png).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Source PNG not found: {src}")

    with tempfile.TemporaryDirectory() as tmp:
        resized_cache = {}
        chunks = []
        for tag, size in ICON_SLOTS:
            if size not in resized_cache:
                out_png = os.path.join(tmp, f"icon_{size}.png")
                subprocess.run(
                    ["sips", "-s", "format", "png", "-z", str(size), str(size), str(src), "--out", out_png],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                resized_cache[size] = Path(out_png).read_bytes()
            data = resized_cache[size]
            chunks.append(tag + struct.pack(">I", len(data) + 8) + data)

    body = b"".join(chunks)
    icns_bytes = b"icns" + struct.pack(">I", len(body) + 8) + body
    dst = Path(dst_icns)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(icns_bytes)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: make_icns.py <input.png> <output.icns>", file=sys.stderr)
        sys.exit(1)
    build_icns(sys.argv[1], sys.argv[2])
