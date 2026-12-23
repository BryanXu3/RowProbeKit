"""Check the Oscar sample and time windows against the original UCI 352 ZIP, offline.

The XML extractor and the independent openpyxl replay both read the pinned source.
Only aggregate counts leave the audit. Temporary pair aliases never leave memory.
"""

import argparse
import hashlib
import json
from collections import Counter
from math import comb
from pathlib import Path

from rowprobekit import canonical, match_replies

from ..oscar_freshness import extract as freshness
from . import extract


class AuditError(ValueError):
    """A fixed diagnostic safe to display without the input data."""


def _check(condition, message):
    if not condition:
        raise AuditError(message)


def _match(records, limit):
    pairs = match_replies({"format": "rowprobekit/reply-pool-v1", "records": records}, limit=limit)
    counts = Counter(row["expect"]["pence"] for row in records)
    repeated = [size for size in counts.values() if size > 1]
    selected = min(limit, len(repeated))
    expected = {
        "records": len(records),
        "possible_pairs": comb(len(records), 2),
        "equal_groups": len(repeated),
        "equal_pairs": sum(comb(size, 2) for size in repeated),
        "matched_pairs": selected,
        "rotated_pairs": selected if selected > 1 else 0,
    }
    _check(canonical(pairs["summary"]) == canonical(expected), "Reply pool counts differ")
    return pairs, sum(repeated)


def check_selection(sales, sample, *, regular_pairs=64, limit=24):
    """Reproduce both pools without using extract.select or its alias map."""
    ranked = sorted(sales, key=lambda buyer: hashlib.sha256(f"oscar-order-v1/{buyer}".encode()).digest())
    records = [{"id": f"r{i}", "expect": {"pence": sales[buyer][0]}} for i, buyer in enumerate(ranked)]
    split = 2 * regular_pairs
    _check(len(ranked) >= split, "Insufficient regular pool")
    population, _ = _match(records, limit)
    remaining, tied_buyers = _match(records[split:], limit)
    regular = [[f"r{i}", f"r{i + 1}"] for i in range(0, split, 2)]
    groups = {"regular": regular, "matched": remaining["matched"], "rotated": remaining["rotated"]}

    # The checked-in aliases are dense in global rank, even when the second
    # member of an early bucket appears well after the pair selection limit.
    selected = {token for pair in regular + groups["matched"] for token in pair}
    members = [row["id"] for row in records if row["id"] in selected]
    aliases = {token: f"b{i:04d}" for i, token in enumerate(members, 1)}
    cohorts = {key: [[aliases[a], aliases[b]] for a, b in pairs] for key, pairs in groups.items()}
    _check(cohorts == sample["cohorts"], "Regular, matched or rotated pairs differ")
    selected_histories = {name: [] for name in aliases.values()}
    for row in sample["orders"]:
        _check(row["buyer"] in selected_histories, "Unexpected sample buyer")
        selected_histories[row["buyer"]].append(row["pence"])
    expected = [sales[buyer] for i, buyer in enumerate(ranked) if f"r{i}" in selected]
    _check(canonical(list(selected_histories.values())) == canonical(expected), "Order history differs")
    stats = sample["stats"]
    outside = remaining["summary"]
    regular_equal = sum(records[i]["expect"] == records[i + 1]["expect"] for i in range(0, split, 2))
    _check(
        stats["sample_buyers"] == len(members)
        and stats["eligible_buyers"] == len(ranked)
        and stats["tied_latest_values_outside_regular"] == outside["equal_groups"]
        and stats["buyers_in_those_ties"] == tied_buyers
        and stats["regular_equal"] == regular_equal,
        "Sampling counts differ",
    )
    return {
        "eligible_buyers": len(ranked),
        "eligible_pairs": population["summary"]["possible_pairs"],
        "eligible_equal_latest_pairs": population["summary"]["equal_pairs"],
        "eligible_equal_latest_groups": population["summary"]["equal_groups"],
        "outside_regular_buyers": outside["records"],
        "outside_regular_pairs": outside["possible_pairs"],
        "outside_regular_equal_latest_pairs": outside["equal_pairs"],
        "outside_regular_equal_latest_groups": outside["equal_groups"],
        "outside_regular_buyers_in_ties": tied_buyers,
        "regular_pairs": len(regular),
        "regular_equal": regular_equal,
        "matched_pairs": len(groups["matched"]),
        "rotated_pairs": len(groups["rotated"]),
    }


def audit(source: Path) -> dict:
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    _check(digest == extract.ZIP_SHA256, "Expected the original UCI 352 ZIP")

    # Defer the optional reader so the synthetic tests and --help need no extra packages.
    from . import verify_sample

    sales, stats = extract.aggregate(extract.line_items(source))
    sample = extract.sample(sales, stats)
    windows = freshness.build(source)
    for path, replay in (
        (extract.FOLDER / "sample.json", sample),
        (freshness.ROOT / "windows.json", windows),
    ):
        _check(path.read_bytes() == extract.encoded(replay).encode(), "Extracted sample or windows differ")

    counts = check_selection(sales, sample)
    static = verify_sample.verify(source, sample)
    timing = verify_sample.verify_windows(source, windows["windows"])
    population = {
        "buyers": timing["eligible_buyers"],
        "pairs": timing["eligible_pairs"],
        "equal_latest_pairs": timing["eligible_equal_latest_pairs"],
        "equal_prior_latest_buyers": timing["eligible_equal_last_two"],
        "excluded_buyers": static["sample_buyers"],
    }
    _check(canonical(population) == canonical(windows["population"]), "Population differs")
    _check(
        all(
            timing[key] == counts[key]
            for key in ("eligible_buyers", "eligible_pairs", "eligible_equal_latest_pairs")
        )
        and timing["excluded_buyers"] == static["sample_buyers"]
        and timing["held_out_buyers"] + static["sample_buyers"] == counts["eligible_buyers"]
        and timing["accepted_invoices_with_subminute_time"] == 0,
        "Independent replay differs",
    )
    return {
        **counts,
        "source_lines": static["source_lines"],
        "accepted_invoices": static["accepted_invoices"],
        "eligible_invoices": stats["eligible_invoices"],
        "eligible_equal_last_two": timing["eligible_equal_last_two"],
        "sample_buyers": static["sample_buyers"],
        "sample_orders": static["sample_orders"],
        "held_out_buyers": timing["held_out_buyers"],
        "held_out_equal_last_two": timing["held_out_equal_last_two"],
        "held_out_one_minute": timing["held_out_one_minute"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--json", action="store_true", help="Print only the verified aggregate counts")
    args, extra = parser.parse_known_args()
    if extra:
        parser.error("Unexpected arguments")
    try:
        result = audit(args.zip)
    except AuditError as error:
        raise SystemExit(str(error)) from None
    except ModuleNotFoundError:
        raise SystemExit("The independent audit requires openpyxl") from None
    except Exception:  # noqa: BLE001 - reader exceptions may contain cell values or identifiers.
        raise SystemExit("Could not verify the local ZIP, sample or time windows") from None
    if args.json:
        print(json.dumps(result, sort_keys=True))
    else:
        print("Verified UCI 352 sample, time windows and reply pairs")
        for name, count in result.items():
            print(name, count)


if __name__ == "__main__":
    main()
