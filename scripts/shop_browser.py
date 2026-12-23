"""Exercise the offline Oscar replay against its checked receipts and study results."""

import re

from playwright.sync_api import expect

from integrations.oscar_page.fields import receipt as field_receipt
from integrations.oscar_page.rollup import receipt as total_receipt
from integrations.oscar_reads.case import receipt
from rowprobekit import canonical, loads, validate_history
from scripts.shop_pages import shop_pages

DESKTOP = {"width": 1440, "height": 1020}
PHONE = {"width": 390, "height": 844}


def _choice(page, key, value):
    return page.locator(f'[data-os="{key}"][data-val="{value}"]')


def _section(page, section):
    expect(page.locator('[data-os="page"][aria-current="page"]')).to_have_attribute("data-val", section)
    for size in (PHONE, DESKTOP):
        page.set_viewport_size(size)
        issue = page.evaluate("""() => {
          if (document.documentElement.scrollWidth > innerWidth+1) return 'page wider than viewport';
          const parts = '#osMain :is(button,h1,h2,h3,p,.osPanel,.osSlip,.osMoney,.osKpi,.osPath,.osMiniLine)';
          for (const el of document.querySelectorAll(parts)) {
            if (!el.clientWidth) continue;
            const box=el.getBoundingClientRect();
            if (box.left < -2 || box.right > innerWidth+2 || el.scrollWidth > el.clientWidth+2)
              return el.tagName+'.'+el.className+' '+el.innerText.slice(0,35);
          }
        }""")
        if issue:
            raise AssertionError(f"Oscar {section} at {size['width']} px: {issue}")


def _receipt(page, focus, group, number, code, mode):
    row = focus["groups"][group][number - 1]
    expected = {**focus["reports"][row[code][mode]], "plan_sha256": row["digest"]}
    with page.expect_download() as downloaded:
        page.locator('[data-os="save"]').click()
    assert downloaded.value.suggested_filename == f"shop-{group}-{number}-{code}-{mode}.json"
    actual = loads(downloaded.value.path().read_bytes())
    validate_history(actual)
    if canonical(actual) != canonical(expected):
        raise AssertionError(f"Wrong Oscar receipt for {group} pair {number}, {code}, {mode}")


def _commands(page):
    page.locator('.mast [data-open="run"]').click()
    dialog = page.locator("#run")
    expect(dialog).to_be_visible()
    command = dialog.locator("#cmdText")
    expect(command).to_contain_text("pip install -r integrations/oscar_freshness/requirements.txt")
    dialog.locator('[data-command="1"]').click()
    expect(command).to_contain_text(
        "PYTHONPATH=src python3 -B -m integrations.oscar_orders --strategy focused "
        '--group regular --pair 2 --code v12 --lang en --outputs-only --out "$result"'
    )
    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()


def _read_comparison(page, data):
    _choice(page, "page", "reads").click()
    _section(page, "reads")
    expect(page.locator("button.osReadRow")).to_have_count(6)
    expect(page.locator(".osReadDetail ol li")).to_have_count(4)
    expect(page.locator(".osReadOutcome")).to_contain_text("Combined check · Fail")
    expect(page.locator(".osReadDetail li").nth(1)).to_contain_text("Cache hit")
    for group in ("matched", "rotated", "regular"):
        _choice(page, "group", group).click()
        source = data["groups"][group]
        for mode, row in source["per_pair"].items():
            _choice(page, "flow", mode).click()
            expected = receipt(group, source["pairs"], mode, row)
            expect(_choice(page, "flow", mode)).to_have_attribute("aria-pressed", "true")
            expect(page.locator(".osReadOutcome")).to_contain_text(
                "Combined check · " + expected["verdict"].title()
            )
            for pos, step in enumerate(row["steps"]):
                expect(page.locator(".osReadDetail li .osReadState").nth(pos)).to_contain_text(
                    step["gates"]["combined"].title()
                )
            filename = f"shop-reads-{group}-{mode}.json"
            if (group, mode) in (("matched", "mixed"), ("regular", "amount"), ("rotated", "split")):
                with page.expect_download() as downloaded:
                    page.locator('[data-os="saveReads"]').click()
                assert downloaded.value.suggested_filename == filename
                actual = loads(downloaded.value.path().read_bytes())
            else:
                # Keep a representative native download per cohort. Check other Blob
                # contents in memory to avoid browser throttling on rapid downloads.
                name, contents = page.evaluate("""async () => {
                  let output,filename;
                  const anchor=HTMLAnchorElement.prototype, click=anchor.click, create=URL.createObjectURL;
                  try {
                    URL.createObjectURL=blob=>{output=blob;return "blob:read-test"};
                    anchor.click=function(){filename=this.download};
                    document.querySelector('[data-os="saveReads"]').click();
                  } finally {
                    URL.createObjectURL=create;
                    anchor.click=click;
                  }
                  return [filename,await output.text()];
                }""")
                assert filename == name
                actual = loads(contents)
            assert canonical(actual) == canonical(expected)
    _choice(page, "flow", "amount").click()
    page.locator('.mast [data-open="run"]').click()
    popup = page.locator("#run")
    popup.locator('[data-command="2"]').click()
    expect(popup.locator("#cmdText")).to_contain_text(
        "oscar_reads --case amount --group regular --verify shop-reads-regular-amount.json"
    )
    page.keyboard.press("Escape")
    expect(popup).not_to_be_visible()
    expect(page).to_have_url(re.compile(r"#view=shop&page=reads&group=regular&flow=amount&lang=en$"))
    page.reload()
    expect(_choice(page, "flow", "amount")).to_have_attribute("aria-pressed", "true")
    expect(_choice(page, "group", "regular")).to_have_attribute("aria-pressed", "true")
    _section(page, "reads")


def _run_option(page, options):
    page.locator('.mast [data-open="run"]').click()
    dialog = page.locator("#run")
    expect(dialog).to_be_visible()
    for n, snippet in options.items():
        dialog.locator(f'[data-command="{n}"]').click()
        expect(dialog.locator("#cmdText")).to_contain_text(snippet)
    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()


def _storefront(page, data):
    _choice(page, "page", "reads").click()
    _choice(page, "surface", "list").click()
    _section(page, "reads")
    expect(page.locator("button.osListRow")).to_have_count(6)
    for key, score in data["pages"]["policies"].items():
        selector = _choice(page, "contract", key)
        selector.click()
        expect(selector).to_have_attribute("aria-pressed", "true")
        expect(selector.locator("span").nth(1)).to_have_text(str(score["pass"]))
        expect(selector.locator("span").nth(2)).to_have_text(str(score["fail"]))
        item = data["pages"]["second_page" if key.startswith("load_") else "native"]
        expect(page.locator(".osLists .osNumbers strong")).to_have_text(
            [f"{item[k]:,}" for k in ("requests", "delivered", "selects")]
        )
    _choice(page, "contract", "next_required").click()
    _run_option(page, {1: "oscar_page --demo", 2: "oscar_page --check", 3: "oscar_page --benchmark"})
    _choice(page, "surface", "fields").click()
    for key, record in data["fields"]["methods"].items():
        _choice(page, "method", key).click()
        expect(page.locator(".osFields .osNumbers strong")).to_have_text(
            [f"{record[k]:,}" for k in ("line_selects", "columns", "detail_cells")]
        )
        expect(page.locator(".osColumns .keep")).to_have_count(3)
        expect(page.locator(".osColumns .drop")).to_have_count(19 if key == "lean" else 0)
        expect(page.locator(".osFields .osPaired strong")).to_have_text(data["field_ms"][key] + " ms")
        _section(page, "reads")
        with page.expect_download() as saved:
            page.locator('[data-os="saveColumns"]').click()
        assert saved.value.suggested_filename == f"shop-columns-{key}.json"
        actual = loads(saved.value.path().read_bytes())
        assert canonical(field_receipt(key, record)) == canonical(actual)
    _choice(page, "method", "batched").click()
    _run_option(
        page,
        {
            1: "oscar_page.fields --case batched",
            2: "--verify shop-columns-batched.json",
            3: "oscar_page.fields --demo",
            4: "oscar_page.fields --check",
            5: "oscar_page.fields --benchmark",
        },
    )
    expect(page).to_have_url(re.compile(r"#view=shop&page=reads&surface=fields&method=batched&lang=en$"))
    page.reload()
    expect(_choice(page, "method", "batched")).to_have_attribute("aria-pressed", "true")
    page.go_back()
    expect(_choice(page, "contract", "next_required")).to_have_attribute("aria-pressed", "true")
    page.go_forward()
    expect(_choice(page, "method", "batched")).to_have_attribute("aria-pressed", "true")


def _totals(page, data):
    _choice(page, "surface", "totals").click()
    for key in ("sum", "count", "history"):
        _choice(page, "aggregate", key).click()
        totals = data["rollup"]["methods"][key]
        example = data["rollup"]["example"][key]
        expect(page.locator(".osTotals .osNumbers strong")).to_have_text(
            [f"{totals[k]:,}" for k in ("wrong_orders", "scope_fail", "outside")]
        )
        expect(page.locator(".osEquation strong").last).to_have_text(f"{example['shown']} items")
        expect(page.locator(".osGroupSlots .in")).to_have_count(20)
        expect(page.locator(".osGroupSlots .over")).to_have_count(2 if key == "history" else 0)
        expect(page.locator(".osTotals .osReadOutcome.fail")).to_have_count(int(key != "sum"))
        _section(page, "reads")
        with page.expect_download() as saved:
            page.locator('[data-os="saveTotals"]').click()
        assert saved.value.suggested_filename == f"shop-totals-{key}.json"
        assert canonical(loads(saved.value.path().read_bytes())) == canonical(total_receipt(key, totals))
    _run_option(
        page,
        {
            1: "oscar_page.rollup --case history",
            2: "--verify shop-totals-history.json",
            3: "oscar_page.rollup --demo",
            4: "oscar_page.rollup --check",
            5: "oscar_page.rollup --benchmark",
        },
    )
    expect(page).to_have_url(re.compile(r"#view=shop&page=reads&surface=totals&aggregate=history&lang=en$"))
    page.reload()
    expect(_choice(page, "aggregate", "history")).to_have_attribute("aria-pressed", "true")
    page.locator(".osTotals .osReadLink").click()
    expect(_choice(page, "method", "lean")).to_have_attribute("aria-pressed", "true")


def _transport(page, data):
    _choice(page, "channel", "stdio").click()
    _section(page, "cost")
    for name in ("all", "regular", "rotated", "matched"):
        _choice(page, "subset", name).click()
        source = data["counts"] if name == "all" else data["groups"][name]
        expect(page.locator(".osWire section .osBench strong")).to_have_text(
            [f"{source[key]:,} / {source['calls']:,}" for key in ("reply_different", "other")]
        )
        expect(page.locator(".osWireCause b")).to_have_text(
            [str(data["hidden"][name].get(k, 0)) for k in ("wide", "late", "mixed")]
        )
        expect(page.locator(".osWire aside .osBench strong")).to_have_text(
            [f"{data['ms'][k]} ms" for k in ("direct", "stdio")]
        )
    _run_option(
        page,
        {
            0: "pip install mcp==2.1.1",
            1: "oscar_stdio --demo",
            2: "oscar_stdio --check",
            3: "oscar_stdio --benchmark",
        },
    )
    expect(page).to_have_url(re.compile(r"#view=shop&page=cost&channel=stdio&subset=matched&lang=en$"))
    page.reload()
    expect(_choice(page, "channel", "stdio")).to_have_attribute("aria-pressed", "true")
    expect(_choice(page, "subset", "matched")).to_have_attribute("aria-pressed", "true")
    page.locator(".osWireCause").nth(1).click()
    expect(_choice(page, "flow", "late")).to_have_attribute("aria-pressed", "true")
    expect(_choice(page, "group", "matched")).to_have_attribute("aria-pressed", "true")
    page.go_back()
    expect(_choice(page, "subset", "matched")).to_have_attribute("aria-pressed", "true")


def _required(page, data):
    _choice(page, "page", "plans").click()
    _choice(page, "mode", "full").click()
    _choice(page, "inspect", "v13").click()
    for name in ("extended", "pinned"):
        _choice(page, "plan", name).click()
        score = data["scores"]["regular"][name]
        expect(page.locator(".osAdded code")).to_have_text([" → ".join(x) for x in score["steps"][-2:]])
        expect(page.locator(".osNumbers strong").first).to_have_text(
            f"{len(score['summary']['full']['found'])} / 9"
        )
        _section(page, "plans")
    _run_option(
        page,
        {
            1: "--strategy pinned --group regular --pair 1 --code v13",
            2: "oscar_orders.regression --check",
            3: "--require-path A2F B1F",
            4: "oscar_orders.conditional --check",
        },
    )
    for key in ("authorization", "length", "random"):
        _choice(page, "baseline", key).click()
        expect(page.locator(".osVsLine:not(.osVsTitle) span:nth-child(3)")).to_have_text(
            [f"{float(data['conditional'][k][key]['mean_found']):.2f}" for k in ("22", "44", "88")]
        )
        if key == "authorization":
            expect(page.locator(".osBehind")).to_have_text("-0.72")
    expect(page).to_have_url(
        re.compile(r"#view=shop&page=plans&group=regular&plan=pinned&inspect=v13&baseline=random&lang=en$")
    )
    page.reload()
    for key, name in (("baseline", "random"), ("inspect", "v13"), ("plan", "pinned")):
        expect(_choice(page, key, name)).to_have_attribute("aria-pressed", "true")


def check_shop(page, url, screenshots=None):
    """Check bilingual navigation, representative interactions and exported public histories."""
    data = shop_pages()
    focus = data["focus"]
    page.goto("about:blank")
    page.set_viewport_size(DESKTOP)
    page.goto(url + "#view=shop")
    expect(page.locator(".tabs [data-view=shop]")).to_have_attribute("aria-current", "page")
    expect(page.locator(".osLink")).to_have_attribute("href", "project-docs/index.html#orders")
    expect(page.locator('[data-os="page"]')).to_have_count(6)
    for language, filename, title in (
        ("zh-CN", "shop.png", "同样的金额，查的是谁的订单？"),
        ("en", "shop.en.png", "Whose order is behind the amount?"),
    ):
        if language == "en":
            page.locator("#lang").click()
        expect(page.locator("html")).to_have_attribute("lang", language)
        expect(page.locator("#osHeadline")).to_have_text(title)
        if screenshots:
            page.mouse.move(0, 0)
            page.evaluate(
                "async()=>{await document.fonts.ready;for(let i=0;i<2;i++)await new Promise(requestAnimationFrame)}"
            )
            page.screenshot(path=screenshots / filename, animations="disabled")
        _section(page, "pair")

    first = focus["groups"]["matched"][0]
    expect(page.locator(".osMoney")).to_have_text(
        [f"£{pence / 100:,.2f}" for pence in (first["bills"][1][1], first["v01"]["pence"])]
    )
    expect(page.locator(".osOrigin code")).to_have_text([first["bills"][1][0], first["v01"]["source"]])
    expect(page.locator(".osVerdict")).to_contain_text("Fail")
    _receipt(page, focus, "matched", 1, "v01", "full")
    _choice(page, "mode", "reply").click()
    expect(page.locator(".osOrigin code")).to_have_count(0)
    expect(page.locator(".osVerdict")).to_contain_text("Pass")
    _receipt(page, focus, "matched", 1, "v01", "reply")
    _choice(page, "group", "regular").click()
    _choice(page, "move", "1").click()
    _choice(page, "code", "v12").click()
    _receipt(page, focus, "regular", 2, "v12", "reply")
    _commands(page)
    _read_comparison(page, data["reads"])

    _choice(page, "page", "time").click()
    _choice(page, "clock", "edge").click()
    _choice(page, "rule", "hour").click()
    _choice(page, "notice", "absent").click()
    stats = data["timing"]["time"]["hour"]["edge"]
    expect(page.locator(".osNumbers strong")).to_have_text(
        [f"{stats[key]:,}" for key in ("orders", "amounts", "hidden")]
    )
    observed = data["timing"]["delay"]["absent"]["observed"]
    expect(page.locator(".osMinute b")).to_have_text(
        [f"{observed[key]['orders']:,}" for key in sorted(observed, key=int)]
    )
    _section(page, "time")

    _choice(page, "page", "commit").click()
    expect(page.locator(".osCommitChoice b")).to_have_text(["2,581", "0", "0"])
    expect(page.locator(".osCommit .osVerdict")).to_contain_text("Stale value reused")
    _choice(page, "write", "guard").click()
    expect(page.locator(".osCommit .osVerdict")).to_contain_text("Matches the ledger")
    expect(page.locator(".osCommit .osMiniLine b").last).to_have_text("5,162")
    _choice(page, "order", "missing").click()
    expect(page.locator(".osCommitChoice b")).to_have_text(["2,581", "2,581", "0"])
    _choice(page, "order", "rollback").click()
    expect(page.locator(".osCommitChoice b")).to_have_text(["0", "0", "0"])
    _choice(page, "relay", "retry").click()
    expect(page.locator(".osRelay .osKpi strong")).to_have_text(["2,581", "5,162", "0"])
    _choice(page, "relay", "rollback").click()
    expect(page.locator(".osRelay .osKpi strong")).to_have_text(["0", "0", "0"])
    _section(page, "commit")

    _choice(page, "page", "plans").click()
    _choice(page, "mode", "full").click()
    _choice(page, "plan", "88").click()
    _choice(page, "inspect", "v06").click()
    expect(page.locator(".osFollow")).to_contain_text("63/64")
    expect(page.locator(".osFollow code")).to_have_text("A1F → A2F → A1F → A1F")
    _choice(page, "inspect", "v02").click()
    score = data["scores"]["regular"]["88"]
    expect(page.locator(".osVersions button")).to_have_count(len(data["truth"]))
    expect(page.locator(".osNumbers strong").first).to_have_text(
        f"{len(score['summary']['full']['found'])} / 9"
    )
    expect(page.locator(".osCase h3")).to_have_text(data["truth"]["v02"]["title_en"])
    expect(page.locator(".osPath code")).to_have_text(
        " → ".join(score["versions"]["v02"]["examples"]["full"]["path"])
    )
    _section(page, "plans")

    _choice(page, "page", "cost").click()
    _section(page, "cost")
    expect(page.locator(".osInstall strong")).to_have_text("52.72 s")
    medians = data["cost"]["batch"]["summary_ms"]
    expect(page.locator(".osBench strong")).to_have_text(
        [f"{float(medians[key]['median']):.2f} ms" for key in ("manual", "library", "paired")]
    )
    expect(page.locator(".osCost aside")).to_contain_text(
        f"{data['cost']['mcp']['mcp_calls']:,} in-process MCP SDK calls"
    )
    page.go_back()
    expect(page).to_have_url(url + "#view=shop&page=plans&group=regular&plan=88&inspect=v02&lang=en")
    expect(_choice(page, "page", "plans")).to_have_attribute("aria-current", "page")
    expect(_choice(page, "plan", "88")).to_have_attribute("aria-pressed", "true")
    expect(_choice(page, "inspect", "v02")).to_have_attribute("aria-pressed", "true")
    page.go_forward()
    expect(page).to_have_url(url + "#view=shop&page=cost&lang=en")
    expect(_choice(page, "page", "cost")).to_have_attribute("aria-current", "page")
    _transport(page, data["wire"])
    _required(page, data)
    _storefront(page, data["store"])
    _totals(page, data["store"])
    page.goto("about:blank")
    print(
        "  Oscar · six offline views, storefront, item fields, MCP, controls, required paths, two languages, replay commands, 18 access, 3 column, 3 grouped and 3 history receipts"
    )
