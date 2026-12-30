"""Verify the offline ledger routes, witness labels, controls and exports in both languages."""

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integrations.drf_orders.ledger.audit import checked, checked_timing  # noqa: E402
from scripts.drf_browser import choose, require  # noqa: E402
from scripts.latest_browser import ROUTE  # noqa: E402

WIDTHS = (1440, 1101, 1024, 961, 901, 830, 741, 720, 625, 520, 390, 320)
DEFAULT = "&study=ledger&key=row&change=restore&signal=advanced"


def layout(page, scope):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        issue = page.evaluate("""async () => {
          await document.fonts.ready;
          if(document.documentElement.scrollWidth>innerWidth+1)return "viewport";
          const nodes=document.querySelectorAll(".ledgerStudy *, .windowRoute *, .osIntro h1,.ledgerShortcut");
          for (const el of nodes) {
            if(!el.clientWidth)continue;
            const bounds=el.getBoundingClientRect(), style=getComputedStyle(el);
            if(el.scrollWidth>el.clientWidth+2 || bounds.left < -2 || bounds.right > innerWidth+2)
              return ["clipped",el.tagName,el.className,el.innerText.slice(0,40)];
            if(el.matches("button,p,th,td,strong,code,small,summary") && parseFloat(style.fontSize)<11)
              return ["small",el.tagName,el.className,style.fontSize];
          }
        }""")
        require(not issue, (scope, width, issue))
    page.set_viewport_size({"width": 1440, "height": 900})


def export(page, key, change, signal, mode, equal, control):
    filename = f"ledger-{key}-{change}-{signal}.json"
    with page.expect_download() as pending:
        page.locator('[data-os="saveLedger"]').click()
    download = pending.value
    require(download.suggested_filename == filename, "Incorrect download name")
    expected = {"key": key, "change": change, "signal": signal, "result": control}
    require(json.loads(download.path().read_bytes()) == expected, "Export differs from the archive")
    download.delete()
    page.locator(".ledgerProbe [data-open=run]").click()
    dialog = page.locator("#run")
    expect(dialog.locator("#cmdText")).to_contain_text("integrations/drf_orders/requirements.txt")
    folder = "integrations/drf_orders/ledger/"
    command = f"python -IB {folder}run.py --case {key} {change} {signal} --evidence {mode}"
    if equal:
        command += " --equal"
    for i, text in enumerate(
        (
            command,
            command + " --verify " + filename,
            f"python3 -ISB {folder}audit.py --check",
            f"python -IB {folder}run.py --check",
            f"python -IB {folder}timing.py --json",
        ),
        1,
    ):
        dialog.locator(f'[data-command="{i}"]').click()
        expect(dialog.locator("#cmdText")).to_have_text(text)
    page.keyboard.press("Escape")


def check_result(page, row, mode, lang):
    record = row["hidden_fail"] if mode == "hidden" else row["record_fail"]
    fail, review = row[f"{mode}_fail"], row[f"{mode}_review"]
    expected = [f"{n} / {row['requests']}" for n in (row["reply_fail"], record, fail, review)]
    expect(page.locator(".ledgerMetrics strong")).to_have_text(expected)
    expect(page.locator(".ledgerCompare .picked td")).to_have_text(
        [str(value) for value in (row["hits"], row["meta_selects"] + row["amount_selects"], fail, review)]
    )
    expect(page.locator(".ledgerReads strong")).to_have_text(
        [str(row["meta_selects"]), str(row["amount_selects"])]
    )
    prices, origins = [], []
    for stage in ("warm", "expected", "observed"):
        sample = row["example"][stage]
        if sample is None:
            prices.append("404")
            origins.append("无有效订单" if lang == "zh" else "No order")
        else:
            prices.append("£%.2f" % (sample["pence"] / 100))
            masked = stage == "observed" and row["hits"] and mode != "full"
            alias = "?" if masked and mode == "hidden" else sample["row"]
            revision = "?" if masked else sample["version"]
            origins.append(f"{alias} · v{revision}")
    expect(page.locator(".ledgerCard strong")).to_have_text(prices)
    expect(page.locator(".ledgerCard code")).to_have_text(origins)


def run(page, site):
    data = checked()["policies"]
    timing = checked_timing()["cases"]
    home = (site / "index.html").as_uri()
    url = home + ROUTE
    for lang in ("zh", "en"):
        suffix = "&lang=en" if lang == "en" else ""
        page.goto(home + "#view=lab" + suffix)
        expect(page.locator(".ledgerShortcut")).to_be_visible()
        layout(page, ("home", lang))
        page.locator(".ledgerShortcut").click()
        expect(page).to_have_url(url + DEFAULT + suffix)
        expect(page.locator(".ledgerStudy")).to_be_visible()
        expect(page.locator(".ledgerBar strong")).to_have_text(
            [
                str(round(timing[event]["median_per_get_ns"][key] / 1000))
                for event in ("repeat", "backfill", "correct")
                for key in ("both", "version", "direct")
            ]
        )
        page.locator(".ledgerTiming summary").click()
        expect(page.locator(".ledgerTiming details p")).to_be_visible()
        layout(page, ("default", lang))
        page.goto(
            url + "&study=ledger&key=constructor&change=__proto__&price=x&signal=y&evidence=z" + suffix
        )
        expect(page).to_have_url(url + DEFAULT + suffix)
        choose(page, "cacheStudy", "access")
        expect(page).to_have_url(url + "&policy=shared&scenario=equal" + suffix)
        choose(page, "cacheStudy", "window")
        expect(page).to_have_url(url + "&study=window&key=revision&change=narrow&revision=held" + suffix)
        choose(page, "cacheStudy", "ledger")
        expect(page).to_have_url(url + DEFAULT + suffix)
        for key, cases in data.items():
            choose(page, "ledgerKey", key)
            for change, signals in cases.items():
                choose(page, "ledgerChange", change)
                for signal, control in signals.items():
                    choose(page, "ledgerSignal", signal)
                    base = url + f"&study=ledger&key={key}&change={change}&signal={signal}"
                    for equal in (False, True) if change == "append" else (False,):
                        if change == "append":
                            choose(page, "ledgerPrice", "equal" if equal else "all")
                        else:
                            expect(page.locator('[data-os="ledgerPrice"]')).to_have_count(0)
                        row = control["equal_prices"] if equal else control
                        for mode in ("full", "id", "hidden"):
                            choose(page, "ledgerEvidence", mode)
                            route = base + ("&price=equal" if equal else "")
                            if mode != "full":
                                route += "&evidence=" + mode
                            expect(page).to_have_url(route + suffix)
                            check_result(page, row, mode, lang)
                            if (key, change, signal, equal, mode) in (
                                ("grant", "append", "advanced", True, "hidden"),
                                ("row", "restore", "advanced", False, "id"),
                                ("version", "empty", "held", False, "full"),
                            ):
                                export(page, key, change, signal, mode, equal, control)
                        if key == "grant" or (key == "version" and signal == "held"):
                            layout(page, (lang, key, change, signal, equal))
        page.reload()
        expect(page.locator('[data-os="ledgerEvidence"][data-val="hidden"]')).to_have_attribute(
            "aria-pressed", "true"
        )
        page.locator("#lang").click()
        expect(page).to_have_url(route + ("" if suffix else "&lang=en"))
        page.locator(".osRelated .osLink").click()
        expect(page).to_have_url((site / "project-docs/index.html").as_uri() + "#orders-s21")
        expect(page.locator("#orders-s21")).to_have_text("账本变了，缓存还算新吗")
        page.locator('#orders a[href*="study=ledger"][href*="key=row"][href*="evidence=id"]').click()
        expect(page).to_have_url(url + DEFAULT + "&evidence=id")
        expect(page.locator(".ledgerMetrics strong")).to_have_text(["0 / 176"] * 3 + ["176 / 176"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, default=ROOT)
    parser.add_argument("--browser", choices=("chrome", "chromium", "webkit"), default="chrome")
    args = parser.parse_args()
    errors = []
    with sync_playwright() as pw:
        browser = (
            pw.chromium.launch(channel="chrome")
            if args.browser == "chrome"
            else getattr(pw, args.browser).launch()
        )
        try:
            page = browser.new_page(
                offline=True, reduced_motion="reduce", viewport={"width": 1440, "height": 900}
            )
            page.set_default_timeout(6500)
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
        f"{args.browser} passed 112 controls, 14 subsets, three evidence modes, "
        f"two languages and {len(WIDTHS)} widths offline."
    )


if __name__ == "__main__":
    main()
