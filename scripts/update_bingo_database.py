#!/usr/bin/env python3
"""
Incrementally update the OoT Bingo race database.

This is a single-file updater. It contains the racetime.gg race-list/detail
retrieval, conversion logic, and Bingo board lookup logic previously kept in
racetime_oot_full.py and GetBingoBoards.py. Those two scripts are not needed.

The updater scans newest-first race listings until it reaches an ID already
in the database, fetches unseen race details, converts Bingo races, retrieves
supported boards, then atomically replaces the gzip database only after
validation succeeds.
"""

import gzip
import json
import math
import os
import re
import tempfile
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

import requests

# ---------------------------------------------------------------------------
# SETTINGS
# ---------------------------------------------------------------------------

BASE_URL = "https://racetime.gg"
CATEGORY = "oot"
PER_PAGE = 100
REQUEST_DELAY = 0.4
MAX_RETRIES = 4
REQUEST_TIMEOUT = 45

BOARD_API_URL = "https://scaramangado.de/oot-bingo-api/"
BOARD_SEEDS_PER_REQUEST = 200
BOARD_REQUEST_DELAY = 0.25
BOARD_TIMEOUT = 60
BOARD_MAX_RETRIES = 4
SUPPORTED_BOARD_MODES = {"normal", "short", "blackout"}

# Run from the repository root. Override with BINGO_DATABASE_PATH if needed.
DATABASE_PATH = Path(os.getenv("BINGO_DATABASE_PATH", "data/all_bingo_activity.json.gz"))

def get_json(session, url, params=None):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = session.get(
                url,
                params=params,
                timeout=45
            )
            response.raise_for_status()
            return response.json()

        except (requests.RequestException, ValueError) as error:
            print(
                f"  Request failed "
                f"({attempt}/{MAX_RETRIES}): {error}"
            )

            if attempt < MAX_RETRIES:
                wait_time = 2 ** attempt
                print(f"  Retrying in {wait_time} seconds...")
                time.sleep(wait_time)

    return None


def extract_race_list(response_data):
    if isinstance(response_data, list):
        return response_data

    if isinstance(response_data, dict):
        if "races" in response_data:
            return response_data["races"]

        if "results" in response_data:
            return response_data["results"]

    raise ValueError(
        "Unexpected race-list API response structure."
    )


def parse_bingo_url(url):
    if not url:
        return None, None, None

    try:
        params = parse_qs(urlparse(url).query)

        version = params.get("version", [None])[0]
        seed = params.get("seed", [None])[0]
        mode = params.get("mode", [None])[0]

        if seed is not None:
            try:
                seed = int(seed)
            except ValueError:
                pass

        return version, seed, mode

    except Exception:
        return None, None, None


def parse_racetime_duration(duration):
    if not duration:
        return "forfeit", None

    pattern = (
        r"P(?:(\d+)D)?"
        r"T(?:(\d+)H)?"
        r"(?:(\d+)M)?"
        r"(?:(\d+(?:\.\d+)?)S)?"
    )

    match = re.fullmatch(pattern, duration)

    if not match:
        print(f"  WARNING: Could not parse duration: {duration}")
        return "forfeit", None

    days = int(match.group(1) or 0)
    hours = int(match.group(2) or 0)
    minutes = int(match.group(3) or 0)
    seconds = float(match.group(4) or 0)

    total_seconds = int(
        days * 86400 + hours * 3600 + minutes * 60 + seconds
    )

    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    if hours > 0:
        display_time = f"{hours}:{minutes:02d}:{seconds:02d}"
    else:
        display_time = f"{minutes}:{seconds:02d}"

    return display_time, total_seconds


def parse_race_date(race):
    timestamp = (
        race.get("ended_at")
        or race.get("started_at")
        or race.get("opened_at")
    )

    if not timestamp:
        return None, None

    try:
        dt = datetime.fromisoformat(
            timestamp.replace("Z", "+00:00")
        )
        dt = dt.astimezone(timezone.utc)

        date = dt.strftime("%Y-%m-%dT%H:%M")

        date_original = (
            f"{dt.month}/{dt.day}/{dt.year} "
            f"{dt.hour:02d}:{dt.minute:02d}"
        )

        return date, date_original

    except ValueError:
        print(f"  WARNING: Could not parse date: {timestamp}")
        return None, timestamp


def is_bingo_race(goal_name):
    return "bing" in (goal_name or "").lower()


def determine_race_type(goal_name, mode):
    goal_lower = (goal_name or "").lower()

    if "shorter" in goal_lower or "shortest" in goal_lower:
        return "shortest"

    if mode:
        return mode

    return "UNKNOWN"


def convert_entrant(entrant):
    user = entrant.get("user") or {}

    time_display, time_seconds = parse_racetime_duration(
        entrant.get("finish_time")
    )

    return {
        "rank": entrant.get("place"),
        "username": user.get("name"),
        "time": time_display,
        "timeSeconds": time_seconds,
        "skill": None,
        "rowCol": "---",
        "selection": None,
        "selectionIndexes": [],
        "comment": entrant.get("comment"),
        "completedGoals": []
    }


def convert_race(race):
    goal = race.get("goal") or {}
    goal_name = goal.get("name")

    bingo_url = race.get("info") or race.get("info_user") or None

    version, seed, mode = parse_bingo_url(bingo_url)

    race_type = determine_race_type(goal_name, mode)
    date, date_original = parse_race_date(race)

    entrants = race.get("entrants") or []

    players = [
        convert_entrant(entrant)
        for entrant in entrants
    ]

    race_url = None

    if race.get("url"):
        race_url = urljoin(BASE_URL, race["url"])

    return {
        "raceId": race.get("slug"),
        "seed": seed,
        "version": version,
        "type": race_type,
        "date": date,
        "dateOriginal": date_original,
        "raceUrl": race_url,
        "bingoUrl": bingo_url,
        "goalUrl": bingo_url,
        "boardRows": None,
        "boardColumns": None,
        "goals": None,
        "goalName": goal_name,
        "recorded": race.get("recorded"),
        "players": players
    }

def normalize_seed(seed):
    if seed is None:
        return None
    if isinstance(seed, float) and seed.is_integer():
        seed = int(seed)
    return str(seed).strip()


def normalize_version(version):
    version = str(version).strip()
    return version if version.startswith("v") else "v" + version


def chunk_list(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def needs_board(race):
    return (
        race.get("boardRows") is None
        or race.get("boardColumns") is None
        or race.get("goals") is None
    )


def infer_dimensions(race, goal_count):
    rows = race.get("boardRows")
    columns = race.get("boardColumns")
    if rows is not None and columns is not None:
        return rows, columns
    if rows is not None and rows > 0 and goal_count % rows == 0:
        return rows, goal_count // rows
    if columns is not None and columns > 0 and goal_count % columns == 0:
        return goal_count // columns, columns
    root = math.isqrt(goal_count)
    if root * root == goal_count:
        return root, root
    return None, None


def fetch_boards(session, version, mode, seeds):
    params = {
        "version": normalize_version(version),
        "seeds": ",".join(seeds),
        "mode": str(mode),
    }
    last_error = None
    for attempt in range(1, BOARD_MAX_RETRIES + 1):
        try:
            response = session.get(BOARD_API_URL, params=params, timeout=BOARD_TIMEOUT)
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict) or "boards" not in result:
                raise ValueError("API response did not contain a 'boards' field.")
            boards_by_seed = {}
            for board in result["boards"]:
                seed = normalize_seed(board.get("seed"))
                if seed is not None:
                    boards_by_seed[seed] = board
            return boards_by_seed
        except (requests.RequestException, ValueError) as error:
            last_error = error
            print(f"    Board request failed ({attempt}/{BOARD_MAX_RETRIES}): {error}")
            if attempt < BOARD_MAX_RETRIES:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"Board API request failed after {BOARD_MAX_RETRIES} attempts: {last_error}")


def apply_boards_to_races(races, session=None):
    """
    Fill missing board fields in the supplied race dictionaries.

    Only normal, short, and blackout modes are sent to the existing board API.
    Returns a summary; it never removes or replaces existing non-null board data.
    """
    own_session = session is None
    if own_session:
        session = requests.Session()

    groups = defaultdict(list)
    missing_seed_count = 0
    skipped_mode_count = 0

    for race in races:
        mode = str(race.get("type", "")).lower()
        if mode not in SUPPORTED_BOARD_MODES:
            if needs_board(race):
                skipped_mode_count += 1
            continue
        if not needs_board(race):
            continue
        seed = normalize_seed(race.get("seed"))
        version = race.get("version")
        if seed is None or version in (None, "", "None"):
            missing_seed_count += 1
            continue
        groups[(str(version), mode)].append(race)

    boards_by_key = {}
    request_count = 0
    requested_seed_count = 0

    try:
        for (version, mode), group_races in groups.items():
            seeds = list(dict.fromkeys(
                normalize_seed(race.get("seed")) for race in group_races
            ))
            for batch in chunk_list(seeds, BOARD_SEEDS_PER_REQUEST):
                request_count += 1
                requested_seed_count += len(batch)
                try:
                    result = fetch_boards(session, version, mode, batch)
                except Exception as error:
                    print(f"  Board batch failed for {version}/{mode}: {error}")
                    continue
                for seed, board in result.items():
                    boards_by_key[(version, mode, seed)] = board
                time.sleep(BOARD_REQUEST_DELAY)

        updated = 0
        still_missing = 0
        missing_dimensions = 0

        for race in races:
            if not needs_board(race):
                continue
            mode = str(race.get("type", "")).lower()
            seed = normalize_seed(race.get("seed"))
            version = str(race.get("version"))
            if mode not in SUPPORTED_BOARD_MODES or seed is None:
                still_missing += 1
                continue
            board = boards_by_key.get((version, mode, seed))
            if board is None:
                still_missing += 1
                continue
            goals = board.get("goals")
            if not isinstance(goals, list) or not goals:
                still_missing += 1
                continue
            if race.get("goals") is None:
                race["goals"] = goals
            rows, columns = infer_dimensions(race, len(goals))
            if race.get("boardRows") is None and rows is not None:
                race["boardRows"] = rows
            if race.get("boardColumns") is None and columns is not None:
                race["boardColumns"] = columns
            if race.get("boardRows") is None or race.get("boardColumns") is None:
                missing_dimensions += 1
            updated += 1

        return {
            "requests": request_count,
            "seedsRequested": requested_seed_count,
            "boardsReceived": len(boards_by_key),
            "racesUpdated": updated,
            "racesStillMissing": still_missing,
            "racesMissingDimensions": missing_dimensions,
            "racesMissingSeedOrVersion": missing_seed_count,
            "racesSkippedUnsupportedMode": skipped_mode_count,
        }
    finally:
        if own_session:
            session.close()

# ---------------------------------------------------------------------------
# INCREMENTAL UPDATE
# ---------------------------------------------------------------------------

def race_slug(listing):
    """Extract the race slug from the listing's URL/name fields."""
    slug = listing.get("slug")
    if slug:
        return str(slug).strip("/")

    url = listing.get("url") or listing.get("data_url")
    if url:
        parts = [part for part in urlparse(url).path.split("/") if part]
        if parts and parts[-1] == "data":
            parts.pop()
        if parts:
            return parts[-1]

    name = listing.get("name") or ""
    if "/" in name:
        return name.rsplit("/", 1)[-1].strip("/")
    return name.strip("/")


def load_database(path):
    """Load and validate the existing gzip database without modifying it."""
    if not path.exists():
        raise FileNotFoundError(
            f"Database not found: {path}. Refusing to create a new database."
        )

    with gzip.open(path, "rt", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict) or not isinstance(data.get("races"), list):
        raise ValueError("Database must be a JSON object containing a 'races' list.")

    races = data["races"]
    if not all(isinstance(race, dict) and race.get("raceId") is not None for race in races):
        raise ValueError("Database contains a race without a raceId.")

    stored_count = data.get("raceCount")
    if stored_count is not None and stored_count != len(races):
        raise ValueError(
            f"Database raceCount ({stored_count}) does not match actual race list ({len(races)})."
        )

    ids = [str(race["raceId"]) for race in races]
    if len(ids) != len(set(ids)):
        raise ValueError("Existing database contains duplicate race IDs.")

    return data, set(ids)


def retrieve_new_listings(session, known_ids):
    """Read newest-first listing pages until the first already-known race."""
    list_url = f"{BASE_URL}/{CATEGORY}/races/data"
    new_listings = []
    seen_slugs = set()
    page = 1

    while True:
        print(f"\nFetching racetime listing page {page}...")
        params = {"page": page, "per_page": PER_PAGE, "show_entrants": "true"}
        page_data = get_json(session, list_url, params=params)
        if page_data is None:
            raise RuntimeError(
                f"Could not retrieve listing page {page}; database was not changed."
            )

        page_races = extract_race_list(page_data)
        print(f"  Listings returned: {len(page_races)}")
        if not page_races:
            break

        found_existing = False
        for listing in page_races:
            slug = race_slug(listing)
            if not slug or slug in seen_slugs:
                continue
            seen_slugs.add(slug)

            if slug in known_ids:
                print(f"  Reached existing race {slug}; stopping older-page scan.")
                found_existing = True
                break

            listing = dict(listing)
            listing["slug"] = slug
            new_listings.append(listing)

        if found_existing or len(page_races) < PER_PAGE:
            break

        page += 1
        time.sleep(REQUEST_DELAY)

    print(f"New race listings identified: {len(new_listings)}")
    return new_listings


def fetch_new_race_details(session, listings):
    """Fetch every unseen race; any detail failure aborts before database write."""
    details = []
    failures = []

    for index, listing in enumerate(listings, start=1):
        slug = listing["slug"]
        race_name = listing.get("name") or slug
        detail_url = listing.get("data_url")
        if detail_url:
            detail_url = urljoin(BASE_URL, detail_url)
        else:
            detail_url = f"{BASE_URL}/{CATEGORY}/{slug}/data"

        print(f"\n[{index}/{len(listings)}] Fetching {race_name} ({slug})")
        detail = get_json(session, detail_url)
        if not isinstance(detail, dict):
            failures.append(slug)
            continue

        detail = dict(detail)
        detail["slug"] = slug
        details.append(detail)
        goal_name = (detail.get("goal") or {}).get("name")
        print(
            f"  Goal: {goal_name!r} | "
            f"{'BINGO' if is_bingo_race(goal_name) else 'not Bingo'} | "
            f"Entrants: {len(detail.get('entrants') or [])}"
        )
        time.sleep(REQUEST_DELAY)

    if failures:
        raise RuntimeError(
            f"Failed to retrieve {len(failures)} race detail(s): "
            f"{', '.join(failures[:20])}. Database was not changed; rerun to retry."
        )
    return details


def normalize_database_before_save(data):
    races = data["races"]
    ids = [str(race.get("raceId")) for race in races]
    if len(ids) != len(set(ids)):
        raise ValueError("Refusing to save: duplicate race IDs detected.")
    if not all(isinstance(race, dict) and race.get("raceId") is not None for race in races):
        raise ValueError("Refusing to save: one or more races have no raceId.")
    data["raceCount"] = len(races)


def atomic_write_gzip(data, path):
    """Write, reopen, validate, and atomically replace the database."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    os.close(fd)
    temp_path = Path(temp_name)

    try:
        with gzip.open(temp_path, "wt", encoding="utf-8", compresslevel=9) as file:
            json.dump(data, file, ensure_ascii=False, separators=(",", ":"))

        with gzip.open(temp_path, "rt", encoding="utf-8") as file:
            check = json.load(file)
        normalize_database_before_save(check)
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def main():
    print("=" * 70)
    print("OoT BINGO DATABASE INCREMENTAL UPDATE")
    print("=" * 70)
    print(f"Database: {DATABASE_PATH}")

    data, known_ids = load_database(DATABASE_PATH)
    original_race_count = len(data["races"])
    # Preserve the database's stored count, including any pre-existing discrepancy.
    original_player_count = data.get("playerResultCount")
    if not isinstance(original_player_count, int):
        original_player_count = sum(len(race.get("players") or []) for race in data["races"])

    print(f"Existing races: {original_race_count}")
    print(f"Existing player results (stored): {original_player_count}")

    with requests.Session() as session:
        session.headers.update({
            "User-Agent": "OoTBingoStats incremental database updater"
        })

        listings = retrieve_new_listings(session, known_ids)
        details = fetch_new_race_details(session, listings)

        new_bingo_races = []
        excluded_count = 0
        conversion_failures = []

        for detail in details:
            goal_name = (detail.get("goal") or {}).get("name")
            if not is_bingo_race(goal_name):
                excluded_count += 1
                continue
            try:
                converted = convert_race(detail)
                if converted.get("raceId") is None:
                    raise ValueError("Converted race has no raceId")
                new_bingo_races.append(converted)
            except Exception as error:
                conversion_failures.append(f"{detail.get('slug')}: {error}")

        if conversion_failures:
            raise RuntimeError(
                "One or more Bingo races could not be converted; database was not changed:\n"
                + "\n".join(conversion_failures[:20])
            )

        new_unique = []
        new_ids = set(known_ids)
        for race in new_bingo_races:
            race_id = str(race["raceId"])
            if race_id not in new_ids:
                new_ids.add(race_id)
                new_unique.append(race)

        print(f"\nNew Bingo races to add: {len(new_unique)}")
        print(f"Non-Bingo races ignored: {excluded_count}")

        if new_unique:
            board_summary = apply_boards_to_races(new_unique, session=session)
            print("\nBoard retrieval summary:")
            for key, value in board_summary.items():
                print(f"  {key}: {value}")

            # Keep the existing oldest-to-newest ordering in the database.
            new_unique.sort(key=lambda race: race.get("date") or "9999")
            data["races"].extend(new_unique)
        else:
            board_summary = {"racesUpdated": 0, "racesStillMissing": 0}
            print("\nNo new Bingo races found; no board requests needed.")

    if not new_unique:
        print("\nNo database changes required.")
        return

    data["playerResultCount"] = original_player_count + sum(
        len(race.get("players") or []) for race in new_unique
    )
    normalize_database_before_save(data)
    atomic_write_gzip(data, DATABASE_PATH)

    added_players = sum(len(race.get("players") or []) for race in new_unique)
    print("\n" + "=" * 70)
    print("UPDATE COMPLETE")
    print("=" * 70)
    print(f"New Bingo races added: {len(new_unique)}")
    print(f"New player results: {added_players}")
    print(f"Total races: {data['raceCount']}")
    print(f"Total player results: {data['playerResultCount']}")
    print(f"Database saved: {DATABASE_PATH}")


if __name__ == "__main__":
    main()
