"""Two synthetic people run the same engine. Nothing one of them typed may show up in the other's pages or CLI
output: that is how we know no person is hard-coded in the kit."""
import os
import shutil
import subprocess
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ENGINE  # noqa: E402
from _persona import persona_home  # noqa: E402

import discover  # noqa: E402
import pack  # noqa: E402
import paths  # noqa: E402
import person  # noqa: E402
import repo  # noqa: E402
import sweep  # noqa: E402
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
    pk = pack.load(home / "pack.yaml")
    out |= {pk.name, *pk.titles_include, *pk.relevance_terms, *pk.socs, *pk.resume.keywords,
            *(c.name for c in pk.resume.custom_lints)}
    return {v for v in out if v}


def lca(employer, title, soc, level, **kw):
    r = {"CASE_STATUS": "Certified", "VISA_CLASS": "H-1B", "JOB_TITLE": title, "SOC_CODE": soc, "EMPLOYER_NAME": employer,
         "NAICS_CODE": "541511", "NEW_EMPLOYMENT": "1", "CHANGE_EMPLOYER": "0", "SECONDARY_ENTITY": "No",
         "H_1B_DEPENDENT": "No", "WORKSITE_CITY": "Springfield", "WORKSITE_STATE": "IL", "PW_WAGE_LEVEL": level,
         "WAGE_RATE_OF_PAY_FROM": "95000", "WAGE_UNIT_OF_PAY": "Year"}
    r.update(kw)
    return r


# Four filings that match persona A's pack and four that match persona B's.
ROWS = [lca(f"Alpha{n} Analytics Inc.", f"Data Analyst {n}", "15-2051.00", "III") for n in "wxyz"] + \
       [lca(f"Beta{n} University Hospital", f"Registered Nurse {n}", "29-1141.00", "II") for n in "wxyz"]
HITS = [(f"Data Analyst {n}", f"https://feed.example/a{n}", "Springfield, IL") for n in "wxyz"] + \
       [(f"Registered Nurse {n}", f"https://feed.example/b{n}", "Boston, MA") for n in "wxyz"]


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
        out = self.cli_outputs()
        a, b = self.vals["persona"], self.vals["persona_b"]
        self.assert_absent(out["persona_b"], a, b, "persona B's ct.py output")
        self.assert_absent(out["persona"], b, a, "persona A's ct.py output")

    def cli_outputs(self):
        """ct.py output per persona, from fresh temp homes that are removed when the test ends."""
        out = {}
        for n in ("persona", "persona_b"):
            home = persona_home(n)
            self.addCleanup(shutil.rmtree, home.parent, True)
            out[n] = cli_output(home)
        return out

    def test_lottery_weight_only_on_the_lottery_route(self):
        self.assertIn("Lottery weight", self.html["persona"])
        self.assertNotIn("Lottery weight", self.html["persona_b"])
        self.assertNotIn("lottery entries", self.html["persona_b"])

    def discover_text(self, name):
        pk = pack.load(self.homes[name] / "pack.yaml")
        route = person.load(self.homes[name] / "settings.yaml").route
        rows = [r for r in ROWS if discover.keep(r, pk)]
        res = discover.run(rows, pk, route, {}, min_filings=1)
        return "\n".join(str(e) for e in res.cap_subject + res.cap_exempt)

    def sweep_text(self, name):
        pk = pack.load(self.homes[name] / "pack.yaml")
        tmp = Path(tempfile.mkdtemp(prefix="kit sweep "))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        db = tmp / "t.db"
        repo.Repo(db).init()

        def connect():
            con = sqlite3.connect(db)
            con.row_factory = sqlite3.Row
            return con
        return sweep.sweep({"sources": [{"employer": "Feed Co", "kind": "fake"}]}, pk, dry_run=True,
                           fetchers={"fake": lambda src: iter(HITS)}, connect=connect)

    def test_discover_and_sweep_show_only_their_own_field(self):
        out = {n: self.discover_text(n) + "\n" + self.sweep_text(n) for n in ("persona", "persona_b")}
        for text, mine, theirs in ((out["persona"], ("Alpha", "Data Analyst"), ("Beta", "Registered Nurse")),
                                   (out["persona_b"], ("Beta", "Registered Nurse"), ("Alpha", "Data Analyst"))):
            for m in mine:
                self.assertIn(m, text)
            for t in theirs:
                self.assertNotIn(t, text)
        a, b = self.vals["persona"], self.vals["persona_b"]
        self.assert_absent(out["persona_b"], a, b, "persona B's discover and sweep output")
        self.assert_absent(out["persona"], b, a, "persona A's discover and sweep output")

    def test_temp_dirs_are_removed(self):
        def ours():
            return {p.name for pat in ("kit persona *", "kit sweep *") for p in Path(tempfile.gettempdir()).glob(pat)}
        before = ours()
        self.cli_outputs()
        self.sweep_text("persona")
        self.assertGreater(len(ours() - before), 0)   # the helpers do make temp dirs
        self.doCleanups()
        self.assertEqual(ours() - before, set(), "temp dirs left behind")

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
