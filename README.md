# Logo research dataset

This repository includes two separate logo collection tools:

- **SVGL catalog export:** `python scripts/export_svgl.py` downloads the current catalog from `https://api.svgl.app`, saves logo and wordmark assets in `data/svgl/logos/`, and writes the catalog metadata, per-asset source URLs, and download status to `data/svgl/manifest.json`.
- **Homepage logo harvester:** Actions > "Harvest logos" > Run workflow (set `max_minutes`, up to ~340). Output: `logo-dataset-<run_id>` artifact containing `logos/` and `manifest.jsonl` (one record per domain, including failures and reasons).

Install dependencies with `pip install -r requirements.txt`. For a small local harvester test, run `python scripts/harvest_logos.py --max-minutes 2 --max-domains 20`. Seeds: edit `data/seeds/queries.txt` and `data/seeds/blocklist.txt`.

SVGL catalog and logo assets are provided by SVGL and the respective trademark/artwork owners. The SVGL export is for design research; check the applicable terms before reusing or redistributing any logo.
