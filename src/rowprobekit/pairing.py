"""Select equal-reply pairs and different-reply controls from a private local pool."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from math import comb
from pathlib import Path

from .spec import Obj, canonical, freeze, load, require, valid_id

POOL = "rowprobekit/reply-pool-v1"
PAIRS = "rowprobekit/reply-pairs-v1"


def match_replies(pool: Obj, *, limit: int = 24) -> Obj:
    """Choose the first two aliases per repeated reply in first-seen order.

    Supply one allowed query per distinct object. Unique aliases alone cannot
    establish that they refer to different objects. Keep the returned pairs
    private. Only the summary omits aliases and expected reply contents.
    """
    require(type(limit) is int and limit > 0, "Use a positive integer pair limit")
    canonical(pool)
    require(
        type(pool) is dict and pool.keys() == {"format", "records"} and pool["format"] == POOL,
        "Expected rowprobekit/reply-pool-v1 with records",
    )
    records = pool["records"]
    require(type(records) is list, "Expected a list of records")
    seen = set()
    groups: dict[bytes, tuple[int, list[str]]] = {}
    for record in records:
        require(
            type(record) is dict and record.keys() == {"id", "expect"}, "Each record needs id and expect"
        )
        alias, reply = record["id"], record["expect"]
        require(valid_id(alias) and alias not in seen, "Invalid or duplicate object alias")
        seen.add(alias)
        require(type(reply) is dict and bool(reply), "Expected a nonempty reply object")
        token = canonical(reply)
        count, first_two = groups.get(token, (0, []))
        if count < 2:
            first_two.append(alias)
        groups[token] = count + 1, first_two

    # A late second hit must not push an earlier group past the selection limit.
    matched = []
    equal_groups = equal_pairs = 0
    for count, first_two in groups.values():
        if count >= 2:
            equal_groups += 1
            equal_pairs += comb(count, 2)
            if len(matched) < limit:
                matched.append(first_two)
    rotated = []
    if len(matched) >= 2:
        rotated = [[left, matched[(i + 1) % len(matched)][1]] for i, (left, _) in enumerate(matched)]
    return {
        "format": PAIRS,
        "summary": {
            "records": len(records),
            "possible_pairs": comb(len(records), 2),
            "equal_pairs": equal_pairs,
            "equal_groups": equal_groups,
            "matched_pairs": len(matched),
            "rotated_pairs": len(rotated),
        },
        "matched": matched,
        "rotated": rotated,
    }


def _limit(text: str) -> int:
    # argparse's default type and choice errors echo the supplied text.
    try:
        return int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("Use a positive integer pair limit") from None


def _language(text: str) -> str:
    if text not in ("en", "zh"):
        raise argparse.ArgumentTypeError("Choose en or zh")
    return text


def add_pairs(subs) -> None:
    cmd = subs.add_parser(
        "pairs",
        allow_abbrev=False,
        help="Find distinct objects with identical expected replies in a private pool.",
        description=(
            "Supply one allowed query per object with a unique local alias. "
            "Select one pair per repeated reply and rotate the right side for controls. "
            "This command runs no queries. "
            "为每个对象提供一次获准查询的别名和预期回复。工具只在本地选样，默认仅显示计数。"
        ),
    )
    cmd.add_argument("pool", type=Path, help="Private local reply-pool-v1 JSON file")
    cmd.add_argument(
        "--limit", type=_limit, default=24, metavar="N", help="Maximum pairs to select (default 24)"
    )
    cmd.add_argument(
        "--lang", type=_language, metavar="{en,zh}", default="en", help="Summary language (default en)"
    )
    cmd.add_argument("--json", action="store_true", help="Print only summary counts as JSON")
    cmd.add_argument("--out", type=Path, metavar="NEW_PRIVATE.json", help="Save selected aliases privately")


def _text(counts: Obj, zh: bool) -> str:
    if zh:
        return (
            "共 {records} 个对象，可组成 {possible_pairs} 对。"
            "{equal_groups} 种预期回复出现多次，共有 {equal_pairs} 对回复相同。\n"
            "选出 {matched_pairs} 对同值样本，轮换右侧对象得到 {rotated_pairs} 对异值对照。"
        ).format(**counts)

    def count(key, noun):
        n = counts[key]
        return f"{n} {noun}" if n == 1 else f"{n} {noun}s"

    return (
        f"{count('records', 'object')}, {count('possible_pairs', 'possible pair')}. "
        f"{count('equal_pairs', 'pair')} with identical replies in {count('equal_groups', 'group')}.\n"
        f"Selected {count('matched_pairs', 'equal-reply pair')} and "
        f"{count('rotated_pairs', 'different-reply control')}."
    )


def execute_pairs(args: argparse.Namespace, write_private) -> int:
    result = match_replies(load(args.pool), limit=args.limit)
    counts = result["summary"]
    message = canonical(counts).decode("utf-8") if args.json else _text(counts, args.lang == "zh")
    if args.out:
        require(
            args.out.suffix == ".json" and not args.out.is_symlink() and not args.out.exists(),
            "Use a new .json path for private pairs",
        )
    with write_private(args.out, freeze(result) + b"\n") if args.out else nullcontext():
        print(message)
    return 0
