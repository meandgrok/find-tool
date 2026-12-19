"""FIND vocabulary + quoting tests on a throwaway fixture (python -m unittest discover -s tests)."""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import query as fq  # noqa: E402
import vocab as fv  # noqa: E402
from test_find import build, w  # noqa: E402


class VocabTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="fnd-vocab-"))
        cls.eng = build(cls.tmp)
        H = cls.tmp / "DEVOPS" / "~hosts" / "journal"
        for i, (day, pages, mood) in enumerate([("2026-01-05", "12", "calm"), ("2026-02-10", "30", "calm"),
                                                ("2026-03-15", "7", "storm, then calm")]):
            w(H / f"log{i}.md", f"---\ntitle: Log {i}\nlogged: {day}\npages: {pages}\nmood: {mood}\n"
              f"password: hunter{i}\napi_key: k{i}\n---\nlog body {i}\n")
        cls.v = cls.eng.vocab()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def titles(self, q, params=None):
        return sorted(it["title"] for it in self.eng.search(q, params or {}, 50)["items"])

    def test_counts_are_real(self):
        o = self.v.overview(50)
        names = {f["name"]: f for f in o["fields"]}
        self.assertEqual(names["mood"]["n"], 3)
        self.assertEqual(names["masks present"]["n"], 1)
        self.assertEqual(dict((t["value"], t["n"]) for t in o["tag"])["rose"], 4)
        self.assertIn("crate.B2101C596975E1ED", [c["value"] for c in o["crate"]])
        self.assertIn("devops", [s["value"] for s in o["in"]])
        self.assertIn("gardener", [a["value"] for a in o["creator"]])

    def test_secrets_never_collected(self):
        names = {f["name"] for f in self.v.overview(200)["fields"]}
        for bad in ("password", "api_key", "codeword"):
            self.assertNotIn(bad, names)
        self.assertEqual(self.v.suggest("field:password", "")["items"], [])

    def test_ranking_prefix_then_fuzzy_by_count(self):
        got = [i["value"] for i in self.v.suggest("field", "m")["items"]]
        self.assertEqual(got[0], "mood")  # most used of the m- prefixes
        self.assertIn("masks present", got)
        self.assertEqual([i["value"] for i in self.v.suggest("field", "mskp")["items"]], ["masks present"])  # fuzzy
        self.assertEqual(self.v.suggest("tag", "ro")["items"][0]["value"], "rose")

    def test_types_inferred_from_values(self):
        self.assertEqual(self.v.field_type("logged")["type"], "date")
        self.assertEqual(self.v.field_type("pages")["type"], "number")
        self.assertEqual(self.v.field_type("mood")["type"], "text")
        vals = self.v.suggest("field:mood", "")
        self.assertEqual(vals["items"][0], {"value": "calm", "n": 2})
        self.assertIn("storm, then calm", [i["value"] for i in vals["items"]])

    def test_ranges_and_unknown_fields(self):
        self.assertEqual(self.titles("", {"field": ["logged=2026-02-01..2026-03-31"]}), ["Log 1", "Log 2"])
        self.assertEqual(self.titles("field:pages=>10"), ["Log 0", "Log 1"])
        self.assertEqual(self.titles("field:pages=<12"), ["Log 0", "Log 2"])
        self.assertEqual(self.titles("field:nosuchfield"), [])  # free-typed unknown field: searches, finds none
        self.assertEqual(self.titles("field:mood=storm"), ["Log 2"])

    def test_comma_values_round_trip(self):
        for lab, val in (("mood", "storm, then calm"), ("masks present", "Patty, Rita"), ('a=b, "c"', 'x, "y"=z')):
            t = fq.term("field", val, False, label=lab)
            self.assertEqual(fq.parse(t)["fields"], [(lab.lower(), val.lower(), False)], t)
            p = fq.quote(lab) + "=" + fq.quote(val)
            self.assertEqual(fq.parse("", {"field": [p]})["fields"], [(lab.lower(), val.lower(), False)], p)
            self.assertEqual(fq.parse("", {"xfield": p})["fields"], [(lab.lower(), val.lower(), True)], p)
        self.assertEqual(self.titles(fq.term("field", "storm, then calm", label="mood")), ["Log 2"])
        self.assertEqual(self.titles("", {"field": ['"masks present"="Patty, Rita"']}), ["Patricia Page"])
        self.assertEqual(fq.parse("", {"tag": 'rose, "a, b"'})["tags"], ["rose", "a, b"])
        self.assertEqual(fq.parse('author:"Smith, J" rose')["fields"], [("author", "smith, j", False)])

    def test_plain_text_unchanged(self):
        for q in ('"rose garden"', '"unclosed', 'a"b c"d', 'foo:"bar baz"', "rose -thorn"):
            self.assertEqual(fq.parse(q)["text"], fq.parse(q.replace("\u0000", ""))["text"])
        self.assertEqual(fq.parse('"rose garden" x')["text"], '"rose garden" x')


if __name__ == "__main__":
    unittest.main()
