"""Offline acceptance of the linked study, from a checkout or an unpacked static site.

Run with Python 3.11+, Playwright and a local browser. Only open a trusted build.
No external calls, browser storage or captures are required.
"""

from __future__ import annotations

import argparse
import json
from itertools import product
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WIDTHS = (1440, 981, 810, 390, 320)


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def labels(name, lang):
    words = {
        None: ("Denied", "已拒绝"),
        "north": ("North", "北区"),
        "south": ("South", "南区"),
        "fixture": ("Fixture", "样例记录"),
        "other": ("Other", "其他记录"),
        "missing": ("Missing", "缺失"),
    }
    return words[name][lang == "zh"] if name in words else name


def assert_layout(page, name):
    errors = page.evaluate("""() => {
      const issues = [];
      if (document.documentElement.scrollWidth > innerWidth + 1) issues.push("page");
      for (const el of document.querySelectorAll('button, h1, h2, .pair, .step, .badge, summary, .tape, .facts')) {
        if (el.clientWidth && el.scrollWidth > el.clientWidth+2 && getComputedStyle(el).overflowX!=='auto')
          issues.push([el.tagName, el.className, el.textContent.slice(0,36),el.scrollWidth-el.clientWidth]);
      }
      return issues;
    }""")
    check(not errors, (name, errors))


def assert_record(page, path, sample, lang):
    # Compare the UI to an independent positional projection of the saved evidence.
    first = next((i for i, (ok, a, b) in enumerate(sample["trace"]) if not ok or a != b), len(path) - 1)
    _, expected, observed = sample["trace"][first]
    expect(page.locator(".answer-top code")).to_have_text(path[first])
    expect(page.locator(".pair strong")).to_have_text([labels(i, lang) for i in (expected, observed)])
    expect(page.locator(".answer." + sample["outcome"])).to_be_visible()
    expect(page.locator(".tape [aria-pressed=true] b, .tape .last b")).to_have_text(list(path))
    expect(page.locator("#trace tbody th code")).to_have_text(list(path))
    expect(page.locator("#catalog [aria-pressed=true] code")).to_have_text(list(path))


def masks(page, base, key, case, lang):
    n = len(case["prefix"]) - 1
    by_path = {tuple(x["path"]): x for x in case["sequences"]}
    counts = dict.fromkeys(by_path, 0)
    for mask in product("01", repeat=n):
        path = tuple(k for k, keep in zip(case["prefix"], (*mask, "1"), strict=True) if keep == "1")
        counts[path] += 1
        page.goto(base + "-" + "".join(mask))
        expect(page.locator("html")).to_have_attribute("lang", "zh-CN" if lang == "zh" else "en")
        expect(page.locator(".casebar nav [aria-current]")).to_have_attribute(
            "href", "#" + base.split("#")[1]
        )
        expect(page.locator("[data-step]")).to_have_count(n)
        selected = page.locator("[data-step]").evaluate_all(
            "rows => rows.map(r => r.getAttribute('aria-pressed')==='true'?'1':'0').join('')"
        )
        check(selected == "".join(mask), (key, selected, mask))
        expect(page.locator("#cli")).to_have_text(
            f"python3 -I -S -B research/trigger_sets/run.py --case {key} --keep {''.join(mask)}"
        )
        assert_record(page, path, by_path[path], lang)
        expect(page.locator("[data-min][aria-pressed=true]")).to_have_count(
            int(list(path) in case["minimal"])
        )
        for pos in range(n):
            other = list(mask)
            other[pos] = "0" if mask[pos] == "1" else "1"
            alt = tuple(a for a, keep in zip(case["prefix"], (*other, "1"), strict=True) if keep == "1")
            expect(page.locator(f"[data-edit='{pos}'] .badge.{by_path[alt]['outcome']}")).to_have_count(1)
    check(all(counts[p] == v["positions"] for p, v in by_path.items()), "Position count mismatch")
    return sum(counts.values())


def interactions(page, base, data, width, lang):
    suffix = "-zh" if lang == "zh" else ""
    page.set_viewport_size({"width": width, "height": 920})
    for key, case in data["cases"].items():
        page.goto(base + "#" + key + suffix)
        expect(page.locator(".answer.same")).to_be_visible()
        expect(page.locator("#catalog [data-row]")).to_have_count(len(case["sequences"]))
        for el in page.locator("details > summary").all():
            el.click()
        assert_layout(page, (width, lang, key))
    page.goto(base + "#v05" + suffix)
    page.locator("[data-min='0']").click()
    expect(page.locator("[data-min='0']")).to_have_attribute("aria-pressed", "true")
    check(page.url.endswith(suffix + "-1100"), page.url)
    page.locator("[data-edit='2']").click()
    expect(page.locator(".answer.pass")).to_be_visible()
    page.locator("[data-step='2']").click()
    expect(page.locator(".answer.same")).to_be_visible()
    page.locator("#lang").click()
    check(page.url.endswith(("-zh" if not suffix else "") + "-1100"), page.url)
    page.reload()
    expect(page.locator("[data-min='0']")).to_have_attribute("aria-pressed", "true")
    page.locator("#lang").click()
    page.locator("[data-op=reset]").click()
    expect(page.locator(".tape [aria-pressed=true]")).to_have_count(4)
    page.locator("#catalog summary").click()
    page.locator("[data-row='0']").click()
    expect(page.locator(".answer.pass")).to_be_visible()
    expect(page.locator("#catalog[open]")).to_have_count(1)
    if page.locator("select[name=fixture]").is_visible():
        page.select_option("select[name=fixture]", "repeat")
    else:
        page.locator(f".casebar a[href='#repeat{suffix}']").click()
    for name, row in data["mcp"].items():
        page.locator(f"[data-budget='{name}']").click()
        values = [row["verdict"].upper(), str(row["opened"]), str(row["calls"])]
        expect(page.locator(".budget-metrics b").nth(2)).to_have_text(values[2])
        check(page.locator(".budget-metrics b").all_text_contents()[:3] == values, (name, values))
        assert_layout(page, (name, width, lang))
    page.goto(base + "#uncertain" + suffix)
    page.locator("[data-mask]").click()
    expect(page.locator(".answer.unknown")).to_be_visible()
    expect(page.locator("[data-min]")).to_have_count(0)
    page.goto(base + "#v05" + suffix + "-001")
    expect(page.locator(".unavailable")).to_be_visible()
    expect(page.locator(".answer")).to_have_count(0)


def transfer(page, url, records, width, lang):
    suffix = "-zh" if lang == "zh" else ""
    base = url + "#transfer" + suffix
    case = records["example"]
    page.goto(url + "#v05" + suffix)
    if page.locator("select[name=fixture]").is_visible():
        page.select_option("select[name=fixture]", "transfer")
    else:
        page.locator(f".casebar a[href='#transfer{suffix}']").click()
    expect(page).to_have_url(base)
    expect(page.locator("[data-policy=minimal]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".trial-table tbody code")).to_have_text(case["session"])
    for col, impl in enumerate((case["training"], case["held"]), start=2):
        for row, (ok, wanted, actual) in enumerate(case["traces"][impl], start=1):
            cell = page.locator(f".trial-table tbody tr:nth-child({row}) td:nth-child({col})")
            if ok and wanted == actual:
                expect(cell).to_have_text(labels(actual, lang))
                expect(cell.locator("b")).to_have_count(0)
            else:
                expect(cell.locator("b")).to_have_text(actual)
                expect(cell.locator("span")).to_contain_text(wanted)
    page.locator("#replay summary").click()
    expect(page.locator("#cli")).to_contain_text("--case v05 v01 --path " + " ".join(case["session"]))
    for key, choice in case["results"].items():
        button = page.locator(f"[data-policy='{key}']")
        button.click()
        expect(page).to_have_url(base + "-" + key)
        expect(button).to_be_focused()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#gate")).to_have_text(choice["gate"].upper())
        expect(page.locator("#calls")).to_have_text(str(choice["calls"]))
        expect(page.locator("#controls")).to_have_text(str(choice["controls"]))
        expect(page.locator(".trial-paths .tokens")).to_have_count(len(choice["selected"]))
        for idx, path in enumerate(choice["selected"]):
            expect(page.locator(".trial-paths .tokens").nth(idx).locator("code")).to_have_text(path)
        stats = records["policies"][key]
        expect(page.locator("#transfer-metrics strong")).to_have_text(
            [f"{stats[k]:,}" for k in ("fail", "review", "pass", "calls")]
        )
        expect(page.locator("#lost")).to_contain_text(f"{stats['fail_to_pass']:,}")
        expect(page.locator("#cli")).to_be_visible()
        assert_layout(page, ("transfer", key, width, lang))
    page.locator("#lang").click()
    page.reload()
    expect(page.locator("[data-policy=minimal_trial]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("html")).to_have_attribute("lang", "en" if lang == "zh" else "zh-CN")
    page.goto(base + "-novel")
    expect(page.locator(".unavailable")).to_be_visible()
    expect(page.locator("#gate")).to_have_count(0)


def visibility(page, url, snapshot, width, lang):
    suffix = "-zh" if lang == "zh" else ""
    base = url + "#visibility" + suffix
    page.goto(url + "#v05" + suffix)
    if page.locator("select[name=fixture]").is_visible():
        page.select_option("select[name=fixture]", "visibility")
    else:
        page.locator(f".casebar a[href='#visibility{suffix}']").click()
    expect(page).to_have_url(base)
    expect(page.locator(".v-trace")).to_have_attribute("data-measurement", "equal-clone-session")
    expect(page.locator("#source")).to_have_attribute(
        "href", "https://github.com/BryanXu3/RowProbeKit/tree/main/research/trigger_sets/visibility"
    )
    page.locator("#replay summary").click()
    word = "订单" if lang == "zh" else "Order"
    rows = snapshot["rows"]
    check(len(rows) == 18, "Incomplete visibility fixture")
    for r in rows:
        picks = r["case"], r["query"], r["transaction"]
        for value in picks:
            option = page.locator(f'button[data-vpick="{value}"]')
            if option.get_attribute("aria-pressed") != "true":
                option.click()
        expect(page.locator(".v-controls [aria-pressed=true]")).to_have_count(3)
        name = "-".join(picks)
        expect(page.locator(".v-trace")).to_have_attribute("data-measurement", name)
        expect(page).to_have_url(base + "-" + name)
        expect(page.locator(".v-path b")).to_have_text(
            [f"{word} {i}" for i in (1, r["writer"], r["orders"][1])]
        )
        prices = {1: "£42.00", 2: "£57.00" if r["case"] == "different" else "£42.00"}
        expect(page.locator(".v-path em")).to_have_text(
            [prices[i] for i in (1, r["writer"], r["orders"][1])]
        )
        expect(page.locator(".v-path small").last).to_have_text(f"{r['selects'][1]} SELECT")
        expect(page.locator(".v-check").first).to_have_attribute("data-result", r["reply_gate"])
        expect(page.locator(".v-check").last).to_have_attribute("data-result", r["gate"])
        expect(page.locator(".v-probe dd")).to_have_text(
            [f"{word} {r[k]}" for k in ("writer", "reader", "released")]
        )
        expect(page.locator(".v-matrix button[aria-pressed=true]")).to_have_attribute(
            "data-vpair", "-".join(picks[1:])
        )
        expect(page.locator("#cli")).to_have_text(
            "python -IB research/trigger_sets/visibility/run.py --case " + " ".join(picks)
        )
        expect(page.locator("#cli")).to_be_visible()
        assert_layout(page, (width, lang, name))
    for level, observations in snapshot["postgres"].items():
        page.locator(f'[data-engine="{level}"]').click()
        for row in observations:
            picks = row["case"], row["query"], row["transaction"]
            key = "-".join(picks)
            target = base + "-" + key + "-" + level
            page.goto(target)
            expect(page.locator("#v-db")).to_have_value(level)
            expect(page.locator(".v-engine-grid [aria-pressed=true]")).to_have_attribute(
                "data-engine", level
            )
            expect(page.locator(".v-path b").last).to_have_text(f"{word} {row['orders'][1]}")
            expect(page.locator(".v-path small").last).to_have_text(f"{row['selects'][1]} SELECT")
            expect(page.locator(".v-check").first).to_have_attribute("data-result", row["reply_gate"])
            expect(page.locator(".v-check").last).to_have_attribute("data-result", row["gate"])
            expect(page.locator(".v-probe dd")).to_have_text(
                [f"{word} {row[k]}" for k in ("writer", "reader", "released")]
            )
            expect(page.locator("#cli")).to_have_text(
                f"python3 -ISB research/trigger_sets/visibility/postgres/run.py --case {level} "
                + " ".join(picks)
            )
            expect(page.locator("#source")).to_have_attribute(
                "href",
                "https://github.com/BryanXu3/RowProbeKit/tree/main/research/trigger_sets/visibility/postgres",
            )
            assert_layout(page, (width, lang, key, level))
    page.goto(base + "-equal-clone-session-rc")
    expect(page.locator(".v-path b").last).to_have_text(f"{word} 2")
    page.locator("[data-engine=rr]").click()
    expect(page).to_have_url(base + "-equal-clone-session-rr")
    page.reload()
    expect(page.locator(".v-path b").last).to_have_text(f"{word} 1")
    page.select_option("#v-db", "wal")
    expect(page).to_have_url(base + "-equal-clone-session")
    page.locator("#replay summary").click()
    page.locator("[data-vpick=equal]").click()
    # Simulate a browser refusing a burst of History API edits.
    page.evaluate(
        """() => {
            history.replaceState = () => { throw new DOMException("Busy", "SecurityError"); };
        }"""
    )
    length = page.evaluate("history.length")
    page.locator('[data-vpair="reuse-call"]').click()
    expect(page).to_have_url(base + "-equal-reuse-call")
    expect(page.locator("#cli")).to_be_visible()
    check(page.evaluate("history.length") == length, "Fragment edit created a new entry")
    expect(page.locator(".v-trace")).to_have_attribute("data-measurement", "equal-reuse-call")
    page.locator("#lang").click()
    page.reload()
    expect(page.locator(".v-trace")).to_have_attribute("data-measurement", "equal-reuse-call")
    expect(page.locator("html")).to_have_attribute("lang", "en" if lang == "zh" else "zh-CN")
    for malformed in (
        "-equal-clone",
        "-equal-old-call",
        "-equal-fresh-session-1",
        "-equal-reuse-call-rc-rr",
    ):
        page.goto(base + malformed)
        expect(page.locator(".unavailable")).to_be_visible()
        expect(page.locator(".v-trace")).to_have_count(0)


def orders(page, url, snapshot, width, lang):
    suffix = "-zh" if lang == "zh" else ""
    page.goto(url + "#visibility" + suffix)
    base = url + "#orders" + suffix
    page.locator(f".read-tabs a[href='#orders{suffix}']").click()
    expect(page.locator(".o-result")).to_have_attribute("data-order", "equal-reuse_count-rows")
    expect(page.locator("#source")).to_have_attribute(
        "href", "https://github.com/BryanXu3/RowProbeKit/tree/main/integrations/oscar_visibility"
    )
    page.locator("#replay summary").click()
    page.locator("#order-notes summary").click()
    length = page.evaluate("history.length")
    for row in snapshot["rows"]:
        case, mode = row["case"], row["mode"]
        for action in (case, mode):
            page.locator(f'[data-shop="{action}"]').click()
        for setting in ("statements", "rows"):
            track = f"{case}-{mode}-{setting}"
            page.locator(f'[data-shop="{setting}"]').click()
            expect(page).to_have_url(base + "-" + track)
            expect(page.locator(".o-result")).to_have_attribute("data-order", track)
            expect(page.locator(".o-result")).to_have_attribute("data-verdict", row["verdict"])
            expect(page.locator(".o-finding code")).to_have_text(
                row["finding" if setting == "statements" else "with_rows"]
            )
            expect(page.locator(".o-numbers dd").first).to_have_text(str(row["selects"]))
            expect(page.locator(".o-numbers dd").nth(1)).to_have_text(str(row["page_rows"][1]))
            expect(page.locator(".o-row b").last).to_contain_text("2" if row["returned"] == "new" else "1")
            amounts = page.locator(".o-row strong").all_inner_texts()
            check((amounts[1] == amounts[2]) == (row["reply"] == "match"), "Unexpected amount")
            cli = f"python -IB integrations/oscar_visibility/run.py --case {case} {mode}"
            expect(page.locator("#cli")).to_have_text(cli + (" --with-rows" if setting == "rows" else ""))
            assert_layout(page, track)
    check(page.evaluate("history.length") == length, "Order edits added browser history")
    page.locator('[data-shop="different"]').click()
    page.locator('[data-shop="reuse_count"]').click()
    page.locator("#lang").click()
    page.reload()
    expect(page.locator("html")).to_have_attribute("lang", "en" if lang == "zh" else "zh-CN")
    expect(page.locator(".o-result")).to_have_attribute("data-order", "different-reuse_count-rows")
    for bad in ("-equal-reuse", "-invalid", "-equal-native-unknown", "-unchanged-constructor-rows"):
        page.goto(base + bad)
        expect(page.locator(".unavailable")).to_be_visible()
        expect(page.locator(".o-result")).to_have_count(0)
    if width == 320:
        page.goto(base)
        expect(page.locator(".o-result")).to_be_visible()
        page.evaluate("TRIGGER_VIEW.data.orders.rows[0].selects=0")
        page.locator('[data-shop="native"]').click()
        expect(page.locator("#error")).to_be_visible()
        expect(page.locator("#view")).to_be_hidden()
        page.reload()


def display(page, url, snapshot, width, lang):
    suffix = "-zh" if lang == "zh" else ""
    page.goto(url + "#orders" + suffix)
    base = url + "#display" + suffix
    page.locator(f".read-tabs a[href='#display{suffix}']").click()
    expect(page.locator(".o-result")).to_have_attribute("data-display-key", "equal-wrong_display")
    expect(page.locator("#source")).to_have_attribute(
        "href",
        "https://github.com/BryanXu3/RowProbeKit/tree/main/integrations/oscar_visibility/selection/single",
    )
    expect(page.locator(".read-tabs [aria-current]")).to_have_attribute("href", "#display" + suffix)
    expect(page.locator("#home")).to_have_attribute("href", "../../index.html#view=shop&lang=" + lang)
    page.locator("#display-timing summary").click()
    expect(page.locator(".d-plot i")).to_have_count(10)
    check(
        page.locator(".d-clocks").evaluate(
            """box => {
              const table = box.querySelector("table");
              const bounds = box.getBoundingClientRect();
              const rect = table.getBoundingClientRect();
              return rect.left >= bounds.left && rect.right <= bounds.right &&
                [...table.querySelectorAll('th,td')].every(c => c.scrollWidth <= c.clientWidth + 1);
            }"""
        ),
        f"Clipped timing table at {width} in {lang}",
    )
    expect(page.locator(".d-clocks tbody tr")).to_have_count(4)
    expect(page.locator(".d-clocks tbody tr td:nth-child(2)")).to_have_text(["2", "3", "3", "6"])
    expect(page.locator(".d-delta strong")).to_have_text(["+7.9 μs", "+3.9 μs"])
    page.locator("#display-notes summary").click()
    page.locator("#replay summary").click()
    length = page.evaluate("history.length")
    for row in snapshot["rows"]:
        case, mode = row["case"], row["mode"]
        page.locator(f'[data-display="{case}"]').click()
        page.locator("#d-mode").select_option(mode)
        key = f"{case}-{mode}"
        expect(page).to_have_url(base + "-" + key)
        expect(page.locator(".o-result")).to_have_attribute("data-display-key", key)
        gate = row["gate"]
        expect(page.locator(".o-result")).to_have_attribute("data-verdict", gate["single"])
        expect(page.locator(".d-reason code")).to_have_text(gate["finding"])
        expect(page.locator(".d-bar strong")).to_have_text(["392", "200"])
        expect(page.locator(".d-counts dd").nth(3)).to_have_text(str(gate["probe_selects"]))
        for n, side in enumerate(("declared", "observed")):
            proof = page.locator(".d-proof").nth(n)
            expect(proof).to_have_attribute("data-outcome", row[side]["verdict"])
            expect(proof.locator("code")).to_have_text(gate["selected" if n else "declared"])
        amounts = page.locator(".o-row strong").all_inner_texts()
        check(amounts[0] == ("£42.00" if case == "equal" else "£57.00"), "Latest amount")
        check((amounts[0] == amounts[2]) == (row["reply"] == "match"), "Display amount")
        check((amounts[2] == "—") == (mode == "broken"), "Missing output")
        rows = "—" if row["fetched_rows"] is None else str(row["fetched_rows"])
        expect(page.locator(".d-counts dd").nth(2)).to_have_text(rows)
        expect(page.locator("#cli")).to_have_text(
            f"python -IB integrations/oscar_visibility/selection/single/run.py --case {case} {mode}"
        )
        expect(page.locator("#replay[open], #display-notes[open]")).to_have_count(2)
        assert_layout(page, key)
    check(page.evaluate("history.length") == length, "Display edits added history")
    page.locator("#d-mode").select_option("hidden")
    expect(page.locator("#d-mode")).to_be_focused()
    expect(page.locator("#display-timing[open]")).to_have_count(1)
    page.locator("#lang").click()
    page.reload()
    expect(page.locator("html")).to_have_attribute("lang", "en" if lang == "zh" else "zh-CN")
    expect(page.locator(".o-result")).to_have_attribute("data-display-key", "different-hidden")
    for bad in ("-same-hidden", "-equal-normal-extra", "-equal-constructor", "-equal-__proto__"):
        page.goto(base + bad)
        expect(page.locator(".unavailable")).to_be_visible()
        expect(page.locator(".o-result")).to_have_count(0)
    if width == 320:
        page.goto(base)
        expect(page.locator(".o-result")).to_be_visible()
        page.evaluate("TRIGGER_VIEW.data.display.rows[0].displayed='older'")
        page.locator('[data-display="different"]').click()
        expect(page.locator("#error")).to_be_visible()
        expect(page.locator("#view")).to_be_hidden()
        page.reload()


def corrupted(page, study):
    with TemporaryDirectory() as tmp:
        for name in ("index.html", "study.js", "study.css"):
            copyfile(study / name, Path(tmp) / name)
        evidence = (study / "evidence.js").read_text()
        for bad in (
            "",
            evidence.replace('"A1F"', '"B2F"', 1),
            evidence.replace('"writer":2', '"writer":1', 1),
            evidence.replace('"total_selects":200', '"total_selects":199', 1),
            evidence.replace('"finding":"wrong_claim"', '"finding":"current"', 1),
        ):
            (Path(tmp) / "evidence.js").write_text(bad)
            page.goto("about:blank")
            page.goto((Path(tmp) / "index.html").as_uri())
            expect(page.locator("#error")).to_be_visible()
            expect(page.locator("#view")).to_be_hidden()


def run(page, root):
    study = root / "research/trigger_sets"
    saved = (study / "evidence.js").read_text().partition("{data:")[2]
    data, _ = json.JSONDecoder().raw_decode(saved)
    url = (study / "index.html").as_uri()
    checks = 0
    for lang in ("en", "zh"):
        suffix = "-zh" if lang == "zh" else ""
        page.goto((root / "index.html").as_uri() + "#view=shop&lang=" + lang)
        page.locator(".osCardStudy").click()
        expect(page).to_have_url(url + "#display" + suffix + "-equal-wrong_display")
        expect(page.locator(".d-lab")).to_be_visible()
        home = (root / "index.html").as_uri() + "#view=history&lang=" + lang
        page.goto(home)
        page.locator("[data-sx-triggers]").click()
        expect(page).to_have_url(url + "#v05" + suffix)
        expect(page.locator("#home")).to_have_attribute(
            "href", "../../index.html#view=history&lang=" + lang
        )
        for key, case in data["cases"].items():
            checks += masks(page, url + "#" + key + suffix, key, case, lang)
        for width in WIDTHS:
            interactions(page, url, data, width, lang)
            transfer(page, url, data["transfer"], width, lang)
            visibility(page, url, data["visibility"], width, lang)
            orders(page, url, data["orders"], width, lang)
            display(page, url, data["display"], width, lang)
    corrupted(page, study)
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, default=ROOT)
    parser.add_argument("--browser", choices=["chrome", "chromium", "webkit", "firefox"], default="chrome")
    args = parser.parse_args()
    errors = []
    with sync_playwright() as pw:
        browser = (
            pw.chromium.launch(channel="chrome")
            if args.browser == "chrome"
            else getattr(pw, args.browser).launch()
        )
        context = browser.new_context(offline=True, reduced_motion="reduce")
        page = context.new_page()
        page.set_default_timeout(4500)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda r: errors.append("external request") if r.url.startswith(("http:", "https:")) else None,
        )
        checks = run(page, args.site.resolve())
        browser.close()
    check(not errors, errors)
    print(
        f"Offline trigger replay passed: {checks} selections, six regression plans, 72 read schedules, 30 Oscar conditions, 18 card controls, two languages, "
        f"{len(WIDTHS)} widths and drift controls."
    )


if __name__ == "__main__":
    main()
