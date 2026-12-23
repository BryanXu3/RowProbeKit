"""Offline Playwright checks for the grant inventory and its standalone report."""

from pathlib import Path
from tempfile import mkdtemp

from playwright.sync_api import expect

from rowprobekit import alias_pair, canonical, diff_grants, loads, parse_grants, save_access
from rowprobekit.receipts import csv_document
from rowprobekit.scope import DIMENSIONS, MAX_BYTES

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "scope"
HEADER = ",".join(DIMENSIONS) + "\n"


def _summary(page, approved, candidate):
    diff = diff_grants(approved, candidate)
    added, removed = len(diff["added"]), len(diff["removed"])
    expect(page.locator(".acHero .pill")).to_have_class("pill " + diff["verdict"])
    expect(page.locator(".acBalance b")).to_have_text([str(diff["approved"]), str(diff["candidate"])])
    counts = [added + removed, added, removed, diff["retained"]]
    expect(page.locator(".acPicks b")).to_have_text([str(n) for n in counts])


def _exports(page, approved, candidate, *, preview=False):
    """Check the actual downloads, including unfiltered rows and header-only CSVs."""
    diff = diff_grants(approved, candidate)
    tables = {
        "approved": approved,
        "candidate": candidate,
        "added": diff["added"],
        "removed": diff["removed"],
    }
    page.locator('[data-ac="export"]').click()
    expect(page.locator("#accessExport")).to_be_visible()
    expect(page.locator("[data-ac-save]")).to_have_count(5)
    for key in (*tables, "access"):
        with page.expect_download() as download:
            # Chromium throttles bursts of more than ten downloads in a second.
            page.locator(f'[data-ac-save="{key}"]').click(delay=110)
        file = download.value
        filename = ("preview-" if preview else "") + key + (".json" if key == "access" else ".csv")
        if file.suggested_filename != filename:
            raise AssertionError(f"Expected {filename}, got {file.suggested_filename}")
        raw = file.path().read_bytes()
        if key == "access":
            if canonical(loads(raw)) != canonical(diff):
                raise AssertionError(f"{filename} disagrees with diff_grants")
        elif raw != csv_document(tables[key]).encode("utf-8"):
            raise AssertionError(f"{filename} disagrees with csv_document")
    page.keyboard.press("Escape")
    expect(page.locator("#accessExport")).to_be_hidden()


def _invalid_inputs(page):
    """Bad pastes stay editable. A failed file read must block stale drafts."""
    editor = page.locator("#grantEditor")
    left, right = page.locator("#acText0"), page.locator("#acText1")
    apply = page.locator('[data-ac="apply"]')
    initial = page.locator(".acHero").text_content()
    page.locator('[data-ac="edit"]').click()
    page.locator('[data-ac="clear"]').click()
    expect(left).to_have_value("")
    expect(right).to_have_value("")
    row = "ops,desk,lookup,status,read,East\n"
    for value, line in (
        ("role,role,feature,field,action,region\n", 1),
        (HEADER + row * 2, 3),
        (HEADER + row.replace("read", "*"), 2),
        (HEADER + row.replace("ops", "客服"), 2),
    ):
        left.fill(value)
        right.fill(HEADER)
        apply.click()
        expect(editor).to_be_visible()
        expect(left).to_have_value(value)
        expect(left).to_have_attribute("aria-invalid", "true")
        expect(page.locator("#acError0")).to_contain_text(f"第 {line} 行")
        expect(right).to_have_attribute("aria-invalid", "false")
    left.fill(HEADER + row)
    for raw, message in ((b"\xff", "UTF-8"), (b"x" * (MAX_BYTES + 1), "2 MiB")):
        page.locator("#acFile1").set_input_files({"name": "bad.csv", "mimeType": "text/csv", "buffer": raw})
        expect(page.locator("#acError1")).to_contain_text(message)
        page.locator('[data-ac="swap"]').click()
        apply.click()
        expect(editor).to_be_visible()
        expect(left).to_have_value(HEADER + row)
        expect(right).to_have_attribute("aria-invalid", "true")
    page.keyboard.press("Escape")
    expect(editor).to_be_hidden()
    expect(left).to_have_value("")
    expect(page.locator(".acHero")).to_have_text(initial)


def _public_pair(page, source, layout):
    # Uploaded columns are deliberately reordered, quoted and CRLF-terminated.
    raw = '\ufeffregion,action,role,system,feature,field\r\nEast,read,"Ops",desk,lookup,status\r\n'
    raw += "West,read,Ops,desk,lookup,amount\r\n"
    pasted = HEADER + "ops,desk,lookup,status,read,East\nOps,desk,lookup,amount,read,West\n"
    source.write_bytes(raw.encode("utf-8"))
    approved, candidate = parse_grants(raw), parse_grants(pasted)
    page.locator('[data-ac="edit"]').click()
    with page.expect_file_chooser() as chooser:
        page.locator('[data-ac-open="0"]').click()
    chooser.value.set_files(source)
    expect(page.locator("#acText0")).to_have_value(raw.replace("\r\n", "\n"))
    page.locator("#acText1").fill(pasted)
    page.locator('[data-ac="swap"]').click()
    expect(page.locator("#acText0")).to_have_value(pasted)
    page.locator('[data-ac="swap"]').click()
    page.locator('[data-ac="apply"]').click()
    expect(page.locator("#grantEditor")).to_be_hidden()
    _summary(page, approved, candidate)
    expect(page.locator(".nearest .altered code")).to_have_text(["Ops", "ops"])
    page.locator('[data-ac-scope="retained"]').click()
    page.locator("#acSearch").fill("wEsT")
    expect(page.locator(".acObject b")).to_have_text(["amount"])
    _exports(page, approved, candidate)
    page.locator('[data-ac="simulate"]').click()
    common = [row for row in candidate if row in approved]
    _summary(page, approved, common)
    expect(page.locator("#acSearch")).to_have_value("")
    layout("access-preview")
    _exports(page, approved, common, preview=True)
    page.locator('[data-ac="simulate"]').click()
    _summary(page, approved, candidate)
    page.locator('[data-ac="edit"]').click()
    expect(page.locator("#acText1")).to_have_value(csv_document(candidate))
    page.keyboard.press("Escape")
    if source.read_bytes() != raw.encode("utf-8"):
        raise AssertionError("Preview changed the imported CSV")


def _local_labels(page, layout):
    labels = [(EXAMPLES / f"{key}.zh.csv").read_text(encoding="utf-8") for key in ("approved", "candidate")]
    page.locator('[data-ac="edit"]').click()
    page.locator('[data-ac="example"]').click()
    expect(page.locator("#acAliases")).to_be_checked()
    expect(page.locator("#acPrivacy")).to_be_visible()
    for i, text in enumerate(labels):
        expect(page.locator(f"#acText{i}")).to_have_value(text)
    page.locator(".csvFormat summary").click()
    layout("access-editor")
    page.locator('[data-ac="apply"]').click()
    pair = alias_pair(*labels)
    approved, candidate = pair["approved"], pair["candidate"]
    _summary(page, approved, candidate)
    expect(page.locator(".deskPath")).to_contain_text("中文示例")
    expect(page.locator("#accessDesk")).not_to_contain_text("手机尾号")
    expect(page.locator(".acObject b").first).to_have_text(
        diff_grants(approved, candidate)["added"][0]["field"]
    )
    page.locator('[data-ac="reveal"]').click()
    expect(page.locator(".acObject b")).to_have_text(["手机尾号"] * 4)
    page.locator("#acSearch").fill("客服专员")
    expect(page.locator(".acMain b")).to_have_text(["客服专员"] * 2)
    expect(page).to_have_url((ROOT / "index.html").as_uri() + "#view=access")
    # Even with original labels visible, the five downloads must contain only codes.
    _exports(page, approved, candidate)
    page.locator('[data-ac="reveal"]').click()
    expect(page.locator("#accessDesk")).not_to_contain_text("客服专员")
    expect(page.locator("#acSearch")).to_have_value("")
    page.locator('[data-ac="reset"]').click()
    expect(page.locator(".acNotice")).to_have_count(0)
    expect(page.locator('[data-ac="reset"]')).to_have_count(0)
    expect(page.locator(".acObject b").first).to_have_text("phoneTail")


def _private_import(page, source):
    """Exercise opt-in coding with a new candidate label absent from the bundled sample."""
    private = "合规（乙）-01"
    before = (EXAMPLES / "approved.zh.csv").read_text(encoding="utf-8")
    after = (EXAMPLES / "candidate.zh.csv").read_text(encoding="utf-8").replace("客服专员", private)
    source.write_bytes(after.encode("utf-8"))
    pair = alias_pair(before, after)
    original_url = page.url
    page.locator('[data-ac="edit"]').click()
    expect(page.locator("#acAliases")).not_to_be_checked()
    page.locator("#acAliases").check()
    page.locator("#acText0").fill(before)
    page.locator("#acFile1").set_input_files(source)
    expect(page.locator("#acText1")).to_have_value(after)
    page.locator('[data-ac="apply"]').click()
    _summary(page, pair["approved"], pair["candidate"])
    expect(page.locator("#accessDesk")).not_to_contain_text(private)
    page.locator("#acSearch").fill(private)
    expect(page.locator(".acRows .deskEmpty")).to_be_visible()
    page.locator('[data-ac="reveal"]').click()
    page.locator("#acSearch").fill(private)
    expect(page.locator(".acMain b")).to_have_text([private] * 2)
    _exports(page, pair["approved"], pair["candidate"])
    expect(page).to_have_url(original_url)
    if source.read_bytes() != after.encode("utf-8"):
        raise AssertionError("Encoding changed the imported labels")


def _standalone(page, root, layout):
    rows = [{k: k.ljust(46, "X") + f"{i:02}" for k in DIMENSIONS} for i in range(14)]
    approved, candidate = rows[:1], rows[::-1]
    report = save_access(approved, candidate, root)
    originals = {path.name: path.read_bytes() for path in root.iterdir()}
    page.goto(report.as_uri())
    expect(page.locator(".tabs")).to_have_count(0)
    expect(page.locator('[data-ac="example"]')).to_have_count(0)
    _summary(page, approved, candidate)
    layout("access-long")
    prev = page.locator('[data-ac-page="-1"]')
    next_page = page.locator('[data-ac-page="1"]')
    status = page.locator(".acPager [role=status]")
    expect(prev).to_be_disabled()
    for start in (0, 6, 12):
        if start:
            next_page.click()
        expect(status).to_have_text(f"{start + 1}–{min(start + 6, 13)} / 13")
        expect(page.locator(".acMain b")).to_have_text([g["role"] for g in rows[start + 1 : start + 7]])
        expect(page.locator('.acRows [aria-pressed="true"] .acMain b')).to_have_text(
            rows[start + 1]["role"]
        )
    expect(next_page).to_be_disabled()
    prev.click()
    expect(page.locator('[data-ac-row="6"]')).to_be_focused()
    page.locator("#acSearch").fill(rows[-1]["region"])
    expect(status).to_have_text("1–1 / 1")
    expect(page.locator(".acMain b")).to_have_text([rows[-1]["role"]])
    _exports(page, approved, candidate)
    page.locator('[data-ac="simulate"]').click()
    _summary(page, approved, approved)
    page.locator('[data-ac="edit"]').click()
    for i in range(2):
        page.locator(f"#acText{i}").fill(HEADER)
    page.locator('[data-ac="apply"]').click()
    _summary(page, [], [])
    expect(page.locator(".acRows .deskEmpty")).to_be_visible()
    expect(page.locator('[data-ac="simulate"]')).to_have_count(0)
    _exports(page, [], [])
    _private_import(page, root.parent / "候选.csv")
    page.reload()
    _summary(page, approved, candidate)
    expect(page.locator(".acNotice")).to_have_count(0)
    if {path.name: path.read_bytes() for path in root.iterdir()} != originals:
        raise AssertionError("The standalone access report was modified")


def test_access(page, tmp: Path, failures, folder, inspect, widths):
    def layout(name, *, capture=False):
        for width in widths:
            inspect(page, name, width, failures, folder, capture=capture)
        page.set_viewport_size({"width": 1280, "height": 900})

    root = Path(mkdtemp(prefix="access-", dir=tmp)).resolve()
    page.goto((ROOT / "index.html").as_uri() + "#view=access")
    expect(page.locator('.tabs [data-view="access"]')).to_have_attribute("aria-current", "page")
    for lang, title in (("zh", "权限清单"), ("en", "Access diff")):
        expect(page).to_have_title(title + " · RowProbeKit")
        expect(page.locator(".acPicks b")).to_have_text(["4", "2", "2", "2"])
        layout("access-" + lang, capture=True)
        page.locator("#lang").click()
    page.locator('[data-ac-scope="added"]').click()
    expect(page.locator(".acVerb small")).to_have_count(2)
    page.locator("#acSearch").fill("missing")
    expect(page.locator(".acRows .deskEmpty")).to_be_visible()
    expect(page.locator("#acDetail .nearest")).to_have_count(0)
    page.locator("#acSearch").fill("AUDITOR")
    expect(page.locator(".nearest .altered code")).to_have_text(["read", "confirm"])
    page.locator('[data-ac-scope="removed"]').click()
    expect(page.locator("#acDetail .deltaTag.removed")).to_be_visible()
    page.locator("#acSearch").fill("")
    page.locator('[data-ac-row="1"]').click()
    expect(page.locator(".nearest .altered code")).to_have_text(["confirm", "read"])
    _invalid_inputs(page)
    _public_pair(page, root / "approved.csv", layout)
    _local_labels(page, layout)
    _standalone(page, root / "standalone", layout)
