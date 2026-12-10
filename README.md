# Logo harvester

Discovers official sites through DuckDuckGo search and saves each homepage logo.

- Run: Actions > "Harvest logos" > Run workflow (set `max_minutes`, up to ~340).
- Output: `logo-dataset-<run_id>` artifact containing `logos/` and `manifest.jsonl` (one record per domain, including failures and reasons).
- Local test: `pip install -r requirements.txt && python scripts/harvest_logos.py --max-minutes 2 --max-domains 20`
- Seeds: edit `data/seeds/queries.txt` and `data/seeds/blocklist.txt`.

Logos are trademarks of their owners; use the dataset for research only, not redistribution.
