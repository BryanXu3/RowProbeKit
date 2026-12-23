"""Post-hoc regression maintenance. Both arms keep the 22 initial calls."""

from rowprobekit import HistoryTrial, extend_schedule

from .adapter import make_trial
from .business import ensure
from .revisit import FIXED
from .study import evaluate, run

BUDGET = 29
ARMS = ("extended", "pinned")
REQUIRED = (("A1F", "A1D", "B1F"), FIXED)


def retained(pair, strategy):
    ensure(strategy in ARMS, "Unknown regression strategy")
    base = make_trial(pair)
    targets = list(map(list, REQUIRED)) if strategy == "pinned" else []
    plan = extend_schedule(base.plan, budget=BUDGET, required_paths=targets)
    trial = HistoryTrial(plan)
    ensure(trial.paths[: len(base.paths)] == base.paths, "Existing plan changed")
    ensure(trial.calls_per_pass <= BUDGET, "Exceeded call budget")
    if targets:
        ensure(trial.paths[len(base.paths) :] == REQUIRED, "Expected the two complete regression paths")
    return trial


def replay(sample, shop, *, verbose=False):
    return evaluate(sample, shop, strategies=ARMS, make_plan=retained, verbose=verbose)


if __name__ == "__main__":
    run(replay, "regression.json")
