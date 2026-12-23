"""Opt-in, in-memory conversion of two local grant inventories to public-format codes."""

from __future__ import annotations

import re

from .scope import DIMENSIONS, MAX_BYTES, MAX_ROWS, Grant, _cells, normalize_grants
from .spec import InputError, Obj, require

_ZH = dict(zip(("角色", "系统", "功能", "字段", "操作", "地区"), DIMENSIONS, strict=True))
_LABEL = re.compile(r"[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff _./()（）-]{0,63}")


def _read(data: bytes | str) -> list[Grant]:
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
    if set(header) == _ZH.keys():
        header = [_ZH[name] for name in header]
    require(set(header) == set(DIMENSIONS), "Expected an all-English or all-Chinese grant header")

    rows = []
    for number, line in enumerate(lines[1:], 2):
        values = _cells(line)
        require(
            all(_LABEL.fullmatch(v) and not v.endswith(" ") for v in values),
            f"Invalid local grant label on line {number}",
        )
        rows.append(dict(zip(header, values, strict=True)))
    return rows


def alias_pair(approved: bytes | str, candidate: bytes | str) -> Obj:
    """Replace labels using one dictionary per dimension over this pair of files.

    Codes depend on the joint vocabulary and must never be reused across batches.
    This reversible substitution does not guarantee anonymity. Keep the returned
    aliases dictionary private in memory. Only pass approved and candidate to diff_grants.
    """
    left, right = _read(approved), _read(candidate)
    both = left + right
    aliases = {}
    lookup = {}
    for dim in DIMENSIONS:
        labels = sorted({row[dim] for row in both})
        aliases[dim] = {f"{dim}-{i:04d}": value for i, value in enumerate(labels, 1)}
        lookup[dim] = {value: code for code, value in aliases[dim].items()}

    def encode(rows: list[Grant]) -> list[Grant]:
        # Each column map is injective, so the strict normalizer also detects duplicate source rows.
        return normalize_grants([{dim: lookup[dim][row[dim]] for dim in DIMENSIONS} for row in rows])

    return {"approved": encode(left), "candidate": encode(right), "aliases": aliases}
