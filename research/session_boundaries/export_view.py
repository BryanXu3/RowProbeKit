"""Keep the offline browser snapshot in sync with the two measured examples."""

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def render():
    report = json.loads((HERE / "results.json").read_bytes())
    view = {key: report[key] for key in ("example", "equal_count", "matched_swaps")}
    view["counts"] = report["cohorts"]["matched"]
    data = json.dumps(view, sort_keys=True, separators=(",", ":"))
    return "// Generated from results.json by export_view.py\nconst studyData = " + data + ";\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = HERE / "evidence.js"
    if args.check:
        if path.read_text(encoding="utf-8") != render():
            raise SystemExit("Offline example differs from results.json")
    else:
        path.write_text(render(), encoding="utf-8")
