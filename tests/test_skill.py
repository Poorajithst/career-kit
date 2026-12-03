"""The kit's own career skill (.claude/skills/career/): links resolve, it names only real commands and engine files,
it holds no person, field value or shell-only step, it states the fixed rules, and the playbook renders it."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401

import yaml  # noqa: E402

import ct  # noqa: E402
import paths  # noqa: E402
import playbook_page  # noqa: E402
import repo  # noqa: E402
from _docs import commands_in, ct_commands, engine_paths_in, shape_problems  # noqa: E402
from web import create_app  # noqa: E402

SKILL = paths.skill_dir()
REFERENCES = ("jd-intake", "truth-gate", "job-sweep", "communications", "campaign", "reviewer", "cover-letter",
              "interview-prep", "offer-compare", "profile-audit")
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
MD_LINK = re.compile(r"\]\(([^)\s#]+\.md)(?:#[^)]*)?\)")
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def skill_files():
    return [SKILL / "SKILL.md"] + [SKILL / "references" / f"{n}.md" for n in REFERENCES]


def read(path):
    return path.read_text(encoding="utf-8")


class DocsHelpersTest(unittest.TestCase):
    """The checker itself, so an empty result below means a clean page, not a blind checker."""

    def test_commands_in(self):
        text = "Run `python3 engine/ct.py pack show`, then ct.py ls stories and ct.py data check; ct.py packet 36 show."
        self.assertEqual(commands_in(text), {"pack show", "ls", "data check", "packet"})
        self.assertIn("pack check", ct_commands())
        self.assertIn("resume-text", ct_commands())
        self.assertNotIn("pack", ct_commands())

    def test_engine_paths_in(self):
        self.assertEqual(engine_paths_in("run `python3 engine/build/build.py --variant x` and engine/sweep.py."),
                         {"engine/build/build.py", "engine/sweep.py"})

    def test_shape_problems_catches_each_kind(self):
        bad = ("see /home/someone/x\nSOC 15-2051\npays $90k\nin 2027\nmail a@corp.test\n"
               "`grep -n x f`\n```\ncat file | wc\n```\n")
        kinds = " ".join(shape_problems(bad))
        for kind in ("absolute path", "SOC-like code", "dollar figure", "four-digit year", "email address",
                     "(grep)", "(cat)", "(pipe)"):
            self.assertIn(kind, kinds)

    def test_shape_problems_exempts_tables_and_prose(self):
        ok = "| Step | Command |\n|---|---|\n| check | `python3 engine/ct.py lint <file>` |\nwrite to x@example.com\n"
        self.assertEqual(shape_problems(ok), [])


class SkillTest(unittest.TestCase):
    def test_frontmatter_and_links(self):
        text = read(SKILL / "SKILL.md")
        m = FRONTMATTER.match(text)
        self.assertIsNotNone(m, "SKILL.md needs YAML frontmatter")
        meta = yaml.safe_load(m.group(1))
        self.assertEqual(meta["name"], "career")
        self.assertTrue(str(meta.get("description") or "").strip())
        linked = set(MD_LINK.findall(text))
        for name in REFERENCES:
            self.assertIn(f"references/{name}.md", linked, f"SKILL.md does not link {name}.md")
        for path in skill_files():
            for target in MD_LINK.findall(read(path)):
                self.assertTrue((path.parent / target).is_file(), f"{path.name}: broken link {target}")
        for _anchor, _label, path in playbook_page.SECTIONS:
            self.assertTrue(path.is_file(), f"playbook section missing: {path}")

    def test_commands_and_paths_exist(self):
        known = ct_commands()
        for path in skill_files():
            text = read(path)
            self.assertLessEqual(commands_in(text), known, f"{path.name} names a command ct.py lacks")
            for p in engine_paths_in(text):
                self.assertTrue((paths.ROOT / p).exists(), f"{path.name}: {p} does not exist")

    def test_shape(self):
        for path in skill_files():
            self.assertEqual(shape_problems(read(path)), [], path.name)

    def test_fixed_rules_present(self):
        text = read(SKILL / "SKILL.md")
        for phrase in ("claims row", "passwords", "CAPTCHA", "Submit", "H-1B filings", "no sponsorship",
                       "human pace", "hash", "Easy Apply"):
            self.assertIn(phrase, text)

    def test_jd_intake_flags_acwia_wages_for_cap_subject_postings(self):
        text = " ".join(read(SKILL / "references" / "jd-intake.md").split())
        self.assertIn("If `pack show` says ACWIA", text)
        self.assertIn("upper bound of the required level", text)
        self.assertNotIn("lower bound", text)

    def test_pack_show(self):
        out = ct.main(["pack", "show", str(FIXTURES / "persona_b" / "me" / "pack.yaml")])
        for section in ("Vocabulary", "Credentials", "Sites", "Visa notes", "Packet documents", "Wage source"):
            self.assertIn(section, out)
        self.assertIn("RN license", out)
        self.assertIn("possible", out)

    def test_pack_show_missing_or_bad_pack_exits(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit) as ctx:
                ct.main(["pack", "show", str(Path(tmp) / "pack.yaml")])
            self.assertIn("/setup pack", str(ctx.exception))
            bad = Path(tmp) / "bad.yaml"
            bad.write_text("pack_version: 1\nname: x\n", encoding="utf-8")
            with self.assertRaises(SystemExit) as ctx:
                ct.main(["pack", "show", str(bad)])
            self.assertIn("problems", str(ctx.exception))

    def test_playbook_renders_kit_skill(self):
        from web import playbook

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            db = tmp / "t.db"
            repo.Repo(db).init()
            app = create_app(db_path=db, testing=True, out_dir=tmp / "out")
            self.assertEqual(app.config["PLAYBOOK_DIR"], paths.skill_dir())
            client = app.test_client()
            urls = ["/playbook", "/playbook/comms"] + [f"/playbook/{n}" for n in REFERENCES if n != "communications"]
            for url in urls:
                resp = client.get(url, base_url="http://127.0.0.1:5057")
                self.assertEqual(resp.status_code, 200, url)
                body = resp.get_data(as_text=True)
                self.assertNotIn(playbook.NOT_INSTALLED, body, url)
                self.assertNotIn("not installed yet", body, url)
        for _anchor, _label, path in playbook_page.SECTIONS:
            self.assertIn("<h1>", playbook_page.md_to_html(path), path.name)


if __name__ == "__main__":
    unittest.main()
