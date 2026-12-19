"""Dec 16 fixes: a .txt file with front matter reads its title and tags from it, like .md (Proof, harbor.txt)."""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import find_engine as fe  # noqa: E402


def w(p: Path, t: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(t, encoding="utf-8")


class TxtFrontMatterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="find-txtfm-"))
        n = cls.tmp / "notes"
        w(n / "harbor.txt", "---\ntitle: Harbor thoughts\ntags: harbor, quay\n---\nNotes about the harbor.\n")
        w(n / "plain.txt", "Plain notes\njust text about the harbor\n")
        w(n / "open.txt", "---\nnot closed front matter about the harbor\n")
        cls.eng = fe.Engine([fe.Source("notes", "folder", str(n), "Notes")])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def item(self, addr_end: str) -> dict:
        hits = [i for i in self.eng.search("harbor", {}, 20)["items"] if i["address"].endswith(addr_end)]
        self.assertEqual(len(hits), 1, addr_end)
        return hits[0]

    def test_title_from_front_matter(self):
        self.assertEqual(self.item("harbor.txt")["title"], "Harbor thoughts")

    def test_snippet_has_no_front_matter(self):
        snip = self.item("harbor.txt")["snippet"]
        self.assertNotIn("---", snip)
        self.assertNotIn("title:", snip)
        self.assertIn("Notes about the harbor.", snip)

    def test_tags_from_front_matter(self):
        self.assertEqual(sorted(self.item("harbor.txt")["tags"]), ["harbor", "quay"])
        self.assertIn("Harbor thoughts", [i["title"] for i in self.eng.search("#quay", {}, 20)["items"]])

    def test_plain_txt_unchanged(self):
        self.assertEqual(self.item("plain.txt")["title"], "Plain notes")
        self.assertEqual(self.item("open.txt")["title"], "---")  # no closing fence: not front matter, as before


if __name__ == "__main__":
    unittest.main()
