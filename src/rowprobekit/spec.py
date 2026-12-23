"""Strict, small, deterministic contracts and capture files for synthetic fixtures."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

SPEC = "rowprobekit/v1"
CAPTURE = "rowprobekit/capture-v1"
REPORT = "rowprobekit/report-v1"
OBSERVED_REPORT = "rowprobekit/report-v2"
FETCH_REPORT = "rowprobekit/report-v3"
MAX_FETCHES = 65536
BASE = "base"
ATTEMPTS = (1, 2)
LIMIT = 8 * 1024 * 1024
MAX_WORLDS = 1024
_ID = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}")
Obj = dict[str, Any]


class InputError(ValueError):
    """An input failed validation. Messages never interpolate user data."""


def require(ok: bool, message: str) -> None:
    if not ok:
        raise InputError(message)


def valid_id(value: object) -> bool:
    return type(value) is str and bool(_ID.fullmatch(value))


def _primitive(value: object, depth: int = 0) -> int:
    """Check shape and bound expansion of aliased Python data before encoding.

    Count a lower bound here. The actual UTF-8 length is checked after JSON
    escaping. A repeated large field must not trigger an unbounded allocation.
    """
    require(depth <= 24, "JSON nesting exceeds the supported depth")
    if type(value) is dict:
        size = 2
        for key, item in value.items():
            require(type(key) is str, "JSON object keys must be strings")
            size += len(key) + 3 + _primitive(item, depth + 1)
            require(size <= LIMIT, "Document exceeds 8 MiB")
        return size
    if type(value) is list:
        size = 2
        for item in value:
            size += _primitive(item, depth + 1)
            require(size <= LIMIT, "Document exceeds 8 MiB")
        return size
    if type(value) is int:
        require(abs(value) <= 9007199254740991, "Use a string for integers outside the JSON safe range")
        return 1
    if type(value) is str:
        require(len(value) <= LIMIT, "Document exceeds 8 MiB")
        return len(value) + 2
    if value is None or type(value) is bool:
        return 4
    raise InputError("Expected JSON primitives. Encode decimals and timestamps as strings")


def canonical(value: object) -> bytes:
    """Type-strict equality for JSON, including false vs 0. Array order matters."""
    _primitive(value)
    try:
        data = json.dumps(
            value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        raise InputError("Invalid UTF-8 or JSON") from None
    require(len(data) <= LIMIT, "Document exceeds 8 MiB")
    return data


def freeze(value: object) -> bytes:
    """Keep insertion order when copying data for the application."""
    canonical(value)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _pairs(entries: list[tuple[str, object]]) -> Obj:
    result: Obj = {}
    for name, item in entries:
        require(name not in result, "Duplicate JSON member")
        result[name] = item
    return result


def loads(data: bytes | str) -> Obj:
    try:
        if isinstance(data, str):
            data = data.encode("utf-8")
        require(isinstance(data, bytes), "Expected JSON text")
        require(len(data) <= LIMIT, "Document exceeds 8 MiB")
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs)
        require(type(value) is dict, "Expected a JSON object")
        canonical(value)
        return value
    except InputError:
        raise
    except (ValueError, TypeError, RecursionError):
        raise InputError("Invalid UTF-8 or JSON") from None


def load(path: str | Path) -> Obj:
    try:
        with Path(path).open("rb") as fh:
            return loads(fh.read(LIMIT + 1))
    except OSError:
        raise InputError("Cannot read local JSON input") from None


def keys(obj: object, needed: set[str], optional: set[str] | None = None) -> None:
    require(type(obj) is dict, "Expected a JSON object")
    actual = set(obj)
    require(
        needed <= actual <= needed.union(optional or set()), "Missing or unexpected contract or capture key"
    )


def sources(value: object, *, allow_empty: bool) -> None:
    require(type(value) is list and (allow_empty or len(value) > 0), "Invalid source list")
    require(all(valid_id(s) for s in value), "Invalid source identifier")
    require(len(set(value)) == len(value), "Duplicate source identifier")


def validate(spec: Obj) -> str:
    """Check the whole manifest and return its canonical SHA-256 fingerprint."""
    raw = canonical(spec)
    keys(spec, {"format", "name", "cases"}, {"fixture_sha256"})
    if "fixture_sha256" in spec:
        token = spec["fixture_sha256"]
        require(
            type(token) is str and re.fullmatch(r"[0-9a-f]{64}", token) is not None,
            "Expected a lowercase SHA-256 fixture digest",
        )
    require(
        spec["format"] == SPEC and valid_id(spec["name"]), "Expected rowprobekit/v1 and a suite identifier"
    )
    require(type(spec["cases"]) is list and bool(spec["cases"]), "Expected at least one case")
    seen = set()
    size = 0
    for case in spec["cases"]:
        keys(case, {"id", "tool", "args", "expect", "probes"}, {"sources", "track_fetches"})
        require(valid_id(case["id"]) and case["id"] not in seen, "Invalid or duplicate case id")
        seen.add(case["id"])
        require(valid_id(case["tool"]) and type(case["args"]) is dict, "Invalid tool or args")
        require(type(case["expect"]) is dict and bool(case["expect"]), "Expected a nonempty output object")
        if "sources" in case:
            sources(case["sources"], allow_empty=False)
        if "track_fetches" in case:
            require(
                case["track_fetches"] is True and "sources" in case and len(case["sources"]) <= MAX_FETCHES,
                "Detailed observations require expected source identifiers",
            )
        require(type(case["probes"]) is list, "Expected a probe list")
        counts = {BASE}
        kinds = set()
        for probe in case["probes"]:
            keys(probe, {"id", "kind"}, {"expect", "expect_no_rows"})
            require(
                valid_id(probe["id"]) and probe["id"] not in counts,
                "Duplicate, reserved or invalid probe id",
            )
            counts.add(probe["id"])
            kind = probe["kind"]
            require(kind in ("invariant", "responsive", "deny"), "Unknown probe kind")
            if "expect_no_rows" in probe:
                require(
                    kind == "deny" and probe["expect_no_rows"] is True and "sources" in case,
                    "Only traced denial probes may request an empty selection",
                )
            if case.get("track_fetches") and kind == "deny":
                require(probe.get("expect_no_rows") is True, "Tracked denials need an empty-row assertion")
            kinds.add(kind)
            if kind == "responsive":
                target = probe.get("expect")
                require(type(target) is dict and bool(target), "Responsive probes need an explicit output")
                require(canonical(target) != canonical(case["expect"]), "Responsive output must change")
            else:
                require("expect" not in probe, "Only responsive probes may override the expected output")
        require(
            {"invariant", "responsive"} <= kinds, "Each case needs both an invariant and a responsive probe"
        )
        size += len(counts)
        require(size <= MAX_WORLDS, "Too many probe contexts")
    return hashlib.sha256(raw).hexdigest()


def bind_fixture(contract: Obj, fixture: object) -> Obj:
    """Copy a contract and bind a trusted, ordered fixture definition to its digest.

    Call at capture time on each side using the actual seed/edits. Dictionary
    insertion order is preserved because row-order bugs depend on it. The
    producer is trusted. A fingerprint cannot attest what a handler executed.
    """
    validate(contract)
    token = hashlib.sha256(freeze(fixture)).hexdigest()
    require(
        contract.get("fixture_sha256", token) == token,
        "An already bound fixture differs from the supplied definition",
    )
    copy = json.loads(freeze(contract))
    copy["fixture_sha256"] = token
    validate(copy)
    return copy


def worlds(case: Obj) -> list[Obj]:
    return [{"id": BASE, "kind": BASE}, *case["probes"]]


def validate_observation(outcome: Obj) -> None:
    if type(outcome) is not dict:
        raise InputError("Expected an observation")
    status = outcome.get("status")
    require(status in ("ok", "denied", "unavailable"), "Invalid observation status")
    keys(outcome, {"status", "data"} if status == "ok" else {"status"}, {"sources", "fetch"})
    if status == "ok":
        require(type(outcome["data"]) is dict, "Output must be an object")
    if "sources" in outcome:
        require(status != "unavailable" and "fetch" not in outcome, "Conflicting source evidence")
        sources(outcome["sources"], allow_empty=True)
    if "fetch" in outcome:
        log = outcome["fetch"]
        keys(log, {"count", "unknown", "keys", "complete"})
        require(type(log["complete"]) is bool, "Invalid observer completeness flag")
        sources(log["keys"], allow_empty=True)
        count, unknown = log["count"], log["unknown"]
        require(
            type(count) is int and type(unknown) is int and 0 <= unknown <= count <= MAX_FETCHES,
            "Invalid fetched row counts",
        )
        require(
            len(log["keys"]) <= count - unknown and bool(log["keys"]) == (count > unknown),
            "Fetched row count and known identifiers disagree",
        )


def index_run(spec: Obj, digest: str, run: Obj) -> dict[tuple[str, str, int], Obj]:
    canonical(run)
    keys(run, {"format", "contract_sha256", "build", "events"})
    require(
        run["format"] == CAPTURE and run["contract_sha256"] == digest, "Capture format or contract mismatch"
    )
    require(valid_id(run["build"]), "Invalid build identifier")
    require(type(run["events"]) is list, "Expected event list")
    contexts = {(c["id"], p["id"]): p for c in spec["cases"] for p in worlds(c)}
    result = {}
    tracked = {c["id"] for c in spec["cases"] if c.get("track_fetches")}
    for event in run["events"]:
        keys(event, {"case", "probe", "attempt", "result"})
        require(valid_id(event["case"]) and valid_id(event["probe"]), "Invalid event identifier")
        require(type(event["attempt"]) is int and event["attempt"] in ATTEMPTS, "Unexpected attempt")
        key = (event["case"], event["probe"], event["attempt"])
        require(key[:2] in contexts and key not in result, "Unexpected or duplicate event")
        validate_observation(event["result"])
        if key[0] in tracked:
            require("sources" not in event["result"], "Use observed() for a tracked case")
        else:
            require("fetch" not in event["result"], "Opt into track_fetches before recording counts")
        if event["result"]["status"] == "denied" and "sources" in event["result"]:
            require(
                contexts[key[:2]].get("expect_no_rows") is True,
                "Refusal row evidence requires an explicit empty-selection probe",
            )
        result[key] = event["result"]
    return result
