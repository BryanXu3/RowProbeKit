"""Match two transport runs, reconstruct the two-attempt checks, and discard the private streams."""

import re
from collections import Counter

from integrations.oscar_orders.business import ensure
from integrations.oscar_reads.score import worst
from integrations.oscar_reads.study import COUNTS, _expected
from rowprobekit import canonical, denied, loads, ok
from rowprobekit.fetches import assess

from .playback import LENGTHS, PROTOCOL


def read_evidence(folder, refs):
    marker = folder / "closed.json"
    ensure(
        marker.is_file()
        and not marker.is_symlink()
        and marker.stat().st_size == 16
        and marker.read_bytes() == b'{"closed":true}\n',
        "Missing clean shutdown",
    )
    source = folder / "evidence.ndjson"
    ensure(
        source.is_file() and not source.is_symlink() and source.stat().st_size <= 1024 * len(refs),
        "Unexpected evidence stream",
    )
    ensure(len(refs) == len(set(refs)), "Duplicate reference")
    records = []
    with source.open("rb") as stream:
        for position, ref in enumerate(refs, 1):
            raw = stream.readline(1025)
            ensure(raw.endswith(b"\n") and len(raw) <= 1024, "Missing or oversized observation")
            record = loads(raw)
            ensure(
                re.fullmatch("[0-9a-f]{32}", ref)
                and record.get("ref") == ref
                and type(record.get("seq")) is int
                and record["seq"] == position,
                "Evidence order mismatch",
            )
            records.append(record)
        ensure(not stream.read(1), "Trailing observation")
    return records


def _assess(step, public, details):
    target = ok({"pence": step.bill["pence"]}) if step.bill else denied()
    same = [canonical(x) == canonical(target) for x in public]
    reply = "pass" if all(same) else "fail"
    label = worst({"match": "pass", "different": "fail", "missing": "review"}[d["label"]] for d in details)
    gates = {"reply": reply, "screen": worst([reply, label])}
    for field in ("database", "combined"):
        origin, _ = assess([d[field] for d in details], int(step.bill is not None))
        gates[field] = worst([reply, {"match": "pass", "unknown": "review", "different": "fail"}[origin]])
    measures = {"calls": 2, **{k: sum(row[k] for row in details) for k in COUNTS if k != "calls"}}
    expected = _expected(step.mode, step.group)["steps"][step.index]
    ensure(canonical({**measures, "gates": gates}) == canonical(expected), "Different delivery or gate")
    return {
        **measures,
        "refusals": sum(r["status"] == "denied" for r in public),
        "reply_different": same.count(False),
        "unseen_in_reply": sum(eq and d["other"] > 0 for eq, d in zip(same, details, strict=True)),
    }


def check_steps(plan, direct, remote, scope):
    """A mismatch, missing item or unknown field fails the comparison, even on a correct total."""
    ensure(len(direct) == len(remote) == len(plan) == LENGTHS[scope], "Incomplete comparison")
    groups = {}
    for i in range(0, len(plan), 8):
        for j in range(i, i + 4):
            indexes = (j, j + 4)
            for k in indexes:
                ensure(canonical(list(direct[k])) == canonical(list(remote[k])), "Reply or record mismatch")
            step = plan[j]
            repeated = plan[j + 4]
            ensure(
                (step.attempt, repeated.attempt) == (1, 2)
                and step.request == repeated.request
                and step.bill == repeated.bill
                and step.mode == repeated.mode,
                "Repetition mismatch",
            )
            counts = _assess(step, [remote[k][0] for k in indexes], [remote[k][1] for k in indexes])
            groups.setdefault(step.group, Counter()).update(counts)
    return {name: dict(row) for name, row in groups.items()}


def summary(scope, groups, version):
    expected = {}
    for group, size in {"regular": 64, "matched": 1 if scope == "demo" else 24, "rotated": 24}.items():
        if group != "matched" and scope != "full":
            continue
        counts = {
            "calls": 48,
            "rows": 38,
            "selects": 32,
            "hits": 6,
            "unknown": 6,
            "other": 12,
            "refusals": 12,
            "reply_different": 0 if group == "matched" else 4,
            "unseen_in_reply": 12 if group == "matched" else 8,
        }
        expected[group] = {k: size * v for k, v in counts.items()}
    ensure(scope in LENGTHS and canonical(groups) == canonical(expected), "Workflow or cohort changed")
    totals = Counter()
    for entry in groups.values():
        totals.update(entry)
    ensure(totals["calls"] == LENGTHS[scope], "Missing calls")
    return {
        "protocol": PROTOCOL,
        "mcp_protocol": version,
        "sdk": "2.1.1",
        "scope": scope,
        "processes": 1,
        "tool_lists": 1,
        "groups": groups,
        "per_transport": dict(totals),
    }
