"""Offline acceptance for the sequence exercise and detached history receipts."""

import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect
from query_browser import ROOT, URL, _download

from experiments.histories import case as reservation
from rowprobekit import (
    EXIT,
    HistoryTrial,
    LookupSequence,
    canonical,
    isolate_history,
    load,
    loads,
    ok,
    save_history,
    unavailable,
)
from rowprobekit.history_demo import expense_factory, expense_plan
from rowprobekit.history_report import cell_status
from rowprobekit.spec import LIMIT, freeze

HOME = URL + "#view=history"
TEST = "test_rowprobe_history.py"


def _commands(page, commands):
    page.locator('[data-open="run"]').click()
    expect(page.locator("#run [data-command]")).to_have_count(len(commands))
    for i, command in enumerate(commands):
        page.locator(f'[data-command="{i}"]').click()
        assert page.locator("#cmdText").text_content() == command
        page.locator("#copy").click()
        assert page.evaluate("window.copied") == command
    page.keyboard.press("Escape")


def _expense_script(plan, report):
    # JSON.stringify preserves the public fixture's insertion order, unlike canonical().
    return (
        (ROOT / "src/rowprobekit/templates/starter_history.py.txt")
        .read_text(encoding="utf-8")
        .replace("@@METHOD@@", f'"{report["after"]}"')
        .replace("@@OUTPUTS_ONLY@@", str(report["outputs_only"]))
        .replace("@@PLAN@@", repr(freeze(plan).decode("utf-8")))
        .encode()
    )


def _run_test(page, root, expected, report, *, selector='[data-hx="test"]', name=TEST):
    """Check every byte against the local template and independently chosen public inputs first."""
    source = _download(page, selector, name)
    if source != expected:
        raise AssertionError("Downloaded history test differs from the trusted public exercise")
    with TemporaryDirectory(prefix="history-", dir=root) as work:
        script = Path(work) / name
        script.write_bytes(source)
        run = subprocess.run(
            [sys.executable, "-B", name, "--out", "receipt"],
            cwd=work,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
            capture_output=True,
            timeout=10,
            check=False,
        )
        if run.returncode != EXIT[report["verdict"]]:
            raise AssertionError(f"Unexpected history test exit {run.returncode}: {run.stderr!r}")
        assert canonical(load(Path(work) / "receipt/history.json")) == canonical(report)


def _short_test(page, root):
    order = "other north limited north other revoked south other".split()
    trial = HistoryTrial({**expense_plan(), "paths": [order]})
    result = isolate_history(
        trial,
        order,
        expense_factory("control"),
        expense_factory("repeat"),
        before="control",
        after="repeat",
    )
    assert result.sequence == ("north", "north", "south")
    expect(page.locator(".sxTape .retained")).to_have_count(3)
    page.locator(".sxReduce summary").click()
    expect(page.locator(".sxReduce details")).to_contain_text(str(result.calls))
    expect(page.locator(".sxReduce pre")).to_contain_text(" ".join(order))
    _run_test(
        page,
        root,
        _expense_script(result.focused_trial(trial).plan, result.replay),
        result.replay,
        selector="[data-sx-small]",
        name="test_history_short.py",
    )
    page.locator(".sxReduce summary").click()


def _export(page, report):
    summary = report["summary"]
    after = summary["after"]
    expect(page.locator(".hxMetrics strong")).to_have_text(
        [
            f"{after['calls']} / {summary['scheduled']}",
            f"{after['cold']['pass']} / {len(report['steps'])}",
            f"{after['all']['pass']} / {summary['paths']}",
            str(after["all"]["fail"]),
            str(after["all"]["review"]),
        ]
    )
    name = f"history-{report['suite']}-{report['after']}.json"
    saved = _download(page, '[data-hx="save"]', name)
    assert canonical(loads(saved)) == canonical(report)


def _round(page, path, index):
    choice = page.locator(f'[data-hx-round="{index}"]')
    choice.press("Enter")
    expect(choice).to_be_focused()
    expect(choice).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#hxDetail h2")).to_have_text(" → ".join(path["path"]))
    expect(page.locator("#hxDetail .pill")).to_have_class("pill " + path["gate"])
    # A matched reply can still have the wrong origin. Check both markers separately.
    cells = page.locator("#hxDetail .hxCell").evaluate_all(
        "els => els.map(el => [el.className, el.querySelector('span').className])"
    )
    assert cells == [
        ["hxCell hx-" + cell_status(cell), "hx-" + cell_status({**cell, "origin": "off"})]
        for pair in zip(path["before"][index], path["after"][index], strict=True)
        for cell in pair
    ]


def _replay(page, root, method, steps, verdict, *, outputs_only=False):
    """Compare the selected exercise, commands, downloaded test and both report runs to Python."""
    order = steps.split()
    plan = {**expense_plan(), "paths": [order]}
    report = HistoryTrial(plan).compare(
        expense_factory("control"),
        expense_factory(method),
        before="control",
        after=method,
        outputs_only=outputs_only,
    )
    assert report["verdict"] == verdict
    assert page.locator("[data-sx-step]").evaluate_all("els => els.map(el => el.value)") == order
    expect(page.locator("[data-sx-reply]")).to_have_attribute("aria-checked", str(not outputs_only).lower())
    expect(page.locator("main [role=status] .pill")).to_have_class("pill " + verdict)
    lang = "" if page.locator("html").get_attribute("lang") == "en" else " --lang zh"
    flags = (" --outputs-only" if outputs_only else "") + lang
    base = f"python3 -B run.py history --method {method}"
    run = f"{base} --path {steps}{flags}"
    _commands(
        page,
        [
            f"{run} --out history-{method}",
            f"{run} --test {TEST}\nPYTHONPATH=src python3 -B {TEST} --check-only{lang}",
            f"{base} --depth 3{flags}",
        ],
    )
    _run_test(page, root, _expense_script(plan, report), report)
    page.locator('[data-hx="report"]').click()
    expect(page.locator(".hxMeta code")).to_contain_text(report["plan_sha256"])
    for index in (0, 1):
        _round(page, report["paths"][-1], index)
    _export(page, report)
    page.locator("[data-hx-cold]").click()
    expect(page.locator("#hxDetail h2")).to_have_text(order[-1])
    expect(page.locator("#hxDetail .pill")).to_have_class("pill pass")
    page.locator('[data-hx="back"]').click()
    return report


def _open(page, raw):
    with page.expect_file_chooser() as chooser:
        page.locator('[data-hx="open"]').click()
    chooser.value.set_files({"name": "history.json", "mimeType": "application/json", "buffer": raw})


def _structural(page, report):
    expect(
        page.locator(
            '[data-sx-scenario],[data-sx-values],[data-sv-answer],[data-hx="test"],[data-hx="report"],.sxEvent,.sxStudy'
        )
    ).to_have_count(0)
    expect(page.locator("main")).not_to_contain_text(
        re.compile(r"\b(?:R17|R23|n17|s17|X1|other_tenant)\b|4,200|¥")
    )
    expect(page.locator(".hxMeta code")).to_contain_text(report["plan_sha256"])
    _export(page, report)


def _local(page, report):
    # Even an exact copy of the sample is a local receipt when opened from disk.
    raw = canonical(report)
    _open(page, raw)
    expect(page).to_have_url(HOME)
    _structural(page, report)
    _commands(
        page,
        [
            "python3 -B run.py history plan.json before.json after.json --outputs-only "
            f"--expect-plan {report['plan_sha256']} --verify history.json"
        ],
    )
    page.locator('.tabs [data-view="lab"]').click()
    page.locator('.tabs [data-view="history"]').click()
    expect(page).to_have_url(HOME)
    _structural(page, report)

    trial = HistoryTrial(expense_plan())
    bad = [
        b"not-json",
        b"\xff" + raw,
        b'{"suite":"duplicate",' + raw[1:],
        canonical(trial.plan),
        canonical(trial.capture("private", expense_factory("control"))),
        canonical({**report, "summary": {**report["summary"], "scheduled": 0}}),
        canonical({**report, "data": "PrivateCanary"}),
        raw.ljust(LIMIT + 1),
    ]
    for payload in bad:
        # A fresh alert is required for each rejection. The previous report must survive.
        page.locator('[data-hx-round="0"]').click()
        expect(page.locator("#hxWarning")).to_be_hidden()
        _open(page, payload)
        expect(page.locator("#hxWarning")).to_be_visible()
        expect(page.locator("main")).not_to_contain_text("PrivateCanary")
        expect(page.locator(".hxMeta code")).to_contain_text(report["plan_sha256"])
    _export(page, report)
    page.locator('[data-hx="back"]').click()
    expect(page.locator('[data-sx-scenario="untraced"]')).to_have_attribute("aria-pressed", "true")


def _route_from_reader(page, report):
    page.goto("about:blank")
    page.goto(URL + "#view=report")
    page.locator("#openFile").click()
    file = page.locator("#reportfile")
    for wrong, hint in (
        ({"format": "rowprobekit/history-log-v1", "data": "PrivateCanary"}, "私有"),
        ({"format": "rowprobekit/history-plan-v1"}, "测试计划"),
        ({**report, "summary": {}}, "无法读取"),
    ):
        file.set_input_files(
            {"name": "bad.json", "mimeType": "application/json", "buffer": canonical(wrong)}
        )
        expect(page.locator("#readError")).to_contain_text(hint)
        expect(page.locator("#reader")).not_to_contain_text("PrivateCanary")
    file.set_input_files(
        {"name": "history.json", "mimeType": "application/json", "buffer": canonical(report)}
    )
    expect(page).to_have_url(HOME)
    _structural(page, report)
    page.locator("#lang").click()
    expect(page).to_have_url(HOME + "&lang=en")
    _structural(page, report)
    page.reload()
    expect(page.locator("[data-sx-scenario]")).to_have_count(5)
    expect(page.locator('[data-hx="back"]')).to_have_count(0)


def _followup(page, layout):
    page.goto("about:blank")
    page.goto(HOME)
    reports = {k: reservation.replay(k)[-1] for k in ("short", "ref", "office")}
    for name, report in reports.items():
        page.locator(f'[data-hx-study="{name}"]').click()
        expect(page.locator(f'[data-hx-study="{name}"]')).to_have_attribute("aria-pressed", "true")
        _export(page, report)
        expect(page.locator("#hxDetail .pill")).to_have_class("pill " + report["verdict"])
        expect(page).to_have_url(re.compile(r"study=" + name + "&"))
    expect(page.locator("#hxDetail h2")).to_have_text("ep-desk → ep-desk → wp-desk")
    _commands(
        page,
        [
            "PYTHONPATH=src python3 -B -m experiments.histories.case office --lang zh --out history-c09-office",
            "PYTHONPATH=src python3 -B -m experiments.histories.followup --check",
        ],
    )
    page.go_back()
    expect(page.locator('[data-hx-study="ref"]')).to_have_attribute("aria-pressed", "true")
    page.go_forward()
    expect(page.locator('[data-hx-study="office"]')).to_have_attribute("aria-pressed", "true")
    page.locator("#lang").click()
    expect(page).to_have_url(re.compile(r"study=office&.*lang=en$"))
    page.reload()
    expect(page.locator("#hxDetail h2")).to_have_text("ep-desk → ep-desk → wp-desk")
    layout("history-followup")
    _open(page, canonical(reports["short"]))
    expect(page.locator("[data-hx-study]")).to_have_count(0)
    _structural(page, reports["short"])
    page.locator('[data-hx="back"]').click()
    expect(page.locator('[data-hx-study="office"]')).to_have_attribute("aria-pressed", "true")
    page.locator('[data-hx="back"]').click()
    expect(page.locator('[data-hx-study="office"]')).to_be_focused()
    expect(page.locator("[data-sx-scenario]")).to_have_count(5)


def _sqlite_cases():
    """Fresh SQLite calls for all 72 selectable orders. Keep controls as the source of card values."""
    keys = load(ROOT / "examples/tenants.keys.json")
    edits = load(ROOT / "examples/tenants.edits.json")
    examples, routes = {}, []

    def reply(log, i):
        result = log["runs"][i]["results"][-1]
        return "denied" if result["status"] == "denied" else result["data"]["state"]

    for method, failures in (("shared", 8), ("repeat", 4), ("late", 6), ("safe", 0)):
        service = LookupSequence(keys, edits=edits, method=method)
        control = service.capture(
            "control", lambda db, service=service: service.sample(db, method="control")
        )
        candidate = service.capture(method, service.sample)
        report = service.trial.assess(control, candidate)
        assert report["summary"]["after"]["all"]["fail"] == failures
        assert report["summary"]["scheduled"] == 108
        examples[method] = service.test_script().encode(), report
        cold = {}
        for i, entry in enumerate(report["paths"]):
            path = entry["path"]
            if len(path) == 1:
                cold[path[0]] = reply(control, i)
                continue
            edit, last = path[-1].split("-")
            buttons = {
                "method": method,
                "edit": edit,
                "reverse": last == "first",
                "repeat": len(path) == 3,
                "deny": last == "stop",
            }
            expected = [
                cold[edit + "-first"],
                cold[edit + "-next"],
                reply(control, i),
                reply(candidate, i),
                entry["gate"],
                report["verdict"],
                "B" if path[0].endswith("-first") else "A",
                "B" if last == "first" else "A",
            ]
            routes.append((buttons, expected))
    assert len({tuple(buttons.values()) for buttons, _ in routes}) == 72
    return examples, routes


def _sqlite_matrix(page, routes, lang):
    """Click real controls in the browser. Never use the bundled data as the expected result."""
    labels = {
        "zh": ["处理中", "已关闭", "拒绝", "通过", "失败", "甲公司", "乙公司"],
        "en": ["Open", "Closed", "Denied", "Passed", "Failed", "Company A", "Company B"],
    }
    names = dict(zip(("open", "closed", "denied", "pass", "fail", "A", "B"), labels[lang], strict=True))
    observed = page.evaluate(
        """routes => {
        const get = selector => document.querySelector(selector);
        const text = selector => get(selector).textContent.trim();
        return routes.map(route => {
            for (const [key, value] of Object.entries(route)) {
                const option = typeof value === 'string';
                const selector = '[data-sv-' + key + (option ? '="' + value + '"' : '') + ']';
                const pressed = () => get(selector).getAttribute('aria-pressed') === 'true';
                if (pressed() !== (option || value)) get(selector).click();
                if (pressed() !== (option || value)) throw Error("Cannot select " + selector);
            }
            const company = el => [...el.childNodes].find(n => n.nodeType === 3).textContent.trim();
            return [
                ...Array.from(document.querySelectorAll('.svRecord b'), el => el.textContent),
                text('.svObserved div b'), text('[data-sv-answer]'),
                text('.svExercise [role=status] .pill'), text('.svExercise .sxTrace b'),
                ...Array.from(document.querySelectorAll('.svOrder > div:first-child > span'), company),
            ];
        });
    }""",
        [buttons for buttons, _ in routes],
    )
    for (buttons, values), row in zip(routes, observed, strict=True):
        expected = [names[value] for value in values]
        if row != expected:
            raise AssertionError(f"SQLite {lang} {buttons}: expected {expected}, saw {row}")


def _sqlite_report(page, root, examples, method, order):
    script, report = examples[method]
    path = next(item for item in report["paths"] if item["path"] == order.split())
    expect(page.locator(".svExercise .pill")).to_have_class("pill " + path["gate"])
    expect(page.locator(".svExercise .sxTrace b")).to_have_class("hx-" + report["verdict"])
    lang = "" if page.locator("html").get_attribute("lang") == "en" else " --lang zh"
    cmd = (
        "python3 -B run.py history --keys examples/tenants.keys.json "
        f"--edits examples/tenants.edits.json --method {method}{lang}"
    )
    _commands(
        page,
        [
            f"{cmd} --out order-history-{method}",
            f"{cmd} --test {TEST}\nPYTHONPATH=src python3 -B {TEST} --check-only{lang}",
        ],
    )
    _run_test(page, root, script, report)
    page.locator('[data-hx="report"]').click()
    expect(page.locator("main h1 .pill")).to_have_class("pill " + report["verdict"])
    for index in (0, 1):
        _round(page, path, index)
    _export(page, report)
    page.locator('[data-hx="back"]').click()
    expect(page.locator(f'[data-sv-method="{method}"]')).to_have_attribute("aria-pressed", "true")


def _sqlite(page, root, layout):
    examples, routes = _sqlite_cases()
    page.locator("[data-sx-values]").press("Enter")
    expect(page.locator("[data-sx-values]")).to_be_focused()
    expect(page.locator(".svRecord.edited i")).to_have_text("B")
    layout("history-values-zh")
    page.locator('[data-sv-edit="base"]').click()
    expect(page.locator(".svRecord.edited")).to_have_count(0)
    # Both orders still say open. The current path passes while the whole receipt fails.
    _sqlite_report(page, root, examples, "shared", "base-first base-next")
    page.locator('[data-sv-edit="editNext"]').click()
    expect(page.locator(".svRecord.edited i")).to_have_text("A")
    page.locator("[data-sv-reverse]").click()
    page.locator('[data-sv-method="repeat"]').click()
    _sqlite_report(page, root, examples, "repeat", "editNext-next editNext-next editNext-first")

    page.locator('[data-sv-method="late"]').click()
    page.locator("[data-sv-repeat]").click()
    page.locator("#lang").click()
    expect(page).to_have_url(HOME + "&scenario=values&method=late&data=editNext&twice=1&withdraw=1&lang=en")
    page.reload()
    layout("history-values-en")
    revoked = "editNext-next editNext-next editNext-stop"
    _sqlite_report(page, root, examples, "late", revoked)
    page.locator('[data-sv-method="safe"]').press("Space")
    _sqlite_report(page, root, examples, "safe", revoked)
    _open(page, canonical(examples["shared"][1]))
    expect(page).to_have_url(HOME + "&lang=en")
    _structural(page, examples["shared"][1])
    page.locator('[data-hx="back"]').click()
    expect(page.locator("[data-sv-deny]")).to_have_attribute("aria-pressed", "true")
    _sqlite_matrix(page, routes, "en")
    page.locator("#lang").click()
    _sqlite_matrix(page, routes, "zh")
    page.locator('[data-sx-scenario="shared"]').click()
    expect(page.locator("[data-sv-answer]")).to_have_count(0)
    expect(page.locator(".sxSource code")).to_have_text(["s17", "n17"])


def _long_receipt(reference_gap=False):
    """Maximum-length aliases and a failure to collect only the second run."""
    aliases = [f"Step{i}" + "a" * 43 for i in range(8)]
    value = {"note": "PrivateCanary"}
    plan = {
        "format": "rowprobekit/history-plan-v1",
        "name": "Suite" + "s" * 43,
        "steps": [{"id": alias, "request": {"i": i}, "expect": value} for i, alias in enumerate(aliases)],
        "paths": [aliases, aliases[::-1]],
    }
    trial = HistoryTrial(plan)

    def factory():
        return lambda _: ok(value)

    before = trial.capture("A" * 48, factory)
    after = trial.capture("B" * 48, factory)
    if reference_gap:
        before["runs"][-1]["results"].pop()
    else:
        after["runs"][-1]["results"] = [unavailable()]
    return trial.assess(before, after)


def _standalone(page, root, layout, imported):
    report = _long_receipt()
    path = save_history(report, root / "standalone-history")
    assert "PrivateCanary" not in path.read_text(encoding="utf-8")
    page.goto(path.as_uri() + "#view=history&scenario=shared")
    expect(page.locator('.tabs,[data-open="run"],[data-hx="back"]')).to_have_count(0)
    _structural(page, report)
    last = report["paths"][-1]
    page.locator(".hxCoverage summary").press("Enter")
    expect(page.locator("[data-hx-group]")).to_have_count(4)
    expect(page.locator('[data-hx-group="switch"] p')).to_contain_text("56 种可能 · 已安排 2 · 证据完整 1")
    page.set_viewport_size({"width": 320, "height": 900})
    assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
    page.locator('[data-hx-group="switch"] button').click()
    expect(page.locator("#hxDetail")).to_be_focused()
    expect(page.locator('[data-hx-round="1"]')).to_have_attribute("aria-pressed", "true")
    _open(page, canonical(_long_receipt(reference_gap=True)))
    expect(page.locator('[data-hx-round="1"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator('[data-hx-round="1"] i')).to_have_class("hx-review")
    expect(page.locator("#hxDetail .hxCell.hx-review")).to_have_count(1)
    expect(page.locator("#hxDetail")).to_contain_text("基准证据不足")
    expect(page.locator("#hxDetail")).to_contain_text("缺少调用记录")
    page.locator('[data-hx="back"]').click()
    _round(page, last, 0)
    expect(page).to_have_url(re.compile(r"#sequence=10&round=1$"))
    page.reload()
    expect(page.locator('[data-hx-round="0"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".hxCell.hx-review")).to_have_count(0)
    _round(page, last, 1)
    expect(page.locator(".hxCell.hx-review")).to_have_count(8)
    expect(page.locator(".hxStep").first).to_contain_text("无法取得回复")
    expect(page.locator(".hxStep").last).to_contain_text("未执行")
    layout("history-long")
    page.locator("#lang").click()
    expect(page).to_have_url(re.compile(r"#sequence=10&round=2&lang=en$"))
    page.reload()
    expect(page.locator(".hxStep").last).to_contain_text("Skipped")
    layout("history-long-en")
    page.locator('[data-hx-page="-1"]').click()
    expect(page.locator('[data-hx-row="0"]')).to_have_attribute("aria-current", "true")
    page.locator('[data-hx-page="1"]').click()
    page.locator('[data-hx-row="9"]').click()
    page.locator("#hxFind").fill("STEP3")
    expect(page.locator("[data-hx-row]")).to_have_count(3)
    page.locator("#hxFilter").select_option("review")
    expect(page.locator("[data-hx-row]")).to_have_count(1)
    page.locator("#hxFind").fill("absent")
    expect(page.locator("[data-hx-row]")).to_have_count(0)
    page.locator('[data-hx="clear"]').click()
    expect(page.locator("#hxFind")).to_have_value("")
    expect(page.locator("#hxFilter")).to_have_value("all")
    page.locator("#hxFind").fill("STEP3")
    page.locator("#hxFilter").select_option("review")
    page.locator('[data-hx-round="1"]').click()
    _open(page, canonical(imported))
    _structural(page, imported)
    page.locator('[data-hx="back"]').click()
    _structural(page, report)
    expect(page.locator("#hxFind")).to_have_value("STEP3")
    expect(page.locator("#hxFilter")).to_have_value("review")
    expect(page.locator("[data-hx-row]")).to_have_count(1)
    expect(page.locator(".hxCell.hx-review")).to_have_count(8)


def test_history(page, root, failures, folder, inspect, widths):
    def layout(name):
        for width in widths:
            inspect(page, name, width, failures, folder)
        page.set_viewport_size({"width": 1280, "height": 900})

    page.goto("about:blank")
    page.goto(HOME)
    expect(page.locator("[data-sx-scenario]")).to_have_count(5)
    expect(page.locator(".sxAmount")).to_have_text(["¥4,200", "¥4,200"])
    expect(page.locator(".sxSource code")).to_have_text(["s17", "n17"])
    layout("history-zh")
    _replay(page, root, "shared", "north south", "fail")
    page.locator("[data-sx-reply]").press("Space")
    local = _replay(page, root, "shared", "north south", "pass", outputs_only=True)

    page.locator('[data-sx-scenario="projection"]').click()
    expect(page.locator(".cold .sxPlain")).to_contain_text("仅状态")
    expect(page.locator(".warm .sxAmount")).to_be_visible()
    page.locator('[data-sx-swap="1"]').click()
    expect(page.locator(".warm .sxPlain")).to_contain_text("仅状态")
    _replay(page, root, "projection", "limited north", "fail")

    page.locator('[data-sx-scenario="late"]').press("Enter")
    page.locator("[data-sx-trace]").click()
    expect(page.locator(".cold .sxStatus")).to_have_text("已拒绝")
    expect(page.locator(".warm .sxAmount")).to_be_visible()
    expect(page.locator(".sxEvent").last).to_contain_text("命中缓存")
    page.locator("[data-sx-reply]").click()
    _replay(page, root, "late", "north revoked", "fail", outputs_only=True)
    page.locator("[data-sx-reply]").click()
    page.locator('[data-sx-fix="1"]').click()
    expect(page.locator(".warm .sxStatus")).to_have_text("已拒绝")
    expect(page.locator(".sxEvent").last).not_to_contain_text("命中缓存")
    _replay(page, root, "safe", "north revoked", "pass")

    page.locator('[data-sx-scenario="repeat"]').click()
    _short_test(page, root)
    expect(page.locator(".sxEvent").first).not_to_contain_text("写缓存")
    expect(page.locator(".sxEvent").nth(1)).to_contain_text("写缓存")
    page.locator('[data-sx-focus="0"]').press("Space")
    expect(page.locator(".sxSource code")).to_have_text(["n17", "n17"])
    page.locator("[data-sx-size]").click()
    expect(page.locator("[data-sx-step]")).to_have_count(2)
    expect(page.locator("main [role=status] .pill")).to_have_class("pill pass")
    page.locator('[data-sx-step="0"]').select_option("south")
    page.locator('[data-sx-step="1"]').select_option("south")
    page.locator("[data-sx-size]").click()
    expect(page.locator('[data-sx-step="2"]')).to_have_value("south")
    page.locator('[data-sx-step="2"]').select_option("north")
    page.locator("#lang").click()
    expect(page).to_have_url(HOME + "&scenario=repeat&steps=south.south.north&trace=1&lang=en")
    page.reload()
    expect(page.locator(".sxSource code")).to_have_text(["n17", "s17"])
    layout("history-en")
    _replay(page, root, "repeat", "south south north", "fail")
    page.locator("#lang").click()

    page.set_viewport_size({"width": 320, "height": 850})
    page.locator('[data-sx-scenario="untraced"]').click()
    expect(page.locator(".sxEvent").last).to_contain_text("命中缓存")
    expect(page.locator(".warm .sxSource code")).to_have_count(0)
    expect(page.locator(".sxEvent").last.locator("code")).to_have_count(0)
    _replay(page, root, "untraced", "north north", "review")
    _local(page, local)
    _sqlite(page, root, layout)
    _route_from_reader(page, local)
    _followup(page, layout)
    with TemporaryDirectory(prefix="history-viewer-", dir=root) as work:
        _standalone(page, Path(work).resolve(), layout, local)
        page.goto("about:blank")
