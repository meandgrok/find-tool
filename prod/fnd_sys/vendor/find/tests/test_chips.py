"""Typed-filter chips: parse() reports each operator token with its span (python -m unittest discover -s tests)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import query as fq  # noqa: E402


def drop(q: str, op: dict) -> str:
    return " ".join((q[: op["start"]] + q[op["end"]:]).split())


class ChipsTest(unittest.TestCase):
    Q = 'rose #thorn -"x y" field:mood="storm, then calm" sort:title \U0001F339 ^EN -is:note match:any'

    def test_ops_cover_every_typed_filter(self):
        ops = fq.parse(self.Q)["ops"]
        self.assertEqual([o["raw"] for o in ops], ["#thorn", '-"x y"', 'field:mood="storm, then calm"', "sort:title",
                                                  "^EN", "-is:note", "match:any"])
        for o in ops:
            self.assertEqual(self.Q[o["start"]:o["end"]], o["raw"])

    def test_utf16_offsets_for_the_browser(self):
        o = fq.parse(self.Q)["ops"][4]  # ^EN sits after an astral emoji
        u = self.Q.encode("utf-16-le")
        self.assertEqual(u[o["u16"][0] * 2:o["u16"][1] * 2].decode("utf-16-le"), "^EN")

    def test_removing_one_chip_keeps_the_rest(self):
        spec = fq.parse(self.Q)
        q2 = drop(self.Q, spec["ops"][2])
        s2 = fq.parse(q2)
        self.assertEqual(s2["fields"], [])
        self.assertEqual(s2["tags"], ["thorn"])
        self.assertEqual(s2["text"], spec["text"])
        self.assertEqual(len(s2["ops"]), len(spec["ops"]) - 1)

    def test_plain_words_and_phrases_are_not_chips(self):
        self.assertEqual(fq.parse('"rose garden" moon')["ops"], [])
        self.assertEqual(fq.parse('xtag:"a b" rose')["ops"], [])  # not a key: stays words, as before
        self.assertEqual(fq.parse('xtag:"a b" rose')["tags"], [])


if __name__ == "__main__":
    unittest.main()
