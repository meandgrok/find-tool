"""Part 1 regression tests: missing/broken FIND_LIB fallback and preview layout beside/under sidebar."""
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

HERE = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_fnd(root: Path, extra_env: dict[str, str]):
    shelf = root / "shelf"
    shelf.mkdir(parents=True, exist_ok=True)
    (shelf / "alpha.md").write_text("---\ntitle: Alpha Note\n---\nAlpha petal content.\n", encoding="utf-8")
    src_yaml = root / "sources.yaml"
    src_yaml.write_text(
        f"sources:\n  - id: shelf\n    kind: folder\n    title: Shelf\n    root: {json.dumps(str(shelf))}\n",
        encoding="utf-8",
    )
    port = _free_port()
    env = dict(
        os.environ,
        FND_HOST="127.0.0.1",
        FND_PORT=str(port),
        FIND_SOURCES=str(src_yaml),
        FIND_STATE_FILE=str(root / "state.json"),
        DECK_HOST_SKINS=str(root / "no-skins"),
    )
    env.pop("FIND_LAN_FILE", None)
    env.update(extra_env)
    proc = subprocess.Popen(
        [sys.executable, "server.py"],
        cwd=str(HERE),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    url = f"http://127.0.0.1:{port}/"
    t0 = time.time()
    while time.time() - t0 < 20:
        if proc.poll() is not None:
            out, err = proc.communicate()
            raise RuntimeError(f"server exited {proc.returncode}: {err.decode(errors='replace')}")
        try:
            with urllib.request.urlopen(url + "api/health", timeout=1) as r:
                if json.load(r).get("ok"):
                    return proc, url
        except OSError:
            time.sleep(0.15)
    proc.kill()
    raise RuntimeError("fileFIND did not become healthy")


def test_missing_find_lib_falls_back_to_bundled_vendor():
    with tempfile.TemporaryDirectory(prefix="fnd-missing-lib-") as td:
        root = Path(td)
        proc, url = _start_fnd(root, {"FIND_LIB": str(root / "does-not-exist")})
        try:
            with urllib.request.urlopen(url + "api/health", timeout=2) as r:
                assert json.load(r)["ok"] is True
        finally:
            proc.terminate()
            proc.wait(5)


def test_broken_symlink_find_lib_falls_back_to_bundled_vendor():
    with tempfile.TemporaryDirectory(prefix="fnd-broken-sym-") as td:
        root = Path(td)
        sym = root / "broken-find-lib"
        sym.symlink_to(root / "missing-target")
        proc, url = _start_fnd(root, {"FIND_LIB": str(sym)})
        try:
            with urllib.request.urlopen(url + "api/health", timeout=2) as r:
                assert json.load(r)["ok"] is True
        finally:
            proc.terminate()
            proc.wait(5)


def test_valid_symlink_find_lib_works():
    with tempfile.TemporaryDirectory(prefix="fnd-valid-sym-") as td:
        root = Path(td)
        sym = root / "valid-find-lib"
        sym.symlink_to(HERE / "vendor" / "find")
        proc, url = _start_fnd(root, {"FIND_LIB": str(sym)})
        try:
            with urllib.request.urlopen(url + "api/health", timeout=2) as r:
                assert json.load(r)["ok"] is True
        finally:
            proc.terminate()
            proc.wait(5)


def test_preview_never_overlaps_sidebar():
    pw = pytest.importorskip("playwright.sync_api")
    with tempfile.TemporaryDirectory(prefix="fnd-layout-") as td:
        root = Path(td)
        proc, url = _start_fnd(root, {"FIND_LIB": str(root / "missing")})
        try:
            with pw.sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    for width, height in [(1280, 800), (860, 700), (680, 800)]:
                        ctx = browser.new_context(viewport={"width": width, "height": height})
                        page = ctx.new_page()
                        page.goto(url + "?q=Alpha", wait_until="networkidle")
                        page.wait_for_selector(".fnd-item", timeout=10000)
                        page.click(".fnd-item")
                        page.wait_for_selector("#view:not([hidden])", timeout=5000)
                        rail_box = page.locator("#rail").bounding_box()
                        view_box = page.locator("#view").bounding_box()
                        assert rail_box is not None and view_box is not None
                        if width > 760:
                            # Side-by-side: preview starts at or right of rail's right edge
                            assert view_box["x"] >= rail_box["x"] + rail_box["width"] - 1, (
                                f"at {width}x{height}: view.x={view_box['x']} overlaps rail right={rail_box['x'] + rail_box['width']}"
                            )
                        else:
                            # Stacked: preview sits cleanly under the sidebar
                            assert view_box["y"] >= rail_box["y"] + rail_box["height"] - 1, (
                                f"at {width}x{height}: view.y={view_box['y']} overlaps rail bottom={rail_box['y'] + rail_box['height']}"
                            )
                        ctx.close()
                finally:
                    browser.close()
        finally:
            proc.terminate()
            proc.wait(5)
