#!/usr/bin/env python3
"""Convert every SVG under data/svgl/logos/ to a PNG in data/svgl/png/.

Uses rsvg-convert (package librsvg2-bin), which keeps each logo's aspect ratio
at the requested width. Existing PNGs that are newer than their SVG are skipped.

Usage: python scripts/svg_to_png.py [--src data/svgl/logos] [--dst data/svgl/png] [--width 512]
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=Path("data/svgl/logos"))
    ap.add_argument("--dst", type=Path, default=Path("data/svgl/png"))
    ap.add_argument("--width", type=int, default=512)
    args = ap.parse_args()

    tool = shutil.which("rsvg-convert")
    if tool is None:
        print("rsvg-convert not found; install librsvg2-bin", file=sys.stderr)
        return 1

    args.dst.mkdir(parents=True, exist_ok=True)
    converted = skipped = failed = 0
    for svg in sorted(args.src.glob("*.svg")):
        png = args.dst / (svg.stem + ".png")
        if png.exists() and png.stat().st_mtime >= svg.stat().st_mtime:
            skipped += 1
            continue
        result = subprocess.run(
            [tool, "-w", str(args.width), "-b", "none", "-f", "png", "-o", str(png), str(svg)],
            capture_output=True, text=True,
        )
        if result.returncode != 0 or not png.exists() or png.stat().st_size == 0:
            failed += 1
            print(f"[warn] {svg}: {result.stderr.strip()[:200]}", file=sys.stderr)
            png.unlink(missing_ok=True)
            continue
        converted += 1

    total = len(list(args.src.glob("*.svg")))
    print(f"[done] svgs={total} converted={converted} skipped={skipped} failed={failed}")
    # Partial failures (e.g. malformed Illustrator namespaces) are logged, not fatal.
    return 0 if (converted or skipped or total == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
