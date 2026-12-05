#!/usr/bin/env python3
"""Tests for Task 4 of the PURA kit: `ct.py mira check` (extension, web, token, connection, profile rows, plus
Node and pnpm for code changes). Temp folders only; reach, which and run are injected. The one socket is a stub
server on 127.0.0.1 with an ephemeral port."""
import http.server
import json
import os
import pathlib
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402
import ct  # noqa: E402
import deps  # noqa: E402
import mira  # noqa: E402

ROOT = _root.ROOT
TOKEN = "t" * 40
OTHER = "u" * 40
PERSONA = HERE / "fixtures" / "persona" / "me"


def rows_by_name(rows):
    return {r.name: r for r in rows}


class CheckBase(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ext = self.tmp / "extension"
        (self.ext / "src").mkdir(parents=True)
        (self.ext / "src" / "a.ts").write_text("export const a = 1;\n", encoding="utf-8")
        (self.ext / "package.json").write_text("{}\n", encoding="utf-8")
        (self.ext / "dist").mkdir()
        (self.ext / "dist" / "manifest.json").write_text("{}\n", encoding="utf-8")
        self.stamp()
        self.home = self.tmp / "home"
        self.home.mkdir()
        (self.home / ".autofill_token").write_text(TOKEN + "\n", encoding="utf-8")
        shutil.copy(PERSONA / "profile.yaml", self.home / "profile.yaml")
        self.record(TOKEN)

    def stamp(self):
        digest, count = mira.source_hash(self.ext)
        (self.ext / "dist" / "kit-build.json").write_text(
            json.dumps({"source_sha256": digest, "files": count}), encoding="utf-8")

    def record(self, token):
        db = self.home / "tracker.db"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts TEXT, actor TEXT, kind TEXT, "
                    "summary TEXT)")
        con.execute("INSERT INTO events (ts, actor, kind, summary) VALUES ('2026-12-01 10:00', 'extension', "
                    "'note', ?)", (f"{mira.CONNECTED_PREFIX} (token {mira.token_fingerprint(token)})",))
        con.commit()
        con.close()

    def check(self, **kw):
        kw.setdefault("reach", lambda url: True)
        return mira.check(self.home, ext_dir=self.ext, **kw)


class CheckTest(CheckBase):
    def test_all_ok(self):
        rows = self.check()
        self.assertEqual([r.name for r in rows], ["extension", "web", "token", "connected", "profile"])
        self.assertTrue(all(r.ok for r in rows), deps.format_rows(rows))

    def test_exit_behaviour(self):
        from unittest import mock
        good = self.check()
        with mock.patch.object(mira, "check", return_value=good):
            self.assertIn("ok       extension", ct.main(["mira", "check"]))
        bad = self.check(reach=lambda url: False)
        with mock.patch.object(mira, "check", return_value=bad):
            with self.assertRaises(SystemExit) as cm:
                ct.main(["mira", "check"])
        for r in bad:
            self.assertIn(r.name, str(cm.exception))

    def test_stale_dist(self):
        (self.ext / "src" / "a.ts").write_text("export const a = 2;\n", encoding="utf-8")
        row = rows_by_name(self.check())["extension"]
        self.assertFalse(row.ok)
        self.assertIn("pnpm build", row.fix)

    def test_missing_dist(self):
        (self.ext / "dist" / "kit-build.json").unlink()
        row = rows_by_name(self.check())["extension"]
        self.assertFalse(row.ok)
        self.assertIn("restore extension/dist from git", row.fix)

    def test_tests_do_not_stale_dist(self):
        d = self.ext / "src" / "x" / "__tests__"
        d.mkdir(parents=True)
        (d / "t.ts").write_text("test\n", encoding="utf-8")
        self.assertTrue(rows_by_name(self.check())["extension"].ok)

    def test_web_row(self):
        row = rows_by_name(self.check(reach=lambda url: False))["web"]
        self.assertFalse(row.ok)
        self.assertIn("python3 engine/web.py", row.fix)

    def test_real_reach_needs_the_marker(self):
        for marked, expected in ((False, False), (True, True)):
            class H(http.server.BaseHTTPRequestHandler):
                def do_GET(self, marked=marked):
                    self.send_response(200)
                    if marked:
                        self.send_header("X-Career-Kit", "1")
                    self.send_header("Content-Length", "0")
                    self.end_headers()

                def log_message(self, *a):
                    pass

            srv = http.server.HTTPServer(("127.0.0.1", 0), H)
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                self.assertIs(mira._reach(f"http://127.0.0.1:{srv.server_port}/"), expected)
            finally:
                srv.shutdown()
                srv.server_close()
        self.assertIs(mira._reach("http://127.0.0.1:1/"), False)

    def _serve(self, handler):
        srv = http.server.HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}/"

    def test_reach_ignores_proxy_environment(self):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("X-Career-Kit", "1")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass

        url = self._serve(H)
        env = {"http_proxy": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"}
        with mock.patch.dict(os.environ, env):
            os.environ.pop("no_proxy", None)
            os.environ.pop("NO_PROXY", None)
            self.assertIs(mira._reach(url), True)

    def test_redirect_is_not_the_tracker(self):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.send_header("X-Career-Kit", "1")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass

        self.assertIs(mira._reach(self._serve(H)), False)

    def test_garbage_answer_is_not_the_tracker(self):
        import socket
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)

        def serve():
            conn, _ = srv.accept()
            conn.recv(1024)
            conn.sendall(b"this is not http\r\n\r\n")
            conn.close()

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        try:
            self.assertIs(mira._reach(f"http://127.0.0.1:{srv.getsockname()[1]}/"), False)
        finally:
            srv.close()

    def test_bad_mira_section_is_reported(self):
        from unittest import mock
        good = self.check()
        for text, reported in (("mira: [1, 2]\n", True), ("mira: {\n", True), ("- a\n", True),
                               ("mira: {switches: 3}\n", True), ("other: 1\n", False),
                               ("mira: {switches: {skipEeo: true}}\n", False)):
            (self.home / "settings.yaml").write_text(text, encoding="utf-8")
            with mock.patch.object(mira, "check", return_value=good), mock.patch.object(ct.paths, "home",
                                                                                         return_value=self.home):
                out = ct.main(["mira", "check"])
            self.assertEqual("the mira section could not be read" in out, reported, text)
            if reported:
                self.assertIn("run /setup mira", out)
        self.assertIn('"Skip EEO questions" to on', out)
        (self.home / "settings.yaml").unlink()
        with mock.patch.object(mira, "check", return_value=good), mock.patch.object(ct.paths, "home",
                                                                                     return_value=self.home):
            self.assertNotIn("settings.yaml", ct.main(["mira", "check"]))

    def test_token_row(self):
        (self.home / ".autofill_token").unlink()
        row = rows_by_name(self.check())["token"]
        self.assertFalse(row.ok)
        self.assertIn("ct.py autofill-token", row.fix)

    def test_connected_follows_current_token(self):
        (self.home / ".autofill_token").write_text(OTHER + "\n", encoding="utf-8")
        row = rows_by_name(self.check())["connected"]
        self.assertFalse(row.ok)
        self.assertIn("Test connection", row.fix)

    def test_connected_detail_shows_time(self):
        self.assertIn("2026-12-01 10:00", rows_by_name(self.check())["connected"].detail)

    def test_profile_row(self):
        (self.home / "profile.yaml").unlink()
        row = rows_by_name(self.check())["profile"]
        self.assertFalse(row.ok)
        self.assertEqual(row.fix, "/setup forms")

    def test_no_db_yet(self):
        (self.home / "tracker.db").unlink()
        before = sorted(p.name for p in self.home.iterdir())
        row = rows_by_name(self.check())["connected"]
        self.assertFalse(row.ok)
        self.assertIn("ct.py init", row.fix)
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), before)

    def test_code_rows_per_os(self):
        for platform, word in (("win32", "winget"), ("darwin", "brew")):
            rows = rows_by_name(self.check(code=True, which=lambda n: None, platform=platform))
            for name in ("node", "pnpm"):
                self.assertFalse(rows[name].ok)
            self.assertIn(word, rows["node"].fix)
            self.assertIn("npm install -g pnpm", rows["pnpm"].fix)
        rows = rows_by_name(self.check(code=True, which=lambda n: None, platform="linux"))
        self.assertIn("nodejs.org", rows["node"].fix)

    def test_node_version(self):
        for out, ok in (("v20.18.0", False), ("v22.1.0", True), ("v20.19.0", True), ("garbage", False)):
            rows = rows_by_name(self.check(code=True, which=lambda n: "/x/" + n, run=lambda exe: out))
            self.assertIs(rows["node"].ok, ok, out)
            self.assertTrue(rows["pnpm"].ok)


class SwitchTest(unittest.TestCase):
    def test_switch_lines(self):
        lines = mira.switch_lines({"switches": {"skipEeo": True, "overlayDismissMs": None,
                                                "saveApplications": True}})
        self.assertEqual(lines, ['In PURA → Settings, set "Skip EEO questions" to on',
                                 'In PURA → Settings, set "Overlay dismiss timer" to Never'])

    def test_switch_lines_off_and_timer(self):
        lines = mira.switch_lines({"switches": {"saveApplications": False, "overlayDismissMs": 15000}})
        self.assertEqual(lines, ['In PURA → Settings, set "Save applications to history" to off',
                                 'In PURA → Settings, set "Overlay dismiss timer" to 15s'])

    def test_switch_lines_unhashable_timer_does_not_crash(self):
        for bad in ([1, 2], {"a": 1}):
            lines = mira.switch_lines({"switches": {"overlayDismissMs": bad}})
            self.assertEqual(len(lines), 1)
            self.assertIn("Overlay dismiss timer", lines[0])

    def test_no_switches(self):
        self.assertEqual(mira.switch_lines({}), [])

    def test_defaults_match_the_extension(self):
        text = (ROOT / "extension/src/lib/settings.ts").read_text(encoding="utf-8")
        body = text.split("export const DEFAULTS: Settings = {", 1)[1].split("};", 1)[0]
        found = {}
        for key, val in re.findall(r"^\s*(\w+):\s*([^,\n]+),", body, re.M):
            found[key] = {"true": True, "false": False, "null": None}.get(val, val)
            if isinstance(found[key], str):
                found[key] = int(val)
        self.assertEqual(found, mira.MIRA_DEFAULTS)
        modal = (ROOT / "extension/src/components/settings-modal.tsx").read_text(encoding="utf-8")
        self.assertEqual(set(mira.SWITCH_LABELS), set(mira.MIRA_DEFAULTS))
        for label in mira.SWITCH_LABELS.values():
            self.assertIn(label, modal)


class HeaderTest(unittest.TestCase):
    def test_header_marks_the_tracker(self):
        from web import create_app
        tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        app = create_app(db_path=tmp / "t.db", testing=True)
        r = app.test_client().get("/", base_url="http://127.0.0.1:5057")
        self.assertEqual(r.headers.get("X-Career-Kit"), "1")


if __name__ == "__main__":
    unittest.main()
