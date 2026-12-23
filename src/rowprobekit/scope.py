"""Compare explicit, offline grant lists. Use public aliases only, as reports retain them."""

from __future__ import annotations

from collections.abc import Iterable

from .spec import InputError, Obj, canonical, require, valid_id

DIMENSIONS = ("role", "system", "feature", "field", "action", "region")
MAX_ROWS = 4096
MAX_BYTES = 2 * 1024 * 1024
_NAMES = frozenset(DIMENSIONS)
Grant = dict[str, str]
_Key = tuple[str, ...]


def _grant_set(rows: list[Grant]) -> set[_Key]:
    require(type(rows) is list, "Expected a list of grants")
    require(len(rows) <= MAX_ROWS, "Grant list exceeds 4096 rows")
    grants = set()
    for row in rows:
        require(
            type(row) is dict and all(type(k) is str for k in row) and row.keys() == _NAMES,
            "Expected exactly the six grant dimensions",
        )
        key = tuple(row[k] for k in DIMENSIONS)
        require(all(valid_id(value) for value in key), "Expected public grant aliases")
        require(key not in grants, "Duplicate grant")
        grants.add(key)
    return grants


def _records(keys: Iterable[_Key]) -> list[Grant]:
    return [dict(zip(DIMENSIONS, key, strict=True)) for key in sorted(keys)]


def normalize_grants(rows: list[Grant]) -> list[Grant]:
    """Validate exact, case-sensitive grants and return independent rows in tuple order."""
    return _records(_grant_set(rows))


def _cells(line: str) -> list[str]:
    # Quotes can only wrap a whole alias. No legal alias contains a comma, quote or newline.
    parts = line.split(",", len(DIMENSIONS))
    require(len(parts) == len(DIMENSIONS), "Expected six columns per grant CSV record")
    return [p[1:-1] if p.startswith('"') and p.endswith('"') else p for p in parts]


def parse_grants(data: bytes | str) -> list[Grant]:
    """Read the UTF-8 grant CSV subset. A header alone represents an empty list."""
    require(type(data) in (bytes, str), "Expected grant CSV text")
    require(len(data) <= MAX_BYTES, "Grant CSV exceeds 2 MiB")
    try:
        raw = data.encode("utf-8") if isinstance(data, str) else data
        require(len(raw) <= MAX_BYTES, "Grant CSV exceeds 2 MiB")
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise InputError("Expected UTF-8 grant CSV") from None
    lines = text.replace("\r\n", "\n").removesuffix("\n").split("\n", MAX_ROWS + 1)
    require(len(lines) <= MAX_ROWS + 1, "Grant list exceeds 4096 rows")
    header = _cells(lines[0])
    require(set(header) == _NAMES, "Expected each grant dimension once in the header")
    return normalize_grants([dict(zip(header, _cells(line), strict=True)) for line in lines[1:]])


def diff_grants(approved: list[Grant], candidate: list[Grant]) -> Obj:
    """Flag any new tuple. Column membership only explains a subset of additions."""
    before, after = _grant_set(approved), _grant_set(candidate)
    added, removed = after - before, before - after
    columns = [{key[i] for key in before} for i in range(len(DIMENSIONS))]
    recombined = (key for key in added if all(value in columns[i] for i, value in enumerate(key)))
    verdict = "fail" if added else "review" if removed or not before else "pass"
    report = {
        "format": "rowprobekit/access-diff-v1",
        "approved": len(before),
        "candidate": len(after),
        "retained": len(before & after),
        "added": _records(added),
        "removed": _records(removed),
        "recombined": _records(recombined),
        "verdict": verdict,
    }
    canonical(report)
    return report
