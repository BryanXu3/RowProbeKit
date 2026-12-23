"""Package actual two-pass receipts and a separate public illustration layer."""

from __future__ import annotations

import json
from importlib.resources import files
from itertools import product
from pathlib import Path

from experiments.histories import case, followup
from rowprobekit import HistoryTrial, LookupSequence, canonical, isolate_history, load, validate_history
from rowprobekit.history_cli import HistoryExample
from rowprobekit.history_demo import METHODS, expense_factory, expense_plan

STUDY = Path(__file__).resolve().parents[1] / "experiments/histories/results.json"


class _Library:
    """Deduplicate immutable objects without changing any assessment labels."""

    def __init__(self):
        self.values = []
        self._index = {}

    def ref(self, obj):
        encoded = canonical(obj)
        if encoded not in self._index:
            self._index[encoded] = len(self.values)
            self.values.append(obj)
        return self._index[encoded]


def _evidence(trial, method, library):
    """Attribute synthetic captions to actual calls, including the missing-observer example."""
    sessions = []

    def factory():
        calls = []
        sessions.append(calls)
        handler = expense_factory(method, observe=lambda event: calls[-1]["trace"].append(event))()

        def read(request):
            calls.append({"trace": []})
            result = handler(request)
            calls[-1]["result"] = result
            return result

        return read

    capture = trial.capture(method, factory)
    n = len(trial.paths)
    if sessions[:n] != sessions[n:]:
        raise ValueError("Only deterministic screenshots can use the single illustration layer")
    for calls, run in zip(sessions, capture["runs"], strict=True):
        if [c["result"] for c in calls] != run["results"]:
            raise ValueError("Misaligned history illustration")
    return capture, [[library.ref(c) for c in seq] for seq in sessions[:n]]


def _study():
    groups = json.loads(STUDY.read_bytes())["groups"]
    comparisons = {}
    for condition, n, misses in (
        ("matched_reset", 3, 2),
        ("short", 7, 3),
        ("outputs_only", 6, 1),
        ("depth_2", 7, 3),
        ("depth_3", 8, 3),
    ):
        group = groups[condition]
        item = group["summary"]
        if (
            len(item["faults_found"]) != n
            or len(item["gaps_found"]) != misses
            or len(item["controls_passed"]) != 4
            or item["controls_blocked"]
        ):
            raise ValueError("Review the sequence study copy before rendering")
        comparisons[condition] = {
            "calls": group["calls"]["candidates"],
            "hits": len(item["faults_found"]),
            "gaps": len(item["gaps_found"]),
            "missed": item["faults_missed"],
        }
    if (
        comparisons["short"]["missed"] != ["c09"]
        or comparisons["short"]["calls"] != comparisons["matched_reset"]["calls"]
    ):
        raise ValueError("Recheck the paired history comparison")
    return comparisons


def _followup():
    """Compute the post-hoc comparison separately from the frozen study."""
    result = followup.run()
    followup.verify(result)
    files = {}
    for name in case.CONDITIONS:
        group = result["groups"][name]
        report = case.replay(name)[-1]
        validate_history(report)
        if (
            report["plan_sha256"] != group["plan_sha256"]
            or report["summary"]["after"]["calls"] != group["c09"]["calls"]
            or report["verdict"] != group["c09"]["verdict"]
        ):
            raise ValueError("Review the c09 replay")
        files[name] = {
            "report": report,
            "calls": group["calls"]["candidates"],
            "hits": group["summary"]["faults_found"],
        }
    return files


def _values(log, n):
    rows = []
    for initial, repeat in zip(log["runs"][:n], log["runs"][n:], strict=True):
        if initial["results"] != repeat["results"]:
            raise ValueError("Nondeterministic lookup fixture")
        seq = []
        for observation in initial["results"]:
            key = "denied" if observation["status"] == "denied" else observation["data"]["state"]
            if key not in ("open", "closed", "denied"):
                raise ValueError("Unexpected public order state")
            seq.append(key)
        rows.append(seq)
    return rows


def _value_pages():
    """Public, fixed, single-output order fixture. Only project actual status and refusal."""
    root = Path(__file__).resolve().parents[1] / "examples"
    keys = load(root / "tenants.keys.json")
    edits = load(root / "tenants.edits.json")
    if (
        keys["target"] != "requested"
        or keys["omit"] != ["tenant"]
        or [keys["records"][k] for k in ("other_tenant", "requested")]
        != [{"tenant": t, "branch": "E", "order_no": "X1", "state": "open"} for t in ("B", "A")]
    ):
        raise ValueError("Recheck the identical-order exercise")
    result = {}
    for method, failures in (("shared", 8), ("repeat", 4), ("late", 6), ("safe", 0)):
        service = LookupSequence(keys, edits=edits, method=method)
        reference = service.capture(
            "control", lambda db, service=service: service.sample(db, method="control")
        )
        candidate = service.capture(method, service.sample)
        report = service.trial.assess(reference, candidate)
        validate_history(report)
        if (
            service.prime != "other_tenant"
            or report["summary"]["after"]["all"]["fail"] != failures
            or report["summary"]["after"]["cold"]["pass"] != 9
            or report["summary"]["scheduled"] != 108
        ):
            raise ValueError("Recheck the multi-dataset claims")

        result[method] = {
            "report": report,
            "before": _values(reference, len(report["paths"])),
            "after": _values(candidate, len(report["paths"])),
            "test": service.test_script(),
        }
    return result


def _isolation():
    order = "other north limited north other revoked south other".split()
    trial = HistoryTrial({**expense_plan(), "paths": [order]})
    proof = isolate_history(
        trial,
        order,
        expense_factory("control"),
        expense_factory("repeat"),
        before="control",
        after="repeat",
    )
    if (
        proof.reason != "confirmed"
        or proof.sequence != ("north", "north", "south")
        or len(proof.prefix) != 7
        or proof.unresolved
        or proof.calls != 980
        or proof.tested != 54
    ):
        raise ValueError("Review the sequence reduction example")
    example = HistoryExample(proof.focused_trial(trial), "repeat")
    return {
        "original": order,
        "kept": list(proof.sequence),
        "tried": proof.tested,
        "calls": proof.calls,
        "test": example.test_script(),
        "check": proof.replay,
    }


def history_pages():
    # No user data is allowed in this path. Standalone exports never call it.
    library = _Library()
    plan = expense_plan()
    aliases = tuple(s["id"] for s in plan["steps"])
    paths = {}
    for size in (2, 3):
        for word in product(aliases, repeat=size):
            trial = HistoryTrial({**plan, "paths": [list(word)]})
            reference = trial.capture("control", expense_factory("control"))
            case = {"digest": trial.digest, "methods": {}}
            for method in METHODS:
                candidate, illustrations = _evidence(trial, method, library)
                picks = {
                    "sequence": illustrations[-1],
                    "cold": library.ref([i[0] for i in illustrations[:-1]]),
                }
                for flag, mode in ((False, "full"), (True, "reply")):
                    report = trial.assess(reference, candidate, outputs_only=flag)
                    validate_history(report)
                    paths_for_report = report.pop("paths")
                    summary = report.pop("summary")
                    report.pop("plan_sha256")
                    picks[mode] = [
                        library.ref(report),
                        library.ref(summary),
                        library.ref(paths_for_report[:-1]),
                        library.ref(paths_for_report[-1]),
                    ]
                case["methods"][method] = picks
            paths[".".join(word)] = case
    return {
        "library": library.values,
        "paths": paths,
        "plan": plan,
        "study": _study(),
        "followup": _followup(),
        "values": _value_pages(),
        "shrink": _isolation(),
        "starter": files("rowprobekit")
        .joinpath("templates", "starter_history.py.txt")
        .read_text(encoding="utf-8"),
    }
