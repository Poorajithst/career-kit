"""Two synthetic people run the same engine. Nothing one of them typed may show up in the other's pages or CLI
output: that is how we know no person is hard-coded in the kit."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ENGINE  # noqa: E402
from _persona import persona_home  # noqa: E402

import paths  # noqa: E402
import person  # noqa: E402
import repo  # noqa: E402
import yaml  # noqa: E402
from web import create_app  # noqa: E402
from web.pages import MORE_PAGES, NAV  # noqa: E402

BASE = "http://127.0.0.1:5057"


def values(home: Path) -> set[str]:
    """Every value this person brought: settings, profile and resume source."""
    p = person.load(home / "settings.yaml")
    prof = yaml.safe_load((home / "profile.yaml").read_text(encoding="utf-8"))
    out = {p.owner, p.goal, p.default_soc, *p.tracks.values(), *(m.label for m in p.milestones),
           prof["firstName"], prof["lastName"], prof["email"], prof["phone"], prof["linkedin"], prof["portfolio"]}
    out |= {e["company"] for e in prof["workExperience"]} | {e["school"] for e in prof["education"]}
    return {v for v in out if v}


def render_all(home: Path) -> str:
    """Every page in the menu and the All pages list, plus a posting and an employer, as one string."""
    with mock.patch.dict(os.environ, {"KIT_HOME": str(home)}):
        r = repo.Repo(paths.db())
        r.init()
        r.sync_tracks(person.load().tracks)
        emp = r.create("employers", {"name": "Neutral Co", "track": 1, "verdict": "SPONSORS"})
        post = r.create("postings", {"employer_id": emp["id"], "title": "Open role", "location": "Seattle, Washington, USA",
                                     "fit": 4})
        app = create_app(testing=True)
        client = app.test_client()
        slugs = [s for _, group in NAV for s, _ in group] + [s for s, _, _ in MORE_PAGES]
        with app.test_request_context():
            from flask import url_for
            urls = [url_for(f"ui.{s}") for s in slugs]
        urls += [f"/postings/{post['id']}", f"/employers/{emp['id']}"]
        pages = []
        for url in urls:
            resp = client.get(url, base_url=BASE)
            if resp.status_code != 200:
                raise AssertionError(f"{url} -> {resp.status_code}")
            pages.append(resp.get_data(as_text=True))
        return "\n".join(pages)


def cli_output(home: Path) -> str:
    env = {**os.environ, "KIT_HOME": str(home)}
    env.pop("CT_DB", None)
    out = []
    for args in (["init"], ["due"], ["report"]):
        done = subprocess.run([sys.executable, str(ENGINE / "ct.py"), *args], env=env, capture_output=True, text=True)
        if done.returncode != 0:
            raise AssertionError(f"ct.py {' '.join(args)}: {done.stderr}")
        out.append(done.stdout)
    out += [(home / n).read_text(encoding="utf-8") for n in ("dashboard.md", "dashboard.html") if (home / n).exists()]
    return "\n".join(out)


class TwoPersonasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.homes = {name: persona_home(name) for name in ("persona", "persona_b")}
        cls.html = {name: render_all(home) for name, home in cls.homes.items()}
        cls.vals = {name: values(home) for name, home in cls.homes.items()}

    @classmethod
    def tearDownClass(cls):
        for home in cls.homes.values():
            shutil.rmtree(home.parent, ignore_errors=True)

    def assert_absent(self, text: str, theirs: set[str], mine: set[str], where: str):
        for v in sorted(theirs - mine):
            self.assertNotIn(v, text, f"{where}: shows another person's value {v!r}")

    def test_pages_show_only_their_own_person(self):
        a, b = self.vals["persona"], self.vals["persona_b"]
        self.assert_absent(self.html["persona_b"], a, b, "persona B's pages")
        self.assert_absent(self.html["persona"], b, a, "persona A's pages")
        self.assertIn("Jordan Example", self.html["persona"])
        self.assertIn("Riley Sample", self.html["persona_b"])

    def test_cli_shows_only_their_own_person(self):
        out = {n: cli_output(persona_home(n)) for n in ("persona", "persona_b")}
        a, b = self.vals["persona"], self.vals["persona_b"]
        self.assert_absent(out["persona_b"], a, b, "persona B's ct.py output")
        self.assert_absent(out["persona"], b, a, "persona A's ct.py output")

    def test_lottery_weight_only_on_the_lottery_route(self):
        self.assertIn("Lottery weight", self.html["persona"])
        self.assertNotIn("Lottery weight", self.html["persona_b"])
        self.assertNotIn("lottery entries", self.html["persona_b"])

    def test_empty_home_asks_for_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"KIT_HOME": tmp}):
                repo.Repo(paths.db()).init()
                client = create_app(testing=True).test_client()
            resp = client.get("/", base_url=BASE)
            self.assertNotEqual(resp.status_code, 500)
            html = resp.get_data(as_text=True)
            self.assertIn("settings.yaml", html)
            self.assertIn("/setup", html)


if __name__ == "__main__":
    unittest.main()
