"""Exercise grant changes, retained evidence, export and both cache routes offline."""

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integrations.drf_orders.windows.audit import checked  # noqa: E402
from scripts.drf_browser import choose, require  # noqa: E402
from scripts.latest_browser import ROUTE, WIDTHS, layout  # noqa: E402


def export(page, key, change, revision, result):
    filename = f"window-{key}-{change}-{revision}.json"
    with page.expect_download() as download:
        page.locator('[data-os="saveWindow"]').click()
    file = download.value
    require(file.suggested_filename == filename, "Unexpected file name")
    expected = {"key": key, "change": change, "revision": revision, "result": result}
    require(json.loads(file.path().read_bytes()) == expected, "Export lost a stratum or score")
    file.delete()
    page.locator(".windowProbe [data-open=run]").click()
    dialog = page.locator("#run")
    expect(dialog.locator("#cmdText")).to_contain_text("integrations/drf_orders/requirements.txt")
    run = "python -IB integrations/drf_orders/windows/run.py"
    command = f"{run} --case {key} {change} {revision}"
    for i, text in enumerate(
        (
            command,
            command + " --verify " + filename,
            "python3 -ISB integrations/drf_orders/windows/audit.py --check",
            run + " --check",
        ),
        1,
    ):
        dialog.locator(f'[data-command="{i}"]').click()
        expect(dialog.locator("#cmdText")).to_have_text(text)
    page.keyboard.press("Escape")


def run(page, site):
    policies = checked()["policies"]
    url = (site / "index.html").as_uri() + ROUTE
    window = url + "&study=window"
    default = window + "&key=revision&change=narrow&revision=held"
    for lang in ("zh", "en"):
        suffix = "&lang=en" if lang == "en" else ""
        page.goto(window + "&key=__proto__&change=constructor&revision=x&price=y&lang=" + lang)
        expect(page).to_have_url(default + suffix)
        choose(page, "cacheStudy", "access")
        expect(page).to_have_url(url + "&policy=shared&scenario=equal" + suffix)
        choose(page, "cacheStudy", "window")
        expect(page).to_have_url(default + suffix)
        for key, cases in policies.items():
            choose(page, "keyBy", key)
            for change, versions in cases.items():
                choose(page, "change", change)
                for revision, cell in versions.items():
                    choose(page, "revision", revision)
                    base = f"{window}&key={key}&change={change}&revision={revision}"
                    for price in ("all",) if change == "repeat" else ("all", "equal"):
                        if change != "repeat":
                            choose(page, "price", price)
                        else:
                            expect(page.locator('[data-os="price"]')).to_have_count(0)
                        row = cell["equal_prices"] if price == "equal" else cell
                        for mode, prefix in (("full", "combined"), ("hidden", "hidden")):
                            choose(page, "evidence", mode)
                            route = base + ("&price=equal" if price == "equal" else "")
                            route += "&evidence=hidden" if mode == "hidden" else ""
                            expect(page).to_have_url(route + suffix)
                            expect(page.locator(".latestMetrics strong")).to_have_text(
                                [
                                    f"{row[field]} / {row['requests']}"
                                    for field in ("reply_fail", prefix + "_fail", prefix + "_review")
                                ]
                            )
                            expect(page.locator(".windowKeys tr.picked td")).to_have_text(
                                [str(row[field]) for field in ("hits", "selects", prefix + "_fail")]
                            )
                            unknown = mode == "hidden" and row["hits"]
                            origin = page.locator(".windowTrace strong").inner_text()
                            require(origin.endswith("?") == bool(unknown), "Inconsistent hidden source")
                        if (
                            key == "revision"
                            and revision == "held"
                            and price == "equal"
                            and change == "narrow"
                        ):
                            export(page, key, change, revision, cell)
                    layout(page, (lang, key, change, revision))
        page.reload()
        expect(page.locator('[data-os="evidence"][data-val="hidden"]')).to_have_attribute(
            "aria-pressed", "true"
        )
        page.locator("#lang").click()
        expect(page).to_have_url(route + ("" if suffix else "&lang=en"))
        page.locator(".osRelated .osLink").click()
        expect(page).to_have_url((site / "project-docs/index.html").as_uri() + "#orders-s20")
        expect(page.locator("#orders-s20")).to_have_text("同一位买家的可见范围变了怎么办")
        page.locator('#orders a[href*="study=window"][href*="price=equal"]').click()
        expect(page).to_have_url(default + "&price=equal")
        expect(page.locator(".latestMetrics strong")).to_have_text(["0 / 4", "4 / 4", "0 / 4"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, default=ROOT)
    parser.add_argument("--browser", choices=("chrome", "webkit"), default="chrome")
    args = parser.parse_args()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome") if args.browser == "chrome" else pw.webkit.launch()
        try:
            page = browser.new_page(
                offline=True, reduced_motion="reduce", viewport={"width": 1440, "height": 900}
            )
            page.set_default_timeout(5000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on(
                "request",
                lambda req: errors.append("external") if req.url.startswith(("http:", "https:")) else None,
            )
            run(page, args.site.resolve())
        finally:
            browser.close()
    require(not errors, errors)
    print(
        f"{args.browser} passed 18 grant controls, 12 strata, both scores, two languages and {len(WIDTHS)} widths offline."
    )


if __name__ == "__main__":
    main()
