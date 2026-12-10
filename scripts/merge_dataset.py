#!/usr/bin/env python3
"""Merge shard outputs into one dataset, deduping by domain.

Usage: python scripts/merge_dataset.py <parts_dir> <out_dir>

Each shard directory (downloaded artifact) contains manifest.jsonl and logos/.
For a domain seen in several shards, the first successful record wins.
"""

import json
import shutil
import sys
from pathlib import Path


def main() -> None:
    parts, out = Path(sys.argv[1]), Path(sys.argv[2])
    (out / "logos").mkdir(parents=True, exist_ok=True)

    records: dict[str, dict] = {}
    for manifest in sorted(parts.rglob("manifest.jsonl")):
        shard_dir = manifest.parent
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            prev = records.get(rec["domain"])
            if prev is None or (rec["ok"] and not prev["ok"]):
                records[rec["domain"]] = {**rec, "_dir": str(shard_dir)}

    with (out / "manifest.jsonl").open("w", encoding="utf-8") as mf:
        for rec in records.values():
            src_dir = rec.pop("_dir")
            if rec["ok"] and rec["logo_file"]:
                src = Path(src_dir) / rec["logo_file"]
                if src.exists():
                    shutil.copy2(src, out / rec["logo_file"])
            mf.write(json.dumps(rec) + "\n")

    ok = sum(1 for r in records.values() if r["ok"])
    print(f"[merge] unique domains={len(records)} logos={ok}")


if __name__ == "__main__":
    main()
