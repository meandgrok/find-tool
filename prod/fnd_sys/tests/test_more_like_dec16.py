"""Dec 16 fixes, browser end-to-end (Playwright, Chromium), loopback only, scratch shelf.

FND-G: Esc closes the help card (1280 and 390 wide); the ? key opens it unless focus is in a text field.
Find more like this: filler words (card, crate, no, stop words) are dropped and a tag is not repeated as a plain word;
a .txt file with front matter gets its title from it and offers Find more like this.
Run: python -m pytest tests/test_more_like_dec16.py   (from prod/fnd_sys)
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parents[1]

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def w(p: Path, t: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(t, encoding="utf-8")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class MoreLikeAndHelpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="find-morelike-"))
        w(cls.tmp / "notes" / "harbor.txt", "---\ntitle: Harbor thoughts\n---\nNotes about the harbor.\n")
        w(cls.tmp / "datbox" / "harbor-card.chip", "---\ntitle: Harbor crate card\ntags: harbor\n---\nA card about the harbor.\n")
        w(cls.tmp / "datbox" / "lamp.md", "---\ntitle: Old lamp and the no card\ntags: attic\n---\nA lamp.\n")
        w(cls.tmp / "sources.yaml", "sources:\n  - id: notes\n    kind: folder\n    title: Notes\n    root: "
          + (cls.tmp / "notes").as_posix() + "\n  - id: datbox\n    kind: folder\n    title: DATBOX decks\n    root: "
          + (cls.tmp / "datbox").as_posix() + "\n")
        cls.port = free_port()
        env = dict(os.environ, FND_HOST="127.0.0.1", FND_PORT=str(cls.port),
                   FIND_SOURCES=str(cls.tmp / "sources.yaml"), FIND_STATE_FILE=str(cls.tmp / "state.json"))
        cls.proc = subprocess.Popen([sys.executable, str(HERE / "server.py")], env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/api/health", timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.proc.terminate()
        cls.proc.wait(timeout=10)

    def page(self, width=1280, height=800):
        pg = self.browser.new_page(viewport={"width": width, "height": height})
        pg.goto(f"http://127.0.0.1:{self.port}/")
        pg.wait_for_timeout(500)
        return pg

    def more_like(self, pg, query: str, title: str) -> str:
        pg.fill("#q", query)
        pg.press("#q", "Enter")
        pg.wait_for_timeout(700)
        rows = pg.locator(".fnd-item")
        titles = rows.locator(".fnd-title").all_inner_texts()
        self.assertIn(title, titles)
        rows.nth(titles.index(title)).click(button="right")
        pg.wait_for_timeout(200)
        item = pg.locator("#ctx button", has_text="Find more like this")
        self.assertEqual(item.count(), 1, title + " has Find more like this")
        item.click()
        pg.wait_for_timeout(500)
        return pg.input_value("#q")

    def test_more_like_drops_filler_and_repeated_tag(self):
        pg = self.page()
        self.assertEqual(self.more_like(pg, "harbor", "Harbor crate card"), "harbor")
        self.assertEqual(self.more_like(pg, "lamp", "Old lamp and the no card"), "attic Old lamp match:any")
        pg.close()

    def test_txt_front_matter_title_and_more_like(self):
        pg = self.page()
        self.assertEqual(self.more_like(pg, "harbor", "Harbor thoughts"), "Harbor thoughts match:any")
        pg.close()

    def test_help_esc_and_question_key(self):
        for width in (1280, 390):
            pg = self.page(width, 760)
            pg.click("#q")
            pg.keyboard.press("?")
            self.assertEqual(pg.input_value("#q"), "?", "typing ? in the box types it")
            self.assertTrue(pg.is_hidden("#help"))
            pg.fill("#q", "")
            pg.evaluate("document.activeElement.blur()")
            pg.keyboard.press("?")
            pg.wait_for_timeout(200)
            self.assertFalse(pg.is_hidden("#help"), f"? opens help at {width}")
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)
            self.assertTrue(pg.is_hidden("#help"), f"Esc closes help at {width}")
            pg.close()


if __name__ == "__main__":
    unittest.main()
