"""FIND polish 20261212, browser end-to-end (Playwright, Chromium).

Builds its own throwaway shelf in a temp folder (no real sources), starts server.py on a free
127.0.0.1 port with FIND_SOURCES / FIND_STATE_FILE pointed there, and stops it when done.
Run: python -m pytest tests/test_e2e_polish.py   (from prod/fnd_sys; needs the playwright package + chromium)
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")

HERE = Path(__file__).resolve().parents[1]
MANY = 230  # more than the 200 the server will ever send


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _write_shelf(root: Path) -> Path:
    notes = root / "shelf" / "notes"
    notes.mkdir(parents=True)
    (notes / "rose-garden.md").write_text(
        "---\ntitle: Rose Garden\ntags: rose, flower\nauthor: gardener\ncreated: 2026-10-02\nmood: sunny\n---\n"
        "The #thorn of the rose. See ^EN-gideon.\n\n" + "\n\n".join("Rose line %d about petals." % i for i in range(80)) + "\n",
        encoding="utf-8")
    (notes / "rose-hip.md").write_text("---\ntitle: Rose Hip Tea\ntags: rose\nauthor: gardener\n---\nRose hip tea and ^EN-gideon.\n", encoding="utf-8")
    (notes / "thorn-notes.md").write_text("---\ntitle: Thorn Notes\ntags: thorn\n---\nA rose has a thorn.\n", encoding="utf-8")
    many = root / "shelf" / "many"
    many.mkdir()
    for i in range(1, MANY + 1):
        (many / ("many-%03d.md" % i)).write_text("---\ntitle: Many needle %03d\n---\nmanyneedle page %d\n" % (i, i), encoding="utf-8")
    y = root / "sources.yaml"
    y.write_text("sources:\n  - id: shelf\n    kind: folder\n    title: Test shelf\n    root: %s\n" % json.dumps(str(root / "shelf")), encoding="utf-8")
    return y


GUEST_LAUNCH = ("import lan_gate; lan_gate.is_local = lambda h: False; "
                "import server; server.LAN_PASS = 'pw'; server.main()")  # every request looks like a LAN guest; still bound to loopback
SHELF = {}


@pytest.fixture(scope="module")
def shelf():
    tmp = tempfile.TemporaryDirectory(prefix="fnd-e2e-")
    root = Path(tmp.name)
    SHELF["root"] = root
    SHELF["yaml"] = _write_shelf(root)
    yield root
    tmp.cleanup()


def _launch(root: Path, guest: bool = False, cookie: str = ""):
    port = _free_port()
    env = dict(os.environ, FND_HOST="127.0.0.1", FND_PORT=str(port), FIND_SOURCES=str(SHELF["yaml"]),
               FIND_STATE_FILE=str(root / ("state-guest.json" if guest else "state.json")),
               DECK_HOST_SKINS=str(root / "no-installed-skins"))
    env.pop("FIND_LAN_FILE", None)
    cmd = [sys.executable, "-c", GUEST_LAUNCH] if guest else [sys.executable, "server.py"]
    proc = subprocess.Popen(cmd, cwd=str(HERE), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = "http://127.0.0.1:%d/" % port
    t0 = time.time()
    while True:  # wait for the index to hold every page
        try:
            req = urllib.request.Request(url + "api/search?q=manyneedle&limit=1", headers={"Cookie": cookie} if cookie else {})
            with urllib.request.urlopen(req, timeout=2) as r:
                if json.load(r).get("total") == MANY:
                    return proc, url
        except OSError:
            pass
        if time.time() - t0 > 60:
            proc.kill()
            raise RuntimeError("scratch FIND did not come up")
        time.sleep(0.3)


def _stop(proc):
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()


@pytest.fixture(scope="module")
def base(shelf):
    proc, url = _launch(shelf)
    try:
        yield url
    finally:
        _stop(proc)


@pytest.fixture(scope="module")
def guest_cookie():
    sys.path.insert(0, str(HERE))
    import lan_gate
    return "fnd_lan=guest." + lan_gate._sign("pw", "guest")


@pytest.fixture(scope="module")
def guest_base(shelf, guest_cookie):
    proc, url = _launch(shelf, guest=True, cookie=guest_cookie)
    try:
        yield url
    finally:
        _stop(proc)


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _page(browser, base, w=1280, h=800, q=""):
    ctx = browser.new_context(viewport={"width": w, "height": h}, has_touch=w < 700)
    page = ctx.new_page()
    page.goto(base + (("?q=" + q) if q else ""))
    if q:
        page.wait_for_selector(".fnd-item, .fnd-empty")
    return page


def _search(page, text):
    page.fill("#q", text)
    page.wait_for_function("t => document.querySelector('#status').textContent.indexOf('result') >= 0 && new URLSearchParams(location.search).get('q') === t", arg=text)
    page.wait_for_timeout(150)


def _rows(page):
    return page.locator(".fnd-item").count()


# ---------- 6. theme loader ----------
def test_theme_loader_same_origin(browser, base):
    ctx = browser.new_context()
    page = ctx.new_page()
    seen = []
    page.on("request", lambda r: seen.append(r.url))
    page.goto(base)
    page.wait_for_timeout(600)
    html = page.content()
    assert "127.0.0.1:43170" not in html
    assert any(u.startswith(base + "skins/dsc-load.js") for u in seen), seen
    r = page.request.get(base + "skins/dsc-load.js?v=5")
    assert r.status == 200
    ctx.close()


# ---------- 2 + FND-B. keyboard ----------
def test_keyboard_rows_and_escape(browser, base):
    page = _page(browser, base, q="rose")
    li = page.locator(".fnd-item").first
    assert li.get_attribute("tabindex") == "0"
    page.focus("#q")
    for _ in range(12):  # Tab reaches a result row
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement.classList.contains('fnd-item')"):
            break
    assert page.evaluate("document.activeElement.getAttribute('data-i')") == "0"
    page.keyboard.press("ArrowDown")
    assert page.evaluate("document.activeElement.getAttribute('data-i')") == "1"
    assert page.locator('.fnd-item[data-i="1"]').get_attribute("aria-current") == "true"
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    assert page.evaluate("document.activeElement.id") == "q"
    page.keyboard.press("ArrowDown")  # from the box: the row is marked, Enter opens it
    page.keyboard.press("Enter")
    page.wait_for_selector("#view:not([hidden]) h2")
    # Esc closes only the preview: the box keeps the query, the list stays
    page.focus("#q")
    page.keyboard.press("Escape")
    assert page.locator("#view").is_hidden()
    assert page.input_value("#q") == "rose"
    page.wait_for_timeout(400)
    assert _rows(page) >= 3
    # Space on a focused row opens it; Esc from inside the preview goes back to that row
    page.focus('.fnd-item[data-i="2"]')
    page.keyboard.press(" ")
    page.wait_for_selector("#view:not([hidden]) #viewClose")
    page.focus("#viewClose")
    page.keyboard.press("Escape")
    assert page.locator("#view").is_hidden()
    assert page.evaluate("document.activeElement.getAttribute('data-i')") == "2"


def test_cross_thread_links_are_buttons(browser, base):
    page = _page(browser, base, q="rose garden")
    page.locator(".fnd-item").first.click()
    page.wait_for_selector("#view:not([hidden]) h2")
    assert page.locator('#view a[href="#"]').count() == 0
    page.locator("#view .fnd-pv-details").evaluate("e => e.open = true")  # cross-threads live in the folded Details section
    n = page.locator("#view .fnd-link[data-k]").count()
    if n:  # threads only show when pages share a cite
        assert page.locator("#view .fnd-link[data-k]").first.evaluate("e => e.tagName + e.type") == "BUTTONbutton"
        page.locator("#view .fnd-link[data-k]").first.click()
        page.wait_for_timeout(300)
        assert page.evaluate("location.hash") == ""


# ---------- 3. focus outlines ----------
def test_focus_visible_outlines(browser, base):
    page = _page(browser, base, q="rose")
    page.click("#advBtn")  # opens the Filters section in the left search rail
    page.locator(".fnd-item").first.click()
    page.wait_for_selector("#view:not([hidden]) #viewClose")
    page.evaluate("document.querySelector('#navback').disabled = false; document.querySelector('#navfwd').disabled = false")
    ids = ["#q", "#qClear", "#moreMenu", "#advBtn", "#helpBtn", "#navback", "#navfwd", "#advReset", "#advCopy", "#asQueryUse",
           "#viewClose", "#copyMd", "#modeToggle", '.fnd-item[data-i="0"]', ".fnd-item .fnd-tag"]
    page.keyboard.press("Shift")  # keyboard modality, so .focus() counts as :focus-visible
    for sel in ids:
        el = page.locator(sel).first
        el.focus()
        style = el.evaluate("e => [e.matches(':focus-visible'), getComputedStyle(e).outlineStyle, getComputedStyle(e).outlineWidth]")
        assert style[0] and style[1] == "solid" and style[2] == "2px", (sel, style)


# ---------- 4. wording ----------
def test_button_wording(browser, base):
    page = _page(browser, base, q="rose garden")
    # three-pane layout: no Find buttons; the preview actions are quiet icon buttons named for screen readers
    assert page.locator(".fnd-go").count() == 0
    page.click("#advBtn")
    assert page.inner_text("#asQueryUse") == "Put in search box"
    page.locator(".fnd-item").first.click()
    page.wait_for_selector("#view:not([hidden]) #viewClose")
    assert page.get_attribute("#viewClose", "aria-label") == "Close preview"
    assert page.get_attribute("#copyMd", "aria-label") == "Copy markdown"
    page.goto(base + "?q=rose&tag=flower&ext=md")
    page.wait_for_selector("#chipsAll")
    assert page.inner_text("#chipsAll") == "Clear all"


# ---------- 5. status + preview errors ----------
def test_status_live_and_preview_errors(browser, base):
    page = _page(browser, base, q="rose")
    st = page.locator("#status")
    assert st.get_attribute("aria-live") == "polite" and st.get_attribute("role") == "status"
    page.route("**/api/view?*", lambda route: route.abort())
    page.locator(".fnd-item").first.click()
    page.wait_for_selector("#view:not([hidden]) .fnd-err")
    assert "did not load" in page.inner_text("#view .fnd-err")
    assert "Preview did not load" in st.inner_text()
    page.unroute("**/api/view?*")
    page.route("**/api/view?*", lambda route: route.fulfill(status=502, body="<html>bad gateway</html>", content_type="text/html"))
    page.locator(".fnd-item").nth(1).click()
    page.wait_for_function("document.querySelector('#view .fnd-err') && document.querySelector('#view .fnd-err').textContent.indexOf('did not answer') >= 0")
    page.click("#viewClose")
    assert page.locator("#view").is_hidden()


# ---------- 1 / FND-J. right-click menu ----------
def test_context_menu(browser, base):
    page = _page(browser, base, q="rose")
    row = page.locator(".fnd-item").first
    row.click(button="right")
    ctx = page.locator("#ctx")
    assert ctx.is_visible()
    labels = ctx.locator("button").all_inner_texts()
    assert "Open preview" in labels and "Copy link" in labels and "Copy address" in labels
    assert page.evaluate("document.activeElement.closest('#ctx') !== null")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Escape")
    assert ctx.is_hidden()
    assert page.evaluate("document.activeElement.classList.contains('fnd-item')")
    assert page.locator("#view").is_hidden()  # Esc on the menu does not touch anything else
    # outside click closes
    row.click(button="right")
    page.mouse.click(5, 790)
    assert ctx.is_hidden()
    # clamped to the viewport at the bottom-right corner
    vw, vh = page.evaluate("[document.documentElement.clientWidth, document.documentElement.clientHeight]")
    row.dispatch_event("contextmenu", {"clientX": vw - 2, "clientY": vh - 2, "button": 2})
    box = ctx.bounding_box()
    assert box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= vw and box["y"] + box["height"] <= vh, box
    page.keyboard.press("Escape")
    # a menu item does its job
    row.click(button="right")
    ctx.locator("button", has_text="Open preview").click()
    page.wait_for_selector("#view:not([hidden]) h2")
    # tag chip
    page.locator(".fnd-item .fnd-tag").first.click(button="right")
    tl = ctx.locator("button").all_inner_texts()
    assert any(t.startswith("Find #") for t in tl) and "Add to search" in tl
    page.keyboard.press("Escape")
    # preview body
    page.locator("#viewText").click(button="right")
    pl = ctx.locator("button").all_inner_texts()
    assert "Close preview" in pl and "Copy markdown" in pl and "Copy link" in pl
    ctx.locator("button", has_text="Close preview").click()
    assert page.locator("#view").is_hidden()
    # source chip (Advanced)
    page.click("#advBtn")
    page.wait_for_selector("#a_in .fnd-src")
    page.locator("#a_in .fnd-src .fnd-src-t").first.click(button="right")
    sl = ctx.locator("button").all_inner_texts()
    assert any(t.startswith("Only ") for t in sl) and any(t.startswith("Turn off") for t in sl)
    ctx.locator("button", has_text="Only ").click()
    page.wait_for_function("new URLSearchParams(location.search).get('in') === 'shelf'")
    # text boxes keep the shared Rosewood text menu (spelling, Cut/Copy/Paste), never the FIND menu
    page.keyboard.press("Escape")
    page.locator("#q").click(button="right")
    page.wait_for_selector(".dsc-spell-menu")
    assert ctx.is_hidden()
    page.keyboard.press("Escape")


# ---------- FND-A. phone ----------
def test_phone_layout(browser, base):
    page = _page(browser, base, 390, 844, q="rose")
    sw = page.evaluate("[document.documentElement.scrollWidth, document.body.scrollWidth]")
    assert max(sw) <= 390, sw
    for sel in ("#q", "#advBtn", "#helpBtn", "#moreMenu"):
        b = page.locator(sel).bounding_box()
        assert b["x"] >= 0 and b["x"] + b["width"] <= 390, (sel, b)
    page.locator(".fnd-item", has_text="Rose Garden").first.click()
    page.wait_for_selector("#view:not([hidden]) h2")
    top = page.locator("header.rw-win-bar").bounding_box()
    vb = page.locator("#view").bounding_box()
    assert vb["y"] >= top["y"] + top["height"] - 1, (vb, top)  # under the bars, not over them
    assert vb["x"] >= 0 and vb["x"] + vb["width"] <= 390
    assert max(page.evaluate("[document.documentElement.scrollWidth, document.body.scrollWidth]")) <= 390
    page.locator("#view").evaluate("e => e.scrollTop = 600")  # Close stays reachable after scrolling
    cb = page.locator("#viewClose").bounding_box()
    assert cb["y"] >= vb["y"] - 1 and cb["y"] < vb["y"] + 60, cb
    page.locator("#view .fnd-pv-details").evaluate("e => e.open = true")
    page.locator('#view .fnd-tag[data-run="author:gardener"]').click()
    page.wait_for_function("new URLSearchParams(location.search).get('q') === 'author:gardener'")
    assert page.locator("#view").is_hidden()  # tapping a chip shows the new results
    assert page.locator("#q").is_visible()  # the search rail (with the search box) is reachable on the phone
    page.click("#advBtn")
    rail = page.locator("#rail").bounding_box()
    assert rail["height"] <= 844 * 0.5, rail
    assert max(page.evaluate("[document.documentElement.scrollWidth, document.body.scrollWidth]")) <= 390
    res = page.locator(".fnd-results").bounding_box()
    assert res["height"] >= 150, res


def test_phone_long_press_menu(browser, base):
    page = _page(browser, base, 390, 844, q="rose")
    row = page.locator(".fnd-item").first
    b = row.bounding_box()
    x, y = b["x"] + 40, b["y"] + 10
    page.evaluate("""([x, y]) => { const t = document.elementFromPoint(x, y);
        t.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, pointerType: 'touch', clientX: x, clientY: y})); }""", [x, y])
    page.wait_for_timeout(750)
    assert page.locator("#ctx").is_visible()
    page.evaluate("""([x, y]) => { const t = document.elementFromPoint(x, y);
        t.dispatchEvent(new PointerEvent('pointerup', {bubbles: true, pointerType: 'touch', clientX: x, clientY: y}));
        t.click(); }""", [x, y])
    assert page.locator("#view").is_hidden()  # the lift after a long-press is not a tap
    cb = page.locator("#ctx").bounding_box()
    assert cb["x"] + cb["width"] <= 390


# ---------- FND-D. more than 60 ----------
def test_show_more_and_cap(browser, base):
    page = _page(browser, base, q="manyneedle")
    assert _rows(page) == 60
    assert "(showing 60)" in page.inner_text("#status")
    for want in (120, 180, 200):
        page.click("#moreBtn")
        page.wait_for_function("n => document.querySelectorAll('.fnd-item').length === n", arg=want)
        assert page.evaluate("document.activeElement.getAttribute('data-i')") == str(want - 60 if want < 200 else 180)
    assert page.locator("#moreBtn").count() == 0
    assert "Showing the first 200 of %d" % MANY in page.inner_text(".fnd-more")
    _search(page, "manyneedle 001")  # a new search starts from the first page again
    page.fill("#q", "manyneedle")
    page.wait_for_function("document.querySelectorAll('.fnd-item').length === 60")


# ---------- FND-F ----------
def test_reset_stale_preview_and_facts(browser, base):
    page = _page(browser, base, q="rose garden")
    page.locator(".fnd-item", has_text="Rose Garden").first.click()
    page.wait_for_selector("#view:not([hidden]) h2")
    page.locator("#view .fnd-pv-details").evaluate("e => e.open = true")
    facts = page.locator("#view table").first.locator("tr td:first-child").all_inner_texts()
    for k in ("author", "created"):
        assert facts.count(k) == 1, facts
    assert "mood" in facts  # other fields still listed
    page.fill("#q", "zzzqqxnothing")
    page.wait_for_selector(".fnd-empty")
    assert page.locator("#view").is_hidden()
    assert "k=" not in page.evaluate("location.search")
    page.fill("#q", "rose")
    page.wait_for_selector(".fnd-item")
    page.click("#advBtn")
    page.fill("#a_tag", "flower")
    page.wait_for_timeout(500)
    page.click("#advReset")
    page.wait_for_timeout(500)
    assert page.input_value("#q") == ""
    assert page.input_value("#a_tag") == ""
    assert _rows(page) == 0
    assert page.evaluate("location.search") == ""


# ---------- three-pane layout: all search lives in the left rail; Filters start folded ----------
def test_three_pane_rail_holds_search_and_filters_fold(browser, base):
    page = _page(browser, base)
    assert page.locator("#rail #q").is_visible()
    assert page.locator("#rail #a_in").count() == 1
    assert page.locator("#rail #adv").count() == 1
    assert page.locator(".fnd-top").count() == 0 and page.locator(".fnd-go").count() == 0
    assert page.locator("#view").is_hidden()  # the preview pane only comes in when a result is picked
    assert page.locator("#adv").is_hidden()
    assert page.get_attribute("#advBtn", "aria-expanded") == "false"
    page.click("#advBtn")
    assert page.locator("#adv").is_visible()
    assert page.get_attribute("#advBtn", "aria-expanded") == "true"
    page.fill("#q", "rose")  # searching never folds the filters away
    page.wait_for_selector(".fnd-item")
    assert page.locator("#adv").is_visible()
    page.click("#advBtn")
    assert page.locator("#adv").is_hidden()
    page.keyboard.press("Control+Shift+F")
    assert page.locator("#adv").is_visible()
    page.locator(".fnd-item").first.click()
    page.wait_for_selector("#view:not([hidden]) h2")
    assert page.locator("#view").is_visible()
    page.keyboard.press("Escape")
    assert page.locator("#view").is_hidden()
    # the rail toggle lives in the top bar only while the rail is shut, and Ctrl+B brings it back
    page.keyboard.press("Control+b")
    assert page.locator("#rail").is_hidden()
    assert page.locator("#railOpen").is_visible()
    page.keyboard.press("Control+b")
    assert page.locator("#q").is_visible()
    assert page.inner_text(".rw-win-title").strip() == "fileFIND"


def test_shared_link_keeps_filters_folded(browser, base):
    for url in ("?q=rose", "?tag=flower", "?q=rose&in=shelf"):
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        page = ctx.new_page()
        page.goto(base + url)
        page.wait_for_selector(".fnd-item")
        assert page.locator("#adv").is_hidden(), url
        ctx.close()
    page = _page(browser, base, 390, 844)  # phone: the rail with the search box is shown, and the page still fits
    assert page.locator("#q").is_visible()
    assert max(page.evaluate("[document.documentElement.scrollWidth, document.body.scrollWidth]")) <= 390


# ---------- decision 2: the title-bar stamp belongs to the skin ----------
def test_title_stamp_is_skin_driven(browser, base):
    page = _page(browser, base)
    assert page.locator("[data-shell-stamp]").count() == 0
    html = page.content()
    assert "READ ONLY" not in html and "CASE FILE" not in html
    after = "getComputedStyle(document.querySelector('.dex-shell-mark'), '::after').content"
    page.evaluate("document.documentElement.setAttribute('data-dsc-skin', 'test.skn')")
    assert page.evaluate(after) in ("none", "normal")  # a skin that gives no stamp: nothing, not even an empty box
    page.add_style_tag(content=':root[data-dsc-skin] { --fnd-stamp: "ON FILE"; }')
    assert page.evaluate(after) == '"ON FILE"'  # a skin sheet for FIND can bring its own
    page.evaluate("document.documentElement.removeAttribute('data-dsc-skin')")
    assert page.evaluate(after) in ("none", "normal")  # own look never shows one


# ---------- decision 3: no disk paths ----------
def _leaks(text):
    root = SHELF["root"]
    bad = [str(root), str(root.resolve()), str(root).replace("\\", "/"), "shelf\\notes"]
    return [b for b in bad if b and b in text]


def test_no_disk_paths_in_preview_or_source_tips(browser, base):
    page = _page(browser, base, q="rose garden")
    page.evaluate("navigator.clipboard.writeText = t => { window.__copied = t; return Promise.resolve(); }")
    page.locator(".fnd-item", has_text="Rose Garden").first.click()
    page.wait_for_selector("#view:not([hidden]) h2")
    page.locator("#view .fnd-pv-details").evaluate("e => e.open = true")
    shown = page.inner_text("#view")
    assert not _leaks(shown), shown
    assert "Test shelf / notes/rose-garden.md" in shown
    assert not _leaks(page.content())
    page.locator("#viewText").click(button="right")
    page.locator("#ctx button", has_text="Copy path").click()
    assert page.evaluate("window.__copied") == "Test shelf / notes/rose-garden.md"
    # the API itself no longer carries the full path or a source root
    j = page.request.get(base + "api/search?q=rose+garden&limit=1").json()
    key = j["items"][0]["view"].split("k=")[1]
    v = page.request.get(base + "api/view?k=" + key).text()
    assert not _leaks(v), v
    sj = page.request.get(base + "api/sources").text()
    assert not _leaks(sj) and '"root"' not in sj, sj
    page.click("#advBtn")
    page.wait_for_selector("#a_in .fnd-src")
    tips = page.eval_on_selector_all("#a_in [data-tip], #a_in [title]", "els => els.map(e => e.getAttribute('data-tip') || e.title)")  # Rosewood moves title into data-tip (custom tooltips)
    assert tips and not any(_leaks(t) for t in tips), tips
    assert any("Test shelf" in t for t in tips)


# ---------- decision 4 (FND-I): a LAN guest cannot switch sources ----------
def test_local_desk_can_still_switch_sources(browser, base):
    page = _page(browser, base)
    sw = page.locator("#a_in .fnd-sw").first
    assert sw.get_attribute("aria-disabled") is None and page.locator(".fnd-lock-note").count() == 0
    assert sw.get_attribute("aria-checked") == "true"
    sw.click()
    page.wait_for_function("document.querySelector('#a_in .fnd-sw').getAttribute('aria-checked') === 'false'")
    page.locator("#a_in .fnd-sw").first.click()
    page.wait_for_function("document.querySelector('#a_in .fnd-sw').getAttribute('aria-checked') === 'true'")
    r = page.request.post(base + "api/sources/toggle", headers={"X-FIND": "1", "Content-Type": "application/json"},
                          data=json.dumps({"id": "shelf", "on": "false"}))
    assert r.status == 400  # a string is not a boolean
    r = page.request.post(base + "api/sources/toggle", headers={"X-FIND": "1", "Content-Type": "application/json"},
                          data=json.dumps({"id": "shelf"}))
    assert r.status == 400  # no "on" key is not "off"
    assert page.request.get(base + "api/sources").json()["sources"][0]["on"] is True


def test_lan_guest_sources_locked(browser, guest_base, guest_cookie):
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    name, _, val = guest_cookie.partition("=")
    ctx.add_cookies([{"name": name, "value": val, "url": guest_base}])
    page = ctx.new_page()
    page.goto(guest_base)
    page.wait_for_selector("#a_in .fnd-src")
    assert page.locator("#a_in").is_visible()
    sw = page.locator("#a_in .fnd-sw").first
    assert sw.get_attribute("aria-disabled") == "true"
    assert "desk copy" in (sw.get_attribute("data-tip") or sw.get_attribute("title") or "")
    assert page.locator(".fnd-lock-note").is_visible()
    sw.click(force=True)  # aria-disabled: Playwright would wait forever without force
    page.wait_for_timeout(500)
    assert page.locator("#a_in .fnd-sw").first.get_attribute("aria-checked") == "true"
    assert page.request.get(guest_base + "api/sources").json()["locked"] is True
    for method in ("post", "put", "delete"):
        kw = {"headers": {"X-FIND": "1", "Content-Type": "application/json"}, "data": json.dumps({"id": "shelf", "on": False})}
        r = getattr(page.request, method)(guest_base + "api/sources/toggle", **kw)
        assert r.status == 403, (method, r.status)
    assert page.request.get(guest_base + "api/sources").json()["sources"][0]["on"] is True
    # searching and filtering by source still work
    page.fill("#q", "rose")
    page.wait_for_selector(".fnd-item")
    assert _rows(page) >= 3
    page.click("#advBtn")
    page.locator("#a_in .fnd-src .fnd-src-t").first.click(button="right")
    labels = page.locator("#ctx button").all_inner_texts()
    assert any(t.startswith("Only ") for t in labels) and not any(t.startswith("Turn ") for t in labels), labels
    page.locator("#ctx button", has_text="Only ").click()
    page.wait_for_function("new URLSearchParams(location.search).get('in') === 'shelf'")
    page.fill("#q", "thorn")
    page.wait_for_selector(".fnd-item")
    ctx.close()


# ---------- x clear button restores the calm empty state ----------
def _empty_state(page):
    return page.evaluate("""() => {
      const vis = el => !!el && !el.hidden && getComputedStyle(el).display !== 'none' && getComputedStyle(el).visibility !== 'hidden' && el.getClientRects().length > 0;
      const w = document.querySelector('#welcome');
      return {
        q: document.querySelector('#q').value,
        url: location.search,
        welcome: vis(w) && w.textContent.indexOf('Search your file cabinet.') >= 0,
        rows: document.querySelectorAll('.fnd-item, .fnd-empty').length,
        back: vis(document.querySelector('#navback')),
        fwd: vis(document.querySelector('#navfwd')),
        nav: vis(document.querySelector('.fnd-list-head .navhist')),
        status: document.querySelector('#status').textContent.trim(),
        view: !document.querySelector('#view').hidden,
      };
    }""")


def test_clear_button_restores_welcome_empty_state(browser, base):
    page = _page(browser, base)
    page.wait_for_selector("#welcome")
    fresh = _empty_state(page)
    assert fresh["welcome"] and not fresh["back"]
    _search(page, "rose")
    assert _rows(page) >= 3
    assert page.locator("#qClear").is_visible()
    page.click("#qClear")
    page.wait_for_timeout(500)
    after = _empty_state(page)
    assert after["q"] == "" and after["url"] == "", after
    assert after["welcome"], after
    assert after["rows"] == 0, after
    assert not after["back"] and not after["nav"], after
    assert after["status"] == "", after
    assert page.locator("#qClear").is_hidden()
    # with a preview open and history behind it, x still lands on the same calm empty state
    _search(page, "rose")
    page.locator(".fnd-item").first.click()
    page.wait_for_selector("#view:not([hidden]) h2")
    page.locator(".fnd-item").nth(1).click()
    page.wait_for_timeout(400)
    page.click("#qClear")
    page.wait_for_timeout(500)
    after = _empty_state(page)
    assert after["q"] == "" and after["url"] == "", after
    assert after["welcome"], after
    assert not after["view"], after
    assert not after["back"] and not after["fwd"] and not after["nav"], after
    # searching again brings results (and history chevrons behave as before)
    _search(page, "thorn")
    assert _rows(page) >= 1
    assert not _empty_state(page)["welcome"]
    page.context.close()


# ---------- HIG: text fields keep built-in spellcheck ----------
def test_all_text_inputs_keep_spellcheck(browser, base):
    page = _page(browser, base)
    page.click("#advBtn")
    page.wait_for_selector("#adv:not([hidden])")
    for fid in ("a_exclude", "a_tag", "a_xtag", "a_cite", "a_word", "a_crate", "a_author", "a_ext"):
        assert page.locator("#" + fid).is_visible(), fid
        assert page.evaluate("id => document.getElementById(id).spellcheck", fid) is True, fid
    page.click("#addField")
    page.wait_for_selector("#frows .f-name")
    page.fill("#frows .f-name", "mood")
    page.wait_for_selector("#frows .f-v")
    bad = page.evaluate("""() => Array.from(document.querySelectorAll('input, textarea')).filter(el => {
        const t = (el.getAttribute('type') || 'text').toLowerCase();
        if (el.tagName === 'INPUT' && !['text', 'search'].includes(t)) return false;
        if (el.hidden || el.getClientRects().length === 0) return false;
        return el.spellcheck !== true;
      }).map(el => el.id || el.className || el.outerHTML.slice(0, 60))""")
    assert bad == [], bad
    checked = page.evaluate("""() => Array.from(document.querySelectorAll('#adv input')).filter(el => ['text', 'search'].includes((el.getAttribute('type') || 'text').toLowerCase()) && el.getClientRects().length).length""")
    assert checked >= 10, checked  # 8 Filters inputs + the dynamic field name and value
    page.context.close()
