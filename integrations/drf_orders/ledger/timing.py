"""Optional local timings for three correct strategies. No observer or SQL counters."""

import argparse
import json
import platform
import sys
from itertools import permutations
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from integrations.drf_orders.protocol import require, schedule, setup_django  # noqa: E402


def batch(key, trials, advanced):
    from rest_framework.test import APIClient

    from integrations.drf_orders.ledger.fixture import change_ledger, prepared
    from integrations.drf_orders.ledger.service import Billing

    elapsed = 0
    with patch.object(Billing, "strategy", key):
        for trial in trials:
            with prepared(trial):
                client = APIClient()
                client.force_authenticate(user=trial.user())
                warm = client.get("/billing/", HTTP_ACCEPT="application/json")
                require(
                    warm.status_code == 200 and warm.content == b'{"pence":%d}' % trial.warm.pence, "Fill"
                )
                change_ledger(trial, advanced)
                client.force_authenticate(user=trial.user(probe=True, advanced=advanced))
                start = perf_counter_ns()
                probe = client.get("/billing/", HTTP_ACCEPT="application/json")
                elapsed += perf_counter_ns() - start
                require(
                    probe.status_code == 200 and probe.content == b'{"pence":%d}' % trial.expected.pence,
                    "Probe",
                )
    return elapsed


def measure():
    invoices, _ = schedule()
    setup_django("integrations.drf_orders.ledger.service")
    from integrations.drf_orders.ledger.fixture import check_reset, plan, seed

    seed(invoices)
    jobs = plan(invoices)
    keys = ("both", "version", "direct")
    scenarios = {"repeat": False, "backfill": True, "correct": True}
    order = list(permutations(keys))
    result = {}
    for event, advanced in scenarios.items():
        trials = jobs[event]
        samples = {key: [] for key in keys}
        for key in keys:
            batch(key, trials[:5], advanced)
        for sequence in order:
            for key in sequence:
                samples[key].append(batch(key, trials, advanced))
        result[event] = {
            "signal": "advanced" if advanced else "held",
            "probes_per_batch": len(trials),
            "batch_ns": samples,
            "median_per_get_ns": {
                key: round(median(values) / len(trials)) for key, values in samples.items()
            },
        }
    check_reset(invoices)
    return {
        "format": "ledger-timing-v1",
        "python": platform.python_version(),
        "order": order,
        "cases": result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true", required=True)
    parser.parse_args()
    print(json.dumps(measure(), sort_keys=True, indent=2))
