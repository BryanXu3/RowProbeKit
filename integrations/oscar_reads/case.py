"""Export a redacted two-attempt receipt for one service variant and cohort."""

import json

from rowprobekit import EXIT, canonical, loads

from .study import PROTOCOL, STEPS, compare, contract, ensure, inventory

FORMAT = "rowprobekit/order-reads-v1"


def receipt(group, size, mode, per_pair):
    return {
        "format": FORMAT,
        "protocol": PROTOCOL,
        "cohort": group,
        "pairs": size,
        "mode": mode,
        "sequence": list(STEPS),
        "attempts": 2,
        "per_pair": per_pair,
        "verdict": per_pair["gates"]["combined"],
    }


def run_case(args, sample, shop):
    cases = contract(sample, args.group)
    result = compare(shop, inventory(sample), args.case, cases)
    report = receipt(args.group, len(cases), args.case, result)
    if args.verify:
        ensure(args.verify.is_file() and not args.verify.is_symlink(), "Select a local JSON receipt")
        with args.verify.open("rb") as source:
            raw = source.read(65537)
        ensure(len(raw) <= 65536, "Receipt is too large")
        ensure(canonical(loads(raw)) == canonical(report), "Receipt and local replay disagree")
    if args.out:
        with args.out.open("xb") as output:
            output.write((json.dumps(report, indent=2, sort_keys=True) + "\n").encode())
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print("OK · receipt reproduced" if args.verify else "Live Oscar replay")
        print(f"{args.group} · {len(cases)} pairs · {args.case} · {report['verdict'].upper()}")
        print("Per pair, both attempts combined")
        for pos, row in zip(STEPS, result["steps"], strict=True):
            print(
                f"{pos:<9}  {row['selects']} SELECT  {row['rows']} rows  {row['hits']} hits  {row['gates']['combined']}"
            )
    return EXIT[report["verdict"]]
