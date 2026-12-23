"""Score the budgeted plans separately. All totals include the cold controls."""

from rowprobekit import HistoryTrial
from rowprobekit.schedule import schedule_history

from .adapter import make_trial
from .study import evaluate, run

BUDGETS = (22, 44, 88)


def planned(pair, strategy):
    plan = make_trial(pair).plan
    plan["paths"] = []
    return HistoryTrial(schedule_history(plan, budget=int(strategy)))


def replay(sample, shop, *, verbose=False):
    return evaluate(sample, shop, strategies=tuple(map(str, BUDGETS)), make_plan=planned, verbose=verbose)


if __name__ == "__main__":
    run(replay, "plans.json")
