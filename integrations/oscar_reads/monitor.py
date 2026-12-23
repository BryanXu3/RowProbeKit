"""Observe rows fetched on one trusted, single-threaded, read-only Oscar connection.

Create and consume all cursors inside watch(). Existing cursors, cursor-level
overrides, other connections, and changes undone between checks can escape
observation. The caller controls the projection: a forged number alias can
misidentify a row. Database scans and unfetched rows are outside this boundary.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field


@dataclass(slots=True)
class Reads:
    """Each delivered row contributes a known order alias or None."""

    rows: list[str | None] = field(default_factory=list)
    complete: bool = True


@contextmanager
def watch(raw: sqlite3.Connection, known: frozenset[str]) -> Iterator[Reads]:
    """Temporarily observe tuple deliveries without issuing SQL or changing values."""
    if raw.row_factory is not None or raw.text_factory is not str:
        raise ValueError("Expected the default SQLite row and text factories")
    read = Reads()

    def capture(cursor, row):
        if len(read.rows) >= 256:
            read.complete = False
            raise OverflowError("Oscar observation exceeds 256 rows")
        if raw.row_factory is not cursor.row_factory or raw.text_factory is not str:
            read.complete = False
        indices = [
            i for i, col in enumerate(cursor.description) if col[0].isascii() and col[0].lower() == "number"
        ]
        alias = row[indices[0]] if len(indices) == 1 and raw.text_factory is str else None
        read.rows.append(alias if type(alias) is str and alias in known else None)
        return row

    raw.row_factory = capture
    try:
        yield read
    except BaseException:
        read.complete = False
        raise
    finally:
        if raw.row_factory is not capture or raw.text_factory is not str:
            read.complete = False
        raw.row_factory = None
        raw.text_factory = str
