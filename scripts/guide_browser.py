"""Read every compiled chapter without a server in the browser acceptance session."""

from pathlib import Path

from playwright.sync_api import expect

ROOT = Path(__file__).resolve().parents[1]
START = (ROOT / "project-docs/index.html").as_uri()


def test_guide(page, widths, folder=None):
    page.set_viewport_size({"width": 1440, "height": 940})
    page.goto(START + "#history")
    expect(page.locator("html")).to_have_attribute("data-ready", "yes")
    expect(page.locator("article:visible")).to_have_id("history")
    expect(page.locator("article")).to_have_count(9)
    expect(page.locator("figure.flow")).to_have_count(3)
    anchors = page.evaluate("""() => {
        const ids=Array.from(document.querySelectorAll("[id]"), el=>el.id);
        if(ids.length!==new Set(ids).size)throw Error("Duplicate manual anchor");
        for(const a of document.querySelectorAll('a[href^="#"]'))
            if(!ids.includes(a.hash.slice(1)))throw Error("No such chapter or section: "+a.hash);
        return Array.from(document.querySelectorAll("article"),el=>el.id);
    }""")
    page.evaluate(
        """async()=>{await Promise.all(Array.from(document.images,x=>{x.loading='eager';return x.decode()}))}"""
    )
    for slug in anchors:
        page.set_viewport_size({"width": 1440, "height": 940})
        page.locator(f'#shelfNav a[href="#{slug}"]').click()
        active = page.locator("article:visible")
        expect(active).to_have_id(slug)
        expect(page.locator("header .launch")).to_have_attribute(
            "href", active.locator(".sourceLinks a").last.get_attribute("href")
        )
        expect(page.locator("#toc a")).to_have_count(active.locator("h2,h3").count())
        for width in widths:
            page.set_viewport_size({"width": width, "height": 900})
            issue = page.evaluate("""()=>{
              if(document.documentElement.scrollWidth>innerWidth+1)return 'page wider than viewport';
              const regions='article:not([hidden]) :is(p,h1,h2,h3,li,figcaption,pre,.guideTable,.guideCode,.related,.flowGrid),header,button';
              for(const el of document.querySelectorAll(regions)){
                if(!el.clientWidth || el.closest('dialog:not([open])'))continue;
                if(el.scrollWidth>el.clientWidth+2&&!el.matches('pre,.guideTable'))
                  return el.tagName+' '+el.className+' '+el.innerText.slice(0,30);
                if(el.getBoundingClientRect().right>innerWidth+2)return 'clipped '+el.tagName;
              }
            }""")
            if issue:
                raise AssertionError(f"Guide {slug} at {width} px: {issue}")
            if folder and width in (1440, 390) and slug in ("overview", "history", "orders"):
                page.evaluate("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
                page.screenshot(path=folder / f"guide-{slug}-{width}.png", animations="disabled")
    page.locator("#menu").click()
    page.locator('#drawer a[href="#history"]').click()
    expect(page.locator("#drawer")).not_to_be_visible()
    expect(page.locator("article:visible")).to_have_id("history")
    page.locator("#history [data-preview]").first.click()
    expect(page.locator("#viewer")).to_be_visible()
    page.locator("#zoom").click()
    expect(page.locator("#zoom")).to_have_attribute("aria-pressed", "true")
    page.locator("#canvas").focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Escape")
    expect(page.locator("#viewer")).not_to_be_visible()
    wrap = page.locator("#history .codeWrap").first
    wrap.click()
    expect(wrap).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#history pre").first).to_have_css("white-space", "pre-wrap")
    page.locator("#history .copy").first.click()
    assert page.evaluate("window.copied") == page.locator("#history pre code").first.text_content()
    page.locator("#menu").click()
    section = page.locator("#mobileToc a").nth(2)
    dest = section.get_attribute("href")
    section.click()
    expect(page).to_have_url(START + dest)
    expect(page.locator(dest)).to_be_in_viewport()
    page.keyboard.press("Control+k")
    expect(page.locator("#query")).to_be_focused()
    page.locator("#query").fill("<no-match>")
    expect(page.locator("#matches a")).to_have_count(0)
    page.locator("#query").fill("c09")
    expect(page.locator("#matches a").first).to_be_visible()
    result = page.locator("#matches a").first.get_attribute("href")
    page.keyboard.press("ArrowDown")
    expect(page.locator("#matches a").first).to_be_focused()
    page.keyboard.press("Enter")
    expect(page).to_have_url(START + result)
    expect(page.locator(result)).to_be_in_viewport()
    page.reload()
    expect(page.locator(result)).to_be_in_viewport()
    page.go_back()
    expect(page).to_have_url(START + dest)
    page.emulate_media(media="print")
    expect(page.locator("article:visible")).to_have_id("history")
    expect(page.locator("header")).not_to_be_visible()
    page.emulate_media(media="screen")
    page.set_viewport_size({"width": 1440, "height": 940})
    page.locator('#history .sourceLinks a[href*="view=history"]').click()
    expect(page.locator("[data-sx-scenario]")).to_have_count(5)
    page.locator('.sxStudy a[href="project-docs/index.html#history"]').click()
    expect(page).to_have_url(START + "#history")
    expect(page.locator("html")).to_have_attribute("data-ready", "yes")
    expect(page.locator("article:visible")).to_have_count(1)
    expect(page.locator("article:visible")).to_have_id("history")
    page.goto("about:blank")
    print(
        f"  Handbook · {len(anchors)} chapters at {len(widths)} widths, local search, zoom, copy, print layout and links"
    )
