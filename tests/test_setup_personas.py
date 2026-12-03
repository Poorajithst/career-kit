"""Four synthetic personas (one per sector) through the setup writer end to end: their first resume against
their pack, no leak between personas, and a real PDF build where Chrome and poppler exist."""
import contextlib
import html
import io
import itertools
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ROOT  # noqa: E402,F401
from _setup import FIXTURES, answers_copy, fixture_answers, fresh_home, use_home  # noqa: E402

import autofill  # noqa: E402
import deps  # noqa: E402
import mira  # noqa: E402
import pack  # noqa: E402
import person  # noqa: E402
import repo  # noqa: E402
import resume_text  # noqa: E402
import setup_write  # noqa: E402
from build import build  # noqa: E402
from kitsetup import status  # noqa: E402

SECTORS = ("corporate", "healthcare", "academia", "research")
ROUTES = {"corporate": "cap_subject", "healthcare": "cap_exempt", "academia": "both", "research": "both"}
SYNTHETIC_FIRST_LINE = "# Synthetic persona for tests. Not a real person."


def run(*argv) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = setup_write.main([str(a) for a in argv])
    return code, out.getvalue()


def answers_for(sector: str, home: Path) -> Path:
    """The persona's answers, with the forms approved (the corporate fixture leaves them unapproved)."""
    forms = {**fixture_answers(sector)["forms"], "approved": True}
    return answers_copy(sector, home, forms=forms)


def set_up(tc, sector: str) -> Path:
    """A fresh KIT_HOME with `sector`'s persona fully set up; returns the home."""
    home = fresh_home()
    use_home(tc, home)
    code, out = run(answers_for(sector, home))
    tc.assertEqual(code, 0, f"{sector}: {out}")
    return home


def plain(markup: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", markup))


def texts(node) -> list[str]:
    """Every `text` value of a mapping/list tree (the bullets, research and teaching lines of a master)."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "text" and isinstance(value, str):
                found.append(value)
            else:
                found += texts(value)
    elif isinstance(node, list):
        for item in node:
            found += texts(item)
    return found


def bullets(content: dict) -> list[str]:
    """The experience bullets of a master."""
    return [b["text"] for e in content.get("experience") or [] for pos in e["positions"]
            for g in pos["groups"] for b in g["bullets"]]


def expected_claim_texts(content: dict) -> list[str]:
    """Every resume string that must reach a claim: bullets, summary, skill details, degrees and schools, and
    every item (a string, or each value of a mapping) of any other list section (research, publications, ...)."""
    found = bullets(content)
    if content.get("summary"):
        found.append(content["summary"])
    found += [sk["detail"] for sk in content.get("skills") or []]
    for edu in content.get("education") or []:
        found += [edu["degree"], edu["school"]]
    for key, value in content.items():
        if key in ("meta", "header", "summary", "skills", "experience", "education") or not isinstance(value, list):
            continue
        for item in value:
            found += [item] if isinstance(item, str) else [str(v) for v in item.values()]
    return found


def needles(sector: str) -> list[str]:
    """What identifies a persona: owner, email, employers and schools."""
    a = fixture_answers(sector)
    content = a["about"]["content"]
    found = [a["about"]["owner"], a["contact"]["email"]]
    found += [e["employer"] for e in content.get("experience") or []]
    found += [e["school"] for e in content.get("education") or []]
    return found


class FixtureFilesTest(unittest.TestCase):
    def test_every_fixture_file_is_marked_synthetic(self):
        for sector in SECTORS:
            for name in ("answers.yaml", "pack.yaml", "resume.txt"):
                with self.subTest(sector=sector, file=name):
                    first = (FIXTURES / sector / name).read_text(encoding="utf-8").splitlines()[0]
                    self.assertEqual(first, SYNTHETIC_FIRST_LINE)

    def test_resume_text_reads_each_resume_and_holds_every_bullet(self):
        for sector in SECTORS:
            with self.subTest(sector=sector):
                path = FIXTURES / sector / "resume.txt"
                got = resume_text.text_of(path)
                self.assertEqual(got, path.read_text(encoding="utf-8", errors="replace"))
                flat = " ".join(got.split())
                bullets = texts(fixture_answers(sector)["about"]["content"])
                self.assertTrue(bullets)
                for bullet in bullets:
                    self.assertIn(bullet, flat)


class PersonaSetupTest(unittest.TestCase):
    def test_dry_run_each(self):
        for sector in SECTORS:
            with self.subTest(sector=sector):
                home = fresh_home()
                use_home(self, home)
                code, out = run(answers_copy(sector, home), "--dry-run")
                self.assertEqual(code, 0, out)
                self.assertFalse(home.exists())

    def test_full_setup_each(self):
        for sector in SECTORS:
            with self.subTest(sector=sector):
                home = fresh_home()
                use_home(self, home)
                answers = fixture_answers(sector)
                code, out = run(answers_for(sector, home))
                self.assertEqual(code, 0, out)

                if answers["mira"]["install"]:  # an installing persona is done only once Mira has connected
                    self.assertEqual({r.section: r for r in status.status(home)}["mira"].state, "missing")
                    (home / ".autofill_token").write_text("t" * 40, encoding="utf-8")
                    repo.Repo(home / "tracker.db").record_extension_connected(mira.token_fingerprint("t" * 40))
                rows = status.status(home)
                bad = {r.section for r in rows if r.state not in ("done", "optional")}
                self.assertEqual(bad, {"data"}, [(r.section, r.state, r.detail) for r in rows])

                self.assertEqual(person.load().route, ROUTES[sector])
                self.assertEqual(person.load().owner, answers["about"]["owner"])
                self.assertEqual(pack.load().sector, sector)
                self.assertEqual(answers["targets"]["sector"], sector)

                profile = yaml.safe_load((home / "profile.yaml").read_text(encoding="utf-8"))
                autofill.validate_profile(profile)
                self.assertTrue(profile["approved"])

                values = {r["value"] for r in repo.Repo(home / "tracker.db", sent_dir=home / "sent").list("claims")}
                expected = expected_claim_texts(answers["about"]["content"])
                self.assertTrue(expected)
                for text in expected:
                    self.assertTrue(any(text in v for v in values), f"no claim holds: {text}")
                if sector != "academia":
                    self.assertTrue(bullets(answers["about"]["content"]))
                else:
                    self.assertGreaterEqual(len(expected), 8)  # CV lines, not bullets, carry this persona

    def test_first_resume_passes_pack_checks(self):
        for sector in SECTORS:
            with self.subTest(sector=sector):
                home = set_up(self, sector)
                data = yaml.safe_load((home / "content" / "master.yaml").read_text(encoding="utf-8"))
                rules = pack.load().resume
                build.sections(data, rules)
                text = plain(build.render_html(data, rules))
                report = build.evaluate(text, 1, data, rules)
                self.assertTrue(report.ok, report.lines())

    def test_no_persona_leaks(self):
        homes = {sector: set_up(self, sector) for sector in SECTORS}
        for x in SECTORS:  # positive control: the search does find a persona's own details
            blob = b"".join(p.read_bytes() for p in homes[x].rglob("*") if p.is_file())
            for needle in needles(x)[:2]:
                self.assertIn(needle.encode("utf-8"), blob, f"{x}: {needle}")
        for x, y in itertools.permutations(SECTORS, 2):
            files = [p for p in homes[y].rglob("*") if p.is_file()]
            self.assertTrue(files)
            for needle in needles(x):
                for path in files:
                    with self.subTest(owner=x, other=y, needle=needle, file=path.name):
                        self.assertNotIn(needle.encode("utf-8"), path.read_bytes())


@unittest.skipUnless(deps.find_chrome() and shutil.which("pdfinfo"), "Chrome and poppler needed")
class RealBuildTest(unittest.TestCase):
    def test_real_build_each(self):
        for sector in SECTORS:
            with self.subTest(sector=sector):
                home = set_up(self, sector)
                r = subprocess.run([sys.executable, str(ROOT / "engine" / "build" / "build.py"), "--no-docx"],
                                   env={**os.environ, "KIT_HOME": str(home)}, capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                pdfs = list((home / "out" / "pdf").glob("*.pdf"))
                self.assertEqual(len(pdfs), 1)
                info = subprocess.run(["pdfinfo", str(pdfs[0])], capture_output=True, text=True).stdout
                pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
                cap = pack.load(home / "pack.yaml").resume.max_pages
                self.assertGreaterEqual(pages, 1)
                if cap is not None:
                    self.assertLessEqual(pages, cap)


if __name__ == "__main__":
    unittest.main()
