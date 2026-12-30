"""Assemble the checked-in chapters into one offline, portable reading view."""

from __future__ import annotations

import base64
import re
from html import escape
from pathlib import Path
from struct import unpack

from scripts.guide_markdown import render

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "project-docs"
CHAPTERS = {
    "overview": ("README", "阅读路线", "从这里开始", "lab"),
    "guide": ("PROJECT_GUIDE", "工具如何查单", "从这里开始", "lab&pair=pair-06&test=base"),
    "history": ("HISTORY", "连续调用与缓存", "动手验证", "history"),
    "orders": ("ORDERS", "电商订单实测", "动手验证", "shop"),
    "handlers": ("HANDLERS", "查询与取行", "动手验证", "builder&mode=sqlite"),
    "release": ("RELEASE", "权限与发布", "动手验证", "release&pickup=filter"),
    "research": ("RESEARCH", "实验设计与局限", "研究与复现", "study"),
    "commands": ("DECISIONS_AND_COMMANDS", "接入与命令", "研究与复现", "builder"),
    "checks": ("VERIFICATION", "复核实验结果", "研究与复现", "report"),
}
LINKS = {v[0] + ".md": "#" + k for k, v in CHAPTERS.items()}
ICONS = {
    "overview": "M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18M16 8l-2.3 5.7L8 16l2.3-5.7Z",
    "guide": "M12 6Q6 2 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
    "history": "M3 5h6v6H3zM15 13h6v6h-6zM9 8h6q3 0 3 3v2M15 16H9q-3 0-3-3v-2",
    "orders": "M4 7h16l1 14H3L4 7Zm4 3V6a4 4 0 1 1 8 0v4",
    "handlers": "M4 5a8 3 0 1 0 16 0 8 3 0 1 0-16 0v14a8 3 0 0 0 16 0V5M4 12a8 3 0 0 0 16 0",
    "release": "M12 2 4 6v6q0 6 8 10 8-4 8-10V6ZM8.5 12l2.5 2.5 5-5",
    "research": "M9 3h6m-5 0v7l-6 9q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8",
    "commands": "M5 6l6 6-6 6m8 0h7",
    "checks": "M6 3h9l4 4v14H5V3ZM9 13l2 2 4-5",
    "search": "M10 3a7 7 0 1 0 0 14 7 7 0 1 0 0-14m5 12 6 6",
    "arrow": "M5 19 19 5M6 5h13v13",
    "print": "M6 9V3h12v6M6 17H3V9h18v8h-3M6 14h12v7H6zM17 11.5h.5",
    "close": "M6 6l12 12M18 6 6 18",
    "menu": "M4 6h16M4 12h16M4 18h16",
    "zoom": "M9 3H3v6M15 3h6v6M3 15v6h6M15 21h6v-6",
    "down": "M12 4v15m-6-6 6 6 6-6",
    "copy": "M9 9h11v12H9zM15 6V3H4v12h2",
}


def icon(key):
    return (
        f'<svg width="18" height="18" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><path d="{ICONS[key]}"/></svg>'
    )


def _link(url: str) -> str:
    # On GitHub the chapters link to runnable examples. Resolve the same
    # fragments against the bundled files when compiling the offline guide.
    page, mark, fragment = url.partition("#")
    site = "https://bryanxu3.github.io/RowProbeKit/"
    if page == site:
        url = "../index.html" + mark + fragment
    elif page == site + "project-docs/":
        url = "index.html" + mark + fragment
    elif page == site + "integrations/odoo_snapshots/index.html":
        url = "../" + url.removeprefix(site)
    if url in LINKS:
        return LINKS[url]
    if url.startswith("index.html#"):
        return url[len("index.html") :]
    if not url.startswith(("https://", "#")):
        target = (DOCS / url.partition("#")[0]).resolve()
        # render.py builds these pages in the same batch as this guide.
        generated = {ROOT / "index.html", ROOT / "demo/index.html"}
        if not target.is_relative_to(ROOT) or (target not in generated and not target.exists()):
            raise ValueError(f"Unknown guide link {url}")
    return url


def _image(src: str, alt: str) -> str:
    if not re.fullmatch(r"\.\./site/preview\.[\w.-]+\.png", src):
        raise ValueError("Only local, curated PNG previews may enter the guide")
    path = DOCS / src
    if path.is_symlink() or not path.resolve().is_relative_to(ROOT / "site"):
        raise ValueError("Expected a local preview")
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Expected a PNG")
    width, height = unpack(">II", data[16:24])
    source = base64.b64encode(data).decode("ascii")
    return (
        f'<figure class="preview"><button data-preview aria-label="放大查看 · {escape(alt)}">'
        f'<img loading="lazy" src="data:image/png;base64,{source}" width="{width}" height="{height}" alt="{escape(alt)}">'
        f"<span>{icon('zoom')}</span></button><figcaption>{escape(alt)}</figcaption></figure>"
    )


def _diagram(source: str) -> str:
    """Draw the checked-in fork/join workflows with real selectable text."""
    labels = dict(re.findall(r'(\w+)\["([^"]+)"\]', source))
    if set(labels) == set("PSABXYJRFC"):
        layers = (("P",), ("S",), ("A", "B"), ("X", "Y"), ("J",), ("R", "F"), ("C",))
        caption = "每个版本独立运行。判定时再读原计划，缩短只处理已经出现的错误。"
    elif set(labels) == set("QRTUWXZ"):
        layers = (("Q",), ("R", "T"), ("U", "W"), ("X", "Z"))
        caption = "查询由授权上下文决定。左侧来自实际业务，右侧来自独立账单。金额和来源要分别比较。"
    elif set(labels) == set("CPLRABVGO"):
        layers = (("C",), ("P",), ("L", "R"), ("A", "B"), ("V",), ("G",), ("O",))
        caption = "独立预期参与两次判断。一次看旧版，一次看候选版。"
    else:
        raise ValueError("Update the offline diagram when the workflow changes")

    def node(alias):
        return "<span>" + "<br>".join(escape(v) for v in labels[alias].split("<br/>")) + "</span>"

    rows = []
    last = ()
    for layer in layers:
        right = last == ("R", "F")
        spacer = '<i aria-hidden="true"></i>' if right else ""
        if last:
            arrows = 2 if len(last) == len(layer) == 2 else 1
            attr = ' class="right"' if right else ""
            rows.append(f"<div{attr}>{spacer}" + icon("down") * arrows + "</div>")
        rows.append("<div>" + spacer + "".join(map(node, layer)) + "</div>")
        last = layer
    return (
        f'<figure class="flow"><div class="flowGrid">{"".join(rows)}</div>'
        f"<figcaption>{caption}</figcaption></figure>"
    )


def _chapter(slug, index):
    name, label, group, example = CHAPTERS[slug]
    title, body, headings = render(
        (DOCS / f"{name}.md").read_text(encoding="utf-8"), slug, link=_link, image=_image, diagram=_diagram
    )
    # Keep the authored top links. Present them as a compact, wrapping list.
    body = re.sub(
        r"\A<p>(<a href=.*?)</p>",
        lambda m: '<div class="related">' + m[1].replace(" · ", "") + "</div>",
        body,
    )
    chapters = list(CHAPTERS)
    adjacent = []
    for n, direction in ((index - 1, "上一篇"), (index + 1, "下一篇")):
        if 0 <= n < len(chapters):
            key = chapters[n]
            adjacent.append(f'<a href="#{key}"><span>{direction}</span>{CHAPTERS[key][1]}</a>')
    return f"""<article id="{slug}" data-chapter="{label}" aria-labelledby="title-{slug}">
        <div class="sectionName">{icon(slug)} {group}<span>/</span>{label}</div>
        <h1 id="title-{slug}" tabindex="-1">{escape(title)}</h1>
        <div class="prose">{body}</div>
        <div class="sourceLinks"><a href="{name}.md">查看 Markdown 原文 {icon("arrow")}</a>
        <a href="../index.html#view={escape(example)}">打开对应实验 {icon("arrow")}</a></div>
        <nav class="adjacent" aria-label="相邻文档">{"".join(adjacent)}</nav></article>"""


def build_guide(version: str) -> str:
    navigation = []
    articles = []
    prior = None
    for idx, (slug, (_, label, group, _)) in enumerate(CHAPTERS.items()):
        if group != prior:
            navigation.append(f'<div class="navLabel">{group}</div>')
            prior = group
        navigation.append(f'<a href="#{slug}">{icon(slug)} {label}</a>')
        articles.append(_chapter(slug, idx))
    css = (ROOT / "site/guide.css").read_text(encoding="utf-8")
    js = (ROOT / "site/guide.js").read_text(encoding="utf-8")
    shell = (ROOT / "src/rowprobekit/templates/index.html").read_text(encoding="utf-8")
    head = shell.split("<title>", 1)[0]
    return f"""{head}<title>RowProbeKit · 项目手册</title><style>{css}</style></head>
<body>
<a class="skip" href="#main">跳至正文</a>
<header><div class="top frame">
  <button class="menu iconBtn" id="menu" aria-label="打开目录">{icon("menu")}</button>
  <a class="brand" href="#overview"><i aria-hidden="true"></i>RowProbe<span>Kit</span></a>
  <span class="mastLabel">项目手册</span>
  <button id="find" aria-label="搜索手册">{icon("search")}<span>搜索手册</span><kbd>⌘ K</kbd></button>
  <a class="launch" href="../index.html#view=history">实验台 {icon("arrow")}</a>
</div></header>
<div class="layout frame">
  <aside class="shelf" aria-label="全部篇目"><nav id="shelfNav" aria-label="项目手册">{"".join(navigation)}</nav>
    <div class="utility"><button data-print>{icon("print")}打印本篇</button><small>v{escape(version)}</small></div>
  </aside>
  <main id="main" tabindex="-1">{"".join(articles)}</main>
  <aside class="contents" aria-label="章节导航"><nav id="toc" aria-label="本篇目录"></nav></aside>
</div>
<dialog id="drawer" aria-labelledby="drawerTitle">
  <div class="modalTop"><h2 id="drawerTitle">手册目录</h2><button class="iconBtn" data-close aria-label="关闭目录">{icon("close")}</button></div>
  <nav aria-label="选择篇目"></nav><div id="mobileToc"></div><button data-print>{icon("print")}打印本篇</button>
</dialog>
<dialog id="searchDialog" aria-label="在全部章节中搜索">
  <div class="modalTop">{icon("search")}<input id="query" type="search" maxlength="80" autocomplete="off" aria-label="输入关键字" placeholder="搜索概念、实验或命令">
    <button class="iconBtn" data-close aria-label="关闭搜索">{icon("close")}</button></div>
  <div id="matches"></div><div id="searchNote" role="status"></div>
</dialog>
<dialog id="viewer" aria-labelledby="imageTitle"><div class="modalTop"><h2 id="imageTitle">放大插图</h2>
  <button id="zoom" aria-pressed="false">原始大小</button><button class="iconBtn" data-close aria-label="关闭插图">{icon("close")}</button></div><div id="canvas" tabindex="0" role="region" aria-label="插图，可用方向键滚动"></div></dialog>
<template id="copyGlyph">{icon("copy")}</template>
<script>{js}</script></body></html>
"""
