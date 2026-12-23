"""Render the small Markdown dialect in project-docs. Only figure callbacks return trusted HTML."""

import re
from collections import deque
from collections.abc import Callable
from html import escape, unescape
from urllib.parse import urlsplit

_INLINE = re.compile(
    r"`(?P<code>[^`]+)`"
    r"|\[(?P<label>[^\]]+)\]\((?P<url>[^)]*)\)"
    r"|\*\*(?P<strong>.+?)\*\*|\*(?P<em>[^*]+)\*"
)
_BLOCK = re.compile(
    r"(?P<heading>#{1,3}) +|(?P<image>!\[)|(?P<fence>```)|(?P<table>\|)"
    r"|(?P<blockquote>> ?)|(?P<ul>[-*] +)|(?P<ol>\d+\. +)"
)


def _safe(url: str) -> str:
    parts = urlsplit(url)
    https = parts.scheme == "https" and parts.hostname and parts.username is None
    relative = not parts.scheme and not url.startswith("/") and ":" not in parts.path.partition("/")[0]
    if not url or re.search(r"[\s\x00-\x1f\x7f\\<>]", url) or not (relative or https):
        raise ValueError(f"Unsafe guide URL: {url!r}")
    return url


def _plain(markup: str) -> str:
    # Strip only tags that we emitted, before decoding literal angle brackets.
    return unescape(re.sub(r"<[^>]*>", "", markup))


def _cells(line: str) -> list[str]:
    if not line.endswith("|"):
        raise ValueError(f"Missing final table delimiter: {line}")
    cells = [""]
    for token in re.split(r"(`[^`]+`|\\\||\|)", line[1:-1]):
        if token == "|":
            cells.append("")
        else:
            cells[-1] += token.replace(r"\|", "|")
    return [cell.strip() for cell in cells]


def _table(lines: list[str], inline: Callable[[str], str]) -> str:
    headers, rules, *rows = map(_cells, lines)
    if any(len(row) != len(headers) for row in [rules, *rows]):
        raise ValueError(f"Inconsistent guide table width: {lines[0]}")
    columns = []
    for rule in rules:
        if not re.fullmatch(r":?-{3,}:?", rule):
            raise ValueError(f"Invalid table separator: {rule}")
        alignment = {(True, True): "center", (True, False): "left", (False, True): "right"}
        align = alignment.get((rule.startswith(":"), rule.endswith(":")))
        columns.append(f' data-align="{align}"' if align else "")

    def row_html(tag, cells):
        scope = ' scope="col"' if tag == "th" else ""
        text = "".join(
            f"<{tag}{scope}{align}>{cell}</{tag}>" for align, cell in zip(columns, cells, strict=True)
        )
        return f"<tr>{text}</tr>"

    labels = list(map(inline, headers))
    name = escape("、".join(map(_plain, labels)))
    body = "".join(row_html("td", map(inline, row)) for row in rows)
    return (
        f'<div class="guideTable" tabindex="0" role="region" aria-label="{name}">'
        f"<table><thead>{row_html('th', labels)}</thead><tbody>{body}</tbody></table></div>"
    )


def render(
    text: str,
    slug: str,
    *,
    link: Callable[[str], str],
    image: Callable[[str, str], str],
    diagram: Callable[[str], str],
) -> tuple[str, str, list[tuple[int, str, str]]]:
    """Return a plain title, HTML body and ordered (level, anchor, plain title) entries."""

    def inline(value: str) -> str:
        out = []
        start = 0
        for token in _INLINE.finditer(value):
            out.append(escape(value[start : token.start()]))
            tag = token.lastgroup
            if tag == "code":
                out.append(f"<code>{escape(token[tag])}</code>")
            elif tag == "url":
                href = _safe(link(_safe(token["url"])))
                out.append(f'<a href="{escape(href)}">{inline(token["label"])}</a>')
            else:
                out.append(f"<{tag}>{inline(token[tag])}</{tag}>")
            start = token.end()
        return "".join(out) + escape(value[start:])

    title = ""
    body = []
    headings = []
    lines = deque(text.splitlines(keepends=True))
    while lines:
        line = lines.popleft().strip()
        if not line:
            continue
        marker = _BLOCK.match(line)
        kind = marker.lastgroup if marker else "p"
        if kind == "heading":
            level = len(marker["heading"])
            label = inline(line[marker.end() :])
            if level == 1:
                if title or body:
                    raise ValueError("The guide must begin with its only h1")
                title = _plain(label)
            else:
                anchor = f"{slug}-s{len(headings) + 1}"
                headings.append((level, anchor, _plain(label)))
                body.append(f'<h{level} id="{escape(anchor)}">{label}</h{level}>')
        elif kind == "image":
            match = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", line)
            if not match:
                raise ValueError(f"Expected a standalone guide image: {line}")
            body.append(image(_safe(match[2]), match[1]))
        elif kind == "fence":
            language = line[3:].strip()
            source = []
            while lines and lines[0].strip() != "```":
                source.append(lines.popleft())
            if not lines:
                raise ValueError(f"Unclosed guide fence: {line}")
            lines.popleft()
            content = "".join(source)
            if language == "mermaid":
                body.append(diagram(content))
            else:
                body.append(
                    f'<div class="guideCode" data-language="{escape(language)}">'
                    f'<pre tabindex="0"><code>{escape(content, quote=False)}</code></pre></div>'
                )
        else:
            group = [line]
            while lines and (next_line := lines[0].strip()):
                following = _BLOCK.match(next_line)
                if (following.lastgroup if following else "p") != kind:
                    break
                group.append(lines.popleft().strip())
            if kind == "table":
                body.append(_table(group, inline))
            elif kind in {"ul", "ol"}:
                start = int(line.split(".", 1)[0]) if kind == "ol" else 1
                attr = f' start="{start}"' if start != 1 else ""
                items = "".join(f"<li>{inline(_BLOCK.sub('', item, count=1))}</li>" for item in group)
                body.append(f"<{kind}{attr}>{items}</{kind}>")
            elif kind == "blockquote":
                quote = " ".join(item[1:].strip() for item in group)
                body.append(f"<blockquote><p>{inline(quote)}</p></blockquote>")
            else:
                body.append(f"<p>{inline(' '.join(group))}</p>")
    if not title:
        raise ValueError("Missing guide title")
    return title, "\n".join(body), headings
