import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import FIXTURES, persona_home  # noqa: E402

import ct  # noqa: E402
import pack  # noqa: E402
import paths  # noqa: E402
import yaml  # noqa: E402

A = FIXTURES / "persona" / "me" / "pack.yaml"
B = FIXTURES / "persona_b" / "me" / "pack.yaml"


def raw_a():
    return yaml.safe_load(A.read_text(encoding="utf-8"))


class PackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pack test "))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, raw, name="pack.yaml"):
        path = self.tmp / name
        path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        return path

    def pack_with(self, **over):
        raw = raw_a()
        raw.update(over)
        return pack.load(self.write(raw))

    def test_loads_persona_a(self):
        p = pack.load(A)
        self.assertEqual(p.name, "Data analyst")
        self.assertEqual(p.socs, ("15-2051",))
        self.assertEqual(p.level_rule, pack.LevelRule(("II", "III", "IV"), 85000))
        self.assertEqual(p.resume.max_pages, 2)
        self.assertEqual(p.resume.keywords, ("Tableau", "Looker"))
        self.assertEqual(p.feeds, ("greenhouse", "lever", "workday"))

    def test_loads_persona_b_and_defaults(self):
        p = pack.load(B)
        self.assertEqual(p.sector, "healthcare")
        self.assertIsNone(p.level_rule.blank_level_floor)
        self.assertEqual(p.resume.custom_lints[0].name, "patient-identifiers")
        self.assertEqual(p.queries, ())
        self.assertEqual(p.area_aliases, {})

    def bare_sectors(self):
        """A sectors dir whose templates carry no requires or defaults, to test the engine's own fallbacks."""
        d = self.tmp / "bare sectors"
        d.mkdir()
        for s in pack.SECTORS:
            (d / f"{s}.yaml").write_text(f"sector: {s}\nlabel: {s}\nrequires: []\ndefaults: {{}}\nsources_cited: []\n",
                                         encoding="utf-8")
        return d

    def test_default_level_rule_when_absent(self):
        raw = raw_a()
        del raw["level_rule"]
        p = pack.load(self.write(raw), sectors_dir=self.bare_sectors())
        self.assertEqual(p.level_rule, pack.LevelRule(("I", "II", "III", "IV"), None))

    def test_absent_resume_is_neutral(self):
        raw = raw_a()
        del raw["resume"]
        p = pack.load(self.write(raw), sectors_dir=self.bare_sectors())
        self.assertEqual(p.resume, pack.ResumeRules("resume", None, (), (), {}, (), (), ()))

    def test_whole_word_terms(self):
        p = self.pack_with(titles_include=["rn"], titles_exclude=["travel nurse"],
                           relevance_terms=["icu", "intensive care"])
        self.assertTrue(p.title_ok("RN - ICU"))
        self.assertFalse(p.title_ok("Summer Intern"))
        self.assertFalse(p.title_ok("Western Region Analyst"))
        self.assertFalse(p.title_ok("RN, Travel Nurse"))
        self.assertEqual(p.relevance("RN Intensive Care (ICU)"), 2)
        self.assertIsNone(pack.terms_pattern([]))

    def test_validate_lists_every_problem(self):
        raw = raw_a()
        raw["sector"] = "government"
        raw["occupations"][0]["soc"] = "15-20"
        raw["level_rule"]["accept_levels"] = ["V"]
        raw["resume"]["sections"] = ["summary", "hobbies"]
        raw["resume"]["required"] = ["publications"]
        raw["resume"]["custom_lints"] = [{"name": "x", "pattern": "(", "why": "y"}]
        raw["resume"]["lints"] = ["spelling"]
        raw["sources"]["feeds"] = ["myspace"]
        del raw["sources_cited"]
        problems = pack.validate(raw)
        self.assertEqual(len(problems), 9, problems)
        for prefix in ("sector:", "occupations[0].soc:", "level_rule.accept_levels:", "resume.sections:",
                       "resume.required:", "resume.custom_lints[0].pattern:", "resume.lints:", "sources.feeds:",
                       "sources_cited:"):
            self.assertEqual(sum(m.startswith(prefix) for m in problems), 1, (prefix, problems))

    def test_valid_raw_has_no_problems(self):
        self.assertEqual(pack.validate(raw_a()), [])

    def test_sector_without_template_fails(self):
        empty = self.tmp / "sectors"
        empty.mkdir()
        with self.assertRaises(pack.PackError) as ctx:
            pack.load(A, sectors_dir=empty)
        self.assertIn("sector: no template sectors/corporate.yaml", str(ctx.exception))

    def test_template_defaults_and_requires(self):
        sectors = self.tmp / "sectors"
        sectors.mkdir()
        (sectors / "corporate.yaml").write_text(yaml.safe_dump({
            "sector": "corporate", "label": "Corporate", "requires": ["credentials"],
            "defaults": {"packet_documents": ["cover_letter"]}, "sources_cited": []}))
        with self.assertRaises(pack.PackError) as ctx:
            pack.load(A, sectors_dir=sectors)
        self.assertIn("credentials: required by the sector template", str(ctx.exception))
        raw = raw_a()
        raw["credentials"] = [{"name": "x"}]
        p = pack.load(self.write(raw), sectors_dir=sectors)
        self.assertEqual(p.packet_documents, ("cover_letter",))

    def test_requires_checks_raw_pack_once(self):
        sectors = self.tmp / "sectors"
        sectors.mkdir()
        (sectors / "corporate.yaml").write_text(yaml.safe_dump({
            "label": "Corporate", "requires": ["credentials"],
            "defaults": {"credentials": [{"name": "x"}]}}))
        with self.assertRaises(pack.PackError) as ctx:
            pack.load(A, sectors_dir=sectors)
        self.assertEqual(str(ctx.exception).count("credentials:"), 1)

    def test_vocabulary_must_be_mapping(self):
        raw = raw_a()
        raw["vocabulary"] = "abc"
        self.assertEqual([m.split(":")[0] for m in pack.validate(raw)], ["vocabulary"])

    def test_pitfalls_must_be_list(self):
        raw = raw_a()
        raw["visa_notes"]["pitfalls"] = "abc"
        self.assertEqual([m.split(":")[0] for m in pack.validate(raw)], ["visa_notes.pitfalls"])

    def test_headings_values_and_keys_checked(self):
        raw = raw_a()
        raw["resume"]["headings"] = {"summary": 5}
        self.assertEqual([m.split(":")[0] for m in pack.validate(raw)], ["resume.headings"])
        raw["resume"]["headings"] = {"nope": "X"}
        self.assertEqual([m.split(":")[0] for m in pack.validate(raw)], ["resume.headings"])

    def test_missing_and_bad_files(self):
        with self.assertRaises(pack.MissingPack) as ctx:
            pack.load(self.tmp / "pack.yaml")
        self.assertIn("pack.yaml", str(ctx.exception))
        self.assertIn("/setup pack", str(ctx.exception))
        bad = self.tmp / "bad.yaml"
        bad.write_text("[1, 2", encoding="utf-8")
        with self.assertRaises(pack.PackError) as ctx:
            pack.load(bad)
        self.assertIn("bad.yaml", str(ctx.exception))
        bad.write_text("- a\n- b\n", encoding="utf-8")
        with self.assertRaises(pack.PackError):
            pack.load(bad)

    def test_non_utf8_pack_is_a_pack_error(self):
        bad = self.tmp / "latin.yaml"
        bad.write_bytes("name: Caf\xe9\n".encode("latin-1"))
        with self.assertRaises(pack.PackError) as ctx:
            pack.load(bad)
        self.assertIn("latin.yaml", str(ctx.exception))
        self.assertIn("save it as UTF-8", str(ctx.exception))
        bad.write_bytes("name: x\n".encode("utf-16"))
        with self.assertRaises(pack.PackError):
            pack.load(bad)

    def test_non_utf8_template_is_a_pack_error(self):
        sectors = self.tmp / "sectors"
        sectors.mkdir()
        (sectors / "corporate.yaml").write_bytes(b"defaults: {x: '\xe9'}\n")
        with self.assertRaises(pack.PackError) as ctx:
            pack.load(A, sectors_dir=sectors)
        self.assertIn("corporate.yaml", str(ctx.exception))
        self.assertIn("UTF-8", str(ctx.exception))

    def test_unreadable_file_is_a_pack_error(self):
        path = self.write(raw_a())
        with mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "Permission denied")):
            with self.assertRaises(pack.PackError) as ctx:
                pack.load(path)
        self.assertIn("could not be read", str(ctx.exception))

    def test_pack_version_true_is_invalid(self):
        raw = raw_a()
        raw["pack_version"] = True
        self.assertEqual([m.split(":")[0] for m in pack.validate(raw)], ["pack_version"])

    def test_ct_pack_check(self):
        out = ct.main(["pack", "check"])
        self.assertIn("Data analyst", out)
        self.assertIn("OK", out)
        raw = raw_a()
        raw["visa_notes"]["h1b_fit"] = "rare"
        out = ct.main(["pack", "check", str(self.write(raw))])
        self.assertIn("WARNING", out)
        self.assertIn("rarely sponsored", out)
        raw["occupations"][0]["soc"] = "nope"
        with self.assertRaises(SystemExit) as ctx:
            ct.main(["pack", "check", str(self.write(raw, "bad.yaml"))])
        self.assertIn("occupations[0].soc", str(ctx.exception))

    def test_paths_home_expands_user(self):
        with mock.patch.dict(os.environ, {"KIT_HOME": "~/kit test"}):
            self.assertEqual(paths.home(), (Path.home() / "kit test").resolve())

    def test_feed_kinds(self):
        self.assertEqual(pack.FEED_KINDS, ("amazon", "greenhouse", "lever", "workday", "ashby", "rss"))


if __name__ == "__main__":
    unittest.main()
