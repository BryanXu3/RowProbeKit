"""Compare the final JSON, the serializer source and the combined contract on paired GETs."""

import json
from collections import Counter
from contextlib import nullcontext
from dataclasses import dataclass
from types import SimpleNamespace

from django.db import connection
from rest_framework.test import APIClient

from . import controls
from .observer import classify, observe
from .protocol import require
from .service import Order, Orders
from .terminal import LastRewrite

STAGES = ("json", "field", "combined")


class Selects:
    """Both sides have the same Django wrapper and independent SQLite counter."""

    def __init__(self):
        self.orm = self.driver = 0
        self.unrecognized = False

    def __call__(self, execute, sql, params, many, context):
        require(not many and sql.lstrip().upper().startswith("SELECT "), "Unexpected SQL")
        result = execute(sql, params, many, context)
        self.orm += 1
        return result

    def trace(self, sql):
        # Exceptions from a SQLite callback may be swallowed. Inspect the flag after the request.
        if sql.lstrip().upper().startswith("SELECT "):
            self.driver += 1
        else:
            self.unrecognized = True


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Duplicate JSON key")
    return obj


def unpack(data, job):
    """Validate the complete API envelope, including links, keys and the order of labels."""
    if job.endpoint == "list":
        base = "http://testserver/orders/"
        previous = base if job.page == 2 else f"{base}?page={job.page - 1}"
        require(
            isinstance(data, dict)
            and set(data) == {"count", "previous", "next", "results"}
            and type(data["count"]) is int
            and data["count"] == job.total
            and data["previous"] == (previous if job.page > 1 else None)
            and data["next"] == (f"{base}?page={job.page + 1}" if job.page * 20 < job.total else None),
            "Unexpected pagination",
        )
        rows = data["results"]
    else:
        rows = [data]
    require(isinstance(rows, list) and len(rows) == len(job.rows), "Unexpected row count")
    for expected, row in zip(job.rows, rows, strict=True):
        require(
            isinstance(row, dict)
            and set(row) == {"order", "pence"}
            and row["order"] == expected.order
            and type(row["pence"]) is int,
            "Unexpected response shape or label",
        )
    return tuple(row["pence"] for row in rows)


@dataclass(frozen=True)
class Observation:
    checks: tuple
    rebound: tuple
    loaded: int
    surplus: int
    recorded: int
    plain: int
    watched: int


def request(job, arm, watched):
    client = APIClient()
    client.force_authenticate(user=SimpleNamespace(buyer=job.buyer, is_authenticated=True))
    count = Selects()
    terminal = LastRewrite() if watched and arm in ("tag_identity", "tagged_swap", "tag_loss") else None
    connection.connection.set_trace_callback(count.trace)
    try:
        with (
            connection.execute_wrapper(count),
            observe(Orders, Order) if watched else nullcontext() as trace,
            controls.apply(job, arm, terminal) as changes,
        ):
            response = client.get(job.url, HTTP_ACCEPT="application/json")
    finally:
        connection.connection.set_trace_callback(None)
    require(not count.unrecognized and count.driver == count.orm, "SQL counters disagree")
    require(response.status_code == 200 and response["Content-Type"] == "application/json", "Bad GET")
    controls.verify(job, arm, changes)
    rendered = unpack(json.loads(response.content, object_pairs_hook=unique), job)
    serialized = unpack(response.data, job)
    if trace is None:
        return response.content, count.orm, None

    controls.withhold(job, arm, trace)
    decisions = tuple(
        classify(trace, job.buyer, row.order, row.pence, field, final, response.accepted_renderer)
        for row, field, final in zip(job.rows, serialized, rendered, strict=True)
    )
    if terminal is not None:
        fields = tuple(
            (row.order, value, check[3])
            for row, value, check in zip(job.rows, serialized, decisions, strict=True)
        )
        bindings = terminal.sources(fields, response.content)
        decisions = tuple(
            combine_terminal(check, row.order, bindings.get(row.order))
            for row, check in zip(job.rows, decisions, strict=True)
        )
    # The control's ground truth is withheld from all three checks.
    moved = {label: source for label, source in changes if label != source}
    displaced = tuple(row.order in moved for row in job.rows)
    prices = {row.order: row.pence for row in (*job.rows, *job.pair)}
    planned = tuple(prices[moved.get(row.order, row.order)] for row in job.rows)
    require(rendered == planned, "Final JSON differs from the intervention")
    for row, decision in zip(job.rows, decisions, strict=True):
        expected = row.order
        if arm in ("equal_swap", "different_swap", "partial_swap", "tagged_swap"):
            expected = moved.get(row.order, expected)
        if (
            arm == "detached"
            or (arm in ("partial_swap", "missing_event") and row == job.pair[0])
            or (arm == "tag_loss" and row in job.pair)
        ):
            expected = None
        require(decision[3] == expected, "Bound key differs from the independent intervention")
    keys = [key for _, key, _, _ in trace.loaded]
    scope = {row.order for row in job.rows}
    require(scope <= set(keys), "Missing a materialized order")
    surplus = sum(key not in scope for key in keys)
    return response.content, count.orm, (decisions, displaced, len(keys), surplus, len(trace.prices))


def combine_terminal(check, order, final_source):
    reply, field, _, _ = check
    outcome = "review" if final_source is None else "pass" if final_source == order else "fail"
    return reply, field, "fail" if reply == "fail" else outcome, final_source


def paired(job, arm, watched_first):
    first = request(job, arm, watched_first)
    second = request(job, arm, not watched_first)
    plain, watched = (second, first) if watched_first else (first, second)
    require(plain[0] == watched[0], "Tracing changed the response bytes")
    return Observation(*watched[2], plain[1], watched[1])


def counts(labels):
    counter = Counter(labels)
    return {state: counter[state] for state in ("pass", "fail", "review")}


def verdict(labels):
    kinds = set(labels)
    if "fail" in kinds:
        return "fail"
    return "pass" if kinds == {"pass"} else "review"


def summarize(first, second):
    require(first and first == second, "Repeated request decisions or counts differ")
    cells = [pair for row in first for pair in zip(row.checks, row.rebound, strict=True)]
    both = first + second
    return {
        "requests": len(first),
        "cells": len(cells),
        "rebound": sum(changed for _, changed in cells),
        "loaded_models": sum(row.loaded for row in first),
        "extra_models": sum(row.surplus for row in first),
        "recorded_prices": sum(row.recorded for row in first),
        "checks": {
            name: {
                "requests": counts(verdict(cell[i] for cell in row.checks) for row in first),
                "cells": counts(cell[i] for cell, _ in cells),
                "rebound": counts(cell[i] for cell, changed in cells if changed),
            }
            for i, name in enumerate(STAGES)
        },
        "sql": {
            "pairs": len(both),
            "plain_selects": sum(row.plain for row in both),
            "observed_selects": sum(row.watched for row in both),
            "pairs_with_delta": sum(row.plain != row.watched for row in both),
        },
    }


def replay(arm, jobs):
    return summarize(*([paired(job, arm, first) for job in jobs] for first in (False, True)))
