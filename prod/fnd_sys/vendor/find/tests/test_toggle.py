"""Source on/off toggles (persisted outside sources.yaml) and the missing-folder state."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import find_engine as fe  # noqa: E402
from test_find import build, w  # noqa: E402


class ToggleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fnd-toggle-"))
        self.eng = build(self.tmp)
        w(self.tmp / "POCKET" / "nope" / "deep" / "owl.md", "---\ntitle: Owl Page\n---\nthe owl hoots\n")
        self.state = self.tmp / "data" / "sources_state.json"
        self.eng.load_state(self.state)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def titles(self, q):
        return sorted(i["title"] for i in self.eng.search(q, {}, 50)["items"])

    def by_id(self):
        return {s["id"]: s for s in self.eng.status()}

    def test_off_by_default_then_on_then_off(self):
        self.assertEqual(self.titles("owl"), [])
        self.assertFalse(self.by_id()["forest"]["on"])
        self.assertTrue(self.eng.set_on("forest", True))
        self.assertEqual(self.titles("owl"), ["Owl Page"])
        self.assertEqual(self.by_id()["forest"]["rows"], 1)
        self.eng.set_on("forest", False)
        self.assertEqual(self.titles("owl"), [])

    def test_off_drops_out_before_reindex(self):
        self.eng.set_on("forest", True)
        self.eng.snapshot(wait=True)
        self.eng.sources[-1].on = False  # flag flipped, index not rebuilt yet
        self.eng._snap["at"] = time.monotonic()
        self.assertEqual(self.titles("owl"), [])

    def test_choice_persists_without_touching_defaults(self):
        self.eng.set_on("forest", True)
        self.eng.set_on("gtd", False)
        saved = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(saved, {"on": {"forest": True, "gtd": False}})
        self.assertNotIn(b"\r", self.state.read_bytes())
        again = build(self.tmp)
        again.load_state(self.state)
        self.assertEqual({s.id: s.on for s in again.sources}["forest"], True)
        self.assertEqual({s.id: s.on for s in again.sources}["gtd"], False)
        self.eng.set_on("forest", False)
        self.eng.set_on("gtd", True)  # back to the defaults: nothing left to remember
        self.assertEqual(json.loads(self.state.read_text(encoding="utf-8")), {"on": {}})
        self.assertFalse(self.eng.set_on("no-such-source", True))

    def test_missing_folder_keeps_choice_and_returns(self):
        nope = self.tmp / "POCKET" / "nope"
        self.eng.set_on("forest", True)
        self.assertEqual(self.titles("owl"), ["Owl Page"])
        moved = self.tmp / "moved-away"
        nope.rename(moved)
        self.eng._snap["at"] = 0.0
        st = self.by_id()["forest"]
        self.assertEqual((st["on"], st.get("error"), st["rows"]), (True, "missing", 0))
        self.assertEqual(self.titles("owl"), [])
        self.assertTrue(self.eng.sources[-1].on)  # the choice stays on
        moved.rename(nope)
        self.eng._snap["at"] = 0.0
        self.assertEqual(self.titles("owl"), ["Owl Page"])
        self.assertNotIn("error", self.by_id()["forest"])

    def test_bad_state_file_is_ignored(self):
        w(self.state, "{not json")
        self.eng.load_state(self.state)
        self.assertFalse({s.id: s.on for s in self.eng.sources}["forest"])


if __name__ == "__main__":
    unittest.main()
