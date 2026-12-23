"""Offline fixture checks, SQLite replays and private generated tests for the studio."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect

from rowprobekit import EXIT, LookupSequence, QueryExample, canonical, loads
from rowprobekit.key_audit import key_document
from rowprobekit.query import MAX_PLAN, METHODS, pickup_fixture

ROOT = Path(__file__).resolve().parents[1]
URL = (ROOT / "index.html").as_uri()
MARKER = "LocalFixtureCanary"


def _download(page, selector, name):
    with page.expect_download() as event:
        # Chromium throttles bursts of more than ten downloads in a second.
        page.locator(selector).click(delay=105)
    file = event.value
    if file.suggested_filename != name:
        raise AssertionError(f"Expected {name}, got {file.suggested_filename}")
    return file.path().read_bytes()


def _check_json(page, selector, expected):
    name = {
        "#export": f"rowprobekit-{expected.get('suite')}-{expected.get('after')}.json",
        "#queryJson": "report.json",
        "#keySave": "key-audit.json",
    }[selector]
    if canonical(loads(_download(page, selector, name))) != canonical(expected):
        raise AssertionError(f"{selector} differs from the Python result")


def _run_test(page, tmp, example, report):
    """Only execute a byte-for-byte match to our own trusted synthetic test."""
    series = isinstance(example, LookupSequence)
    name = "test_rowprobe_history.py" if series else "test_rowprobe_sqlite.py"
    source = _download(page, "#qSeqTest" if series else "#queryTest", name)
    if source != example.test_script().encode():
        raise AssertionError(f"Generated {example.method} test differs from the matching Python template")
    with TemporaryDirectory(prefix="query-", dir=tmp) as work:
        root = Path(work).resolve()
        (root / name).write_bytes(source)
        run = subprocess.run(
            [sys.executable, "-B", name, "--out", "result"],
            cwd=root,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
            capture_output=True,
            timeout=10,
            check=False,
        )
        if run.returncode != EXIT[report["verdict"]]:
            raise AssertionError(f"Unexpected {example.method} test exit {run.returncode}: {run.stderr!r}")
        result = (root / "result" / ("history.json" if series else "report.json")).read_bytes()
        if MARKER.encode() in result + run.stdout or canonical(loads(result)) != canonical(report):
            raise AssertionError("Generated test did not reproduce the redacted SQLite comparison")


def _import(page, raw):
    page.locator("#keyOpen").press("Enter")
    with page.expect_file_chooser() as chooser:
        page.locator("#keyChoose").press("Enter")
    chooser.value.set_files({"name": "fixture.keys.json", "mimeType": "application/json", "buffer": raw})
    expect(page.locator("#keyTarget")).to_be_focused()
    expect(page.locator("#keySource")).to_have_value("")


def _round_trip(page, plan, name):
    raw = _download(page, "#keySample", name)
    saved = loads(raw)
    # Canonical JSON ignores key order, but the first-match lookup depends on it.
    order = list(plan["records"])
    if canonical(saved) != canonical(plan) or list(saved["records"]) != order:
        raise AssertionError(f"{name} lost the selection or row order")
    _import(page, raw)
    expect(page.locator("#keyTarget")).to_have_value(str(order.index(plan["target"])))
    expect(page.locator("[data-drop][aria-pressed=true] span")).to_have_text(plan["omit"])
    _check_json(page, "#keySave", key_document(plan))


def _fixtures(page, layout):
    expect(page.locator(".kStats b")).to_have_text(["1", "#01", "#01"])
    for i, title in ((1, "首行碰巧选对了"), (3, "第一条已经不是目标"), (2, "回复相同，却选错了行")):
        button = page.locator(f'[data-fixture="{i}"]')
        button.press("Space")
        expect(button).to_be_focused()
        expect(page.locator(".keyResult h2")).to_have_text(title)
    expect(page.locator(".kStats b")).to_have_text(["2", "#01", "#02"])
    for lang, title in (("zh", "样本检查"), ("en", "Fixture check")):
        expect(page).to_have_title(title + " · RowProbeKit")
        layout("keys-" + lang, capture=True)
        page.locator("#lang").click()

    plan = {**pickup_fixture("same_before"), "omit": ["site", "ticket"]}
    page.locator('[data-drop="0"]').press("Space")
    _round_trip(page, plan, "pickup.keys.json")
    page.locator("#keyTarget").select_option("2")
    page.locator("#keyReset").press("Enter")
    expect(page.locator("#keyReset")).to_be_disabled()
    expect(page.locator(".kStats b")).to_have_text(["1", "#03", "#03"])
    _round_trip(page, {**plan, "target": "remote", "omit": []}, "fixture.keys.json")
    page.locator("#keyForget").press("Enter")
    expect(page.locator("#keyTarget")).to_have_count(0)

    # Do not wait between changes. A deferred hash write used to lose the source selection.
    page.locator('[data-fixture="2"]').press("Space")
    page.locator('[data-drop="0"]').press("Space")
    page.locator("#keyTry").press("Enter")
    route = URL + "#view=builder&mode=sqlite&fixture=same_before&omit=site.ticket&method=first"
    expect(page).to_have_url(route)
    page.go_back()
    expect(page).to_have_url(URL + "#view=builder&mode=keys&fixture=same_before&omit=site.ticket")
    expect(page.locator('[data-fixture="2"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".dropList [aria-pressed=true]")).to_have_count(2)
    page.go_forward()
    expect(page).to_have_url(route)
    expect(page.locator(".qFetched .extra")).to_contain_text("Q9")
    return plan


def _replay(page, plan, method, *, presence=False):
    example = QueryExample(plan, method=method, presence=presence)
    report = example.compare()
    checks = {w["id"]: w for w in report["cases"][0]["after"]["worlds"]}
    probe = (
        "revoked" if method == "late" else "without-01" if method == "companion" and presence else "base"
    )
    check = checks[probe]
    expect(page.locator("#qStatement")).to_have_text(example.sql)
    expect(page.locator(".qSql code")).to_have_text("fetchall()" if method == "filter" else "fetchone()")
    expect(page.locator(".qFetched > small").first).to_have_text(f"取回 {check['fetches'][0]['count']} 行")
    for field in ("value", "source"):
        tone = {"match": "pass", "unknown": "review"}.get(check[field], "fail")
        expect(page.locator(f".qMarks .{field}.{tone}")).to_be_visible()
    _check_json(page, "#queryJson", report)
    return example, report


def _queries(page, tmp, plan, layout):
    expect(page.locator("[data-method]")).to_have_count(len(METHODS))
    expect(page.locator("#qPresence")).to_have_attribute("aria-checked", "false")
    for method in METHODS:
        choice = page.locator(f'[data-method="{method}"]')
        choice.press("Space")
        expect(choice).to_be_focused()
        expect(choice).to_have_attribute("aria-pressed", "true")
        example, report = _replay(page, plan, method)
        if method == "exact":
            _run_test(page, tmp, example, report)

    switch = page.locator("#qPresence")
    switch.press("Space")
    expect(switch).to_be_focused()
    expect(switch).to_have_attribute("aria-checked", "true")
    example, report = _replay(page, plan, "companion", presence=True)
    _run_test(page, tmp, example, report)
    for lang, source in (("zh", "SQLite 实测回放"), ("en", "Recorded SQLite run")):
        expect(page.locator(".qSource")).to_contain_text(source)
        page.locator(".qSql summary").click()
        expect(page.locator("#qStatement")).to_be_visible()
        layout("query-" + lang, capture=True)
        page.locator("#lang").click()
    return report


def _linked_report(page, report, layout):
    open_report = page.locator("[data-query-report]")
    back = page.locator("[data-return-query]").first
    query = "mode=sqlite&fixture=same_before&omit=site.ticket&method=companion&presence=1"
    route = URL + "#view=report&" + query + "&sample=sqlite&case=lookup&probe=without-01"
    open_report.press("Enter")
    expect(page).to_have_url(route)
    expect(back).to_be_focused()
    expect(page.locator("#samples")).to_have_value("sqlite")
    expect(page.locator(".matrix [data-probe]")).to_have_count(len(report["cases"][0]["after"]["worlds"]))
    _check_json(page, "#export", report)
    page.go_back()
    expect(page).to_have_url(URL + "#view=builder&" + query)
    expect(page.locator("#qPresence")).to_have_attribute("aria-checked", "true")
    page.go_forward()
    expect(page).to_have_url(route)
    layout("query-report-zh")
    page.locator("#lang").click()
    expect(page).to_have_url(route + "&lang=en")
    page.reload()
    expect(page.locator(".testrow[aria-pressed=true]")).to_have_attribute("data-probe", "without-01")
    expect(page.locator(".qRecap b")).to_have_text("Require a peer")
    layout("query-report-en")
    _check_json(page, "#export", report)
    back.press("Enter")
    expect(open_report).to_be_focused()
    expect(page.locator("[data-method=companion]")).to_have_attribute("aria-pressed", "true")
    open_report.press("Enter")

    # A manual file must remain a separate report even when its data resembles the replay.
    local = {**report, "after": "manual-copy"}
    page.locator("#openFile").click()
    page.locator("#reportfile").set_input_files(
        {"name": "copy.json", "mimeType": "application/json", "buffer": canonical(local)}
    )
    expect(page.locator("#closeFile")).to_be_visible()
    expect(page.locator("[data-return-query], .qRecap, #samples")).to_have_count(0)
    page.locator('.tabs [data-view="builder"]').press("Enter")
    open_report.press("Enter")
    expect(page.locator("[data-resume-file]")).to_be_visible()
    _check_json(page, "#export", report)
    page.locator("[data-resume-file]").press("Enter")
    expect(page.locator(".genericversion code")).to_have_text("manual-copy")
    _check_json(page, "#export", local)
    page.locator("#closeFile").click()


def _private(page):
    if page.evaluate(
        """marker => document.documentElement.outerHTML.includes(marker) ||
        decodeURIComponent(location.href).includes(marker) ||
        [...document.querySelectorAll("input,textarea")].some(el => el.value.includes(marker))""",
        MARKER,
    ):
        raise AssertionError("A private fixture value or row name reached the page or URL")


def _local(page, tmp, layout):
    serial = "serial".ljust(48, "X")
    value = MARKER + " 北区🌱\n \"$& $' $` @@METHOD@@ @@PRESENCE@@ @@FIXTURE@@ @@INPUT@@"
    plan = {
        "format": "rowprobekit/keys-v1",
        "match": ["campus", serial],
        "project": ["state"],
        "target": MARKER + "Target",
        "records": {
            MARKER + "Twin": {"campus": value, serial: 8, "state": MARKER, "unused": "discard"},
            MARKER + "Target": {"campus": value, serial: 3, "state": MARKER},
        },
        "omit": [serial],
    }
    raw = json.dumps(plan, ensure_ascii=False).encode()
    _import(page, raw)
    expect(page).to_have_url(URL + "#view=builder&mode=keys&input=local")
    expect(page.locator(".keyHint")).to_contain_text("模拟")
    expect(page.locator(".kStats b")).to_have_text(["2", "#01", "#02"])
    _private(page)
    layout("keys-local-zh")
    page.locator("#keyTry").press("Enter")
    expect(page).to_have_url(URL + "#view=builder&mode=sqlite&input=local&method=first")
    expect(page.locator(".qSource")).to_contain_text("尚未执行")
    expect(page.locator("[data-query-report], #queryJson, .qMarks")).to_have_count(0)
    expect(page.locator(".qFetched .extra")).to_contain_text("#01")
    example = QueryExample(plan, method="first")
    expect(page.locator("#qStatement")).to_have_text(example.sql)
    _private(page)
    _run_test(page, tmp, example, example.compare())
    page.locator("#qSeq summary").press("Enter")
    expect(page.locator("#qSeqFirst")).to_have_value("0")
    expect(page.locator("#qSeqHint")).to_contain_text("第 01 行 → 第 02 行")
    _private(page)
    layout("sequence-builder-local")
    for method in ("shared", "safe"):
        page.locator("#qSeqMethod").select_option(method)
        sequence = LookupSequence(plan, method=method)
        _run_test(page, tmp, sequence, sequence.compare())
        _private(page)
    page.locator("#lang").click()
    expect(page.locator(".qSource")).to_contain_text("Preview · not executed")
    page.locator(".qRun [data-open=run]").press("Enter")
    expect(page.locator("#cmdText")).to_contain_text(f"fixture.keys.json --method first --omit {serial}")
    _private(page)
    page.keyboard.press("Escape")
    page.locator(".qSql summary").click()
    layout("query-local-en")
    page.locator("#keyForget").press("Enter")
    expect(page.locator(".qSource")).to_contain_text("Recorded SQLite run")
    expect(page.locator("#keyForget")).to_have_count(0)
    page.locator("#lang").click()
    page.locator(".keyModes [data-design=keys]").press("Enter")
    _import(page, raw)
    expect(page).to_have_url(URL + "#view=builder&mode=keys&input=local")
    page.reload()
    expect(page.locator(".fixtureExpired")).to_be_visible()
    expect(page.locator("#keyForget, #keyTarget")).to_have_count(0)
    _private(page)


def _limits(page):
    plan = pickup_fixture()
    page.locator("#keyOpen").press("Enter")
    page.locator("#keySource").fill(json.dumps({**plan, "omit": ["ticket", "ticket"]}))
    page.locator("#keyLoad").press("Enter")
    expect(page.locator("#keyError")).to_contain_text("omit")
    page.keyboard.press("Escape")
    expect(page.locator("#keySource")).to_have_value("")

    # These are valid for equality analysis but unsuitable for the SQLite example.
    rows = plan["records"]
    target = rows[plan["target"]]
    many = {f"row{i}": {**target, "ticket": str(i)} for i in range(32)}
    reserved = {key: {**row, "rowid": i} for i, (key, row) in enumerate(rows.items())}
    for change, reason in (
        ({"project": ["site"]}, "project"),
        ({"project": ["rowid"], "records": reserved}, "rowid"),
        ({"records": many, "target": "row31"}, "2 至 31"),
        ({"records": {**rows, "original": {**target, "ready": 1}}}, "统一"),
        ({"records": {**rows, "original": {**target, "ticket": "A" * MAX_PLAN}}}, "12 KiB"),
    ):
        _import(page, canonical({**plan, **change}))
        page.locator("#keyTry").press("Enter")
        expect(page.locator(".qError p")).to_contain_text(reason)
        expect(page.locator("#queryTest, #queryJson, [data-query-report], .qSource")).to_have_count(0)
        page.locator(".qError [data-design=keys]").press("Enter")


def test_query(page, tmp: Path, failures, folder, inspect, widths):
    def layout(name, *, capture=False):
        for width in widths:
            inspect(page, name, width, failures, folder, capture=capture)
        page.set_viewport_size({"width": 1280, "height": 900})

    start = URL + "#view=builder&mode=keys"
    page.goto("about:blank")
    page.goto(start)
    plan = _fixtures(page, layout)
    report = _queries(page, tmp, plan, layout)
    _linked_report(page, report, layout)
    page.goto("about:blank")
    page.goto(start)
    _local(page, tmp, layout)
    _limits(page)
    page.goto("about:blank")
