"""Check guide rendering against the checked-in sources without running any examples."""

import re
import sys
import unittest
from html import escape
from pathlib import Path
from xml.etree import ElementTree as ET

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from guide_markdown import render  # noqa: E402

FENCES = re.compile(r"^```(\w*)\n(.*?)^```$", re.MULTILINE | re.DOTALL)


def parse(source, slug="sample", link=str):
    def image(src, alt):
        return f'<figure src="{escape(src)}">{escape(alt)}</figure>'

    def diagram(raw):
        return f'<figure class="diagram">{escape(raw)}</figure>'

    title, body, headings = render(source, slug, link=link, image=image, diagram=diagram)
    return title, ET.fromstring(f"<main>{body}</main>"), headings


class GuideMarkdownTests(unittest.TestCase):
    def test_titles_and_inline_markup(self):
        title, root, headings = parse(
            "# **开头** `<标记>`\n## 试 *一次*\n### 试 `一次`\n"
            "**查看[`SQL` 示例](../index.html?a=1&b=2)。** <script>原文</script>\n"
            "`[不链接](x) **不加粗**`",
            link=lambda href: href.replace("../", '#"'),
        )
        self.assertEqual(title, "开头 <标记>")
        self.assertEqual(headings, [(2, "sample-s1", "试 一次"), (3, "sample-s2", "试 一次")])
        self.assertEqual(root.findtext("h2/em"), "一次")
        self.assertEqual(root.findtext("h3/code"), "一次")
        self.assertEqual(root.findtext("p/strong/a/code"), "SQL")
        self.assertEqual([a.attrib for a in root.iter("a")], [{"href": '#"index.html?a=1&b=2'}])
        self.assertIsNone(root.find(".//script"))
        self.assertIn("<script>原文</script>", "".join(root.itertext()))
        self.assertEqual(root.findtext("p/code"), "[不链接](x) **不加粗**")

    def test_lists_and_table(self):
        _, root, _ = parse(
            "# 示例\n3. 三\n4. 四\n- 一\n- 二\n> **引用**\n"
            '| `A & B` | "选择" |\n| :---: | ---: |\n| 甲\\|乙 | `a|b` |\n'
        )
        self.assertEqual(root.find("ol").get("start"), "3")
        self.assertEqual([node.text for node in root.iter("li")], ["三", "四", "一", "二"])
        self.assertEqual(root.findtext("blockquote/p/strong"), "引用")
        table = root.find("div[@class='guideTable']")
        self.assertEqual(table.get("role"), "region")
        self.assertEqual(table.get("tabindex"), "0")
        self.assertEqual(table.get("aria-label"), 'A & B、"选择"')
        cells = table.findall("table/tbody/tr/td")
        self.assertEqual([cell.get("data-align") for cell in cells], ["center", "right"])
        self.assertEqual([*cells[0].itertext(), *cells[1].itertext()], ["甲|乙", "a|b"])

    def test_preformatted_source_and_callbacks(self):
        code = "\n  # 标题？\n\t</code><i>& `原样`  \n\n"
        diagram = 'flowchart LR\n    A --> B["甲<br/>乙"]\n'
        _, root, _ = parse(
            f'# 例子\n![说明 & "甲"](../site/view.png)\n```sh\n{code}```\n```mermaid\n{diagram}```'
        )
        self.assertEqual(root.findtext("figure[@src='../site/view.png']"), '说明 & "甲"')
        self.assertEqual(root.findtext("figure[@class='diagram']"), diagram)
        self.assertEqual(root.findtext("div[@data-language='sh']/pre[@tabindex='0']/code"), code)
        self.assertIsNone(root.find(".//i"))

    def test_unsafe_urls(self):
        for url in (
            "JaVaScript:bad",
            "data:text/html,x",
            "http://x",
            "//x",
            "/a",
            "\\x",
            "file:///a",
            "a\tb",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    parse(f"# 例\n[访问]({url})", link=lambda _: "#safe")
                with self.assertRaises(ValueError):
                    parse(f"# 例\n![说明]({url})")
        with self.assertRaises(ValueError):
            parse("# 例\n[访问](README.md)", link=lambda _: "javascript:bad")

    def test_incomplete_source(self):
        for source in ("## 缺标题", "# 一\n# 二", "# 例\n```sh\nmissing", "# 例\n| 一 | 二 |\n| --- |"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                parse(source)

    def test_project_docs(self):
        docs = sorted((SCRIPTS.parent / "project-docs").glob("*.md"))
        self.assertEqual(len(docs), 9)
        for doc in docs:
            with self.subTest(doc=doc.name):
                source = doc.read_text(encoding="utf-8")
                title, root, headings = parse(source, doc.stem)
                prose = FENCES.sub("", source)
                self.assertEqual(re.findall(r"^# (.+)$", prose, re.M), [title])
                self.assertIsNone(root.find(".//h1"))
                sections = re.findall(r"^(#{2,3}) (.+)$", prose, re.M)
                expected = [
                    (len(mark), f"{doc.stem}-s{i}", label.replace("`", "").replace("*", ""))
                    for i, (mark, label) in enumerate(sections, 1)
                ]
                self.assertEqual(headings, expected)
                self.assertEqual(
                    [
                        (int(h.tag[1]), h.get("id"), "".join(h.itertext()))
                        for h in root
                        if h.tag in ("h2", "h3")
                    ],
                    expected,
                )
                self.assertEqual(
                    [a.get("href") for a in root.iter("a")],
                    re.findall(r"(?<!!)\[[^\]]+\]\(([^)]+)\)", prose),
                )
                self.assertEqual(
                    [(img.text, img.get("src")) for img in root.findall("figure[@src]")],
                    re.findall(r"!\[([^\]]+)\]\(([^)]+)\)", prose),
                )
                blocks = FENCES.findall(source)
                self.assertEqual(
                    [
                        (node.get("data-language"), node.findtext("pre/code"))
                        for node in root.findall("div[@class='guideCode']")
                    ],
                    [(lang, code) for lang, code in blocks if lang != "mermaid"],
                )
                self.assertEqual(
                    [node.text for node in root.findall("figure[@class='diagram']")],
                    [code for lang, code in blocks if lang == "mermaid"],
                )
                fenced = set(root.findall(".//pre/code"))
                self.assertEqual(
                    [node.text for node in root.iter("code") if node not in fenced],
                    re.findall(r"`([^`]+)`", prose),
                )
                self.assertEqual(
                    len(root.findall(".//table")), len(re.findall(r"^\| *:?-{3,}", prose, re.M))
                )
                self.assertEqual(len(root.findall(".//li")), len(re.findall(r"^(?:-|\d+\.) ", prose, re.M)))


if __name__ == "__main__":
    unittest.main()
