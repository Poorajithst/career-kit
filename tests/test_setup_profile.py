"""setup_write.py: the profile sections contact, links and forms."""
import contextlib
import io
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ROOT  # noqa: E402,F401
from _setup import answers_copy, fixture_answers, fresh_home, use_home  # noqa: E402

import autofill  # noqa: E402
import repo  # noqa: E402
import setup_write  # noqa: E402
from web import create_app  # noqa: E402

SECTIONS = ("--section", "contact", "--section", "links", "--section", "forms")


def run(*argv) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = setup_write.main([str(a) for a in argv])
    return code, out.getvalue()


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


class SetupProfileTest(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        use_home(self, self.home)
        self.profile = self.home / "profile.yaml"

    def full_run(self, **overrides):
        answers = answers_copy("corporate", self.home, **overrides)
        code, out = run(answers, *SECTIONS)
        self.assertEqual(code, 0, out)
        return answers

    def test_contact_links_forms(self):
        self.full_run()
        data = load(self.profile)
        autofill.validate_profile(data)
        self.assertEqual(data["firstName"], "Jordan")
        self.assertEqual(data["linkedin"], "https://linkedin.example.org/in/jordan-example")
        self.assertIs(data["standard"]["sponsorshipNeeded"], True)
        self.assertIs(data["approved"], False)
        self.assertEqual(data["version"], 1)
        self.assertNotIn("scholar", data)
        if os.name == "posix":
            self.assertEqual(self.profile.stat().st_mode & 0o777, 0o600)
        self.assertEqual(load(self.home / "settings.yaml")["outbound"], "ask")

    def test_links_before_contact_refused(self):
        answers = answers_copy("corporate", self.home)
        code, out = run(answers, "--section", "links")
        self.assertEqual(code, 1)
        self.assertIn("links: write the contact section first", out)
        code, out = run(answers, "--section", "forms")
        self.assertEqual(code, 1)
        self.assertIn("forms: write the contact section first", out)
        self.assertFalse(self.profile.exists())

    def test_null_link_removes_key_other_keys_kept(self):
        answers = self.full_run()
        before = load(self.profile)
        self.assertIn("github", before)
        data = yaml.safe_load(answers.read_text(encoding="utf-8"))
        data["links"]["github"] = None
        answers.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        code, out = run(answers, "--section", "links")
        self.assertEqual(code, 0, out)
        after = load(self.profile)
        self.assertNotIn("github", after)
        self.assertEqual({k: v for k, v in before.items() if k != "github"}, after)

    def test_bad_values_named(self):
        base = fixture_answers("corporate")
        links = {**base["links"], "portfolio": "ftp://x"}
        forms = {**base["forms"], "standard": {"visaType": "Tourist"},
                 "custom": [{"match": "What is your gender?", "answer": "x"}], "outbound": "always"}
        answers = answers_copy("corporate", self.home, links=links, forms=forms)
        code, out = run(answers, *SECTIONS)
        self.assertEqual(code, 1)
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 4, out)
        for prefix in ("links.portfolio:", "forms.standard", "forms.custom", "forms.outbound:"):
            self.assertEqual(len([ln for ln in lines if ln.startswith(prefix)]), 1, (prefix, out))
        self.assertFalse(self.profile.exists())
        self.assertFalse((self.home / "settings.yaml").exists())

    def test_contact_rerun_keeps_other_keys(self):
        answers = self.full_run()
        data = yaml.safe_load(answers.read_text(encoding="utf-8"))
        data["contact"]["city"] = "Chicago"
        answers.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        code, out = run(answers, "--section", "contact")
        self.assertEqual(code, 0, out)
        after = load(self.profile)
        self.assertEqual(after["city"], "Chicago")
        self.assertIn("linkedin", after)
        self.assertIn("standard", after)

    def test_forms_approved_and_outbound(self):
        base = fixture_answers("corporate")
        self.full_run(forms={**base["forms"], "approved": True, "outbound": "resume_only"})
        self.assertIs(load(self.profile)["approved"], True)
        self.assertEqual(load(self.home / "settings.yaml")["outbound"], "resume_only")

    def test_forms_rerun_without_outbound_keeps_the_choice(self):
        base = fixture_answers("corporate")
        answers = self.full_run(forms={**base["forms"], "outbound": "resume_only"})
        data = load(answers)
        data["forms"].pop("outbound")
        data["forms"]["approved"] = True
        answers.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        code, out = run(answers, "--section", "forms")
        self.assertEqual(code, 0, out)
        self.assertEqual(load(self.home / "settings.yaml")["outbound"], "resume_only")

    def test_new_link_keys_valid_and_shown(self):
        links = {"scholar": "https://scholar.example.com/jordan", "orcid": "https://orcid.example.org/0000-0000",
                 "licenseLookup": "https://licenses.example.org/jordan"}
        self.full_run(links={**fixture_answers("corporate")["links"], **links})
        data = load(self.profile)
        autofill.validate_profile(data)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        r = repo.Repo(d / "t.db", sent_dir=d / "sent")
        app = create_app(db_path=r.db_path, testing=True, port=5057, sent_dir=d / "sent", out_dir=d / "out",
                         profile_path=self.profile)
        body = app.test_client().get("/", base_url="http://127.0.0.1:5057").get_data(as_text=True)
        panel = re.search(r'<div id="links-panel".*?</div>', body, re.S).group(0)
        for label in ("Google Scholar", "ORCID", "License lookup"):
            self.assertIn(f'aria-label="Copy {label}"', panel)


if __name__ == "__main__":
    unittest.main()
