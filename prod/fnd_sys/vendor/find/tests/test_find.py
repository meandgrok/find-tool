"""FIND engine tests on a throwaway fixture (python -m unittest discover -s tests)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import find_engine as fe  # noqa: E402
import query as fq  # noqa: E402


def w(p: Path, t: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(t, encoding="utf-8")


def build(tmp: Path) -> fe.Engine:
    H = tmp / "DEVOPS" / "~hosts"
    w(H / "_hosts.yaml", "secret:\n  show: false\n")
    w(H / "bible" / "rose-garden.md", "---\ntitle: Rose Garden\ntags: rose, flower\nauthor: Gardener\ncreated: 2026-10-02\n---\n"
      "The #thorn of the rose. See ^EN-gideon and ^OT-001.T01 and [[Water]].\nUses $menthol and crate.ABCDEF0123456789 too.\n")
    w(H / "bible" / "water.md", "---\ntitle: Water\ncrate: crate.ABCDEF0123456789\n---\nWater runs under the rose garden.\n")
    w(H / "bible" / "leftover.txt", "Leftover Notes\nthe rose remembers the moon\n")
    w(H / "bible" / "moon.sky", '---\ntitle: Moon Page\n---\n<wrapper wide #top>\nThe moon and the #rose. <outlink: https://x.y "silver link">\n</>\n')
    w(H / "bible" / "twin.md", "---\ntitle: Twin Old\n---\nold twin words\n")
    w(H / "bible" / "twin.sky", "---\ntitle: Twin New\n---\nnew twin words\n")
    w(H / "bible" / "guest.chip", "---\ntitle: Guest Chip\ntags: rose\n---\nchip body with rose\n")
    w(H / "bible" / "hidden.md", "---\ntitle: Hidden Rose\nhidden: true\n---\nrose\n")
    w(H / "bible" / "vault" / "_shell.md", "---\ntitle: Vault\ncodeword: opensesame\n---\n")
    w(H / "bible" / "vault" / "locked-rose.md", "---\ntitle: Locked Rose\n---\nrose in the vault\n")
    w(H / "bible" / "skyvault" / "_shell.sky", "---\ntitle: SkyVault\ncodeword: x\n---\n")
    w(H / "bible" / "skyvault" / "sv.md", "---\ntitle: SkyVault Rose\n---\nrose secret\n")
    pk = H / "bible" / "patricia.rosedoc"
    w(pk / "rosedoc.yaml", "rosedoc: 1\ncrate: crate.B2101C596975E1ED\ntitle: Patricia Page\n")
    w(pk / "file.md", "---\ntitle: Patricia Page\n---\nPatricia walks by the rose #mask\n")
    w(pk / "meta.yaml", 'ab:\n  fields:\n    - { type: input, label: masks present, value: "Patty, Rita" }\n'
      '    - { type: input, label: creator, value: "gardener" }\n')
    w(pk / "cu-tags.yaml", "next: 2\nthoughts:\n  - { id: menthol, at: 1791587092, leaf: menthol }\n")
    w(pk / "cabinet.notes", "---\nnote_id: io-1\nhouse: io\ntitle: Rose note\n---\nA note about the rose and ^EN-gideon\n")
    sk = H / "bible" / "skyonly.skydoc"
    w(sk / "rosedoc.yaml", "rosedoc: 1\ncrate: crate.1111111111111111\ntitle: Sky Doc\n")
    w(sk / "file.sky", "---\ntitle: Sky Doc\n---\nA skydoc about the rose\n")
    w(H / "secret" / "s.md", "---\ntitle: Secret Rose\n---\nrose\n")
    cb = H / "lookup.codebay"
    w(cb / "_banks.yaml", "EN:\n  meaning: entity\n  source: hand\nOT:\n  meaning: glass log\n  source: glass\n  levels: T/B/L\n")
    w(cb / "index.md", "---\ntitle: Codebay\n---\n")
    w(cb / "EN" / "index.md", "---\ntitle: EN\n---\n")
    w(cb / "EN" / "GIDEON" / "index.md", "---\ntitle: Gideon\n---\nGideon the entity\n")
    w(H / "journal" / "day.md", "---\ntitle: Day One\n---\nNothing about flowers. rose rose rose\n")
    P = tmp / "POCKET"
    d = P / "ark" / "0. System" / "name-dorothy.rosedoc"
    w(d / "rosedoc.yaml", "rosedoc: 1\ncrate: crate.9E9CE158ECE3BD85\ntitle: Dorothy\n")
    w(d / "file.md", "---\ntitle: Dorothy\n---\nThe baker #bread\n")
    w(d / "notes" / "ab-dorothy-baker-7b825cda.chip", "chip: cc.tfc.note.v1\nid: '7b825cda'\nhouse: ab\ntitle: Dorothy Baker\n"
      "body: |-\n  The oven rose early.\n")
    bl = P / "blotters" / "detective.rosebin"
    w(bl / "ab-dorothy-baker-7b825cda.chip", "chip: cc.tfc.note.v1\nid: '7b825cda'\ntitle: Dorothy Baker\nbody: |-\n  The oven rose early.\n")
    w(bl / "ab-other-11111111.chip", "chip: cc.tfc.note.v1\nid: '11111111'\ntitle: Lone note\nbody: |-\n  a master note about rose\n")
    g = P / "gtd" / "beta-box-678aa57d.rosebin"
    w(g / "bin.yaml", "name: Beta Box\n")
    w(g / "card-aaaabbbb.chip", "schema: bb.gtd.chip.v2\ntitle: Ship the rose rom\nnotes: write the readme\ntags: [rom, rose]\n")
    w(P / "never" / "keys.txt", "DEMO private key rose\n")
    srcs = [fe.Source("devops", "devops", str(tmp / "DEVOPS")),
            fe.Source("ark", "folder", str(P / "ark"), "OIC-X-T3 ark"),
            fe.Source("blotters", "folder", str(P / "blotters"), "Blotters"),
            fe.Source("gtd", "folder", str(P / "gtd"), "GTD"),
            fe.Source("bible-again", "folder", str(H / "bible"), "same bible, another door"),
            fe.Source("never", "folder", str(P / "never"), "never"),
            fe.Source("forest", "folder", str(P / "nope"), "off", on=False)]
    return fe.Engine(srcs, never=[str(P / "never")])


class FindTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="fnd-test-"))
        cls.eng = build(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def titles(self, q, params=None, limit=50):
        return [it["title"] for it in self.eng.search(q, params or {}, limit)["items"]]

    def test_plain_merged_reads_every_kind(self):
        t = self.titles("rose")
        for want in ("Rose Garden", "Water", "Leftover Notes", "Moon Page", "Guest Chip", "Patricia Page",
                     "Sky Doc", "Dorothy", "Lone note", "Ship the rose rom", "Day One"):
            self.assertIn(want, t)
        for never in ("Hidden Rose", "Locked Rose", "SkyVault Rose", "Secret Rose", "DEMO private key rose"):
            self.assertNotIn(never, t)

    def test_each_real_file_once(self):
        t = self.titles("rose")
        self.assertEqual(len(t), len(set(t)), t)
        self.assertNotIn("Dorothy Baker", t)  # master chip rides under its doc (carbon), not twice
        dot = [it for it in self.eng.search("oven", {}, 20)["items"]]
        self.assertEqual([i["title"] for i in dot], ["Dorothy"])
        self.assertEqual(dot[0]["subs"][0]["title"], "Dorothy Baker")

    def test_sky_twin_and_sky_text(self):
        self.assertEqual(self.titles("twin words"), ["Twin New"])
        self.assertEqual(self.titles("silver link"), ["Moon Page"])
        self.assertEqual(self.titles("wrapper"), [])

    def test_tags(self):
        t = self.titles("#rose")
        self.assertEqual(sorted(t), sorted(["Rose Garden", "Moon Page", "Guest Chip", "Ship the rose rom"]))
        self.assertNotIn("Rose Garden", self.titles("rose -#thorn"))
        self.assertIn("Patricia Page", self.titles("tag:menthol"))  # CU pin

    def test_exclude_and_any(self):
        self.assertNotIn("Rose Garden", self.titles("rose -thorn"))
        any_t = self.titles("moon zebra match:any")
        self.assertIn("Moon Page", any_t)
        self.assertEqual(self.titles("moon zebra"), [])

    def test_cites_and_codebay(self):
        t = self.titles("^EN-gideon")
        self.assertIn("Rose Garden", t)
        self.assertIn("Patricia Page", t)  # its cabinet note cites it
        self.assertTrue(any(x.startswith("EN-GIDEON") for x in t), t)
        self.assertTrue(any(x.startswith("EN-GIDEON") for x in self.titles("cite:EN")))
        self.assertIn("Rose Garden", self.titles("^OT-001"))  # glass bank chain rolls up
        self.assertTrue(any(x.startswith("EN bank") for x in self.titles("entity", {"is": "bank"})))

    def test_fields_types_sources(self):
        self.assertEqual(sorted(self.titles("author:gardener")), ["Patricia Page", "Rose Garden"])
        self.assertEqual(sorted(self.titles("rose", {"is": "chip"})), ["Guest Chip", "Ship the rose rom"])
        self.assertEqual(self.titles("rose in:gtd"), ["Ship the rose rom"])
        self.assertIn("Patricia Page", self.titles('field:"masks present"=rita'))
        self.assertEqual(self.titles("rose ext:txt"), ["Leftover Notes"])

    def test_crate_word_dates_sort(self):
        self.assertEqual(sorted(self.titles("crate:ABCDEF0123456789")), ["Rose Garden", "Water"])
        self.assertEqual(self.titles("$menthol"), ["Rose Garden"])
        self.assertEqual(self.titles("created:2026-10"), ["Rose Garden"])
        self.assertEqual(self.titles("rose", {"mod_from": "2001-01-01", "is": "txt"}), ["Leftover Notes"])
        self.assertEqual(self.titles("rose", {"mod_to": "2001-01-01"}), [])
        t = self.titles("rose sort:title")
        self.assertEqual(t, sorted(t, key=str.lower))

    def test_plain_mode_is_devops(self):
        a = self.eng.search("rose", {"plain": "1"}, 20)
        b = self.eng.devops_search("rose", 20)
        a.pop("ms"); b.pop("ms"); a.pop("mode")
        self.assertEqual(a, b)

    def test_view_threads(self):
        it = self.eng.search("Rose Garden", {}, 5)["items"][0]
        v = self.eng.view(it["view"].split("k=")[1])
        labels = [t["label"] for t in v["threads"]]
        self.assertIn("#rose", labels)
        self.assertIn("^EN-gideon", labels)
        tg = next(t for t in v["threads"] if t["label"] == "^EN-gideon")
        self.assertTrue(any(h["title"].startswith("Patricia Page") for h in tg["hits"]))
        self.assertIsNone(self.eng.view("0" * 16))

    def test_query_parser(self):
        s = fq.parse('rose -"old thing" #a -#b ^EN-x in:kd1 is:chip sort:modified match:any "two words"')
        self.assertEqual(s["text"], 'rose "two words"')
        self.assertEqual((s["not_terms"], s["tags"], s["not_tags"], s["cites"]), (["old thing"], ["a"], ["b"], ["EN-x"]))
        self.assertEqual((s["in"], s["is"], s["sort"], s["match"]), (["kd1"], ["chip"], "modified", "any"))
        self.assertFalse(fq.parse("plain words here")["advanced"])


if __name__ == "__main__":
    unittest.main()
