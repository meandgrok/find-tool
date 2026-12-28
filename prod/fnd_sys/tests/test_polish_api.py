"""FIND polish 20261212: theme loader on FIND's own origin (LAN-safe), status line, button wording.
Run: python -m pytest tests/test_polish_api.py   (from prod/fnd_sys). Loopback only, no sources needed."""
from __future__ import annotations

import json
import re
import sys
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import server  # noqa: E402

HTML = (HERE / "rom" / "index.html").read_text(encoding="utf-8")
JS = (HERE / "rom" / "app.js").read_text(encoding="utf-8")


def _serve():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def test_theme_loader_is_same_origin():
    assert "127.0.0.1:43170" not in HTML
    assert re.search(r'<script src="/skins/dsc-load\.js\?v=\d+" data-rom="cc\.fnd" data-pick>', HTML)


def test_skins_routes_served_by_find():
    assert server._dsc_serve is not None, "ROM_DECK/skins/dsc_serve.py not found from fnd_sys"
    httpd, base = _serve()
    try:
        with urllib.request.urlopen(base + "/skins/dsc-load.js") as r:
            assert r.status == 200
            assert r.headers["Content-Type"].startswith("text/javascript")
            body = r.read()
        builtin = server._dsc_serve.find_builtin_skins(server.HERE) / "dsc-load.js"
        assert body == builtin.read_bytes()
        with urllib.request.urlopen(base + "/skins/active") as r:
            assert r.status == 200 and b'"ok": true' in r.read()
        with urllib.request.urlopen(base + "/") as r:
            assert b"/skins/dsc-load.js" in r.read()
    finally:
        httpd.shutdown()


def test_status_line_is_live():
    assert re.search(r'id="status" role="status" aria-live="polite"', HTML)
    assert 'id="ctx" role="menu"' in HTML


def test_button_wording_and_case():
    assert 'class="fnd-go' not in HTML  # three-pane layout: no chunky Find button
    assert ">Put in search box</button>" in HTML
    for word in ('aria-label="Close preview"', 'aria-label="Copy markdown"', ">Clear all</button>", "\">Find</button></h3>"):
        assert word in JS, word
    for old in (">close</button>", ">copy markdown</button>", ">clear all</button>", ">search</button>", ">put in search box<"):
        assert old not in JS and old not in HTML, old


def test_no_hash_links_and_cache_bust():
    assert 'href="#"' not in JS
    assert "app.js?v=20261227-lux2" in HTML and "app.css?v=20261227-lux2" in HTML


def test_files_lf_no_bom():
    for name in ("rom/index.html", "rom/app.js", "rom/app.css", "server.py"):
        raw = (HERE / name).read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), name
        assert b"\r\n" not in raw, name


# ---------- decisions 2 to 4 ----------
CSS = (HERE / "rom" / "app.css").read_text(encoding="utf-8")


def test_title_stamp_not_hardcoded():
    assert "data-shell-stamp" not in HTML
    assert "READ ONLY" not in HTML + JS + CSS.replace("e.g. roms/cc.fnd.css", "") and "CASE FILE" not in HTML + JS
    assert "content: var(--fnd-stamp, none)" in CSS


class FakeEngine:
    def __init__(self, root: Path):
        self.sources = [SimpleNamespace(id="shelf", title="Test shelf", kind="folder", on=True, default_on=True, note="", root=root),
                        SimpleNamespace(id="gone", title="Gone", kind="folder", on=True, default_on=True, note="", root=root / "missing")]
        self.calls = []

    def status(self):
        return [{"id": "shelf", "on": True, "rows": 3, "ms": 1}]

    def progress(self):
        return {"rows": 0, "src": "", "building": False}

    def set_on(self, sid, on):
        self.calls.append((sid, on))
        return sid == "shelf"


def _req(base, path, method="GET", body=None, cookie=""):
    headers = {"X-FIND": "1", "Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/" + path, data=data, method=method, headers=headers)) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_display_path_is_relative_to_its_source(tmp_path):
    notes = tmp_path / "shelf" / "notes"
    notes.mkdir(parents=True)
    f = notes / "a.md"
    f.write_text("x", encoding="utf-8")
    eng = FakeEngine(tmp_path / "shelf")
    assert server.display_path(eng, {"path": str(f), "src": "shelf"}) == ("Test shelf", "notes/a.md")
    assert server.display_path(eng, {"path": str(f), "src": "elsewhere"}) == ("Test shelf", "notes/a.md")
    outside = tmp_path / "other" / "b.md"
    assert server.display_path(eng, {"path": str(outside), "src": "shelf"}) == ("", "b.md")
    assert server.display_path(eng, {"path": ""}) == ("", "")
    out = server._view_out({"row": {}, "x": {"path": str(f), "src": "shelf"}, "text": "t"}, eng)
    assert out["path"] == "notes/a.md" and str(tmp_path) not in json.dumps(out, default=str)


def test_sources_carry_no_root_and_say_if_locked(tmp_path):
    out = server._sources_out(FakeEngine(tmp_path), locked=True)
    assert out["locked"] is True and "root" not in json.dumps(out) and str(tmp_path) not in json.dumps(out)
    assert {s["state"] for s in out["sources"]} == {"on", "missing"}


def test_lan_guest_cannot_switch_sources(tmp_path, monkeypatch):
    eng = FakeEngine(tmp_path)
    monkeypatch.setattr(server, "engine", lambda: eng)
    monkeypatch.setattr(server, "LAN_PASS", "pw")
    cookie = "fnd_lan=guest." + server.lan_gate._sign("pw", "guest")
    httpd, base = _serve()
    try:
        # this PC (loopback): still allowed, and the body must be a real boolean
        assert _req(base, "api/sources/toggle", "POST", {"id": "shelf", "on": False})[0] == 200
        assert _req(base, "api/sources/toggle", "POST", {"id": "shelf", "on": "false"})[0] == 400
        assert _req(base, "api/sources/toggle", "POST", {"id": "shelf"})[0] == 400
        assert _req(base, "api/sources")[1]["locked"] is False
        assert eng.calls == [("shelf", False)]
        # a LAN guest: every request comes from somewhere that is not loopback
        monkeypatch.setattr(server.lan_gate, "is_local", lambda h: False)
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            code, body = _req(base, "api/sources/toggle", method, {"id": "shelf", "on": True}, cookie)
            assert code == 403 and "desk copy" in body["error"], (method, code)
        assert _req(base, "api/sources", "POST", {"id": "shelf", "on": True}, cookie)[0] == 403
        assert eng.calls == [("shelf", False)]  # nothing changed
        code, body = _req(base, "api/sources", "GET", None, cookie)
        assert code == 200 and body["locked"] is True and all("root" not in s for s in body["sources"])
        assert _req(base, "api/health", "GET", None, cookie)[0] == 200  # read-only use is untouched
        assert _req(base, "api/sources/toggle", "POST", {"id": "shelf", "on": True})[0] != 200  # no cookie: the gate, not the toggle
    finally:
        httpd.shutdown()
