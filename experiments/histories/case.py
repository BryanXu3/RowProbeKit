"""Collect synthetic input files or a detached receipt for the c09 demonstration."""

from __future__ import annotations

import argparse
from functools import partial
from pathlib import Path

from rowprobekit import EXIT, HistoryTrial, InputError, extend_history, format_brief, load, save_history
from rowprobekit.output import _write, json_document

from . import runner
from .followup import BUDGET, CONTROL, TARGET

CONDITIONS = ("short", CONTROL, TARGET)


def replay(condition: str):
    if condition not in CONDITIONS:
        raise ValueError("Unknown example condition")
    runner.verify_inputs()
    from .service import build

    trial = HistoryTrial(load(runner.ROOT / "plan.json"))
    if condition != "short":
        trial = extend_history(trial, family="repeat", budget=BUDGET, vary=condition)
    before = trial.capture("control", runner.reference)
    candidate = trial.capture("c09", partial(build, "c09"))
    return trial, before, candidate, trial.assess(before, candidate)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("condition", choices=CONDITIONS)
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--out", type=Path, help="Redacted offline receipt")
    destination.add_argument(
        "--private", type=Path, help="New private directory for the plan and both raw logs"
    )
    parser.add_argument("--lang", choices=("en", "zh"), default="en")
    args = parser.parse_args()
    try:
        trial, before, candidate, report = replay(args.condition)
        if args.private:
            args.private.mkdir(mode=0o700)
            _write(
                args.private,
                {
                    "plan.json": json_document(trial.plan),
                    "before.json": json_document(before),
                    "after.json": json_document(candidate),
                },
            )
        if args.out:
            if args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
                parser.error("Choose a new or empty directory for the receipt")
            save_history(report, args.out)
    except (InputError, OSError, RuntimeError):
        parser.error("Check the public exercise files and choose a fresh output directory")
    print(format_brief(report, language=args.lang), end="")
    return EXIT[report["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
