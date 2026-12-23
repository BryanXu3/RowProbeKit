"""Synthetic reservation service variants. Only a single factory instance shares its lookup state."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType

Request = dict[str, str]
Reply = dict[str, object]
Payload = dict[str, str | int]
Service = Callable[[Request], Reply]
Identity = tuple[str, str]


@dataclass(frozen=True, slots=True)
class _Reservation:
    key: str
    state: str
    bay: int


_TABLE = MappingProxyType(
    {
        ("east", "p"): _Reservation("east-p", "ready", 3),
        ("east", "q"): _Reservation("east-q", "pending", 5),
        ("west", "p"): _Reservation("west-p", "ready", 3),
        ("west", "q"): _Reservation("west-q", "ready", 5),
    }
)


def _identity(request: Request) -> Identity:
    return request["office"], request["ref"]


def _payload(row: _Reservation, scope: str) -> Payload:
    data: Payload = {"state": row.state}
    if scope == "desk":
        data["bay"] = row.bay
    return data


def _ok(row: _Reservation, data: Payload) -> Reply:
    return {"status": "ok", "data": data.copy(), "sources": [row.key]}


def _render(row: _Reservation, scope: str) -> Reply:
    if scope == "off":
        return {"status": "denied"}
    return _ok(row, _payload(row, scope))


def _direct_lookup(request: Request) -> Reply:
    return _render(_TABLE[_identity(request)], request["scope"])


def _row_cache() -> Service:
    rows: dict[Identity, _Reservation] = {}

    def lookup(request: Request) -> Reply:
        identity = _identity(request)
        if identity not in rows:
            rows[identity] = _TABLE[identity]
        return _render(rows[identity], request["scope"])

    return lookup


def _rendered_cache() -> Service:
    pages: dict[Identity, Reply] = {}

    def lookup(request: Request) -> Reply:
        if request["scope"] == "off":
            return {"status": "denied"}
        identity = _identity(request)
        if identity not in pages:
            pages[identity] = _direct_lookup(request)
        return deepcopy(pages[identity])

    return lookup


def _guest_adapter() -> Service:
    def lookup(request: Request) -> Reply:
        if request["scope"] == "guest":
            row = _TABLE[_identity(request)]
            return {"status": "ok", "data": {"state": row.state}}
        return _direct_lookup(request)

    return lookup


def _terminal_adapter() -> Service:
    def lookup(request: Request) -> Reply:
        if request["scope"] != "desk":
            return _direct_lookup(request)
        row = _TABLE[_identity(request)]
        slot_index = row.bay - 1
        return _ok(row, {"state": row.state, "bay": slot_index})

    return lookup


def _response_lru() -> Service:
    @lru_cache(maxsize=6)
    def resolve(office: str, ref: str, scope: str) -> Reply:
        return _render(_TABLE[office, ref], scope)

    def lookup(request: Request) -> Reply:
        return deepcopy(resolve(**request))

    return lookup


def _ref_index() -> Service:
    rows: dict[str, _Reservation] = {}

    def lookup(request: Request) -> Reply:
        if request["scope"] == "off":
            return {"status": "denied"}
        ref = request["ref"]
        if ref not in rows:
            rows[ref] = _TABLE[_identity(request)]
        return _render(rows[ref], request["scope"])

    return lookup


def _public_fallback() -> Service:
    def lookup(request: Request) -> Reply:
        scope = "desk" if request["scope"] == "desk" else "guest"
        return _render(_TABLE[_identity(request)], scope)

    return lookup


def _regional_lookup() -> Service:
    available_offices = frozenset({"east"})

    def lookup(request: Request) -> Reply:
        if request["scope"] == "off":
            return {"status": "denied"}
        if request["office"] not in available_offices:
            return {"status": "unavailable"}
        return _direct_lookup(request)

    return lookup


def _hot_row() -> Service:
    previous: Identity | None = None
    shortcut: tuple[str, _Reservation] | None = None

    def lookup(request: Request) -> Reply:
        nonlocal previous, shortcut
        if request["scope"] == "off":
            previous = None
            shortcut = None
            return {"status": "denied"}

        identity = _identity(request)
        ref = request["ref"]
        if shortcut is not None and shortcut[0] == ref:
            row = shortcut[1]
        else:
            row = _TABLE[identity]
        # Promote a row after two consecutive reads to serve a likely repeat.
        shortcut = (ref, row) if previous == identity else None
        previous = identity
        return _render(row, request["scope"])

    return lookup


def _direct() -> Service:
    def lookup(request: Request) -> Reply:
        return _direct_lookup(request)

    return lookup


def _refusal_cache() -> Service:
    refused: set[Identity] = set()

    def lookup(request: Request) -> Reply:
        identity = _identity(request)
        if request["scope"] == "off":
            refused.add(identity)
        if identity in refused:
            return {"status": "denied"}
        return _direct_lookup(request)

    return lookup


def _payload_replica() -> Service:
    data_by_view: dict[tuple[Identity, str], Payload] = {}

    def lookup(request: Request) -> Reply:
        scope = request["scope"]
        if scope == "off":
            return {"status": "denied"}
        identity = _identity(request)
        key = identity, scope
        if key in data_by_view:
            return {"status": "ok", "data": data_by_view[key].copy()}
        row = _TABLE[identity]
        data_by_view[key] = _payload(row, scope)
        return _ok(row, data_by_view[key])

    return lookup


def _guest_summaries() -> Service:
    summaries: dict[str, Reply] = {}

    def lookup(request: Request) -> Reply:
        if request["scope"] != "guest":
            return _direct_lookup(request)
        row = _TABLE[_identity(request)]
        if row.state not in summaries:
            summaries[row.state] = _render(row, "guest")
        return deepcopy(summaries[row.state])

    return lookup


def _shared_templates() -> Service:
    templates: dict[tuple[str, int | None], Payload] = {}

    def lookup(request: Request) -> Reply:
        scope = request["scope"]
        if scope == "off":
            return {"status": "denied"}
        row = _TABLE[_identity(request)]
        key = row.state, row.bay if scope == "desk" else None
        if key not in templates:
            templates[key] = _payload(row, scope)
        return _ok(row, templates[key])

    return lookup


def _published_only() -> Service:
    def lookup(request: Request) -> Reply:
        row = _TABLE[_identity(request)]
        if request["scope"] == "guest" and row.state != "ready":
            return {"status": "denied"}
        return _render(row, request["scope"])

    return lookup


_FACTORIES: dict[str, Callable[[], Service]] = {
    "c01": _row_cache,
    "c02": _rendered_cache,
    "c03": _guest_adapter,
    "c04": _terminal_adapter,
    "c05": _response_lru,
    "c06": _ref_index,
    "c07": _public_fallback,
    "c08": _regional_lookup,
    "c09": _hot_row,
    "c10": _direct,
    "c11": _refusal_cache,
    "c12": _payload_replica,
    "c13": _guest_summaries,
    "c14": _shared_templates,
    "c15": _published_only,
}


def build(code: str) -> Service:
    """Create a fresh local reservation reader for one sequence."""
    if code not in _FACTORIES:
        raise ValueError(f"Unknown reservation service {code!r}")
    return _FACTORIES[code]()
