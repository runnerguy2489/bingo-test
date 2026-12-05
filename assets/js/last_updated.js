(function () {
    "use strict";

    const timestampElement = document.getElementById("last-updated");
    if (!timestampElement) return;

    fetch("data/last_updated.json", { cache: "no-store" })
        .then(response => {
            if (!response.ok) {
                throw new Error("Could not load update timestamp.");
            }
            return response.json();
        })
        .then(data => {
            if (!data.lastUpdatedUtc) {
                throw new Error("Update timestamp is missing.");
            }

            const date = new Date(data.lastUpdatedUtc);
            if (Number.isNaN(date.getTime())) {
                throw new Error("Update timestamp is invalid.");
            }

            const parts = new Intl.DateTimeFormat("en-US", {
                timeZone: "America/New_York",
                year: "numeric",
                month: "2-digit",
                day: "2-digit",
                hour: "2-digit",
                minute: "2-digit",
                hourCycle: "h23"
            }).formatToParts(date);

            const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
            timestampElement.textContent =
                "Last updated: " +
                values.year + "-" + values.month + "-" + values.day +
                " " + values.hour + ":" + values.minute;
        })
        .catch(error => {
            console.error("Unable to display last update time:", error);
            timestampElement.textContent = "Last updated: unavailable";
        });
})();
