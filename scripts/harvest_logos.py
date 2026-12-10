#!/usr/bin/env python3
"""Harvest company logos from domains discovered via DuckDuckGo.

Pipeline:
  1. For each seed query, run a DuckDuckGo text search and collect result domains.
  2. Drop blocklisted / duplicate domains.
  3. For each new domain, fetch the homepage and pick the best logo candidate
     (apple-touch-icon > svg icon > og:image > header <img> with "logo" > favicon).
  4. Download it, sanity-check it, and save it under out/logos/.
  5. Append one JSON line per domain to out/manifest.jsonl (success or failure).

Stops when the time budget (--max-minutes) runs out, or the seed queue is done.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from ddgs import DDGS
from PIL import Image

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
MAX_IMAGE_BYTES = 2_000_000
MIN_RASTER_SIDE = 32
IMG_EXTS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp",
            "image/svg+xml": "svg", "image/gif": "gif", "image/x-icon": "ico",
            "image/vnd.microsoft.icon": "ico"}


def load_lines(path: Path) -> list[str]:
    return [l.strip() for l in path.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.strip().startswith("#")]


def base_domain(url: str) -> str | None:
    host = urlparse(url).netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host or None


def is_blocked(domain: str, blocklist: list[str]) -> bool:
    return any(domain == b or domain.endswith("." + b) for b in blocklist)


def discover_domains(query: str, page: int, per_query: int, blocklist: list[str]) -> list[str]:
    domains: list[str] = []
    try:
        results = DDGS().text(query, max_results=per_query, page=page, region="wt-wt")
    except Exception as exc:  # rate limit / network: back off and skip this query
        print(f"[search] failed for {query!r}: {exc}")
        time.sleep(30)
        return domains
    for r in results or []:
        d = base_domain(r.get("href", ""))
        if d and not is_blocked(d, blocklist) and d not in domains:
            domains.append(d)
    return domains


def pick_logo_candidates(html: str, page_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    cands: list[tuple[int, str]] = []

    for link in soup.find_all("link", rel=True):
        rels = " ".join(link.get("rel", [])).lower()
        href = link.get("href")
        if not href:
            continue
        typ = (link.get("type") or "").lower()
        if "apple-touch-icon" in rels:
            cands.append((0, urljoin(page_url, href)))
        elif "icon" in rels and ("svg" in typ or href.lower().endswith(".svg")):
            cands.append((1, urljoin(page_url, href)))

    for meta in soup.find_all("meta"):
        key = (meta.get("property") or meta.get("name") or "").lower()
        if key in ("og:image", "twitter:image") and meta.get("content"):
            cands.append((2, urljoin(page_url, meta["content"])))

    for img in soup.find_all("img"):
        blob = " ".join([*img.get("class", []), img.get("id", ""),
                         img.get("alt", ""), img.get("src", "")]).lower()
        if "logo" in blob and img.get("src") and not img["src"].startswith("data:"):
            cands.append((3, urljoin(page_url, img["src"])))

    for link in soup.find_all("link", rel=True):
        rels = " ".join(link.get("rel", [])).lower()
        if "icon" in rels and link.get("href"):
            cands.append((4, urljoin(page_url, link["href"])))

    cands.sort(key=lambda t: t[0])
    seen, ordered = set(), []
    for _, url in cands:
        if url not in seen:
            seen.add(url)
            ordered.append(url)
    return ordered


def fetch_image(session: requests.Session, url: str) -> tuple[bytes, str] | None:
    try:
        r = session.get(url, timeout=12, stream=True)
        r.raise_for_status()
        ctype = r.headers.get("Content-Type", "").split(";")[0].strip().lower()
        data = b""
        for chunk in r.iter_content(65536):
            data += chunk
            if len(data) > MAX_IMAGE_BYTES:
                return None
    except requests.RequestException:
        return None
    ext = IMG_EXTS.get(ctype)
    if ext is None:
        # Fall back to the URL extension when the server sends a generic type
        guess = Path(urlparse(url).path).suffix.lower().lstrip(".")
        if guess in {"png", "jpg", "jpeg", "webp", "svg", "gif", "ico"}:
            ext = "jpg" if guess == "jpeg" else guess
        else:
            return None
    if ext != "svg":
        try:
            with Image.open(io.BytesIO(data)) as im:
                if min(im.size) < MIN_RASTER_SIDE:
                    return None
        except Exception:
            return None
    return data, ext


def extract_logo(session: requests.Session, domain: str, out_dir: Path) -> dict:
    record = {"domain": domain, "ok": False, "logo_file": None,
              "logo_url": None, "reason": None, "ts": int(time.time())}
    page = None
    for scheme in ("https://", "http://"):
        try:
            r = session.get(f"{scheme}{domain}/", timeout=12, allow_redirects=True)
            if r.status_code == 200 and "text/html" in r.headers.get("Content-Type", ""):
                page = (r.text, r.url)
                break
        except requests.RequestException:
            continue
    if page is None:
        record["reason"] = "no_homepage"
        return record

    html, final_url = page
    for cand in pick_logo_candidates(html, final_url)[:6]:
        img = fetch_image(session, cand)
        if img is None:
            continue
        data, ext = img
        digest = hashlib.sha1(data).hexdigest()[:10]
        name = f"{domain}__{digest}.{ext}"
        (out_dir / "logos" / name).write_bytes(data)
        record.update(ok=True, logo_file=f"logos/{name}", logo_url=cand)
        return record
    record["reason"] = "no_logo_found"
    return record


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", type=Path, default=Path("data/seeds/queries.txt"))
    ap.add_argument("--blocklist", type=Path, default=Path("data/seeds/blocklist.txt"))
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--per-query", type=int, default=25)
    ap.add_argument("--max-pages", type=int, default=40,
                    help="result pages to walk per query (split across shards)")
    ap.add_argument("--shard", type=int, default=0, help="this runner's index")
    ap.add_argument("--shards", type=int, default=1, help="total runners")
    ap.add_argument("--max-minutes", type=float, default=300)
    ap.add_argument("--max-domains", type=int, default=5000)
    ap.add_argument("--delay", type=float, default=2.0,
                    help="seconds between site requests (be polite)")
    args = ap.parse_args()

    deadline = time.time() + args.max_minutes * 60
    (args.out / "logos").mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "manifest.jsonl"

    seen: set[str] = set()
    if manifest_path.exists():  # resume support within the same workspace
        for line in manifest_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                seen.add(json.loads(line)["domain"])

    blocklist = load_lines(args.blocklist)
    session = requests.Session()
    session.headers["User-Agent"] = UA

    processed = ok = 0
    with manifest_path.open("a", encoding="utf-8") as mf:
        for query in load_lines(args.queries):
            if time.time() > deadline or processed >= args.max_domains:
                break
            # Shard k walks pages k+1, k+1+N, k+1+2N, ... so runners never repeat a page.
            pages = range(args.shard + 1, args.max_pages + 1, args.shards)
            for page in pages:
                if time.time() > deadline or processed >= args.max_domains:
                    break
                for domain in discover_domains(query, page, args.per_query, blocklist):
                    if time.time() > deadline or processed >= args.max_domains:
                        break
                    if domain in seen:
                        continue
                    seen.add(domain)
                    rec = extract_logo(session, domain, args.out)
                    rec["query"] = query
                    rec["shard"] = args.shard
                    mf.write(json.dumps(rec) + "\n")
                    mf.flush()
                    processed += 1
                    ok += rec["ok"]
                    if processed % 25 == 0:
                        print(f"[progress] domains={processed} logos={ok}")
                    time.sleep(args.delay)
                time.sleep(3)
            time.sleep(5)  # pause between searches to avoid DDG rate limits

    print(f"[done] domains processed={processed} logos saved={ok}")


if __name__ == "__main__":
    main()
