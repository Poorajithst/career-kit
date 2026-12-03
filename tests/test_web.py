#!/usr/bin/env python3
"""Tests for repo.py, the web app's guards and the JSON API. Every test uses a temporary database.

Run from career/:  python3 -m unittest discover -s tracker -p 'test_*.py'
"""
import hashlib
import os
import pathlib
import re
import sqlite3
import stat
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from _persona import init_repo  # noqa: E402

import repo  # noqa: E402
from web import create_app  # noqa: E402
from web import security  # noqa: E402

PORT = 5057
BASE = f"http://127.0.0.1:{PORT}"


class TempDB(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.repo = repo.Repo(self.dir / "t.db", sent_dir=self.dir / "sent")
        init_repo(self.repo)

    def tearDown(self):
        self.tmp.cleanup()

    def seed_basic(self):
        emp = self.repo.create("employers", {"name": "Acme", "verdict": "SPONSORS", "track": "1"})
        post = self.repo.create("postings", {"employer_id": emp["id"], "title": "Data Analyst", "url": "u1"})
        return emp, post


class RepoTest(TempDB):
    def test_wal_and_foreign_keys_on(self):
        with self.repo.connect() as con:
            self.assertEqual(con.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(con.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_create_coerces_types_and_returns_row(self):
        emp, post = self.seed_basic()
        self.assertEqual(emp["track"], 1)          # "1" stored as an integer
        self.assertEqual(post["status"], "found")  # schema default
        self.assertEqual(self.repo.get("postings", post["id"])["title"], "Data Analyst")

    def test_validation_messages(self):
        cases = [
            ({"name": "B", "verdict": "MAYBE"}, "verdict must be one of"),
            ({"name": "B", "track": "x"}, "whole number"),
            ({"name": "B", "priority": 7}, "must be one of"),
            ({"nme": "typo"}, "unknown column"),
            ({"verdict": "AVOID"}, "required field"),
            ({"name": "B", "updated": "27/11/2026"}, "YYYY-MM-DD"),
            ({"name": "B", "notes": ["a"]}, "expected text or a number"),
            ({}, "no fields"),
        ]
        for data, msg in cases:
            with self.subTest(data=data):
                with self.assertRaisesRegex(repo.ValidationError, msg):
                    self.repo.create("employers", data)
        emp, post = self.seed_basic()
        with self.assertRaisesRegex(repo.ValidationError, "between 1 and 5"):
            self.repo.update("postings", post["id"], {"fit": 9})
        with self.assertRaisesRegex(repo.ValidationError, "cannot be empty"):
            self.repo.update("postings", post["id"], {"title": ""})
        with self.assertRaisesRegex(repo.ValidationError, "unknown table"):
            self.repo.list("wages")              # reference data is not a writable resource
        with self.assertRaisesRegex(repo.ValidationError, "referenced row"):
            self.repo.create("postings", {"employer_id": 999, "title": "Orphan"})

    def test_update_list_filters_and_order(self):
        emp, post = self.seed_basic()
        self.repo.create("postings", {"employer_id": emp["id"], "title": "Infra TPM", "fit": 3})
        row = self.repo.update("postings", post["id"], {"fit": "5", "status": "ready"})
        self.assertEqual((row["fit"], row["status"]), (5, "ready"))
        self.assertEqual([r["title"] for r in self.repo.list("postings", {"status": "ready"})], ["Data Analyst"])
        self.assertEqual([r["fit"] for r in self.repo.list("postings", order="-fit")], [5, 3])
        self.assertEqual(len(self.repo.list("postings", limit=1)), 1)
        self.assertEqual(self.repo.count("postings", {"employer_id": emp["id"]}), 2)
        with self.assertRaises(repo.ValidationError):
            self.repo.list("postings", order="title; DROP TABLE postings")
        with self.assertRaises(repo.NotFoundError):
            self.repo.update("postings", 999, {"fit": 1})
        with self.assertRaises(repo.NotFoundError):
            self.repo.get("postings", 999)

    def test_employer_update_stamps_updated(self):
        emp = self.repo.create("employers", {"name": "Acme", "updated": "2000-01-01"})
        self.assertNotEqual(self.repo.update("employers", emp["id"], {"priority": 1})["updated"], "2000-01-01")

    def test_unique_is_conflict_and_delete_is_safe(self):
        emp, post = self.seed_basic()
        with self.assertRaises(repo.ConflictError):
            self.repo.create("employers", {"name": "Acme"})
        with self.assertRaisesRegex(repo.ConflictError, "referenced by postings"):
            self.repo.delete("employers", emp["id"])
        self.assertEqual(self.repo.delete("postings", post["id"])["id"], post["id"])
        self.repo.delete("employers", emp["id"])
        self.assertEqual(self.repo.list("employers"), [])

    def test_due_pipeline_and_found(self):
        self.repo.create("tasks", {"title": "Overdue", "due": "2000-01-01"})
        self.repo.create("tasks", {"title": "Finished", "due": "2000-01-01", "status": "done"})
        self.assertEqual([r["item"] for r in self.repo.due(7)], ["Overdue"])
        emp, post = self.seed_basic()
        self.repo.create("postings", {"employer_id": emp["id"], "title": "Better fit", "fit": 4})
        found = self.repo.postings_found()
        self.assertEqual([p["title"] for p in found], ["Better fit", "Data Analyst"])
        self.assertEqual(found[0]["employer"], "Acme")
        pipe = self.repo.pipeline()
        self.assertEqual(pipe["postings"]["found"], 2)
        self.assertEqual(pipe["applications"]["offer"], 0)   # every stage present even at zero

    def test_log_send_hashes_copies_and_blocks_duplicates(self):
        emp, post = self.seed_basic()
        resume = self.dir / "r.pdf"
        resume.write_bytes(b"resume bytes")
        res = self.repo.log_send(post["id"], resume)
        self.assertEqual(res["sha256"], hashlib.sha256(b"resume bytes").hexdigest())
        self.assertEqual(pathlib.Path(res["copy"]).read_bytes(), b"resume bytes")
        self.assertEqual(self.repo.get("postings", post["id"])["status"], "applied")
        with self.assertRaises(repo.ConflictError):
            self.repo.log_send(post["id"], resume)
        with self.assertRaises(repo.NotFoundError):
            self.repo.log_send(999, resume)
        with self.assertRaises(repo.ValidationError):
            self.repo.log_send(post["id"], self.dir / "missing.pdf")

    def test_wage_lookup_escapes_like(self):
        with self.repo.connect() as con:
            con.execute("INSERT INTO wages VALUES ('42660','Seattle-Tacoma-Bellevue, WA','15-2051',1,2,133349,158350)")
        self.assertEqual(self.repo.wage("15-2051", "Seattle")[0]["level3"], 133349)
        self.assertEqual(self.repo.wage("15-2051", "42660")[0]["area"], "42660")
        self.assertEqual(self.repo.wage("15-2051", "%"), [])          # wildcard is literal
        with self.assertRaises(repo.ValidationError):
            self.repo.wage("", "Seattle")

    def test_read_only_query(self):
        with self.assertRaises(repo.ValidationError):
            self.repo.read_only_query("DELETE FROM tasks")
        with self.assertRaises(repo.ValidationError):
            self.repo.read_only_query("SELECT 1; DELETE FROM tasks")
        self.assertEqual(self.repo.read_only_query("SELECT COUNT(*) AS n FROM tasks"), [{"n": 0}])


class WebTest(TempDB):
    def setUp(self):
        super().setUp()
        self.token_file = self.dir / ".api_token"
        self.out = self.dir / "out"
        self.out.mkdir()
        self.app = create_app(db_path=self.repo.db_path, testing=True, token_path=self.token_file, port=PORT,
                              sent_dir=self.repo.sent_dir, out_dir=self.out)
        self.client = self.app.test_client()
        self.token = self.app.config["API_TOKEN"]

    # helpers
    def get(self, path, **kw):
        return self.client.get(path, base_url=BASE, **kw)

    def api(self, method, path, json=None, token=True, headers=None):
        h = dict(headers or {})
        if token:
            h["Authorization"] = f"Bearer {self.token}"
        return self.client.open(path, method=method, json=json, headers=h, base_url=BASE)

    def csrf(self):
        html = self.get("/settings").get_data(as_text=True)
        return re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)


class TokenAndHostTest(WebTest):
    def test_token_file_created_private(self):
        self.assertTrue(self.token_file.exists())
        self.assertEqual(stat.S_IMODE(self.token_file.stat().st_mode), 0o600)
        self.assertEqual(self.token_file.read_text().strip(), self.token)
        os.chmod(self.token_file, 0o644)
        self.assertEqual(security.load_or_create_token(self.token_file), self.token)   # same token, perms fixed
        self.assertEqual(stat.S_IMODE(self.token_file.stat().st_mode), 0o600)

    def test_host_header_rejected(self):
        for host in ("evil.example", "127.0.0.1", "localhost:9999", "127.0.0.1.evil.example:5057"):
            with self.subTest(host=host):
                self.assertEqual(self.client.get("/", headers={"Host": host}).status_code, 400)
        r = self.client.get("/api/v1", headers={"Host": "evil.example", "Authorization": f"Bearer {self.token}"})
        self.assertEqual((r.status_code, r.get_json()["error"]["code"]), (400, "bad_host"))
        self.assertEqual(self.client.get("/", base_url=f"http://localhost:{PORT}").status_code, 200)

    def test_pages_render_with_nav_and_headers(self):
        from web.pages import NAV
        for _, items in NAV:
            for slug, label in items:
                path = "/" if slug == "today" else f"/{slug}"
                with self.subTest(path=path):
                    r = self.get(path)
                    self.assertEqual(r.status_code, 200)
                    html = r.get_data(as_text=True)
                    self.assertIn(f"<h1>{label}</h1>", html)
                    self.assertIn('aria-current="page"', html)
                    if slug != "settings":
                        self.assertNotIn(self.token, html)       # token appears on Settings only
        self.assertIn(self.token, self.get("/settings").get_data(as_text=True))
        r = self.get("/")
        self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.get("/no-such-page").status_code, 404)


class CsrfTest(WebTest):
    def test_post_without_or_with_wrong_token_is_rejected(self):
        self.assertEqual(self.client.post("/settings/rotate-token", base_url=BASE).status_code, 400)
        self.csrf()  # creates a session token
        r = self.client.post("/settings/rotate-token", data={"csrf_token": "wrong"}, base_url=BASE)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.token_file.read_text().strip(), self.token)   # nothing changed

    def test_cross_site_requests_are_refused_even_with_token(self):
        tok = self.csrf()
        r = self.client.post("/settings/rotate-token", data={"csrf_token": tok}, base_url=BASE,
                             headers={"Origin": "http://evil.example"})
        self.assertEqual(r.status_code, 403)
        r = self.client.post("/settings/rotate-token", data={"csrf_token": tok}, base_url=BASE,
                             headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)

    def test_valid_token_rotates_api_token(self):
        tok = self.csrf()
        r = self.client.post("/settings/rotate-token", data={"csrf_token": tok}, base_url=BASE,
                             headers={"Origin": BASE})
        self.assertEqual(r.status_code, 302)
        new = self.token_file.read_text().strip()
        self.assertNotEqual(new, self.token)
        self.assertEqual(stat.S_IMODE(self.token_file.stat().st_mode), 0o600)
        self.assertEqual(self.api("GET", "/api/v1").status_code, 401)        # old token no longer works
        self.token = new
        self.assertEqual(self.api("GET", "/api/v1").status_code, 200)


class ApiTest(WebTest):
    def test_auth_required(self):
        self.assertEqual(self.api("GET", "/api/v1", token=False).status_code, 401)
        r = self.api("GET", "/api/v1/postings", token=False, headers={"Authorization": "Bearer nope"})
        self.assertEqual(r.status_code, 401)
        self.assertIn("Bearer", r.headers["WWW-Authenticate"])
        r = self.api("GET", "/api/v1/postings", token=False, headers={"Authorization": f"Basic {self.token}"})
        self.assertEqual(r.status_code, 401)
        self.get("/settings")  # a browser session cookie must not stand in for the token
        self.assertEqual(self.api("POST", "/api/v1/tasks", json={"title": "x"}, token=False).status_code, 401)
        r = self.api("GET", "/api/v1/nonexistent/path/here", token=False)
        self.assertEqual(r.status_code, 401)

    def test_index_describes_resources(self):
        body = self.api("GET", "/api/v1").get_json()
        self.assertEqual(set(body), {"ok", "data", "error"})
        self.assertTrue(body["ok"])
        self.assertIn("SPONSORS", body["data"]["resources"]["employers"]["enums"]["verdict"])
        self.assertEqual(body["data"]["resources"]["postings"]["ranges"]["fit"], [1, 5])

    def test_create_update_round_trip(self):
        r = self.api("POST", "/api/v1/employers", json={"name": "Acme", "verdict": "SPONSORS", "track": 1})
        self.assertEqual(r.status_code, 201)
        emp = r.get_json()["data"]
        r = self.api("POST", "/api/v1/postings", json={"employer_id": emp["id"], "title": "Data Analyst"})
        self.assertEqual(r.status_code, 201)
        post = r.get_json()["data"]
        self.assertTrue(r.headers["Location"].endswith(f"/api/v1/postings/{post['id']}"))
        r = self.api("PATCH", f"/api/v1/postings/{post['id']}", json={"fit": 4, "status": "ready"})
        self.assertEqual((r.get_json()["data"]["fit"], r.get_json()["data"]["status"]), (4, "ready"))
        self.assertEqual(self.api("GET", f"/api/v1/postings/{post['id']}").get_json()["data"]["fit"], 4)
        r = self.api("GET", "/api/v1/postings?status=ready&order=-fit&limit=10")
        self.assertEqual(r.headers["X-Total-Count"], "1")
        self.assertEqual(r.get_json()["data"][0]["title"], "Data Analyst")
        self.assertEqual(self.repo.get("postings", post["id"])["status"], "ready")   # same database as the CLI
        r = self.api("DELETE", f"/api/v1/employers/{emp['id']}")
        self.assertEqual((r.status_code, r.get_json()["error"]["code"]), (409, "conflict"))
        self.assertEqual(self.api("DELETE", f"/api/v1/postings/{post['id']}").status_code, 200)
        self.assertEqual(self.api("GET", f"/api/v1/postings/{post['id']}").status_code, 404)

    def test_errors_use_the_envelope(self):
        cases = [
            (self.api("POST", "/api/v1/employers", json={"name": "B", "verdict": "MAYBE"}), 400, "validation"),
            (self.api("POST", "/api/v1/employers", json=["not", "an", "object"]), 400, "validation"),
            (self.client.post("/api/v1/tasks", data="title=x", base_url=BASE,
                              headers={"Authorization": f"Bearer {self.token}"}), 400, "validation"),
            (self.api("GET", "/api/v1/wages-typo"), 404, "not_found"),
            (self.api("GET", "/api/v1/tasks/999"), 404, "not_found"),
            (self.api("GET", "/api/v1/tasks?bogus=1"), 400, "validation"),
            (self.api("PUT", "/api/v1/tasks/1", json={}), 405, "method_not_allowed"),
            (self.api("GET", "/api/v1/a/b/c"), 404, "not_found"),
        ]
        for r, status, code in cases:
            with self.subTest(code=code, status=status):
                body = r.get_json()
                self.assertEqual(r.status_code, status)
                self.assertEqual((body["ok"], body["data"], body["error"]["code"]), (False, None, code))
        self.api("POST", "/api/v1/employers", json={"name": "Dup"})
        self.assertEqual(self.api("POST", "/api/v1/employers", json={"name": "Dup"}).status_code, 409)

    def test_due_pipeline_found_and_wages(self):
        self.api("POST", "/api/v1/tasks", json={"title": "Overdue", "due": "2000-01-01"})
        self.assertEqual(self.api("GET", "/api/v1/due?days=3").get_json()["data"][0]["item"], "Overdue")
        self.assertEqual(self.api("GET", "/api/v1/due?days=x").status_code, 400)
        self.assertEqual(self.api("GET", "/api/v1/pipeline").get_json()["data"]["applications"]["applied"], 0)
        self.assertEqual(self.api("GET", "/api/v1/postings/found").get_json()["data"], [])
        with self.repo.connect() as con:
            con.execute("INSERT INTO wages VALUES ('14460','Boston-Cambridge-Newton, MA-NH','15-2051',1,2,3,4)")
        self.assertEqual(self.api("GET", "/api/v1/wages?soc=15-2051&area=Boston").get_json()["data"][0]["level4"], 4)
        self.assertEqual(self.api("GET", "/api/v1/wages").status_code, 400)


class FilesTest(WebTest):
    def test_only_out_and_sent_served_without_traversal(self):
        (self.out / "resume.pdf").write_bytes(b"%PDF-1.4")
        (self.out / "page.html").write_text("<script>alert(1)</script>")
        (self.out / ".hidden.pdf").write_bytes(b"x")
        self.assertEqual(self.get("/files/out/resume.pdf").status_code, 200)
        for path in ("/files/out/page.html", "/files/out/.hidden.pdf", "/files/out/%2e%2e/t.db",
                     "/files/out/..%2ft.db", "/files/tracker/t.db", "/files/out/missing.pdf",
                     "/files/sent/../t.db"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path).status_code, 404)

class LocalDateTest(WebTest):
    def test_create_fills_local_dates(self):
        from unittest import mock
        with mock.patch.object(repo, "local_today", return_value="2026-11-27"):
            emp = self.repo.create("employers", {"name": "Dated", "verdict": "SPONSORS"})
            post = self.repo.create("postings", {"employer_id": emp["id"], "title": "TPM", "url": "d1"})
            app = self.repo.create("applications", {"posting_id": post["id"]})
            inter = self.repo.create("interactions", {"kind": "call"})
        self.assertEqual(emp["updated"], "2026-11-27")
        self.assertEqual(post["found"], "2026-11-27")
        self.assertEqual(app["applied"], "2026-11-27")
        self.assertEqual(inter["date"], "2026-11-27")

    def test_today_unscored_counts_only_fit_null(self):
        emp = self.repo.create("employers", {"name": "Acme2", "verdict": "SPONSORS"})
        for i, fit in enumerate((4, 3, None)):
            data = {"employer_id": emp["id"], "title": f"P{i}", "url": f"s{i}"}
            self.repo.create("postings", {**data, "fit": fit} if fit else data)
        html = self.get("/overview").get_data(as_text=True)
        self.assertIn("1 waiting for an apply-or-skip call", html)
        self.assertIn("2 shortlisted", html)


class SweepDateTest(unittest.TestCase):
    def test_sweep_insert_uses_local_date(self):
        import importlib
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["CT_DB"] = str(pathlib.Path(tmp) / "t.db")
            try:
                import ct
                ct = importlib.reload(ct)
                ct.init()
                import sweep
                sweep = importlib.reload(sweep)
                cfg = {"titles_include": ["program manager"], "titles_exclude": [], "relevance_terms": ["security"],
                       "min_relevance": 1, "sources": [{"employer": "Acme", "kind": "fake"}]}
                fake = {"fake": lambda src: iter([("Security Program Manager", "u1", "Boston, MA")])}
                with mock.patch.object(repo, "local_today", return_value="2026-11-27"):
                    sweep.sweep(cfg, fetchers=fake)
                row = sqlite3.connect(os.environ["CT_DB"]).execute("SELECT found, notes FROM postings").fetchone()
                self.assertEqual(row[0], "2026-11-27")
                self.assertTrue(row[1].startswith("sweep 2026-11-27"))
            finally:
                os.environ.pop("CT_DB", None)

class RawInsertDateTest(unittest.TestCase):
    """Paths that bypass Repo.create (sweep's employer insert, seed, log-the-send) still write local dates."""

    def setUp(self):
        import importlib
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CT_DB"] = str(pathlib.Path(self.tmp.name) / "t.db")
        import ct
        self.ct = importlib.reload(ct)
        self.ct.init()

    def tearDown(self):
        os.environ.pop("CT_DB", None)
        self.tmp.cleanup()

    @staticmethod
    def query(sql):
        con = sqlite3.connect(os.environ["CT_DB"])
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def test_sweep_new_employer_gets_local_date(self):
        import importlib
        from unittest import mock
        import sweep
        sweep = importlib.reload(sweep)
        with mock.patch.object(repo, "local_today", return_value="2026-11-27"):
            con = self.ct.connect()
            with con:
                sweep.employer_id(con, "NewCo")
            con.close()
        self.assertEqual(self.query("SELECT updated FROM employers WHERE name = 'NewCo'")[0][0], "2026-11-27")

    def test_log_the_send_gets_local_applied_date(self):
        from unittest import mock
        r = repo.Repo(os.environ["CT_DB"], sent_dir=pathlib.Path(self.tmp.name) / "sent")
        emp = r.create("employers", {"name": "Acme"})
        post = r.create("postings", {"employer_id": emp["id"], "title": "T", "url": "x"})
        resume = pathlib.Path(self.tmp.name) / "r.pdf"
        resume.write_bytes(b"%PDF")
        with mock.patch.object(repo, "local_today", return_value="2026-11-27"):
            res = r.log_send(post["id"], resume)
        self.assertEqual(r.get("applications", res["application_id"])["applied"], "2026-11-27")


if __name__ == "__main__":
    unittest.main()
