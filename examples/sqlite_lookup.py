"""Run from the checkout with PYTHONPATH=src python3 -B examples/sqlite_lookup.py."""

from rowprobekit import check_sqlite

# Use reviewed Python constants and synthetic bindings. Never accept user SQL.
EXACT = "SELECT status FROM records WHERE row_key = :target AND depot = :depot"
BY_DEPOT = "SELECT status FROM records WHERE depot = :depot ORDER BY rowid DESC LIMIT 1"


def run(candidate):
    return check_sqlite(
        EXACT,
        candidate,
        records={
            "buyer": {"depot": "north", "status": "ready"},
            "second": {"depot": "north", "status": "ready"},
            "third": {"depot": "north", "status": "ready"},
        },
        target="buyer",
        edits={
            "buyer": {"status": "collected"},
            "second": {"status": "delayed"},
            "third": {"status": "held"},
        },
        columns=("status",),
        params={"depot": "north"},
    )


if __name__ == "__main__":
    broken = run(BY_DEPOT)
    initial = broken["cases"][0]["after"]["worlds"][0]
    print("Initial output:", initial["value"], "Selected row:", initial["source"])
    for case in broken["cases"]:
        codes = dict.fromkeys(item["code"] for item in case["after"]["findings"])
        print(case["id"], case["gate"], *codes)
    repaired = run(EXACT)
    print("With the key filter:", repaired["verdict"])
    if (broken["verdict"], repaired["verdict"]) != ("fail", "pass"):
        raise SystemExit("Unexpected SQLite result")
