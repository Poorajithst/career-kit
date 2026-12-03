import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import FIXTURES  # noqa: E402

import pack  # noqa: E402
import paths  # noqa: E402
import yaml  # noqa: E402

KEYS = {"sector", "label", "requires", "defaults", "sources_cited"}
A = FIXTURES / "persona" / "me" / "pack.yaml"
B = FIXTURES / "persona_b" / "me" / "pack.yaml"
PACKS = FIXTURES / "packs"


def templates():
    return sorted(paths.sectors_dir().glob("*.yaml"))


class SectorTemplateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sector test "))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_four_templates_exist(self):
        self.assertEqual([p.stem for p in templates()], sorted(pack.SECTORS))

    def test_template_shape(self):
        for path in templates():
            with self.subTest(path.name):
                t = yaml.safe_load(path.read_text(encoding="utf-8"))
                self.assertTrue(KEYS <= set(t), set(t))
                self.assertEqual(t["sector"], path.stem)
                d = t["defaults"]
                for s in d["resume"]["sections"]:
                    self.assertIn(s, pack.SECTIONS)
                for f in (d.get("sources") or {}).get("feeds") or []:
                    self.assertIn(f, pack.FEED_KINDS)
                for s in (d.get("sources") or {}).get("sites") or []:
                    self.assertTrue(s["url"].startswith("https://"), s)
                    self.assertTrue(s["name"] and s["note"])
                self.assertTrue(t["sources_cited"])
                for c in t["sources_cited"]:
                    self.assertTrue(c["fact"] and c["url"].startswith("https://"))
                    self.assertIn(str(c["date"]), ("2026-12-02", "2026-12-03"))

    def test_researched_sites_are_cited(self):
        for stem in ("academia", "healthcare", "research"):
            with self.subTest(stem):
                t = yaml.safe_load((paths.sectors_dir() / f"{stem}.yaml").read_text(encoding="utf-8"))
                sites = t["defaults"]["sources"]["sites"]
                self.assertGreaterEqual(len(sites), 3)
                cited = {c["url"] for c in t["sources_cited"]}
                for s in sites:
                    self.assertIn(s["url"], cited)

    def test_academia_cv_fixture(self):
        p = pack.load(PACKS / "academia_cv.yaml")
        self.assertEqual(p.resume.format, "cv")
        self.assertIsNone(p.resume.max_pages)
        self.assertIn("research_statement", p.packet_documents)
        self.assertIsNone(p.level_rule.blank_level_floor)

    def test_academia_research_default_acwia(self):
        self.assertEqual(pack.load(PACKS / "academia_cv.yaml").wage_source, "acwia")
        self.assertEqual(pack.load(PACKS / "research.yaml").wage_source, "acwia")
        self.assertEqual(pack.load(A).wage_source, "alc")
        raw = yaml.safe_load(A.read_text(encoding="utf-8"))
        raw["wage_source"] = "oes"
        path = self.tmp / "pack.yaml"
        path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        with self.assertRaises(pack.PackError) as cm:
            pack.load(path)
        self.assertIn("wage_source", str(cm.exception))

    def test_research_fixture(self):
        p = pack.load(PACKS / "research.yaml")
        self.assertEqual(p.resume.format, "cv")
        self.assertIn("research_statement", p.packet_documents)
        self.assertNotIn("teaching_statement", p.packet_documents)

    def test_healthcare_requires_credentials(self):
        raw = yaml.safe_load(B.read_text(encoding="utf-8"))
        del raw["credentials"]
        path = self.tmp / "pack.yaml"
        path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        with self.assertRaises(pack.PackError) as cm:
            pack.load(path)
        self.assertIn("credentials", str(cm.exception))

    def test_persona_b_loads_with_template(self):
        p = pack.load(B)
        self.assertEqual(p.packet_documents, ("cover_letter",))

    def test_corporate_template_under_persona_a(self):
        p = pack.load(A)
        self.assertEqual(p.resume.max_pages, 2)
        self.assertEqual(p.feeds, ("greenhouse", "lever", "workday"))
        self.assertEqual(p.packet_documents, ("cover_letter",))

    def test_corporate_feeds_default_when_pack_silent(self):
        raw = yaml.safe_load(A.read_text(encoding="utf-8"))
        del raw["sources"]
        path = self.tmp / "pack.yaml"
        path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        self.assertIn("amazon", pack.load(path).feeds)

    def test_corporate_requires_level_rule(self):
        raw = yaml.safe_load(A.read_text(encoding="utf-8"))
        del raw["level_rule"]
        path = self.tmp / "pack.yaml"
        path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        with self.assertRaises(pack.PackError) as cm:
            pack.load(path)
        self.assertIn("level_rule", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
