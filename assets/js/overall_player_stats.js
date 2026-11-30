function canonicalPlayerName(name, aliases) {
    let current = String(name ?? "").trim();
    const aliasesByLowercase = new Map(
        Object.entries(aliases).map(([alias, dominant]) => [
            alias.trim().toLocaleLowerCase(),
            String(dominant).trim()
        ])
    );
    const seen = new Set();

    while (aliasesByLowercase.has(current.toLocaleLowerCase()) &&
           !seen.has(current.toLocaleLowerCase())) {
        const key = current.toLocaleLowerCase();
        seen.add(key);
        current = aliasesByLowercase.get(key);
    }

    return current;
}

async function loadOverallPlayerStats() {
    const container = document.getElementById("overall-player-stats");
    const pageSize = 100;

    const raceTypes = [
        { value: "all", label: "All" },
        { value: "normal", label: "Normal" },
        { value: "blackout", label: "Blackout" },
        { value: "short", label: "Short" },
        { value: "child", label: "Child" },
        { value: "double", label: "Double" },
        { value: "anti", label: "Anti Bingo" }
    ];

    const columns = [
        { key: "player", label: "Player", type: "text", defaultVisible: true },
        { key: "lastActiveDate", label: "Last Active", type: "date", defaultVisible: true },
        { key: "bingosEntered", label: "Bingos\nEntered", type: "number", defaultVisible: true },
        { key: "completions", label: "Completions", type: "number", defaultVisible: true },
        { key: "forfeits", label: "Forfeits", type: "number", defaultVisible: true },
        { key: "completionPercent", label: "% Complete", type: "number", percent: true, defaultVisible: true },
        { key: "wins", label: "Wins", type: "number", defaultVisible: true },
        { key: "winPercent", label: "Win%", type: "number", percent: true, defaultVisible: true },
        { key: "top3Finishes", label: "Top 3\nFinishes", type: "number", defaultVisible: false },
        { key: "totalTimeSeconds", label: "Total Time", type: "duration", defaultVisible: true },
        { key: "averageTimeSeconds", label: "Average Time", type: "duration", defaultVisible: false },
        { key: "bestTimeSeconds", label: "Best Time", type: "duration", defaultVisible: false },
        { key: "worstTimeSeconds", label: "Worst Time", type: "duration", defaultVisible: false },
        { key: "medianTimeSeconds", label: "Median Time", type: "duration", defaultVisible: false },
        { key: "blanks", label: "Blanks", type: "number", defaultVisible: false },
        { key: "snipes", label: "Snipes", type: "number", defaultVisible: false },
        { key: "sniped", label: "Sniped", type: "number", defaultVisible: false }
    ];

    let raceData = [];
    let players = [];
    let selectedType = "normal";
    let selectedVersions = new Set();
    let selectedStartDate = "";
    let selectedEndDate = "";
    let selectedTimePreset = "all";
    let timePresetButtons = [];
    let startDateInput = null;
    let endDateInput = null;
    let visibleColumns = new Set(
        columns.filter(column => column.defaultVisible).map(column => column.key)
    );
    let sortCriteria = [{ key: "completions", direction: "desc" }];
    let currentPage = 1;
    let currentSummaryData = { raceCount: 0, playerResultCount: 0 };

    const number = value => Number(value || 0).toLocaleString();
    const percent = value => Number(value || 0).toFixed(2) + "%";
    const isValidTime = value =>
        typeof value === "number" && Number.isFinite(value);
    const isBlankRowCol = value =>
        value === null ||
        value === undefined ||
        (typeof value === "string" && ["", "---"].includes(value.trim()));

    function getTodayISO() {
        const now = new Date();
        const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
        return local.toISOString().slice(0, 10);
    }

    const EARLIEST_BINGO_DATE = "2010-11-07";

    function normalizeType(value) {
        return String(value ?? "").trim().toLowerCase();
    }

    function getRaceDateISO(race) {
        const value = race?.date ?? race?.dateOriginal;
        if (value === null || value === undefined) return "";
        const text = String(value).trim();

        // ISO date strings are preferred and can be compared directly.
        const iso = text.slice(0, 10);
        if (iso.length === 10 &&
            iso[4] === "-" && iso[7] === "-" &&
            [...iso].every((char, index) =>
                index === 4 || index === 7 || (char >= "0" && char <= "9")
            )) {
            return iso;
        }

        // Older exports may contain dates like 11/7/2010 19:00.
        const dateParts = text.split("/");
        if (dateParts.length >= 3) {
            const month = Number(dateParts[0]);
            const day = Number(dateParts[1]);
            const year = Number(dateParts[2].slice(0, 4));
            if (year >= 1000 && month >= 1 && month <= 12 &&
                day >= 1 && day <= 31) {
                return String(year).padStart(4, "0") + "-" +
                    String(month).padStart(2, "0") + "-" +
                    String(day).padStart(2, "0");
            }
        }
        return "";
    }

    function addDaysToISO(dateISO, days) {
        const date = new Date(dateISO + "T12:00:00");
        date.setDate(date.getDate() + days);
        const year = date.getFullYear();
        const month = String(date.getMonth() + 1).padStart(2, "0");
        const day = String(date.getDate()).padStart(2, "0");
        return year + "-" + month + "-" + day;
    }

    function subtractOneYear(dateISO) {
        const [year, month, day] = dateISO.split("-").map(Number);
        const targetYear = year - 1;
        const target = new Date(targetYear, month - 1, day);
        if (target.getMonth() !== month - 1) {
            target.setDate(0);
        }
        return [
            target.getFullYear(),
            String(target.getMonth() + 1).padStart(2, "0"),
            String(target.getDate()).padStart(2, "0")
        ].join("-");
    }

    function updateTimePresetButtons() {
        timePresetButtons.forEach(button => {
            const active = button.dataset.preset === selectedTimePreset;
            button.classList.toggle("active", active);
            button.setAttribute("aria-pressed", String(active));
        });
    }

    function applyTimePreset(preset) {
        const today = getTodayISO();
        const earliest = EARLIEST_BINGO_DATE;

        selectedTimePreset = preset;
        selectedEndDate = today;

        switch (preset) {
            case "30":
                selectedStartDate = addDaysToISO(today, -29);
                break;
            case "90":
                selectedStartDate = addDaysToISO(today, -89);
                break;
            case "year":
                selectedStartDate = subtractOneYear(today);
                break;
            case "ytd":
                selectedStartDate = today.slice(0, 4) + "-01-01";
                break;
            case "all":
                selectedStartDate = EARLIEST_BINGO_DATE;
                break;
            default:
                selectedStartDate = EARLIEST_BINGO_DATE;
                selectedTimePreset = "all";
                break;
        }

        if (startDateInput) startDateInput.value = selectedStartDate;
        if (endDateInput) endDateInput.value = selectedEndDate;
        updateTimePresetButtons();
        currentPage = 1;
        refresh();
    }

    function applyInitialAllTimeRange() {
        selectedStartDate = EARLIEST_BINGO_DATE;
        selectedEndDate = getTodayISO();
        selectedTimePreset = "all";
    }

    function formatDuration(totalSeconds) {
        if (totalSeconds === null || totalSeconds === undefined || !Number.isFinite(Number(totalSeconds))) {
            return "—";
        }

        let remaining = Math.max(0, Math.floor(Number(totalSeconds)));
        const units = [
            ["y", 365 * 24 * 60 * 60],
            ["d", 24 * 60 * 60],
            ["h", 60 * 60],
            ["m", 60],
            ["s", 1]
        ];
        const parts = [];

        units.forEach(([label, seconds]) => {
            const amount = Math.floor(remaining / seconds);
            if (amount > 0) {
                parts.push(amount + label);
                remaining %= seconds;
            }
        });

        return parts.join(" ") || "0s";
    }

    function getVisibleColumns() {
        return columns.filter(column => visibleColumns.has(column.key));
    }

    function getValue(player, key) {
        if (key === "completionPercent") {
            return player.bingosEntered
                ? player.completions / player.bingosEntered * 100
                : 0;
        }
        if (key === "winPercent") {
            return player.bingosEntered
                ? player.wins / player.bingosEntered * 100
                : 0;
        }
        if (key === "lastActiveDate") return player.lastActiveDate ?? null;
        return player[key] ?? null;
    }

    function buildPlayerProfileUrl(username) {
        const params = new URLSearchParams();
        params.set("player", username);
        params.set("type", selectedType);
        [...selectedVersions].sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" }))
            .forEach(version => params.append("version", version));
        params.set("start", selectedStartDate);
        params.set("end", selectedEndDate);
        params.set("preset", selectedTimePreset);
        return "player_profile.html?" + params.toString();
    }

    function formatCell(player, column) {
        const value = getValue(player, column.key);

        if (column.percent) return percent(value);
        if (column.type === "duration") return formatDuration(value);
        if (column.type === "number") return number(value);
        if (column.type === "date") {
            if (!value) return "—";
            return value;
        }
        return String(value ?? "");
    }

    function makeElement(tag, className, text) {
        const element = document.createElement(tag);
        if (className) element.className = className;
        if (text !== undefined) element.textContent = text;
        return element;
    }

    function compareByColumn(a, b, criterion) {
        const valueA = getValue(a, criterion.key);
        const valueB = getValue(b, criterion.key);

        // Keep players without a time statistic at the bottom in either sort direction.
        if (valueA === null && valueB !== null) return 1;
        if (valueB === null && valueA !== null) return -1;
        if (valueA === null && valueB === null) return 0;

        let comparison;
        if (criterion.key === "player" || criterion.key === "lastActiveDate") {
            comparison = String(valueA).localeCompare(String(valueB), undefined, {
                sensitivity: "base",
                numeric: true
            });
        } else {
            comparison = Number(valueA) - Number(valueB);
        }

        return comparison * (criterion.direction === "asc" ? 1 : -1);
    }

    function getSortedPlayers() {
        return [...players].sort((a, b) => {
            for (const criterion of sortCriteria) {
                const comparison = compareByColumn(a, b, criterion);
                if (comparison !== 0) return comparison;
            }
            return 0;
        });
    }

    function calculatePlayerStats() {
        const playerMap = new Map();
        const filteredRaces = raceData.filter(race => {
            const typeMatches = selectedType === "all" ||
                normalizeType(race.type) === normalizeType(selectedType);
            const versionMatches = selectedVersions.has(String(race.version).trim());

            // All Time remains unbounded for career totals.
            if (selectedTimePreset === "all") {
                return typeMatches && versionMatches;
            }

            const raceDate = getRaceDateISO(race);
            const dateRangeValid = selectedStartDate && selectedEndDate &&
                selectedStartDate <= selectedEndDate;
            return typeMatches && versionMatches && dateRangeValid &&
                raceDate >= selectedStartDate &&
                raceDate <= selectedEndDate;
        });

        function getPlayer(username) {
            // Match the case-insensitive unique-player definition used by Overall Stats.
            const playerKey = username.trim().toLocaleLowerCase();
            if (!playerMap.has(playerKey)) {
                playerMap.set(playerKey, {
                    player: username.trim(),
                    lastActiveDate: null,
                    bingosEntered: 0,
                    completions: 0,
                    forfeits: 0,
                    wins: 0,
                    top3Finishes: 0,
                    totalTimeSeconds: 0,
                    averageTimeSeconds: null,
                    bestTimeSeconds: null,
                    worstTimeSeconds: null,
                    medianTimeSeconds: null,
                    blanks: 0,
                    snipes: 0,
                    sniped: 0,
                    times: [],
                    bestTimeRaceUrl: null,
                    worstTimeRaceUrl: null
                });
            }
            return playerMap.get(playerKey);
        }

        let playerResultCount = 0;

        filteredRaces.forEach(race => {
            const timedPlayers = [];
            const raceUrl = race.raceUrl || (typeof race.raceId === "number"
                ? "http://www.speedrunslive.com/races/result/" + race.raceId
                : (typeof race.raceId === "string" && race.raceId
                    ? "https://racetime.gg/oot/" + race.raceId
                    : ""));

            (race.players || []).forEach(result => {
                if (!result || typeof result.username !== "string" || !result.username.trim()) {
                    return;
                }

                playerResultCount++;
                const player = getPlayer(result.username);
                const raceDate = getRaceDateISO(race);
                if (raceDate && (!player.lastActiveDate || raceDate > player.lastActiveDate)) {
                    player.lastActiveDate = raceDate;
                }
                player.bingosEntered++;

                if (!isValidTime(result.timeSeconds)) {
                    player.forfeits++;
                    return;
                }

                const rank = Number(result.rank);
                if (rank === 1) player.wins++;
                if (Number.isFinite(rank) && rank >= 1 && rank <= 3) {
                    player.top3Finishes++;
                }

                const time = result.timeSeconds;
                player.completions++;
                player.totalTimeSeconds += time;
                player.times.push(time);
                if (player.bestTimeSeconds === null || time < player.bestTimeSeconds) {
                    player.bestTimeSeconds = time;
                    player.bestTimeRaceUrl = raceUrl || null;
                }
                if (player.worstTimeSeconds === null || time > player.worstTimeSeconds) {
                    player.worstTimeSeconds = time;
                    player.worstTimeRaceUrl = raceUrl || null;
                }
                timedPlayers.push({ username: result.username, timeSeconds: time });

                if (isBlankRowCol(result.rowCol)) {
                    player.blanks++;
                }
            });

            // Count each close opponent individually. A player can earn multiple
            // snipes in one race, and a result exactly 10 seconds apart does not count.
            for (let i = 0; i < timedPlayers.length; i++) {
                for (let j = i + 1; j < timedPlayers.length; j++) {
                    const first = timedPlayers[i];
                    const second = timedPlayers[j];
                    const difference = Math.abs(first.timeSeconds - second.timeSeconds);

                    if (difference > 0 && difference < 10) {
                        const faster = first.timeSeconds < second.timeSeconds ? first : second;
                        const slower = faster === first ? second : first;
                        getPlayer(faster.username).snipes++;
                        getPlayer(slower.username).sniped++;
                    }
                }
            }
        });

        players = Array.from(playerMap.values());

        players.forEach(player => {
            player.forfeits = player.bingosEntered - player.completions;

            if (player.completions > 0) {
                player.averageTimeSeconds = player.totalTimeSeconds / player.completions;
                player.times.sort((a, b) => a - b);
                player.bestTimeSeconds = player.times[0];
                player.worstTimeSeconds = player.times[player.times.length - 1];

                const middle = Math.floor(player.times.length / 2);
                player.medianTimeSeconds = player.times.length % 2 === 0
                    ? (player.times[middle - 1] + player.times[middle]) / 2
                    : player.times[middle];
            }

            delete player.times;
        });

        return {
            raceCount: filteredRaces.length,
            playerResultCount
        };
    }

    function buildControls() {
        const controls = makeElement("div", "player-stats-controls");

        const typeGroup = makeElement("div", "player-stats-control-group");
        const typeLabel = makeElement("label", "", "Bingo type");
        typeLabel.htmlFor = "player-stats-type";
        const typeSelect = makeElement("select", "player-stats-select");
        typeSelect.id = "player-stats-type";

        raceTypes.forEach(type => {
            const option = makeElement("option", "", type.label);
            option.value = type.value;
            typeSelect.appendChild(option);
        });

        typeSelect.value = selectedType;
        typeSelect.addEventListener("change", () => {
            selectedType = typeSelect.value;
            const versions = getVersionsForSelectedType();
            selectedVersions = new Set(versions);
            currentPage = 1;
            refresh();
        });

        typeGroup.append(typeLabel, typeSelect);

        const versionGroup = makeElement("div", "player-stats-control-group");
        const versionHeading = makeElement("div", "player-stats-control-label", "Versions");
        const versionOptions = makeElement("div", "player-stats-version-options");
        versionGroup.append(versionHeading, versionOptions);

        const timeGroup = makeElement("div", "player-stats-control-group player-stats-time-group");
        const timeHeading = makeElement("div", "player-stats-control-label", "Time");
        const presetContainer = makeElement("div", "player-stats-time-presets");
        const presets = [
            ["30", "Past 30 Days"],
            ["90", "Past 90 Days"],
            ["year", "Past Year"],
            ["ytd", "YTD"],
            ["all", "All Time"]
        ];

        timePresetButtons = presets.map(([preset, label]) => {
            const button = makeElement("button", "player-stats-time-preset", label);
            button.type = "button";
            button.dataset.preset = preset;
            button.addEventListener("click", () => applyTimePreset(preset));
            presetContainer.appendChild(button);
            return button;
        });

        const dateInputs = makeElement("div", "player-stats-date-inputs");
        const startField = makeElement("label", "player-stats-date-field", "Start date");
        startDateInput = makeElement("input", "player-stats-date-input");
        startDateInput.type = "date";
        startDateInput.value = selectedStartDate;
        startDateInput.addEventListener("change", () => {
            selectedStartDate = startDateInput.value;
            selectedTimePreset = "custom";
            updateTimePresetButtons();
            currentPage = 1;
            refresh();
        });
        startField.appendChild(startDateInput);

        const endField = makeElement("label", "player-stats-date-field", "End date");
        endDateInput = makeElement("input", "player-stats-date-input");
        endDateInput.type = "date";
        endDateInput.value = selectedEndDate;
        endDateInput.addEventListener("change", () => {
            selectedEndDate = endDateInput.value;
            selectedTimePreset = "custom";
            updateTimePresetButtons();
            currentPage = 1;
            refresh();
        });
        endField.appendChild(endDateInput);
        dateInputs.append(startField, endField);

        timeGroup.append(timeHeading, presetContainer, dateInputs);

        const columnGroup = makeElement("details", "player-stats-column-details");
        columnGroup.open = true;
        const columnSummary = makeElement("summary", "", "Choose columns");
        const columnOptions = makeElement("div", "player-stats-column-options");

        columns.filter(column => column.key !== "player").forEach(column => {
            const label = makeElement("label", "player-stats-checkbox");
            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.checked = visibleColumns.has(column.key);
            checkbox.addEventListener("change", () => {
                if (checkbox.checked) {
                    visibleColumns.add(column.key);
                } else {
                    visibleColumns.delete(column.key);
                }
                render();
            });
            const labelText = column.label.replace("\n", " ");
            label.append(checkbox, document.createTextNode(labelText));
            columnOptions.appendChild(label);
        });

        columnGroup.append(columnSummary, columnOptions);
        controls.append(typeGroup, versionGroup, timeGroup, columnGroup);
        updateTimePresetButtons();

        container.replaceChildren(controls);
        renderVersionOptions();
        return controls;
    }

    function getVersionsForSelectedType() {
        return [...new Set(
            raceData
                .filter(race => selectedType === "all" ||
                    normalizeType(race.type) === normalizeType(selectedType))
                .map(race => String(race.version).trim())
        )].sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" }));
    }

    function isBetaVersion(version) {
        return String(version).toLowerCase().startsWith("beta");
    }

    function renderVersionOptions() {
        const versionOptions = container.querySelector(".player-stats-version-options");
        versionOptions.replaceChildren();

        const versions = getVersionsForSelectedType();
        const versionsLocked = selectedType === "all";
        const betaVersions = versions.filter(isBetaVersion);
        const regularVersions = versions.filter(version => !isBetaVersion(version));
        const allSelected = versions.length > 0 && versions.every(version => selectedVersions.has(version));

        const allLabel = makeElement("label", "player-stats-checkbox player-stats-all-versions");
        const allCheckbox = document.createElement("input");
        allCheckbox.type = "checkbox";
        allCheckbox.checked = versionsLocked || allSelected;
        allCheckbox.disabled = versionsLocked;
        allCheckbox.addEventListener("change", () => {
            selectedVersions = allCheckbox.checked ? new Set(versions) : new Set();
            currentPage = 1;
            refresh();
        });
        allLabel.append(allCheckbox, document.createTextNode("All versions"));
        versionOptions.appendChild(allLabel);

        const versionList = makeElement("div", "player-stats-version-list");

        if (betaVersions.length) {
            const betaLabel = makeElement("label", "player-stats-checkbox");
            const betaCheckbox = document.createElement("input");
            betaCheckbox.type = "checkbox";
            betaCheckbox.checked = versionsLocked || betaVersions.every(version => selectedVersions.has(version));
            betaCheckbox.disabled = versionsLocked;
            betaCheckbox.addEventListener("change", () => {
                betaVersions.forEach(version => {
                    if (betaCheckbox.checked) {
                        selectedVersions.add(version);
                    } else {
                        selectedVersions.delete(version);
                    }
                });
                currentPage = 1;
                refresh();
            });
            betaLabel.append(betaCheckbox, document.createTextNode("Beta versions"));
            versionList.appendChild(betaLabel);
        }

        regularVersions.forEach(version => {
            const label = makeElement("label", "player-stats-checkbox");
            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.checked = versionsLocked || selectedVersions.has(version);
            checkbox.disabled = versionsLocked;
            checkbox.addEventListener("change", () => {
                if (checkbox.checked) {
                    selectedVersions.add(version);
                } else {
                    selectedVersions.delete(version);
                }
                currentPage = 1;
                refresh();
            });
            label.append(checkbox, document.createTextNode(version));
            versionList.appendChild(label);
        });

        versionOptions.appendChild(versionList);

        if (!versions.length) {
            versionOptions.appendChild(makeElement("span", "player-stats-muted", "No versions found."));
        }
    }

    function refresh() {
        currentSummaryData = calculatePlayerStats();
        renderVersionOptions();
        render();
    }

    function render() {
        const summaryData = currentSummaryData;
        const visible = getVisibleColumns();
        const sortedPlayers = getSortedPlayers();
        const totalPages = Math.max(1, Math.ceil(sortedPlayers.length / pageSize));
        currentPage = Math.min(Math.max(1, currentPage), totalPages);
        const startIndex = (currentPage - 1) * pageSize;
        const pagePlayers = sortedPlayers.slice(startIndex, startIndex + pageSize);

        const tableWrap = makeElement("div", "h2h-table-wrap player-stats-table-wrap");
        const table = makeElement("table", "h2h-table player-stats-table");
        const thead = document.createElement("thead");
        const headerRow = document.createElement("tr");

        visible.forEach(column => {
            const th = document.createElement("th");
            th.dataset.columnKey = column.key;
            const button = makeElement("button", "player-stats-sort", column.label);
            button.type = "button";
            button.addEventListener("click", () => {
                const existingIndex = sortCriteria.findIndex(item => item.key === column.key);
                if (existingIndex === 0) {
                    sortCriteria[0].direction = sortCriteria[0].direction === "asc" ? "desc" : "asc";
                } else if (existingIndex > 0) {
                    const [existing] = sortCriteria.splice(existingIndex, 1);
                    sortCriteria.unshift(existing);
                } else {
                    const ascendingFirst = [
                        "player",
                        "averageTimeSeconds",
                        "bestTimeSeconds",
                        "medianTimeSeconds"
                    ].includes(column.key);
                    sortCriteria.unshift({
                        key: column.key,
                        direction: ascendingFirst ? "asc" : "desc"
                    });
                    sortCriteria = sortCriteria.slice(0, 2);
                }
                currentPage = 1;
                render();
            });

            const sortIndex = sortCriteria.findIndex(item => item.key === column.key);
            if (sortIndex >= 0) {
                const criterion = sortCriteria[sortIndex];
                const arrow = criterion.direction === "asc" ? " ▲" : " ▼";
                const priority = sortIndex === 0 ? "" : " " + (sortIndex + 1);
                button.appendChild(document.createTextNode(arrow + priority));
                th.setAttribute("aria-sort", sortIndex === 0
                    ? (criterion.direction === "asc" ? "ascending" : "descending")
                    : "other");
                button.title = "Sort priority " + (sortIndex + 1) + ", " + criterion.direction + "ending";
            } else {
                th.setAttribute("aria-sort", "none");
                button.title = "Sort by " + column.label.replace("\n", " ");
            }

            th.appendChild(button);
            headerRow.appendChild(th);
        });

        thead.appendChild(headerRow);
        table.appendChild(thead);

        const tbody = document.createElement("tbody");
        pagePlayers.forEach(player => {
            const row = document.createElement("tr");
            visible.forEach(column => {
                const cell = makeElement(
                    "td",
                    column.key === "player" ? "player-stats-name" : "",
                    formatCell(player, column)
                );
                cell.dataset.columnKey = column.key;
                if (column.key === "player" && player.player) {
                    const link = makeElement("a", "player-stats-profile-link", player.player);
                    link.href = buildPlayerProfileUrl(player.player);
                    cell.replaceChildren(link);
                }
                if (column.key === "bestTimeSeconds" && player.bestTimeRaceUrl && player.bestTimeSeconds !== null) {
                    const link = makeElement("a", "player-stats-race-link", formatDuration(player.bestTimeSeconds));
                    link.href = player.bestTimeRaceUrl;
                    link.target = "_blank";
                    link.rel = "noopener noreferrer";
                    cell.replaceChildren(link);
                } else if (column.key === "worstTimeSeconds" && player.worstTimeRaceUrl && player.worstTimeSeconds !== null) {
                    const link = makeElement("a", "player-stats-race-link", formatDuration(player.worstTimeSeconds));
                    link.href = player.worstTimeRaceUrl;
                    link.target = "_blank";
                    link.rel = "noopener noreferrer";
                    cell.replaceChildren(link);
                }
                row.appendChild(cell);
            });
            tbody.appendChild(row);
        });

        if (!pagePlayers.length) {
            const row = document.createElement("tr");
            const cell = makeElement("td", "player-stats-empty", "No player statistics were found for these filters.");
            cell.colSpan = visible.length;
            row.appendChild(cell);
            tbody.appendChild(row);
        }

        table.appendChild(tbody);
        tableWrap.appendChild(table);

        function makePagination() {
            const pagination = makeElement("div", "player-stats-pagination");
            const previousButton = makeElement("button", "player-stats-page-button", "Previous");
            previousButton.type = "button";
            previousButton.disabled = currentPage === 1;
            previousButton.addEventListener("click", () => {
                currentPage--;
                render();
            });

            const nextButton = makeElement("button", "player-stats-page-button", "Next");
            nextButton.type = "button";
            nextButton.disabled = currentPage === totalPages;
            nextButton.addEventListener("click", () => {
                currentPage++;
                render();
            });

            const firstShown = sortedPlayers.length ? startIndex + 1 : 0;
            const lastShown = Math.min(startIndex + pageSize, sortedPlayers.length);
            const pageLabel = makeElement(
                "span",
                "player-stats-page-label",
                "Showing " + number(firstShown) + "–" + number(lastShown) +
                " of " + number(sortedPlayers.length) + " players · Page " +
                number(currentPage) + " of " + number(totalPages)
            );
            pagination.append(previousButton, pageLabel, nextButton);
            return pagination;
        }

        const topPagination = makePagination();
        const bottomPagination = makePagination();

        const topScrollbar = makeElement("div", "player-stats-top-scrollbar");
        topScrollbar.setAttribute("aria-hidden", "true");
        const topScrollbarInner = makeElement("div", "player-stats-top-scrollbar-inner");
        topScrollbar.appendChild(topScrollbarInner);

        const sortNote = makeElement(
            "p",
            "h2h-table-note",
            "Select a column heading to sort. Select it again to reverse the sort order. " +
            "The table displays 100 players per page. Close finishes are counted once per opponent " +
            "when the time difference is under 10 seconds."
        );

        const summary = makeElement(
            "p",
            "player-stats-summary",
            number(players.length) + " players · " +
            number(summaryData?.raceCount ?? 0) + " races · " +
            number(summaryData?.playerResultCount ?? 0) + " player entries"
        );

        const controls = container.querySelector(".player-stats-controls");
        container.replaceChildren(controls, summary, topPagination, topScrollbar, tableWrap, bottomPagination, sortNote);

        topScrollbarInner.style.width = table.scrollWidth + "px";
        topScrollbar.addEventListener("scroll", () => {
            if (tableWrap.scrollLeft !== topScrollbar.scrollLeft) {
                tableWrap.scrollLeft = topScrollbar.scrollLeft;
            }
        });
        tableWrap.addEventListener("scroll", () => {
            if (topScrollbar.scrollLeft !== tableWrap.scrollLeft) {
                topScrollbar.scrollLeft = tableWrap.scrollLeft;
            }
        });
    }

    try {
        const response = await fetch("data/player_race_data.json");
        if (!response.ok) throw new Error("Could not load player_race_data.json.");

        const datesResponse = await fetch("data/player_race_dates.json");
        if (!datesResponse.ok) {
            throw new Error("Could not load player_race_dates.json.");
        }
        const raceDates = await datesResponse.json();

        const data = await response.json();
        if (!Array.isArray(data.races)) {
            throw new Error('The JSON file does not contain a "races" array.');
        }

        raceData = data.races.filter(race =>
            race &&
            typeof race.type === "string" &&
            Array.isArray(race.players)
        );

        const aliasesResponse = await fetch("data/player_aliases.json");
        if (!aliasesResponse.ok) throw new Error("Could not load player_aliases.json.");
        const aliases = await aliasesResponse.json();
        raceData.forEach(race => race.players.forEach(result => {
            if (result && typeof result.username === "string") {
                result.username = canonicalPlayerName(result.username, aliases);
            }
        }));

        // The compact race dataset omits dates. Restore them from the
        // parallel raceId -> date index before applying any date filters.
        raceData.forEach(race => {
            const date = raceDates[String(race.raceId)];
            if (date) race.date = date;
        });

        if (!raceData.length) {
            throw new Error("The race data file does not contain any usable races.");
        }

        applyInitialAllTimeRange();

        const availableTypes = new Set(raceData.map(race => normalizeType(race.type)));
        if (!availableTypes.has(normalizeType(selectedType))) {
            selectedType = raceTypes.find(type => availableTypes.has(normalizeType(type.value)))?.value || "normal";
        }

        selectedVersions = new Set(getVersionsForSelectedType());
        buildControls();
        // Ensure the initial date input reflects the initialized All Time range.
        if (startDateInput) startDateInput.value = selectedStartDate;
        if (endDateInput) endDateInput.value = selectedEndDate;
        updateTimePresetButtons();
        refresh();
    } catch (error) {
        container.replaceChildren(
            makeElement("p", "h2h-error", "Unable to load overall player statistics."),
            makeElement("p", "h2h-table-note", error.message)
        );
        console.error(error);
    }
}

loadOverallPlayerStats();
