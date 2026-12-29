"""Exercise every latest-order scenario, evidence projection and policy offline."""

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integrations.drf_orders.latest.audit import checked  # noqa: E402
from scripts.drf_browser import choose, require  # noqa: E402

ROUTE = "#view=shop&page=reads&surface=cache"
WIDTHS = (1440, 1024, 961, 901, 830, 741, 720, 625, 390, 320)


def layout(page, key):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        problem = page.evaluate("""() => {
          if(document.documentElement.scrollWidth>innerWidth+1)return "viewport";
          for(const item of document.querySelectorAll(".latestStudy *, .osSurfaces *, .osIntro h1")){
            if(!item.clientWidth)continue;
            const box=item.getBoundingClientRect();
            if(item.scrollWidth>item.clientWidth+2||box.left<-2||box.right>innerWidth+2)
              return [item.tagName,item.className,item.innerText.slice(0,32)];
          }
        }""")
        require(not problem, (key, width, problem))
    page.set_viewport_size({"width": 1440, "height": 900})


def download(page, policy, scenario, result):
    filename = f"latest-{policy}-{scenario}.json"
    with page.expect_download() as action:
        page.locator('[data-os="saveLatest"]').click()
    file = action.value
    require(file.suggested_filename == filename, "Wrong filename")
    require(
        json.loads(file.path().read_bytes()) == {"policy": policy, "scenario": scenario, "result": result},
        "Wrong export",
    )
    file.delete()
    page.locator(".latestProbe [data-open=run]").click()
    dialog = page.locator("#run")
    expect(dialog).to_be_visible()
    expect(dialog.locator("#cmdText")).to_contain_text("integrations/drf_orders/requirements.txt")
    run = "python -IB integrations/drf_orders/latest/run.py"
    cmd = f"{run} --case {policy} {scenario}"
    for i, text in enumerate(
        (
            cmd,
            cmd + " --verify " + filename,
            "python3 -ISB integrations/drf_orders/latest/audit.py --check",
            run + " --check",
        ),
        1,
    ):
        dialog.locator(f'[data-command="{i}"]').click()
        expect(dialog.locator("#cmdText")).to_have_text(text)
    page.keyboard.press("Escape")


def run(page, site):
    data = checked()["policies"]
    url = (site / "index.html").as_uri() + ROUTE
    for lang in ("zh", "en"):
        suffix = "&lang=en" if lang == "en" else ""
        page.goto(url + "&policy=__proto__&scenario=constructor&evidence=no&lang=" + lang)
        expect(page).to_have_url(url + "&policy=shared&scenario=equal" + suffix)
        for key, policy in (
            ("scoped", "scoped"),
            ("early", "fixed"),
            ("scoped", "guarded"),
            ("early", "shared"),
        ):
            button = page.locator(f'[data-os="dimension"][data-val="{key}"]')
            button.press("Space")
            expect(button).to_be_focused()
            expect(page).to_have_url(url + f"&policy={policy}&scenario=equal" + suffix)
        for policy, cases in data.items():
            choose(page, "policy", policy)
            for scenario, row in cases.items():
                choose(page, "scenario", scenario)
                base = url + f"&policy={policy}&scenario={scenario}"
                n = row["requests"]
                for mode, prefix in (("full", "combined"), ("hidden", "hidden")):
                    choose(page, "evidence", mode)
                    expect(page).to_have_url(
                        base + ("&evidence=hidden" if mode == "hidden" else "") + suffix
                    )
                    expect(page.locator(".latestMetrics strong")).to_have_text(
                        [
                            f"{row[field]} / {n}"
                            for field in ("reply_fail", prefix + "_fail", prefix + "_review")
                        ]
                    )
                    expect(page.locator(".latestScope dd")).to_have_text(
                        [
                            str(row[k])
                            for k in ("status_200", "status_403", "hits", "misses", "skipped", "selects")
                        ]
                    )
                layout(page, (lang, policy, scenario))
                if (policy, scenario) in (("shared", "equal"), ("fixed", "revoked")):
                    download(page, policy, scenario, row)
        page.reload()
        expect(page.locator('[data-os="evidence"][data-val="hidden"]')).to_have_attribute(
            "aria-pressed", "true"
        )
        page.locator("#lang").click()
        expect(page).to_have_url(base + "&evidence=hidden" + ("" if suffix else "&lang=en"))
        page.locator("#lang").click()
        page.locator(".osRelated .osLink").click()
        expect(page).to_have_url((site / "project-docs/index.html").as_uri() + "#orders-s19")
        expect(page.locator("#orders-s19")).to_have_text("缓存命中后还会检查权限吗")
        page.locator('#orders a[href*="policy=scoped"]').click()
        expect(page).to_have_url(url + "&policy=scoped&scenario=revoked")
        choose(page, "surface", "api")
        expect(page.locator(".drfStudy")).to_be_visible()
        choose(page, "surface", "cache")
        expect(page.locator(".latestStudy")).to_be_visible()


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
        f"{args.browser} passed 20 cache controls, both scores, two languages and {len(WIDTHS)} widths offline."
    )


if __name__ == "__main__":
    main()
