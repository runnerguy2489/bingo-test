# OoT Bingo incremental database updater

This package updates `all_bingo_activity.json.gz` from the racetime.gg OoT category.

## Files

- `update_bingo_database.py` — daily incremental updater.
- `racetime_oot_full.py` — original full-scrape script, made import-safe so the updater can reuse its conversion functions. Running it directly still runs the full scrape.
- `GetBingoBoards.py` — original board retriever, refactored to expose `apply_boards_to_races()` for reuse. Running it directly still runs its standalone repair workflow.
- `.github/workflows/update-bingo-database.yml` — scheduled GitHub Actions workflow.

## Local run

Place `racetime_oot_full.py`, `GetBingoBoards.py`, and `update_bingo_database.py` in `scripts/`, and place the database at `data/all_bingo_activity.json.gz`, then run from the repository root:

```bash
python -m pip install -r requirements.txt
python scripts/update_bingo_database.py
```

The updater scans the racetime.gg listing from newest to oldest and stops when it reaches a race ID already present in the database. It then fetches details for the unseen listings and keeps only goals whose name contains `bing`, matching the existing full-scrape logic.

Board retrieval uses the existing Bingo API for `normal`, `short`, and `blackout` modes. Other modes and races without a usable seed/version are still added, but their board fields remain null.

## Safety behavior

- The input database must already exist and be valid gzip JSON.
- Existing race IDs are checked as strings, which handles both legacy numeric IDs and racetime.gg slug IDs.
- Any race-detail request or Bingo conversion failure aborts the run without changing the database. The next run can retry it.
- Board API failures do not discard a race; the race is saved with missing board fields.
- The new archive is written to a temporary file, read back and validated, then atomically replaces the original.
- Existing historical race records are not modified.
- The JSON `raceCount` is updated from the actual race list. The existing `playerResultCount` is preserved and incremented only by entrants in newly added races; this avoids changing the two-result discrepancy present in the supplied source database.

## GitHub Actions

The workflow runs daily at 11:00 UTC (6:00 AM Eastern in standard time; 7:00 AM during daylight time) and can also be started manually from the Actions tab.

The repository must contain the database at `data/all_bingo_activity.json.gz`, and the three Python scripts under `scripts/`. The workflow needs repository Actions permission to write contents. In GitHub, check **Settings → Actions → General → Workflow permissions → Read and write permissions**.

## Important pagination assumption

The incremental scan assumes the racetime.gg category listing is newest-first. That is the ordering used by the full-scrape script and the reason it is safe to stop at the first known race ID. If the API's ordering behavior changes, remove the early-stop logic and scan every listing page before filtering IDs.
