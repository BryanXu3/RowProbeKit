"""Build or verify the offline entry points from local, executable fixtures."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from examples.stock import evaluate  # noqa: E402
from experiments.entitlements import followup, showcase  # noqa: E402
from experiments.entitlements.replay import experiment as independent  # noqa: E402
from experiments.retail import replay  # noqa: E402
from experiments.sensitivity.study import study  # noqa: E402
from rowprobekit import __version__, alias_pair, canonical, parse_grants, validate_review  # noqa: E402
from rowprobekit.history_output import history_assets  # noqa: E402
from rowprobekit.output import _html  # noqa: E402
from rowprobekit.receipts import desk_assets  # noqa: E402
from rowprobekit.showcase import _demonstration, demo, runs  # noqa: E402
from rowprobekit.wire import validate_report  # noqa: E402
from scripts.guide import build_guide  # noqa: E402
from scripts.history_pages import history_pages  # noqa: E402
from scripts.query_pages import query_data  # noqa: E402
from scripts.shop_pages import shop_pages  # noqa: E402
from scripts.tenant_pages import tenant_pages  # noqa: E402


def observations():
    """Project only the public synthetic fields we intend to display.

    Re-run the SQL, including the uninstrumented path, on every build. Keep
    the seed's group labels separate from the detector's actual judgments.
    """
    seed = json.loads(replay.SEED.read_bytes())
    pairs = replay.describe(seed)
    if (
        len(pairs) != 16
        or any(
            sum(p["detected"][i] for p in pairs if p["group"] != "normal") != count
            for i, count in enumerate((4, 8, 12))
        )
        or any(any(p["detected"]) for p in pairs if p["group"] == "normal")
    ):
        raise ValueError("The reported numbers have changed. Review the text and chart.")
    trials = study()
    if trials != json.loads((ROOT / "experiments/sensitivity/results.json").read_bytes()):
        raise ValueError("The sensitivity experiment needs review")
    original, _ = independent()
    extra = followup.study()
    folder = ROOT / "experiments/entitlements"
    for name, data in (("results", original), ("followup", extra)):
        if data != json.loads((folder / (name + ".json")).read_bytes()):
            raise ValueError("Review entitlement study results before rendering")
    snapshots = {mode: showcase.evaluate(mode) for mode in showcase.MODES}
    scores = [len(original["scores"][stage]["fault"]) for stage in ("base", "edited", "complete")]
    later = [len(extra[phase]["flagged"]["fault"]) for phase in ("standard", "literal")]
    if scores != [3, 4, 5] or later != [6, 8]:
        raise ValueError("Review entitlement page copy")
    tenant_reports, tenant_traces = tenant_pages(ROOT / "examples")
    catalog = {
        **tenant_reports,
        **{name: pair[0] for name, pair in snapshots.items()},
        "outputs": evaluate("extra-row", trace=False),
        "extra-row": evaluate("extra-row"),
        "reject-all": evaluate("reject-all"),
        "no-trace": evaluate("no-trace"),
        "scoped": evaluate("correct"),
        **json.loads((ROOT / "site/mcp-reports.json").read_bytes()),
    }
    for report in catalog.values():
        validate_report(report)
    if {key: doc["verdict"] for key, doc in catalog.items()} != {
        "tenant-first": "fail",
        "tenant-filter": "fail",
        "tenant-exact": "pass",
        "roles-merged": "fail",
        "grant-fixed": "pass",
        "reviewer-lost": "fail",
        "outputs": "pass",
        "extra-row": "fail",
        "reject-all": "fail",
        "no-trace": "review",
        "scoped": "pass",
        "renewal": "fail",
        "loan-control": "pass",
        "mask-change": "fail",
        "mask-repair": "pass",
        "mask-control": "pass",
    }:
        raise ValueError("The example gallery has changed. Review the lab's explanations.")
    release_set = json.loads((ROOT / "site/dispatch.json").read_bytes())
    dispatch = release_set["reviews"]
    profiles = release_set["coverage"]
    expectations = {
        "original": (6, 16, "pass", "pass"),
        "mapped": (7, 20, "fail", "pass"),
        "boundary": (7, 21, "fail", "fail"),
    }
    for profile, (linked, conditions, field, region) in expectations.items():
        for build, expected in (("audit_field", field), ("audit_region", region), ("compatible", "pass")):
            r = profiles[profile][build]
            validate_review(r)
            if (
                r["tools"][0]["coverage"]["linked"] != linked
                or r["behavior"]["summary"]["expected_calls_per_build"] != 2 * conditions
                or r["behavior"]["verdict"] != expected
                or r["verdict"] != ("review" if profile == "original" else expected)
            ):
                raise ValueError("Recheck the grant coverage comparison")
    for receipt in dispatch.values():
        validate_review(receipt)
    if {k: r["verdict"] for k, r in dispatch.items()} != {
        "hidden": "fail",
        "early": "pass",
        "late": "fail",
        "unseen": "review",
        "plaintext": "fail",
        "revoked": "fail",
        "expanded": "fail",
        "declaration": "review",
        "incomplete": "review",
        "reduced": "review",
        "compatible": "pass",
    }:
        raise ValueError("Recheck the dispatch demo decisions")
    for key, metric in (("early", "match"), ("late", "mismatch"), ("unseen", "unknown")):
        stats = dispatch[key]["behavior"]["summary"]["evidence"]["after"]
        if stats["refusal_rows"][metric] != 4 or stats["denials"]["match"] != 4:
            raise ValueError("Refusal evidence no longer matches the explanation")
    covers = {
        key: parse_grants((ROOT / "examples/scope" / (key + ".csv")).read_bytes())
        for key in ("approved", "candidate")
    }
    labels = [
        (ROOT / "examples/scope" / (name + ".zh.csv")).read_text(encoding="utf-8")
        for name in ("approved", "candidate")
    ]
    alias_pair(*labels)
    example = json.loads((ROOT / "examples/pickup.keys.json").read_bytes())
    scenarios = json.loads((ROOT / "experiments/adoption/followup.json").read_bytes())["scenarios"]
    query = query_data(example, scenarios)
    pickup = json.loads((ROOT / "site/pickup-reviews.json").read_bytes())
    if {k: r["verdict"] for k, r in pickup.items()} != {
        "control": "pass",
        "filter": "fail",
        "late": "fail",
        "exact_no_text": "review",
        "filter_no_text": "fail",
    }:
        raise ValueError("Recheck the MCP pickup review decisions")
    for name, receipt in pickup.items():
        validate_review(receipt)
        if name in ("control", "filter", "late"):
            # These links promise the very same fixture, calls and findings.
            method = "exact" if name == "control" else name
            trace = query["reports"][query["index"][f"same_before/4/{method}/0"]]
            if {**trace, "before": "baseline", "after": name} != receipt["behavior"]:
                raise ValueError("Direct SQLite and MCP behavior no longer match")
    retail = replay.trial(seed, True)[2]
    validate_report(retail)

    def artifact(path):
        return json.loads((ROOT / "experiments" / path).read_bytes())

    omissions = artifact("omissions/results.json")
    removal = artifact("dropin/presence.json")
    adapters = {name: item["summary"] for name, item in artifact("dropin/results.json").items()}
    if (
        omissions["expected"] != omissions["sqlite_two_passes"]
        or omissions["fixtures_by_neighbor_count"] != {"0": 26, "1": 48, "2": 42, "3": 12}
        or removal["subsets"]["match_iff_present"] != ["01"]
        or removal["changed_scored"]
        or any(x["eligible"] != x["correct"] for x in adapters.values())
    ):
        raise ValueError("Review the research page against the recorded outcomes")
    return {
        "history": history_pages(),
        "shop": shop_pages(),
        "fields": {"omissions": omissions, "removal": removal, "adapters": adapters},
        "tenants": tenant_traces,
        "retail": retail,
        "keyLab": {
            "example": example,
            "scenarios": scenarios,
            "query": query,
        },
        "desk": {**release_set, "pickup": pickup, "access": {**covers, "samples": labels}},
        "catalog": catalog,
        "permissions": {
            "example": {name: pair[1] for name, pair in snapshots.items()},
            "initial": scores,
            "followup": later,
            "budget": [
                sum(original["conditions"].values()),
                *[extra[p]["conditions"] for p in ("standard", "literal")],
            ],
            "recorded": original["recorded_calls"],
        },
        "conditions": trials["conditions"],
        "version": __version__,
        "builder": (ROOT / "site/test_rowprobe.py.txt").read_text(encoding="utf-8"),
        "pairs": pairs,
        "commit": seed["origin"]["commit"],
        "license": replay.SEED.with_name("LICENSE.sierra.txt").read_text(encoding="utf-8"),
        "digest": seed["origin"]["sha256"]["db.json"],
    }


def site() -> str:
    css, js = desk_assets()
    history_css, history_js = history_assets()
    css += "\n" + history_css
    js += "\n" + history_js
    bundle = _demonstration(*runs())
    bundle["study"] = observations()
    canonical(bundle)
    return _html(
        bundle,
        site_style=css
        + "\n"
        + "\n".join(
            (ROOT / "site" / name).read_text(encoding="utf-8")
            for name in (
                "studio.css",
                "history-lab.css",
                "sequence-values.css",
                "builder.css",
                "key-lab.css",
                "linked.css",
                "query-lab.css",
                "field-study.css",
                "tenant-sample.css",
                "shop.css",
                "amounts.css",
                "drf.css",
                "latest.css",
                "windows.css",
                "ledger.css",
            )
        ),
        site_js=js
        + "\n"
        + "\n".join(
            (ROOT / "site" / name).read_text(encoding="utf-8")
            for name in (
                "studio.js",
                "history-lab.js",
                "sequence-values.js",
                "sequence-builder.js",
                "gallery.js",
                "tenant-sample.js",
                "builder.js",
                "key-audit.js",
                "field-study.js",
                "query-lab.js",
                "key-lab.js",
                "amounts.js",
                "drf.js",
                "latest.js",
                "windows.js",
                "ledger.js",
                "shop.js",
            )
        ),
    )


def build(check: bool) -> bool:
    with TemporaryDirectory() as tmp:
        demo(tmp, fixtures=False)
        files = {ROOT / "demo" / f.name: f.read_bytes() for f in Path(tmp).iterdir()}
        files[ROOT / "index.html"] = site().encode("utf-8")
        files[ROOT / "project-docs/index.html"] = build_guide(__version__).encode("utf-8")
        stale = [f for f, data in files.items() if not f.exists() or f.read_bytes() != data]
        for f in stale:
            print("Out of date" if check else "Rebuilt", f.relative_to(ROOT))
            if not check:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(files[f])
    if not stale:
        print(
            "Offline reports, workbench and guide match fresh portable runs, documentation and the stored MCP examples. For live SDK replay use scripts/mcp_reports.py --check."
        )
    return not check or not stale


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare without writing to the repository.")
    raise SystemExit(0 if build(parser.parse_args().check) else 1)
