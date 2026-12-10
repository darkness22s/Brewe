#!/usr/bin/env python3
"""Export the complete SVGL catalog and its logo assets for research.

SVGL catalog data is fetched from its public API. Asset URLs and catalog
metadata are retained in manifest.json for attribution and provenance.
Logo artwork remains the property of its respective owners.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

API_URL = "https://api.svgl.app"
SVGL_ORIGIN = "https://svgl.app"
USER_AGENT = "Brewe-SVGL-research-dataset/1.0 (catalog export)"


def resolve_asset_url(route: object) -> str:
    if isinstance(route, str):
        return route if route.startswith(("http://", "https://")) else SVGL_ORIGIN + "/" + route.lstrip("/")
    if isinstance(route, dict):
        # Theme variants are downloaded separately and both are recorded.
        raise ValueError("theme variants must be resolved individually")
    raise ValueError(f"unsupported asset route: {route!r}")


def safe_name(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._")
    return value[:80] or "logo"


def routes_for(entry: dict) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for key in ("route", "wordmark"):
        route = entry.get(key)
        if isinstance(route, str) and route:
            result.append((key, resolve_asset_url(route)))
        elif isinstance(route, dict):
            for theme, value in route.items():
                if isinstance(value, str) and value:
                    result.append((f"{key}-{theme}", resolve_asset_url(value)))
    return result


def download(session: requests.Session, url: str, destination: Path) -> None:
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            response = session.get(url, timeout=30)
            if response.status_code == 429 or response.status_code >= 500:
                response.raise_for_status()
            response.raise_for_status()
            if not response.content:
                raise ValueError("empty asset response")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(response.content)
            return
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"could not download {url}: {last_error}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/svgl"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    try:
        response = session.get(API_URL, timeout=30)
        response.raise_for_status()
        catalog = response.json()
    except (requests.RequestException, ValueError) as exc:
        print(f"Failed to fetch SVGL catalog: {exc}", file=sys.stderr)
        return 1
    if not isinstance(catalog, list):
        print("SVGL API returned an unexpected catalog format", file=sys.stderr)
        return 1

    records: list[dict] = []
    asset_dir = args.out / "logos"
    failures = 0
    for index, entry in enumerate(catalog, start=1):
        if not isinstance(entry, dict):
            continue
        record = dict(entry)
        record["assets"] = []
        ident = str(entry.get("id", index))
        title = safe_name(str(entry.get("title", "logo")))
        for kind, url in routes_for(entry):
            path_ext = Path(urlparse(url).path).suffix.lower()
            ext = path_ext if re.fullmatch(r"\.[a-z0-9]{1,8}", path_ext) else ".svg"
            filename = f"{safe_name(ident)}-{title}-{safe_name(kind)}{ext}"
            relative = Path("logos") / filename
            asset_record = {"kind": kind, "url": url, "file": relative.as_posix()}
            try:
                download(session, url, args.out / relative)
                asset_record["ok"] = True
            except RuntimeError as exc:
                asset_record.update(ok=False, error=str(exc))
                failures += 1
                print(f"[warning] {entry.get('title', ident)} ({kind}): {exc}", file=sys.stderr)
            record["assets"].append(asset_record)
        records.append(record)
        if index % 50 == 0:
            print(f"[progress] {index}/{len(catalog)} catalog entries")

    manifest = {
        "source": API_URL,
        "catalog_page": SVGL_ORIGIN,
        "attribution": "SVGL catalog; individual logos are trademarks/artwork of their respective owners.",
        "usage_note": "Collected for design research. Check each asset owner's terms before reuse or redistribution.",
        "entry_count": len(records),
        "asset_failure_count": failures,
        "entries": records,
    }
    (args.out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"[done] entries={len(records)} asset failures={failures} output={args.out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
