"""setup_write.py: the answers file, staging, and the `about` section (master.yaml, claims, settings owner)."""
import contextlib
import copy
import io
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ROOT  # noqa: E402,F401
from _setup import answers_copy, fixture_answers, fresh_home, use_home  # noqa: E402

import repo  # noqa: E402
import setup_write  # noqa: E402
from kitsetup import about, commit  # noqa: E402

BULLET_1 = "Acme Analytics · Data Analyst · Jun 2027 – Present · bullet 1"


def run(*argv) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = setup_write.main([str(a) for a in argv])
    return code, out.getvalue()


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def claims(home: Path) -> list[dict]:
    return repo.Repo(home / "tracker.db", sent_dir=home / "sent").list("claims")


class SetupAboutTest(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        use_home(self, self.home)
        self.about = fixture_answers("corporate")["about"]

    def test_about_writes_master_and_claims(self):
        answers = answers_copy("corporate", self.home)
        code, out = run(answers, "--section", "about")
        self.assertEqual(code, 0, out)
        master = load(self.home / "content" / "master.yaml")
        expected = copy.deepcopy(self.about["content"])
        expected["meta"]["file_stem"] = "Jordan_Example_Resume"
        self.assertEqual(master, expected)

        rows = claims(self.home)
        names = [r["claim"] for r in rows]
        self.assertEqual(len(rows), 9, names)
        self.assertEqual(len(set(names)), len(names))
        self.assertIn("Acme Analytics · Data Analyst · Jun 2027 – Present", names)
        self.assertIn("summary", names)
        self.assertIn("skills · Tools", names)
        self.assertIn("education · Example State University · M.S. Data Science", names)
        values = {r["value"] for r in rows}
        bullets = self.about["content"]["experience"][0]["positions"][0]["groups"][0]["bullets"]
        for b in bullets:
            self.assertIn(b["text"], values)
        by_name = {r["claim"]: r for r in rows}
        self.assertEqual(by_name[BULLET_1]["value"], bullets[0]["text"])
        self.assertEqual(by_name[BULLET_1]["source"], "resume file Jordan_Example_Resume.pdf")
        self.assertEqual(by_name[BULLET_1]["source_date"], "2030-12-10")
        self.assertEqual(by_name[BULLET_1]["status"], "candidate_stated")
        self.assertEqual(by_name[BULLET_1]["used_in"], "master.yaml")
        self.assertEqual(by_name["Acme Analytics · Data Analyst · Jun 2027 – Present"]["value"],
                         "Data Analyst, Acme Analytics, Jun 2027 – Present")
        self.assertEqual(by_name["Conference talk"]["status"], "pending")
        self.assertEqual(by_name["Conference talk"]["source"], "setup interview")
        self.assertEqual(by_name["Volunteer data tutor"]["status"], "candidate_stated")
        self.assertEqual(load(self.home / "settings.yaml"), {"owner": "Jordan Example"})

    def test_rerun_no_duplicates_keeps_verified(self):
        answers = answers_copy("corporate", self.home)
        self.assertEqual(run(answers, "--section", "about")[0], 0)
        count = len(claims(self.home))
        code, out = run(answers, "--section", "about")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(claims(self.home)), count)
        backups = self.home / "setup" / "backups"
        self.assertEqual(list(backups.glob("*")) if backups.exists() else [], [])

        r = repo.Repo(self.home / "tracker.db", sent_dir=self.home / "sent")
        row = r.list("claims", {"claim": BULLET_1})[0]
        r.update("claims", row["id"], {"status": "verified", "verifier": "a reviewer"})

        data = load(answers)
        data["about"]["content"]["experience"][0]["positions"][0]["groups"][0]["bullets"][0]["text"] = \
            "Built a daily operations dashboard used by 45 managers."
        answers.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        code, out = run(answers, "--section", "about")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(claims(self.home)), count)
        kept = r.list("claims", {"claim": BULLET_1})[0]
        self.assertEqual(kept["status"], "verified")
        self.assertEqual(kept["value"], row["value"])
        self.assertIn("kept 1 (verified or retired)", out)
        self.assertEqual(len(list(backups.glob("master.yaml-*"))), 1, list(backups.iterdir()))
        self.assertEqual(len(list(backups.iterdir())), 1)

    def test_rerun_keeps_retired_claims(self):
        answers = answers_copy("corporate", self.home)
        self.assertEqual(run(answers, "--section", "about")[0], 0)
        r = repo.Repo(self.home / "tracker.db", sent_dir=self.home / "sent")
        row = r.list("claims", {"claim": BULLET_1})[0]
        r.update("claims", row["id"], {"status": "retired"})
        data = load(answers)
        data["about"]["content"]["experience"][0]["positions"][0]["groups"][0]["bullets"][0]["text"] = \
            "Built a weekly operations dashboard."
        answers.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        code, out = run(answers, "--section", "about", "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("keep 1 (verified or retired)", out)
        code, out = run(answers, "--section", "about")
        self.assertEqual(code, 0, out)
        kept = r.list("claims", {"claim": BULLET_1})[0]
        self.assertEqual((kept["status"], kept["value"]), ("retired", row["value"]))
        self.assertIn("kept 1 (verified or retired)", out)

    def test_existing_file_not_utf8_is_a_problem_not_a_traceback(self):
        answers = answers_copy("corporate", self.home)
        master = self.home / "content" / "master.yaml"
        master.parent.mkdir(parents=True)
        master.write_bytes(b"summary: caf\xe9\n")
        for extra in (("--dry-run",), ()):
            code, out = run(answers, "--section", "about", *extra)
            self.assertEqual(code, 1, out)
            self.assertIn("content/master.yaml", out)
            self.assertNotIn("Traceback", out)
        self.assertFalse((self.home / "tracker.db").exists())
        self.assertEqual(master.read_bytes(), b"summary: caf\xe9\n")

    def test_yaml_special_text_round_trips(self):
        section = copy.deepcopy(self.about)
        section["owner"] = "José Núñez"
        content = section["content"]
        del content["meta"]
        content["summary"] = "null"
        bullets = content["experience"][0]["positions"][0]["groups"][0]["bullets"]
        bullets[0] = {"lead": "Lead: Data", "text": "- yes: #1 no"}
        bullets[1] = {"lead": "no", "text": "yes"}
        answers = answers_copy("corporate", self.home, about=section)
        code, out = run(answers, "--section", "about")
        self.assertEqual(code, 0, out)
        master = load(self.home / "content" / "master.yaml")
        self.assertEqual(master, {"meta": {"file_stem": "José_Núñez_Resume"}, **content})
        self.assertEqual(master["summary"], "null")
        self.assertEqual(load(self.home / "settings.yaml"), {"owner": "José Núñez"})
        self.assertEqual(about.file_stem("José Núñez"), "José_Núñez_Resume")
        self.assertIn("- yes: #1 no", {r["value"] for r in claims(self.home)})

    def test_answers_file_stem_is_kept(self):
        section = copy.deepcopy(self.about)
        section["content"]["meta"]["file_stem"] = "JExample_CV"
        answers = answers_copy("corporate", self.home, about=section)
        self.assertEqual(run(answers, "--section", "about")[0], 0)
        self.assertEqual(load(self.home / "content" / "master.yaml")["meta"]["file_stem"], "JExample_CV")

    def test_broken_answers_write_nothing(self):
        section = copy.deepcopy(self.about)
        section["stated_on"] = "next May"
        section["content"] = ["not", "a", "mapping"]
        section["facts"][0]["status"] = "verified"
        answers = answers_copy("corporate", self.home, about=section, extras={"x": 1})
        code, out = run(answers, "--section", "about")
        self.assertEqual(code, 1, out)
        for path in ("about.stated_on:", "about.content:", "about.facts[0].status:", "extras:"):
            self.assertIn(path, out)
        self.assertFalse(self.home.exists(), list(self.home.rglob("*")) if self.home.exists() else None)

    def test_yaml_error_and_list(self):
        self.home.parent.mkdir(parents=True, exist_ok=True)
        broken = self.home.parent / "broken answers.yaml"
        broken.write_text("[1, 2", encoding="utf-8")
        code, out = run(broken, "--section", "about")
        self.assertEqual(code, 1, out)
        self.assertIn(str(broken), out)
        listed = self.home.parent / "list.yaml"
        listed.write_text("- a\n", encoding="utf-8")
        code, out = run(listed, "--section", "about")
        self.assertEqual(code, 1, out)
        self.assertIn("expected a mapping", out)
        self.assertFalse(self.home.exists())

    def test_unknown_or_unwritable_section_is_a_problem(self):
        answers = answers_copy("corporate", self.home)
        code, out = run(answers, "--section", "nonsense")
        self.assertEqual(code, 1, out)
        self.assertIn("nonsense", out)
        self.assertFalse(self.home.exists())

    def test_over_long_text_is_a_problem(self):
        section = copy.deepcopy(self.about)
        section["content"]["experience"][0]["positions"][0]["groups"][0]["bullets"][0]["text"] = \
            "x" * (repo.MAX_TEXT + 1)
        section["facts"][1]["claim"] = "c" * (repo.MAX_TEXT + 1)
        answers = answers_copy("corporate", self.home, about=section)
        code, out = run(answers, "--section", "about")
        self.assertEqual(code, 1, out)
        self.assertIn("about.content.experience[0].positions[0].groups[0].bullets[0].text: text longer than", out)
        self.assertIn("about.facts[1]: claim claim longer than", out)
        self.assertFalse(self.home.exists())

    def test_tracker_failure_on_a_new_home_writes_nothing(self):
        answers = answers_copy("corporate", self.home)
        real, calls = commit._insert, []

        def flaky(con, row):
            calls.append(row["claim"])
            if len(calls) > 3:
                raise sqlite3.OperationalError("disk I/O error (injected)")
            real(con, row)

        with mock.patch.object(commit, "_insert", flaky):
            code, out = run(answers, "--section", "about")
        self.assertEqual(code, 1, out)
        self.assertEqual(len(calls), 4)
        self.assertIn("disk I/O error (injected)", out)
        self.assertNotIn("Traceback", out)
        self.assertFalse(self.home.exists(), list(self.home.rglob("*")) if self.home.exists() else None)

    def test_tracker_failure_keeps_everything_as_it_was(self):
        answers = answers_copy("corporate", self.home)
        self.assertEqual(run(answers, "--section", "about")[0], 0)
        master = (self.home / "content" / "master.yaml").read_text(encoding="utf-8")
        before = claims(self.home)
        data = load(answers)
        data["about"]["content"]["experience"][0]["positions"][0]["groups"][0]["bullets"][1]["text"] = "Changed."
        data["about"]["facts"].append({"claim": "New fact", "value": "Something new", "status": "pending"})
        answers.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with mock.patch.object(commit, "_update", side_effect=sqlite3.OperationalError("database is locked")):
            code, out = run(answers, "--section", "about")
        self.assertEqual(code, 1, out)
        self.assertIn("database is locked", out)
        self.assertEqual(claims(self.home), before)  # the new fact's insert was rolled back too
        self.assertEqual((self.home / "content" / "master.yaml").read_text(encoding="utf-8"), master)
        self.assertFalse((self.home / "setup").exists())

    def test_dry_run_writes_nothing(self):
        answers = answers_copy("corporate", self.home)
        code, out = run(answers, "--section", "about", "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("would write content/master.yaml", out)
        self.assertIn("would add 9 claims", out)
        self.assertFalse(self.home.exists())


if __name__ == "__main__":
    unittest.main()
