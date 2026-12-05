
import gzip
import json
import math
import calendar
import re

from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean


# ============================================================
# SETTINGS
# ============================================================

SCRIPT_DIR = Path(__file__).resolve().parent

if SCRIPT_DIR.name.lower() == "scripts":
    ROOT_DIR = SCRIPT_DIR.parent
else:
    ROOT_DIR = SCRIPT_DIR

DATA_DIR = ROOT_DIR / "data"

MASTER_FILE = DATA_DIR / "all_bingo_activity.json.gz"

UNDER_TARGET_SECONDS = 75 * 60  # 1 hour, 15 minutes


# ============================================================
# COMMON HELPER FUNCTIONS
# ============================================================

def is_valid_time(value):
    """Check for a finite, non-negative numeric time."""

    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0
    )


def get_rank(player):
    """Convert rank to an integer when possible."""

    rank = player.get("rank")

    if isinstance(rank, bool):
        return None

    if isinstance(rank, int):
        return rank

    if isinstance(rank, str):
        try:
            return int(rank)
        except ValueError:
            return None

    if isinstance(rank, float) and math.isfinite(rank):
        if rank.is_integer():
            return int(rank)

    return None


def write_json(filename, data, compact=False):
    """Write a generated JSON file into the data folder."""

    output_path = DATA_DIR / filename

    with output_path.open("w", encoding="utf-8") as file:
        if compact:
            json.dump(
                data,
                file,
                ensure_ascii=False,
                separators=(",", ":")
            )
        else:
            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=2
            )

    size_mb = output_path.stat().st_size / (1024 * 1024)

    print(f"  Created: {filename} ({size_mb:.2f} MB)")


def get_selected_items(player, goals):
    """Return unique selected goal names for a player."""

    selected_items = set()

    for index in player.get("selectionIndexes") or []:

        if isinstance(index, bool) or not isinstance(index, int):
            continue

        if 0 <= index < len(goals):
            item = goals[index]

            if isinstance(item, str) and item.strip():
                selected_items.add(item.strip())

    return selected_items


def format_duration(seconds):
    """Convert seconds into H:MM:SS."""

    total_seconds = round(seconds)

    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60

    return f"{hours}:{minutes:02d}:{seconds:02d}"


def is_blank_row_col(value):
    return (
        value is None
        or (
            isinstance(value, str)
            and value.strip() in ("", "---")
        )
    )


def is_v7_or_later(version):
    """Include beta versions whose base version is V7 or later."""

    if version is None:
        return False

    match = re.search(r"\d+", str(version))

    return bool(match and int(match.group()) >= 7)


# ============================================================
# 1. MONTHLY RACE COUNTS
# Output: monthly_race_counts.json
# ============================================================

def generate_monthly_counts(races):

    monthly_counts = Counter()

    for race in races:

        race_date = datetime.fromisoformat(
            race["date"].replace("Z", "+00:00")
        )

        monthly_counts[
            (race_date.year, race_date.month)
        ] += 1

    years = sorted(
        {year for year, month in monthly_counts},
        reverse=True
    )

    output = {
        "totalRaces": len(races),
        "source": MASTER_FILE.name,
        "years": {
            str(year): [
                {
                    "month": calendar.month_name[month],
                    "count": monthly_counts[(year, month)]
                }
                for month in range(1, 13)
            ]
            for year in years
        }
    }

    write_json("monthly_race_counts.json", output)

    return output


# ============================================================
# 2. HEAD-TO-HEAD DATA
# Output: head_to_head.json
# ============================================================

def generate_head_to_head(races):

    compact_races = []
    unique_players = set()
    player_result_count = 0

    for race in races:

        compact_players = []

        for player in race.get("players", []):

            username = player.get("username")

            if username is None or not str(username).strip():
                continue

            username = str(username)

            unique_players.add(username)
            player_result_count += 1

            compact_players.append({
                "username": username,
                "rank": player.get("rank"),
                "time": player.get("time"),
                "timeSeconds": player.get("timeSeconds"),
                "rowCol": player.get("rowCol")
            })

        compact_races.append({
            "raceId": race.get("raceId"),
            "date": race.get("date"),
            "type": race.get("type"),
            "version": race.get("version"),
            "raceUrl": race.get("raceUrl"),
            "players": compact_players
        })

    player_list = sorted(unique_players, key=str.casefold)

    output = {
        "schemaVersion": 1,
        "source": MASTER_FILE.name,
        "raceCount": len(compact_races),
        "playerResultCount": player_result_count,
        "uniquePlayerCount": len(player_list),
        "players": player_list,
        "races": compact_races
    }

    write_json("head_to_head.json", output, compact=True)

    return output


# ============================================================
# 3. OVERALL ITEM STATISTICS
# Output: overall_item_stats.json
# ============================================================

def generate_overall_item_stats(races):

    groups = defaultdict(dict)
    race_counts = defaultdict(int)
    board_counts = defaultdict(int)

    completed_player_result_count = 0

    for race in races:

        bingo_type = race.get("type")
        version = race.get("version")

        if not bingo_type or version is None:
            continue

        race_date = str(race.get("date") or "")[:10]
        group_key = (bingo_type, str(version), race_date)

        groups[group_key]
        race_counts[group_key] += 1

        goals = race.get("goals") or []

        if not goals:
            continue

        board_counts[group_key] += 1

        board_items = {
            goal.strip()
            for goal in goals
            if isinstance(goal, str) and goal.strip()
        }

        for item in board_items:

            if item not in groups[group_key]:

                groups[group_key][item] = {
                    "appearances": 0,
                    "used": 0,
                    "wins": 0,
                    "top3Finishes": 0,
                    "totalTimeSeconds": 0,
                    "times": [],
                    "underTarget": 0
                }

            groups[group_key][item]["appearances"] += 1

        for player in race.get("players", []):

            if not is_valid_time(player.get("timeSeconds")):
                continue

            completed_player_result_count += 1

            time_seconds = player["timeSeconds"]
            rank = get_rank(player)
            selected_items = get_selected_items(player, goals)

            for item in selected_items:

                if item not in groups[group_key]:
                    continue

                stats = groups[group_key][item]
                stats["used"] += 1

                if rank == 1:
                    stats["wins"] += 1

                if rank is not None and 1 <= rank <= 3:
                    stats["top3Finishes"] += 1

                stats["totalTimeSeconds"] += time_seconds
                stats["times"].append(time_seconds)

                if (
                    bingo_type == "normal"
                    and time_seconds < UNDER_TARGET_SECONDS
                ):
                    stats["underTarget"] += 1

    item_names = sorted(
        {
            item
            for item_stats in groups.values()
            for item in item_stats
        },
        key=str.casefold
    )

    item_indexes = {
        item: index
        for index, item in enumerate(item_names)
    }

    output_groups = []

    for (bingo_type, version, race_date), item_stats in sorted(
        groups.items(),
        key=lambda entry: (
            entry[0][0],
            entry[0][1],
            entry[0][2]
        )
    ):

        item_rows = []

        for item in sorted(item_stats, key=str.casefold):

            stats = item_stats[item]

            item_rows.append([
                item_indexes[item],
                stats["appearances"],
                stats["used"],
                stats["wins"],
                stats["top3Finishes"],
                stats["totalTimeSeconds"],
                stats["underTarget"],
                sorted(stats["times"])
            ])

        output_groups.append([
            bingo_type,
            version,
            race_date,
            race_counts[(bingo_type, version, race_date)],
            board_counts[(bingo_type, version, race_date)],
            item_rows
        ])

    output = {
        "schemaVersion": 2,
        "underTargetSeconds": UNDER_TARGET_SECONDS,
        "raceTypes": sorted({
            group[0] for group in output_groups
        }),
        "versions": sorted({
            str(group[1]) for group in output_groups
        }),
        "itemNames": item_names,
        "raceCount": len(races),
        "completedPlayerResultCount": completed_player_result_count,
        "groups": output_groups
    }

    write_json("overall_item_stats.json", output, compact=True)

    return output


# ============================================================
# 4. OVERALL PLAYER STATISTICS
# Output: overall_player_stats.json
# ============================================================

def generate_overall_player_stats(races):

    stats = defaultdict(lambda: {
        "player": "",
        "bingosEntered": 0,
        "completions": 0,
        "forfeits": 0,
        "wins": 0,
        "top3Finishes": 0,
        "totalTimeSeconds": 0
    })

    processed_results = 0

    for race in races:

        for result in race.get("players", []):

            username = result.get("username")

            if not isinstance(username, str) or not username.strip():
                continue

            player = stats[username]

            player["player"] = username
            player["bingosEntered"] += 1
            processed_results += 1

            if is_valid_time(result.get("timeSeconds")):

                player["completions"] += 1
                player["totalTimeSeconds"] += result["timeSeconds"]

                rank = result.get("rank")

                if isinstance(rank, int) and not isinstance(rank, bool):

                    if rank == 1:
                        player["wins"] += 1

                    if 1 <= rank <= 3:
                        player["top3Finishes"] += 1

            else:
                player["forfeits"] += 1

    output_players = []

    for player in stats.values():

        entered = player["bingosEntered"]

        player["completionPercent"] = round(
            player["completions"] / entered * 100, 2
        )

        player["winPercent"] = round(
            player["wins"] / entered * 100, 2
        )

        output_players.append(player)

    output_players.sort(
        key=lambda item: item["player"].casefold()
    )

    output = {
        "schemaVersion": 1,
        "source": MASTER_FILE.name,
        "raceCount": len(races),
        "playerResultCount": processed_results,
        "playerCount": len(output_players),
        "players": output_players
    }

    write_json("overall_player_stats.json", output)

    return output


# ============================================================
# 5. OVERALL STATISTICS
# Output: overall_stats.json
# ============================================================

def generate_overall_stats(races):

    all_players = [
        player
        for race in races
        for player in race.get("players", [])
    ]

    total_races = len(races)
    total_player_results = len(all_players)

    completions = [
        player for player in all_players
        if is_valid_time(player.get("timeSeconds"))
    ]

    forfeits = [
        player for player in all_players
        if player.get("timeSeconds") is None
    ]

    completion_count = len(completions)
    forfeit_count = len(forfeits)

    completion_rate = (
        completion_count / total_player_results
        if total_player_results else 0
    )

    average_entrants = (
        total_player_results / total_races
        if total_races else 0
    )

    total_time_seconds = sum(
        player["timeSeconds"]
        for player in completions
    )

    unique_usernames = {
        player["username"].strip().casefold()
        for player in all_players
        if isinstance(player.get("username"), str)
        and player["username"].strip()
    }

    unique_player_count = len(unique_usernames)

    largest_race = max(
        races,
        key=lambda race: len(race.get("players", [])),
        default=None
    )

    most_entrants = (
        len(largest_race.get("players", []))
        if largest_race else 0
    )

    largest_race_details = None

    if largest_race:
        largest_race_details = {
            "raceId": largest_race.get("raceId"),
            "seed": largest_race.get("seed"),
            "type": largest_race.get("type"),
            "date": largest_race.get("date"),
            "raceUrl": largest_race.get("raceUrl")
        }

    normal_races = [
        race for race in races
        if race.get("type") == "normal"
    ]

    normal_finishes = [
        player["timeSeconds"]
        for race in normal_races
        for player in race.get("players", [])
        if is_valid_time(player.get("timeSeconds"))
    ]

    normal_winners = [
        player["timeSeconds"]
        for race in normal_races
        for player in race.get("players", [])
        if player.get("rank") == 1
        and is_valid_time(player.get("timeSeconds"))
    ]

    average_normal_finish = (
        mean(normal_finishes) if normal_finishes else 0
    )

    average_normal_winner = (
        mean(normal_winners) if normal_winners else 0
    )

    normal_bingo_blanks = [
        player
        for race in normal_races
        for player in race.get("players", [])
        if is_valid_time(player.get("timeSeconds"))
        and is_blank_row_col(player.get("rowCol"))
    ]

    normal_bingo_blanks_v7_plus = [
        player
        for race in normal_races
        if is_v7_or_later(race.get("version"))
        for player in race.get("players", [])
        if is_valid_time(player.get("timeSeconds"))
        and is_blank_row_col(player.get("rowCol"))
    ]

    race_type_counts = Counter(
        race.get("type") for race in races
    )

    race_types = [
        {
            "type": race_type,
            "count": count
        }
        for race_type, count in sorted(
            race_type_counts.items(),
            key=lambda item: (-item[1], str(item[0]))
        )
    ]

    race_version_counts = Counter(
        str(race.get("version") or "Unknown")
        for race in races
    )

    race_versions = [
        {
            "version": version,
            "count": count
        }
        for version, count in sorted(
            race_version_counts.items(),
            key=lambda item: (-item[1], item[0])
        )
    ]

    output = {
        "source": MASTER_FILE.name,
        "totalRaces": total_races,
        "totalPlayerResults": total_player_results,
        "uniquePlayers": unique_player_count,
        "averageEntrantsPerRace": average_entrants,
        "mostEntrantsInRace": most_entrants,
        "mostEntrantsRace": largest_race_details,
        "completions": completion_count,
        "forfeits": forfeit_count,
        "completionRate": completion_rate,
        "totalTimeSeconds": total_time_seconds,
        "normalRaceCount": len(normal_races),
        "normalFinishCount": len(normal_finishes),
        "averageNormalFinishSeconds": average_normal_finish,
        "averageNormalFinishTime": (
            format_duration(average_normal_finish)
            if normal_finishes else "N/A"
        ),
        "normalWinnerCount": len(normal_winners),
        "averageNormalWinnerSeconds": average_normal_winner,
        "averageNormalWinnerTime": (
            format_duration(average_normal_winner)
            if normal_winners else "N/A"
        ),
        "normalBingoBlanks": len(normal_bingo_blanks),
        "normalBingoBlanksV7Plus": len(normal_bingo_blanks_v7_plus),
        "raceTypes": race_types,
        "raceVersions": race_versions
    }

    write_json("overall_stats.json", output)

    return output


# ============================================================
# 6. PLAYER PROFILE DATA
# Output: player_profile_stats.json
# ============================================================

def generate_player_profile_stats(races):

    compact_races = []
    player_result_count = 0

    for race in races:

        goals = race.get("goals") or []
        players = []

        for result in race.get("players") or []:

            indexes = result.get("selectionIndexes") or []

            selected_items = [
                goals[index]
                for index in indexes
                if (
                    isinstance(index, int)
                    and not isinstance(index, bool)
                    and 0 <= index < len(goals)
                )
            ]

            seconds = result.get("timeSeconds")

            if not is_valid_time(seconds):
                seconds = None

            players.append({
                "username": result.get("username"),
                "rank": result.get("rank"),
                "time": result.get("time"),
                "timeSeconds": seconds,
                "rowCol": result.get("rowCol"),
                "selectedItems": selected_items
            })

            player_result_count += 1

        compact_races.append({
            "raceId": race.get("raceId"),
            "date": race.get("date"),
            "version": str(race.get("version") or ""),
            "type": str(race.get("type") or ""),
            "raceUrl": race.get("raceUrl"),
            "players": players
        })

    output = {
        "schemaVersion": 1,
        "sourceFile": MASTER_FILE.name,
        "raceCount": len(compact_races),
        "playerResultCount": player_result_count,
        "races": compact_races
    }

    write_json("player_profile_stats.json", output, compact=True)

    return output


# ============================================================
# 7. PLAYER RACE DATA
# Output: player_race_data.json
# ============================================================

def generate_player_race_data(races):

    compact_races = []
    player_result_count = 0
    valid_timed_result_count = 0

    all_types = set()
    all_versions = set()

    for race in races:

        race_type = str(race.get("type") or "")
        version = str(race.get("version") or "")

        all_types.add(race_type)
        all_versions.add(version)

        compact_players = []

        for player in race.get("players") or []:

            time_seconds = player.get("timeSeconds")

            if not is_valid_time(time_seconds):
                time_seconds = None
            else:
                valid_timed_result_count += 1

            compact_players.append({
                "username": player.get("username"),
                "rank": player.get("rank"),
                "timeSeconds": time_seconds,
                "rowCol": player.get("rowCol")
            })

            player_result_count += 1

        compact_races.append({
            "raceId": race.get("raceId"),
            "version": version,
            "type": race_type,
            "players": compact_players
        })

    output = {
        "schemaVersion": 1,
        "sourceFile": MASTER_FILE.name,
        "raceCount": len(compact_races),
        "playerResultCount": player_result_count,
        "validTimedResultCount": valid_timed_result_count,
        "types": sorted(all_types),
        "versions": sorted(all_versions),
        "races": compact_races
    }

    write_json("player_race_data.json", output)

    return output


# ============================================================
# 8. PLAYER RACE DATE INDEX
# Output: player_race_dates.json
# ============================================================

def generate_player_race_dates(races):

    race_dates = {}

    for race in races:

        race_id = race.get("raceId")
        race_date = race.get("date")

        if race_id is None:
            raise ValueError(
                "A race is missing its raceId. "
                "Cannot generate player_race_dates.json."
            )

        if not isinstance(race_date, str) or not race_date.strip():
            raise ValueError(
                f"Race {race_id} is missing a valid date. "
                "Cannot generate player_race_dates.json."
            )

        race_dates[str(race_id)] = race_date

    if len(race_dates) != len(races):
        raise ValueError(
            "Duplicate race IDs found while generating "
            "player_race_dates.json."
        )

    write_json("player_race_dates.json", race_dates, compact=True)

    return race_dates


# ============================================================
# MAIN
# ============================================================

def main():

    print()
    print("==============================================")
    print("       GENERATE WEBSITE DATA FROM MASTER")
    print("==============================================")

    if not MASTER_FILE.exists():
        raise FileNotFoundError(
            f"\nCould not find master archive:\n{MASTER_FILE}"
        )

    print(f"\nReading master archive: {MASTER_FILE.name}")

    with gzip.open(MASTER_FILE, "rt", encoding="utf-8") as file:
        source_data = json.load(file)

    if not isinstance(source_data, dict):
        raise ValueError("Master archive must contain a JSON object.")

    races = source_data.get("races")

    if not isinstance(races, list):
        raise ValueError(
            'Master archive must contain a "races" list.'
        )

    print(f"Races found: {len(races):,}")

    player_result_count = sum(
        len(race.get("players") or [])
        for race in races
    )

    print(f"Player results found: {player_result_count:,}")

    metadata_count = source_data.get("raceCount")

    if metadata_count is not None and metadata_count != len(races):
        print(
            "\nWARNING: Master metadata raceCount "
            f"({metadata_count:,}) does not match the "
            f"actual race count ({len(races):,})."
        )

    print("\nGenerating website JSON files...\n")

    generate_monthly_counts(races)
    generate_head_to_head(races)
    generate_overall_item_stats(races)
    generate_overall_player_stats(races)
    generate_overall_stats(races)
    generate_player_profile_stats(races)
    generate_player_race_data(races)
    generate_player_race_dates(races)

    print()
    print("==============================================")
    print("             GENERATION COMPLETE")
    print("==============================================")
    print(f"Races processed:        {len(races):,}")
    print(f"Player results:         {player_result_count:,}")
    print("JSON files generated:   8")
    print(f"Output folder:          {DATA_DIR}")
    print("==============================================")


if __name__ == "__main__":
    main()
