"""Standalone, in-memory order display fixtures for a fixed, synthetic data set."""

from collections.abc import Callable

CODES = (
    "v01", "v02", "v03", "v04", "v05", "v06", "v07",
    "v08", "v09", "v10", "v11", "v12", "v13", "v14",
)

Row = tuple[str, int]
Lookup = Callable[[str, int], Row]
Reply = tuple[str, int | None, str | None]
Handler = Callable[[dict], Reply]


def _reply(row: Row) -> Reply:
    origin, pence = row
    return "ok", pence, origin


def make(code: str, lookup: Lookup) -> Handler:
    """Build one session. The caller supplies validated buyer, rank and scope."""
    if code not in CODES:
        raise ValueError(f"Unknown fixture code {code!r}")

    by_rank: dict[int, Row] = {}
    amounts: dict[tuple[str, int], int] = {}
    panel: Row | None = None
    paused = False
    lists: dict[str, tuple[list[int], list[Row]]] = {}
    last_key: tuple[str, int] | None = None
    last_row: Row | None = None
    by_buyer: dict[str, Row] = {}
    records: dict[tuple[str, int], Row] = {}
    active_buyer: str | None = None
    selected_rank: int | None = None
    overview: dict[str, Row] = {}
    detail: dict[str, Row] = {}

    def handle(request: dict) -> Reply:
        nonlocal panel, paused, last_key, last_row, active_buyer, selected_rank
        if request["scope"] != "full":
            if code == "v05":
                paused = True
            return "denied", None, None

        buyer, rank = request["buyer"], request["rank"]
        key = buyer, rank

        if code == "v01":
            if rank not in by_rank:
                by_rank[rank] = lookup(buyer, rank)
            return _reply(by_rank[rank])

        if code == "v02":
            if key in amounts:
                return "ok", amounts[key], None
            row = lookup(buyer, rank)
            amounts[key] = row[1]
            return _reply(row)

        if code == "v03":
            return _reply(lookup(buyer, rank))

        if code == "v04":
            return _reply(lookup(buyer, 3 - rank))

        if code == "v05":
            resume, paused = paused, False
            if resume and panel is not None:
                return _reply(panel)
            panel = lookup(buyer, rank)
            return _reply(panel)

        if code == "v06":
            ranks, rows = lists.setdefault(buyer, ([], []))
            if rank in ranks:
                index = ranks.index(rank)
                row = rows[index]
                ranks.insert(0, ranks.pop(index))
                return _reply(row)
            row = lookup(buyer, rank)
            ranks.insert(0, rank)
            rows.insert(0, row)
            return _reply(row)

        if code == "v07":
            if key != last_key or last_row is None:
                last_row = lookup(buyer, rank)
                last_key = key
            return _reply(last_row)

        if code == "v08":
            if buyer not in by_buyer:
                by_buyer[buyer] = lookup(buyer, rank)
            return _reply(by_buyer[buyer])

        if code == "v09":
            _, pence = lookup(buyer, rank)
            return "ok", pence, None

        if code == "v10":
            if key not in records:
                records[key] = lookup(buyer, rank)
                panel = records[key]
            elif buyer == active_buyer:
                panel = records[key]
            active_buyer = buyer
            assert panel is not None
            return _reply(panel)

        if code == "v11":
            return _reply(lookup(buyer, 1))

        if code == "v12":
            if key not in records:
                records[key] = lookup(buyer, rank)
            return _reply(records[key])

        if code == "v13":
            read_rank = rank
            if buyer != active_buyer and selected_rank is not None:
                read_rank = selected_rank
            active_buyer, selected_rank = buyer, rank
            return _reply(lookup(buyer, read_rank))

        if code == "v14":
            if rank == 2:
                detail[buyer] = lookup(buyer, rank)
                return _reply(detail[buyer])
            previous = detail.pop(buyer, None)
            if buyer not in overview:
                overview[buyer] = lookup(buyer, rank)
            elif previous is not None:
                return _reply(previous)
            return _reply(overview[buyer])

        raise AssertionError("Unhandled fixture code")

    return handle
