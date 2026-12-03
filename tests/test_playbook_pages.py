#!/usr/bin/env python3
"""Tests for Playbook, Communications and Settings. Temporary database and a temporary playbook directory.

Run from career/:  python3 -m unittest discover -s tracker -p 'test_*.py'
"""
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)

from test_pages import BASE, PageTest  # noqa: E402


class PlaybookTest(PageTest):
    def use_fixture_skill(self):
        """A made-up career skill (tests/fixtures/skill): the kit ships no skill until setup adds one."""
        self.app.config["PLAYBOOK_DIR"] = pathlib.Path(__file__).resolve().parent / "fixtures" / "skill"

    def use_temp_playbook(self, **refs):
        d = pathlib.Path(self.tmp.name) / "playbook"
        (d / "references").mkdir(parents=True)
        (d / "SKILL.md").write_text("---\nname: x\n---\n# The loop\n\nSee [sweep](references/job-sweep.md).\n")
        for name, text in refs.items():
            (d / "references" / f"{name}.md").write_text(text)
        self.app.config["PLAYBOOK_DIR"] = d

    def test_playbook_renders_skill(self):
        self.use_fixture_skill()
        r = self.get("/playbook")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("application playbook", html.lower())
        self.assertNotIn("name: career", html)  # frontmatter dropped
        self.assertIn('href="/playbook/job-sweep"', html)
        self.assertIn('href="/playbook/comms"', html)

    def test_playbook_ref_renders(self):
        self.use_fixture_skill()
        r = self.get("/playbook/truth-gate")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Truth gate", r.get_data(as_text=True))

    def test_playbook_ref_whitelist(self):
        for path in ("/playbook/../schema", "/playbook/nope", "/playbook/..%2Fschema", "/playbook/SKILL"):
            self.assertEqual(self.get(path).status_code, 404, path)

    def test_playbook_escapes_html(self):
        self.use_temp_playbook(evil="# Evil\n\n<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n")
        html = self.get("/playbook/evil").get_data(as_text=True)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("<img src=x", html)

    def test_playbook_blocks_script_urls(self):
        self.use_temp_playbook(evil="[a](javascript:alert(1)) [b](JaVa\tScript:alert(2)) [c](//evil.test) "
                                    "[d](https://ok.test) ![e](data:text/html,x)\n")
        html = self.get("/playbook/evil").get_data(as_text=True)
        self.assertNotIn("javascript", html.lower())
        self.assertNotIn("//evil.test", html)
        self.assertNotIn("data:text", html)
        self.assertIn('href="https://ok.test"', html)

    def test_playbook_blocks_entity_encoded_schemes(self):
        self.use_temp_playbook(evil="[a](&#106;avascript:alert(1)) [b](java&#x09;script:alert(2)) "
                                    "[c](javascript&colon;alert(3)) [d](&#x6A;avascript:alert(4))\n")
        html = self.get("/playbook/evil").get_data(as_text=True)
        self.assertNotIn("href=\"&", html)
        self.assertNotIn("alert", html)
        self.assertEqual(html.count("<a>"), 4)

    def test_playbook_blocks_backslash_offsite(self):
        self.use_temp_playbook(evil="[y](/\\evil.com) [z](/ok/page) [w](#top)\n")
        html = self.get("/playbook/evil").get_data(as_text=True)
        self.assertNotIn("evil.com", html)
        self.assertIn('href="/ok/page"', html)
        self.assertIn('href="#top"', html)

    def test_comms_has_fill_fields_and_copy(self):
        self.use_fixture_skill()
        r = self.get("/playbook/comms")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        for field in ("name", "company", "title", "link"):
            self.assertIn(f'data-fill="{field}"', html)
        self.assertGreaterEqual(html.count("data-copy-template"), 8)
        self.assertIn("Copy", html)
        self.assertIn("[company]", html)  # placeholders are in the source text; JS replaces them
        self.assertNotIn("<script>", html.replace('<script src', ""))  # no inline script (CSP)

    def test_comms_escapes_and_splits(self):
        self.use_temp_playbook(communications="# Comms\n\nIntro.\n\n## 1. One\n> Hi [name] <b>x</b>\n\n## 2. Two\n> Yo\n")
        html = self.get("/playbook/comms").get_data(as_text=True)
        self.assertEqual(html.count("data-copy-template"), 2)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", html)
        self.assertIn("Hi [name]", html)

    def test_comms_missing_file_is_404(self):
        self.use_temp_playbook()
        self.assertEqual(self.get("/playbook/comms").status_code, 404)


class SettingsTest(PageTest):
    def test_settings_shows_owner_goal_targets_and_curl(self):
        html = self.get("/settings").get_data(as_text=True)
        self.assertIn("Jordan Example", html)
        self.assertIn("H-1B registration in 2031", html)
        self.assertIn("/api/v1/postings", html)
        self.assertIn("Authorization: Bearer", html)
        self.assertNotIn(f'-H "Authorization: Bearer {self.app.config["API_TOKEN"]}', html)


if __name__ == "__main__":
    unittest.main()
