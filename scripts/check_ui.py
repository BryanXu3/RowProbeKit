"""Offline browser tests for the research lab, demo, and exported reports.

Run scripts/render.py first. Requires the Playwright Python package and a matching
local browser. Execute only for a trusted checkout. Builder tests run generated Python. No network, external servers or persistent browser profiles.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from access_browser import test_access  # noqa: E402
from data_path_browser import test_study_links  # noqa: E402
from guide_browser import test_guide  # noqa: E402
from history_browser import test_history  # noqa: E402
from history_matrix import history_matrix  # noqa: E402
from linked_browser import test_linked  # noqa: E402
from pickup_browser import test_pickup  # noqa: E402
from query_browser import test_query  # noqa: E402
from query_matrix import matrix  # noqa: E402
from release_browser import test_release  # noqa: E402
from shop_browser import check_shop  # noqa: E402
from tenant_browser import test_tenants  # noqa: E402

from rowprobekit import capture, compare, ok, save_report, unavailable  # noqa: E402

WIDTHS = [
    1440,
    1200,
    1101,
    1024,
    981,
    960,
    901,
    900,
    821,
    820,
    761,
    760,
    601,
    590,
    500,
    490,
    440,
    390,
    381,
    360,
    320,
]
VIEWPORTS = [1440, 1024, 390, 320]
TITLES = {"builder": "生成测试", "lab": "订单实验台", "study": "研究方法", "report": "order-desk"}


def require(condition, msg):
    if not condition:
        raise AssertionError(msg)


def long_report(directory):
    field = "v" * 48
    case = {
        "id": "a",
        "tool": "Order" + "X" * 43,
        "args": {},
        "expect": {field: "A"},
        "probes": [
            {"id": "decoy" + "x" * 43, "kind": "invariant"},
            {"id": "owner" + "x" * 43, "kind": "responsive", "expect": {field: "B"}},
        ],
    }
    spec = {
        "format": "rowprobekit/v1",
        "name": "Local" + "A" * 43,
        "cases": [{**deepcopy(case), "id": "Public" + "z" * 40 + f"{i:02d}"} for i in range(24)],
    }

    def handler(cid, probe, _tool, _args):
        if cid.endswith("00"):
            return unavailable()
        return ok({field: "B" if probe.startswith("owner") else "A"})

    before = capture(spec, "Before" + "a" * 42, handler)
    after = capture(spec, "After" + "b" * 43, handler)
    after["events"][6]["result"] = ok({field: "X"})
    return save_report(compare(spec, before, after), directory)


def inspect(page, name, width, failures, folder, *, capture=True):
    page.set_viewport_size({"width": width, "height": 940 if width > 900 else 850})
    issues = page.evaluate("""() => {
      const issue = [];
      if (document.documentElement.scrollWidth > innerWidth + 1)
        issue.push('viewport: '+document.documentElement.scrollWidth);
      for(const el of document.querySelectorAll(
        'button,h1,h2,article,aside,nav,.record,.resultNode,.strip,.numeral,.diagnosis,.entry,.rowTag,.sampleGroup,.actuals,.choices,.inspect,.feature,.tablehead,.caseKey,.brand,.compare,.headline,.selector,.rate,dialog[open],.tableStatus,.title,.mastActions,.buildMatrix,.buildPick,.buildSettings,.buildPreview,.buildFile,.orderStrip,.permitBody,.permitView,.permitAnswers,.desk,.dCard,.acRows,.deskActions,.dBetween,.rvGridCells,.rvBuilds,.rvToolBar,.rvVersion,.rvCompare,.nearest,.deskHead,.kRows,.kRows td,.kRows th,.keyCard,.keyChoices,.keyTools,.qLayout,.qContext,.qNode,.qSql,#qStatement,.qRecap,.qSource,.qMarks,.qActions,.qDiagram,.qFetched span,.tenantTrace li,.tenantAnswers,.tenantCall,.acMeter,.acBalance,.sxNode,.sxSlip,.sxSource,.sxTrace,.sxScore,.sxValue,.sxCases,.sxFollowStudy,.sxCaseList,.sxCasesIntro,.sxPairIntro,.sxReduce,.sxReduceTop,.sxTape,.sxTape li,.sxPair,.sxCompare,.sxFlow,.hxMetrics,.hxListRows,.hxStep,.hxCell,.hxMeta,.hxCoverage,.hxGroups,.hxGroups section,.svExercise,.svOrder,.svTools,.svDiagram,.svRecord,.svObserved,.svStage,.svFacts,.hxSwitch,.sxBoardTop,.qSeqControls,.qSeqBody'
      )) {
        if (!el.clientWidth || !el.clientHeight || el.closest('dialog:not([open])'))continue;
        if(el.scrollWidth>el.clientWidth+2)
          issue.push(el.tagName+'.'+el.className+' '+el.innerText.slice(0,24)+' +'+(el.scrollWidth-el.clientWidth));
      }
      const rail=document.querySelector("aside.sxCases"), choices=rail?.querySelector(".sxChoices");
      if(choices){
        if(choices.clientWidth < rail.clientWidth - 30)issue.push("scenario titles squeezed by adjacent columns");
        for(const label of choices.querySelectorAll("b")){
          const rect=label.getBoundingClientRect();
          const line=parseFloat(getComputedStyle(label).lineHeight);
          if(rect.height>line*2+2)issue.push("scenario label over two lines: "+label.innerText);
        }
      }
      return issue.slice(0,6);
    }""")
    if issues:
        failures.append([name, width, issues])
    if folder and width in VIEWPORTS and capture:
        height = page.evaluate("Math.ceil(document.documentElement.scrollHeight)")
        page.set_viewport_size({"width": width, "height": height})
        page.evaluate("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
        page.screenshot(path=folder / f"{name}-{width}.png", animations="disabled")


def test_keyboard(page):
    """Activation and focus through rerenders, without a pointing device."""
    page.goto((ROOT / "index.html").as_uri() + "#view=lab")
    page.set_viewport_size({"width": 1280, "height": 850})

    def activate(selector, key="Enter"):
        button = page.locator(selector)
        button.focus()
        page.keyboard.press(key)
        return button

    expect(activate('.simSwitch [data-trial="other"]', "Space")).to_be_focused()
    expect(page.locator('.simSwitch [data-trial="other"]')).to_have_attribute("aria-pressed", "true")
    trace = activate('[data-open="trace"]')
    expect(page.locator("#trace")).to_be_visible()
    page.keyboard.press("Escape")
    expect(trace).to_be_focused()
    expect(activate('.tabs [data-view="builder"]')).to_be_focused()
    expect(activate('[data-rule="exact"]', "Space")).to_be_focused()
    expect(page.locator("#buildStatus")).to_contain_text("退出 0")
    open_code = activate("#seeCode")
    expect(page.locator("#codeDialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(open_code).to_be_focused()
    expect(activate('.tabs [data-view="report"]')).to_be_focused()
    expect(activate('.caseItem[data-case="revoked"]')).to_be_focused()
    expect(activate('.matrix [data-probe="cutoff"]')).to_be_focused()
    expect(page.locator('.matrix [data-probe="cutoff"]')).to_have_attribute("aria-pressed", "true")
    dialog = activate("#openFile")
    expect(page.locator("#reader")).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_focused()
    activate('.tabs [data-view="study"]')
    expect(page).to_have_url(re.compile(r"view=study"))
    expect(page.locator(".permitStage b")).to_have_text(["3 / 8", "4 / 8", "5 / 8"])
    activate(".permitStudyBox summary")
    expect(page.locator(".permitStudyBox details p")).to_contain_text("8/8")
    activate("[data-grant-example]")
    expect(page.locator(".permitAnswers b")).to_have_text(["未覆盖", "已覆盖"])
    expect(page).to_have_url(re.compile(r"sample=roles-merged"))
    page.go_back()
    expect(page.locator(".permissionStudy")).to_be_visible()
    # Fresh page for subsequent cases and no retained UI choices.
    page.goto("about:blank")


def test_studio(page, failures, folder):
    page.goto((ROOT / "index.html").as_uri())
    expect(page.locator(".record")).to_have_count(2)
    expect(page.locator(".rowTag.correct")).to_have_count(1)
    expect(page.locator(".rowTag.incorrect")).to_have_count(1)
    expect(page.locator(".recordStack")).to_contain_text("order-11")
    expect(page.locator(".resultNode")).to_contain_text("order-12")
    page.locator(".featureBtns .solid").click()
    expect(page.locator(".rowTag.incorrect")).to_have_count(2)
    page.locator(".featureBtns .solid").click()
    expect(page.locator(".record.edited .person0")).to_have_count(1)
    page.locator(".featureBtns .solid").click()
    expect(page.locator(".record.edited")).to_have_count(0)
    for lang in ("zh", "en"):
        for view in ("lab", "report", "builder", "study"):
            page.locator(f'.tabs [data-view="{view}"]').click()
            if lang == "zh":
                require(TITLES[view] in page.title(), "Unexpected title")
            for width in WIDTHS:
                inspect(page, view + "-" + lang, width, failures, folder)
            page.set_viewport_size({"width": 1440, "height": 970})
        page.locator("#lang").click()
    for order in ("AB", "CAB", "CBA", "ABC"):
        page.locator(f'[data-order="{order}"]').click()
        values = page.locator(".rate b").all_inner_texts()
        counts = {"AB": [4, 8, 12], "CAB": [4, 8, 12], "CBA": [], "ABC": [0, 8, 12]}[order]
        if counts:
            require([int(x.split()[0]) for x in values] == counts, "Wrong insertion-order numbers")
        else:
            require(values == ["—"] * 3, "No-denominator state")
        total = 1 if order == "AB" else 4
        expect(page.locator("[data-edit]")).to_have_count(total)
        for i in range(total):
            page.locator("[data-edit]").nth(i).click()
            expect(page.locator('[data-edit][aria-pressed="true"]')).to_have_count(1)
    page.locator("[data-reproduce]").click()
    expect(page.locator("#cmdText")).to_contain_text("sensitivity/study.py")
    page.keyboard.press("Escape")
    page.locator('[data-open="source"]').click()
    page.locator("#source summary").click()
    expect(page.locator("#source details")).to_contain_text("Sierra")
    page.locator("#source [data-close]").click()
    expect(page.locator(".samplePicks button")).to_have_count(16)
    page.locator('[data-pair="pair-08"]').click()
    expect(page.locator(".simTitle")).to_contain_text("索引冲突")
    page.locator("[data-open=trace]").click()
    expect(page.locator("#trace .traceTable td.errorText")).to_have_count(1)
    expect(page.locator("#trace .traceTable td.errorText")).to_contain_text("order-16")
    page.locator("#pairCopy").click()
    require(page.evaluate("window.copied").endswith("pair-08"), "Trace command uses the wrong pair")
    for width in (1440, 390, 320):
        inspect(page, "trace", width, failures, folder)
    page.locator("#trace [data-close]").click()
    page.set_viewport_size({"width": 1440, "height": 940})
    expect(page).to_have_url(re.compile(r"pair=pair-08"))
    page.go_back()
    expect(page.locator(".paper")).to_be_visible()
    page.go_forward()
    expect(page.locator(".simTitle")).to_contain_text("索引冲突")
    page.locator("[data-open=trace]").click()
    expect(page.locator("#trace .traceTable td.errorText")).to_have_count(1)
    expect(page.locator("#trace .traceTable td.errorText")).to_contain_text("order-16")
    page.locator("#pairCopy").click()
    require(page.evaluate("window.copied").endswith("pair-08"), "Trace command uses the wrong pair")
    for width in (1440, 390, 320):
        inspect(page, "trace", width, failures, folder)
    page.locator("#trace [data-close]").click()
    page.set_viewport_size({"width": 1440, "height": 940})
    page.locator('[data-move="-1"]').click()
    expect(page.locator(".simTitle")).to_contain_text("pair-07")
    page.locator('[data-move="1"]').click()
    expect(page.locator(".simTitle")).to_contain_text("pair-08")
    expect(page.locator(".blocks button")).to_have_count(36)
    page.locator('[data-sample="same"]').click()
    expect(page.locator(".simTitle")).to_contain_text("pair-06")
    page.locator('.blocks [data-band="1"][data-pair="pair-02"]').click()
    expect(page.locator('.simulator .simSwitch [aria-pressed="true"]')).to_have_text("只改乙")
    expect(page).to_have_url(re.compile(r"pair=pair-02&test=other"))
    page.reload()
    expect(page.locator(".simTitle")).to_contain_text("pair-02")
    expect(page.locator('.simulator .simSwitch [aria-pressed="true"]')).to_have_text("只改乙")
    for i in range(16):
        for probe in ("base", "other", "own"):
            page.locator(f'.simSwitch [data-trial="{probe}"]').click()
            require(
                page.evaluate("""() => {
              const sample=JSON.parse(document.getElementById("data").textContent).study.pairs.find(
                p=>p.id===document.querySelector(".simTitle code").textContent
              );
              const check=sample.checks[document.querySelector('.simSwitch [aria-pressed=true]').dataset.trial];
              const node=document.querySelector('.resultNode code').textContent;
              const count=document.querySelectorAll('.rowTag.incorrect').length;
              return node===sample.orders[check.selected] && count===check.selected+Number(check.result!==check.values[0]);
            }"""),
                f"Trace mismatch at {i} / {probe}",
            )
        page.locator('[data-move="1"]').click()
    page.locator('[data-open="run"]').click()
    for i in (1, 0, 2):
        page.locator(f'[data-command="{i}"]').click()
        page.locator("#copy").click()
        require(page.evaluate("window.copied") == page.locator("#cmdText").inner_text(), "Wrong copy")
        inspect(page, "quick", 320, failures, folder, capture=False)
    page.locator("#run [data-close]").click()
    page.locator("[data-home]").click()
    expect(page.locator(".simTitle")).to_contain_text("pair-06")
    page.locator('.tabs [data-view="report"]').click()


def run_generated(folder, path, rule):
    """Execute the trusted checkout's generated test in a private directory."""
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    expected = int(rule != "exact")
    run = subprocess.run(
        [sys.executable, "-B", path],
        cwd=folder,
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
        check=False,
    )
    require(run.returncode == expected, f"Builder exit mismatch: {run.stderr}")
    output = run.stdout.splitlines()
    page = Path(output[1])
    require(page.is_file() and page.is_relative_to(folder.resolve()), "Missing generated report")
    report = json.loads(page.with_name("report.json").read_bytes())
    require(report["verdict"].upper() == output[0] == ("FAIL" if expected else "PASS"), "Builder decision")
    require(
        report["summary"]["candidate_calls"] == report["summary"]["baseline_calls"] == 12, "Builder calls"
    )
    return report, page


def test_builder(page, tmp, failures, folder):
    page.goto((ROOT / "index.html").as_uri() + "#view=builder")
    expect(page.locator("#builder")).to_be_visible()
    page.set_viewport_size({"width": 1230, "height": 915})
    page.locator("#copyBuilder").click()
    require(
        page.evaluate("window.copied") == "PYTHONPATH=src python3 -B test_rowprobe.py", "Builder command"
    )
    page.locator("#build-field").fill("orderFlag")
    page.locator("#build-after").fill("silver")
    expect(page.locator("#saveTest")).to_be_disabled()
    expect(page.locator("#buildError")).not_to_be_empty()
    for field, value in (("after", "<img>"), ("after", 'x" + code()'), ("field", "invalid identifier")):
        page.locator("#build-" + field).fill(value)
        expect(page.locator("#seeCode")).to_be_disabled()
        expect(page.locator(".buildMatrix")).to_have_count(0)
    page.locator("#builderReset").click()
    root = (tmp / "generated files").resolve()
    root.mkdir()
    script = root / "test_rowprobe.py"
    for preset in range(3):
        page.locator(f'[data-preset="{preset}"]').click()
        if preset == 0:
            page.locator("#build-field").fill("member_group")
            page.locator("#build-before").fill("新用户")
            page.locator("#build-after").fill("正式会员")
            page.locator("#lang").click()
            expect(page.locator("#build-after")).to_have_value("正式会员")
            require("member_group" not in page.url, "Builder linked custom values")
            page.locator("#lang").click()
        if preset == 1:
            page.locator("#build-after").fill("1.2")
            expect(page.locator("#seeCode")).to_be_disabled()
            page.locator("#build-after").fill("-7")
        if preset == 2:
            page.locator("#build-before").select_option("false")
            expect(page.locator("#saveTest")).to_be_disabled()
            page.locator("#build-after").select_option("true")
        for rule in ("last", "stale", "exact"):
            page.locator(f'[data-rule="{rule}"]').click()
            preview = page.locator(".buildMatrix tbody tr").evaluate_all("""rows=>rows.map(
                row=>Array.from(row.querySelectorAll("td")).slice(1).map(cell=>cell.className==="matches")
            )""")
            require(len(preview) == 3, "Missing preview")
            page.locator("#seeCode").click()
            source = page.locator("#testSource").text_content()
            require("@@" not in source, "Builder placeholder not expanded")
            if not preset and rule == "last":
                page.locator("#copyCode").click()
                require(page.evaluate("window.copied") == source, "Clipboard copy lost code")
                for width in [1440, 390, 320]:
                    inspect(page, "script", width, failures, folder)
                page.set_viewport_size({"width": 1210, "height": 880})
            if rule == "stale":
                page.locator("#codeDialog [data-close]").click()
            with page.expect_download() as event:
                page.locator("#saveTest" if rule == "stale" else "#saveCode").click()
            require(event.value.suggested_filename == script.name, "Unexpected builder filename")
            event.value.save_as(script)
            if rule != "stale":
                page.keyboard.press("Escape")
            require(script.read_text(encoding="utf-8") == source, "Preview differs from script")
            report, generated = run_generated(root, script, rule)
            checks = [
                [c["after"]["worlds"][i]["value"] == "match" for c in report["cases"]] for i in range(3)
            ]
            require(preview == checks, f"Preview/Python disagree: {preset}, {rule}")
            for case in report["cases"]:
                require(
                    [c["id"] for c in case["after"]["worlds"]] == ["base", "other-02", "target"],
                    "Probe mapping",
                )
            require("正式会员" not in generated.read_text(encoding="utf-8"), "Fixture value in report")
    require(len(list((root / "artifacts").iterdir())) == 9, "Multiple downloads reused a report directory")
    page.locator('[data-preset="0"]').click()
    page.locator("#build-field").fill("x" * 32)
    page.locator("#build-before").fill("A" * 24)
    page.locator("#build-after").fill("B" * 24)
    for width in [1024, 820, 390, 320]:
        inspect(page, "wide-values", width, failures, folder)
    page.locator("#builderReset").click()
    expect(page.locator("#build-before")).to_have_value("silver")
    page.locator('.tabs [data-view="report"]').click()
    page.locator("#openFile").click()
    page.locator("#reportfile").set_input_files(generated.with_name("report.json"))
    expect(page.locator("#closeFile")).to_be_visible()
    expect(page.locator(".kicker")).to_contain_text("record-lookup")
    expect(page.locator("#casetitle")).to_contain_text("目标排第 1 位")
    expect(page.locator(".orderSketch li")).to_have_count(2)
    page.locator('[data-probe="other-02"]').click()
    expect(page.locator(".orderSketch li.editRow")).to_contain_text("第 2 条")
    page.locator('[data-step="1"]').click()
    expect(page.locator("#casetitle")).to_contain_text("目标排第 2 位")
    page.locator('[data-probe="target"]').click()
    expect(page.locator(".orderSketch li.focusRow.editRow")).to_contain_text("第 1 条")
    for width in (1440, 390, 320):
        inspect(page, "generated", width, failures, folder)
    page.locator("#closeFile").click()


def test_report(page, folder, failures):
    page.set_viewport_size({"width": 1280, "height": 885})
    expect(page.locator(".caseItem")).to_have_count(7)
    expect(page.locator(".testrow")).to_have_count(4)
    page.locator("#decision").click()
    expect(page.locator("#overall")).to_be_visible()
    expect(page.locator("#overall .tally")).to_have_count(6)
    expect(page.locator("#overall .tally").nth(1).locator(".cell")).to_have_text(["15", "6", "0"])
    expect(page.locator("#overall .tally").nth(5).locator(".cell")).to_have_text(["6", "3", "3"])
    for width in (1440, 390, 320):
        inspect(page, "evidence", width, failures, folder)
    page.locator("#closeOverall").click()
    page.set_viewport_size({"width": 1280, "height": 885})
    page.locator("#guide").click()
    expect(page.locator("#manual")).to_be_visible()
    page.locator("#close").click()
    for f, n in (("fail", 5), ("review", 1), ("pass", 1), ("all", 7)):
        page.locator(f'[data-filter="{f}"]').click()
        expect(page.locator(".caseItem")).to_have_count(n)
    page.locator('[data-case="same-answer"]').click()
    page.locator('.choices [data-probe="neighbor"]').click()
    expect(page.locator(".outputs b")).to_have_text(["A", "B"])
    page.locator("#evidence summary").click()
    expect(page.locator(".finding")).to_contain_text("INVARIANT_CHANGED")
    for i, file in ((0, "report.json"), (1, "fixed.json")):
        page.locator(f'[data-build="{i}"]').click()
        with page.expect_download() as download:
            page.locator("#export").click()
        require(
            json.loads(Path(download.value.path()).read_bytes())
            == json.loads((ROOT / "demo" / file).read_bytes()),
            "Export mismatch",
        )
    expect(page.locator(".finding")).to_have_count(0)
    page.locator("#decision").click()
    expect(page.locator("#overall .tally").nth(5).locator(".cell")).to_have_text(["12", "0", "0"])
    page.keyboard.press("Escape")
    expect(page.locator(".outputs b")).to_have_text(["A", "A"])
    expect(page.locator("#casetitle")).to_contain_text("关联买家")
    page.locator("#lang").click()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator("#casetitle")).to_contain_text("Only Ava")
    check_urls = set()
    for i in (1, 0):
        page.locator(f'[data-build="{i}"]').click()
        for case in ("same-answer", "silent-read", "mask", "frozen", "revoked", "no-witness", "clean"):
            page.locator(f'[data-case="{case}"]').click()
            suffix = "&build=fixed&lang=en" if i else "&lang=en"
            expect(page).to_have_url(
                re.compile(r"case=" + re.escape(case) + r"&probe=[^&]+" + suffix + r"$")
            )
            current = page.evaluate("location.href")
            require(
                "case=" + case in current and (("build=fixed" in current) == bool(i)),
                f"Deep link did not update for {i} / {case}: {current}",
            )
            check_urls.add(current)
            for j in range(4):
                page.locator(".matrix .testrow").nth(j).click()
                expect(page.locator('.choices [aria-pressed="true"]')).to_have_count(1)
                expect(page.locator('.matrix [aria-pressed="true"]')).to_have_count(1)
                expect(page.locator(".inspectHead")).to_be_visible()
            inspect(page, "example-" + case, 901, failures, None, capture=False)
    require(len(check_urls) == 14, "Build or case lost in shareable link")
    page.locator("#lang").click()
    page.locator('[data-step="1"]').click()
    expect(page.locator("#casetitle")).to_contain_text("只改乙")
    page.locator('[data-step="-1"]').click()
    page.locator('.choices [data-probe="buyer"]').click()
    expect(page).to_have_url(re.compile(r"case=clean&probe=buyer$"))
    page.reload()
    expect(page.locator('.testrow[aria-pressed="true"]')).to_have_attribute("data-probe", "buyer")
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#case-menu").click()
    page.locator('[data-case="no-witness"]').click()
    expect(page.locator("#case-menu")).to_have_attribute("aria-expanded", "false")
    expect(page.locator("#casetitle")).to_contain_text("无法核实")
    page.locator('[data-build="1"]').click()
    expect(page.locator("#casetitle")).to_contain_text("独立记录")
    inspect(page, "fixed-mobile", 390, failures, folder)
    test_intake(page, folder, failures)
    if page.locator(".tabs").count():
        test_gallery(page, folder, failures)
        page.locator('.tabs [data-view="lab"]').click()
        expect(page.locator(".simulator")).to_be_visible()


def test_gallery(page, folder, failures):
    page.set_viewport_size({"width": 1280, "height": 940})
    picker = page.locator("#samples")
    for main, variants in (
        (
            "extra-row",
            {
                "outputs": "pass",
                "extra-row": "fail",
                "reject-all": "fail",
                "no-trace": "review",
                "scoped": "pass",
            },
        ),
        ("roles-merged", {"roles-merged": "fail", "reviewer-lost": "fail", "grant-fixed": "pass"}),
        ("renewal", {"renewal": "fail", "loan-control": "pass"}),
        ("mask-change", {"mask-change": "fail", "mask-repair": "pass", "mask-control": "pass"}),
    ):
        picker.select_option(main)
        expect(page.locator(".gallerySide")).to_be_visible()
        for name, verdict in variants.items():
            page.locator(f'[data-variant="{name}"]').click()
            expect(page.locator("#decision .pill")).to_have_class("pill " + verdict)
            expect(page.locator(f'[data-variant="{name}"]')).to_have_attribute("aria-current", "true")
            expect(page.locator("#evidence")).to_have_attribute("open", "")
            expect(page.locator(".visual")).to_have_count(0)
            expect(page.locator(".testrow").first).to_be_visible()
        if main == "roles-merged":
            page.locator('[data-variant="roles-merged"]').click()
            for mode, failed in (
                ("roles-merged", "base"),
                ("reviewer-lost", "withdrawn"),
                ("grant-fixed", None),
            ):
                page.locator(f'[data-variant="{mode}"]').click()
                for probe in ("separate", "complete", "withdrawn", "base"):
                    page.locator(f'.testrow[data-probe="{probe}"]').click()
                    expect(page.locator(".permitView tbody tr")).to_have_count(2)
                    expect(page.locator(".permitView .fit")).to_have_count(3 if probe == "complete" else 2)
                    expected = {
                        "separate": "未覆盖",
                        "complete": "已覆盖",
                        "withdrawn": "拒绝查询",
                        "base": "未覆盖",
                    }[probe]
                    actual = (
                        ("未覆盖" if probe == "withdrawn" else "已覆盖") if probe == failed else expected
                    )
                    expect(page.locator(".permitAnswers b")).to_have_text([expected, actual])
                    expect(page.locator(".permitAnswers .fail")).to_have_count(int(probe == failed))
            page.locator('[data-variant="roles-merged"]').click()
        for width in (1440, 901, 390, 320):
            inspect(page, "gallery-" + main, width, failures, folder)
        page.locator("#case-menu").click()
        page.locator(f'[data-variant="{main}"]').click()
        expect(page.locator("#case-menu")).to_have_attribute("aria-expanded", "false")
        page.locator("#lang").click()
        expect(page).to_have_url(re.compile(r"sample=" + main + r".*&lang=en$"))
        page.reload()
        expect(page.locator(".gallerySide")).to_be_attached()
        expect(page.locator("#decision .pill")).to_have_class("pill fail")
        page.set_viewport_size({"width": 1280, "height": 940})
        page.locator(".reproduce summary").click()
        expect(page.locator(".reproduce pre")).to_contain_text("PYTHONPATH=src")
        page.locator("#lang").click()
    picker.select_option("orders")
    expect(page.locator(".caseItem")).to_have_count(7)
    expect(page.locator(".visual")).to_be_visible()


def test_intake(page, folder, failures):
    page.set_viewport_size({"width": 1280, "height": 885})
    report = json.loads((ROOT / "demo/report.json").read_text())
    initial = page.locator("#casetitle").inner_text()
    page.locator("#openFile").click()
    expect(page.locator("#reader")).to_be_visible()
    for width in (1440, 390, 320):
        inspect(page, "reader", width, failures, folder)
    invalid = [
        b"not-json",
        b'{"suite":"overwritten",' + json.dumps(report).encode()[1:],
        json.dumps(report).replace('"calls": 2', '"calls": 2.0', 1).encode(),
        b'{"format":"rowprobekit/capture-v1"}',
        b"",
        json.dumps({**report, "verdict": "pass"}).encode(),
        json.dumps({**report, "data": {"secret": "SENSITIVE_SAMPLE"}}).encode(),
        json.dumps({**report, "suite": "<img onerror='window.xss=true' />"}).encode(),
    ]
    stale = deepcopy(report)
    stale["summary"]["evidence"]["after"]["eligible"]["match"] = 21
    invalid.append(json.dumps(stale).encode())
    for field, value in (("status", "denied"), ("relation", "unknown"), ("verdict", "review")):
        invalid_world = deepcopy(report)
        invalid_world["cases"][0]["after"]["worlds"][0][field] = value
        invalid.append(json.dumps(invalid_world).encode())
    for file in invalid:
        page.locator("#reportfile").set_input_files(
            {"name": "data.json", "mimeType": "application/json", "buffer": file}
        )
        expect(page.locator("#readError")).not_to_be_empty()
        expect(page.locator("#casetitle")).to_have_text(initial)
    require(not page.evaluate("window.xss"), "Invalid input executed")
    page.locator("#reportfile").set_input_files(ROOT / "demo" / "report.json")
    expect(page.locator("#closeFile")).to_be_visible()
    expect(page.locator("#casetitle")).to_have_text("same-answer")
    expect(page.locator(".simulator")).to_have_count(0)
    expect(page.locator(".visual")).to_have_count(0)
    expect(page.locator("#decision")).to_contain_text("暂缓发布")
    inspect(page, "import", 390, failures, folder)
    page.locator("#openFile").click()
    repaired = json.loads((ROOT / "demo/fixed.json").read_bytes())
    repaired["suite"] = "imported"
    page.evaluate(
        """r=>{
      const file=new File([JSON.stringify(r)],'control.json',{type:'application/json'});
      const event=new Event('drop',{bubbles:true,cancelable:true});
      Object.defineProperty(event,'dataTransfer',{value:{files:[file]}});
      document.querySelector('#drop').dispatchEvent(event);
    }""",
        repaired,
    )
    expect(page.locator("#reader")).not_to_be_visible()
    expect(page.locator(".kicker")).to_contain_text("imported")
    expect(page.locator("#decision")).to_contain_text("检查通过")
    with page.expect_download() as result:
        page.locator("#export").click()
    require(
        json.loads(Path(result.value.path()).read_bytes()) == repaired,
        "Uploaded and re-exported data changed",
    )
    page.locator("#closeFile").click()
    expect(page.locator(".visual")).to_have_count(1)
    expect(page.locator("#closeFile")).to_have_count(0)


def test_mixed_evidence(page, tmp):
    """A green candidate does not imply that both sides were verified."""
    spec = {
        "format": "rowprobekit/v1",
        "name": "test",
        "cases": [
            {
                "id": "reach",
                "tool": "status",
                "args": {},
                "expect": {"count": 1},
                "sources": ["allowed"],
                "probes": [
                    {"id": "other", "kind": "invariant"},
                    {"id": "own", "kind": "responsive", "expect": {"count": 2}},
                ],
            }
        ],
    }

    def read(_case, probe, *_):
        return ok({"count": 2 if probe == "own" else 1}, ["allowed"])

    left = capture(spec, "old", read)
    right = capture(spec, "new", read)
    left["events"].pop(0)
    page.goto(save_report(compare(spec, left, right), tmp / "old-incomplete").as_uri())
    expect(page.locator(".callout.review")).to_contain_text("基准版证据不完整")
    expect(page.locator(".title .pill")).to_contain_text("需复核")
    page.locator("#guide").click()
    expect(page.locator("#manual")).to_contain_text("before.json")
    expect(page.locator("#manual")).not_to_contain_text("v2-fixed.json")
    page.keyboard.press("Escape")
    left = capture(spec, "old", read)
    right["events"][0]["result"] = ok({"count": 1})
    right["events"][3]["result"] = ok({"count": 1}, ["wrong"])
    page.goto(save_report(compare(spec, left, right), tmp / "mixed").as_uri())
    details = page.locator(".callout.fail")
    expect(details).to_contain_text("证据缺失")
    require(
        details.inner_text().index("批准集合") < details.inner_text().index("证据缺失"),
        "Missing evidence hides a violation",
    )
    page.locator("#lang").click()
    expect(details).to_contain_text("Observed row keys")
    page.locator("#openFile").click()
    page.locator("#reportfile").set_input_files(tmp / "old-incomplete" / "report.json")
    expect(page.locator(".callout.review")).to_contain_text("baseline evidence is incomplete")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--browser", choices=["chrome", "chromium", "webkit", "firefox"], default="chrome")
    args = parser.parse_args()
    folder = args.screenshots
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
    errors = []
    failures = []
    with TemporaryDirectory() as tmp, sync_playwright() as w:
        if args.browser == "firefox":
            # Keep macOS Firefox app state separate even from the user's default profile.
            dirs = {key: str((Path(tmp) / key).resolve()) for key in ("MOZ_APP_DATA", "MOZ_LOCAL_APP_DATA")}
            for path in dirs.values():
                Path(path).mkdir()
            browser = w.firefox.launch(env={**os.environ, **dirs})
        else:
            browser = (
                w.chromium.launch(channel="chrome")
                if args.browser == "chrome"
                else getattr(w, args.browser).launch()
            )
        ctx = browser.new_context(
            offline=True, viewport={"width": 1440, "height": 970}, reduced_motion="reduce"
        )
        ctx.add_init_script("""Object.defineProperty(navigator,'clipboard',{ value:{
              writeText: async text=>{window.copied=text;}
            }});""")
        page = ctx.new_page()
        page.set_default_timeout(3500)
        expect.set_options(timeout=3200)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" else None)
        page.on(
            "request",
            lambda r: errors.append("external request") if r.url.startswith(("https:", "http:")) else None,
        )
        try:
            test_guide(page, WIDTHS, folder)
            check_shop(page, (ROOT / "index.html").as_uri(), folder)
            page.goto("about:blank")
            test_release(page, Path(tmp), failures, folder, inspect, WIDTHS)
            test_pickup(page, Path(tmp), failures, folder, inspect, WIDTHS)
            page.goto("about:blank")
            test_history(page, Path(tmp), failures, folder, inspect, WIDTHS)
            page.goto("about:blank")
            test_access(page, Path(tmp), failures, folder, inspect, WIDTHS)
            page.goto("about:blank")
            history_matrix(page)
            matrix(page)
            test_query(page, Path(tmp), failures, folder, inspect, WIDTHS)
            page.goto("about:blank")
            test_study_links(page, Path(tmp), failures, folder, inspect, WIDTHS)
            test_tenants(page, failures, folder, inspect, WIDTHS)
            test_linked(page, (ROOT / "index.html").as_uri())
            page.goto("about:blank")
            test_keyboard(page)
            test_studio(page, failures, folder)
            test_builder(page, Path(tmp), failures, folder)
            test_report(page, folder, failures)
            page.goto((ROOT / "demo/index.html").as_uri())
            test_report(page, None, failures)
            test_mixed_evidence(page, Path(tmp))
            page.goto(long_report(Path(tmp)).as_uri())
            page.locator("#case-menu").click()
            page.locator('[data-filter="review"]').click()
            expect(page.locator(".caseItem")).to_have_count(1)
            page.locator('[data-filter="all"]').click()
            page.locator(".caseItem").last.click()
            for width in WIDTHS:
                inspect(page, "long-ids", width, failures, folder)
            page.locator("#lang").click()
            inspect(page, "long-en", 320, failures, folder)
        finally:
            browser.close()
            if failures:
                print(f"{len(failures)} layouts to check")
                for row in failures[:40]:
                    print(row)
            if errors:
                print("Page errors:", errors[:6])
    require(not failures and not errors, "Browser regression")
    print(
        f"{args.browser}: offline sequences, release, grants, tenant rotations, blind spots, refusals, lab, study, keyboard, linked reports, generated tests, exports, all 16 pairs and {len(WIDTHS)} widths OK"
    )


if __name__ == "__main__":
    main()
