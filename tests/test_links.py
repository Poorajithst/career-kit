#!/usr/bin/env python3
"""Top-bar "Links" panel: the user's public links, read from content/profile.yaml, each with a Copy button.

GitHub and Medium are optional https keys of
the profile contract (section 4); a link with no value is left out of the panel.

Run from career/:  python3 -m unittest discover -s tracker -p 'test_*.py'
"""
import pathlib
import re
import sys
import tempfile
import unittest

import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from _root import ENGINE  # noqa: E402
import paths  # noqa: E402
from _persona import init_repo  # noqa: E402

import autofill  # noqa: E402
import repo  # noqa: E402
from web import create_app, links, pages  # noqa: E402

BASE = "http://127.0.0.1:5057"
STATIC = ENGINE / "web" / "static"

FAKE = {
    "version": 1, "approved": False,
    "firstName": "Test", "lastName": "Person",
    "email": "test.person@example.org", "phone": "+1 (617) 555-0100",
    "city": "Boston", "country": "United States",
    "linkedin": "https://www.linkedin.com/in/test-person",
    "github": "https://github.com/test-person",
    "medium": "https://medium.com/@test-person",
    "portfolio": "https://test-person.example",
}


def write_profile(path, data):
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self.tmp.name) / "profile.yaml"

    def tearDown(self):
        self.tmp.cleanup()

    def test_reads_links_in_order_with_hrefs(self):
        write_profile(self.path, FAKE)
        got = links.public_links(self.path)
        self.assertEqual([x["label"] for x in got], ["LinkedIn", "GitHub", "Medium", "Website", "Email", "Phone"])
        by = {x["label"]: x for x in got}
        self.assertEqual(by["GitHub"]["value"], "https://github.com/test-person")
        self.assertEqual(by["GitHub"]["href"], "https://github.com/test-person")
        self.assertEqual(by["Website"]["value"], "https://test-person.example")
        self.assertEqual(by["Email"]["href"], "mailto:test.person@example.org")
        self.assertEqual(by["Phone"]["value"], "+1 (617) 555-0100")
        self.assertEqual(by["Phone"]["href"], "tel:+16175550100")

    def test_missing_or_empty_values_are_left_out(self):
        data = {k: v for k, v in FAKE.items() if k not in ("github", "phone")}
        write_profile(self.path, {**data, "medium": ""})
        self.assertEqual([x["label"] for x in links.public_links(self.path)], ["LinkedIn", "Website", "Email"])

    def test_unsafe_values_are_left_out(self):
        write_profile(self.path, {**FAKE, "linkedin": "javascript:alert(1)", "github": "http://github.com/x",
                                  "email": "not-an-email", "phone": "call me <b>", "medium": ["x"]})
        self.assertEqual([x["label"] for x in links.public_links(self.path)], ["Website"])

    def test_not_approved_profile_still_lists_links(self):
        """The approval gate guards the extension; the panel is the user's own view."""
        write_profile(self.path, {**FAKE, "approved": False})
        self.assertEqual(len(links.public_links(self.path)), 6)

    def test_missing_or_broken_file_gives_no_links(self):
        self.assertEqual(links.public_links(self.path), [])
        self.path.write_text("linkedin: [unclosed\n", encoding="utf-8")
        self.assertEqual(links.public_links(self.path), [])
        self.path.write_text("- just a list\n", encoding="utf-8")
        self.assertEqual(links.public_links(self.path), [])


class ContractTest(unittest.TestCase):
    def test_github_and_medium_are_optional_https_profile_keys(self):
        self.assertEqual(autofill.PROFILE_KEYS["github"], ("url", False))
        self.assertEqual(autofill.PROFILE_KEYS["medium"], ("url", False))
        autofill.validate_profile({**FAKE, "approved": True})
        with self.assertRaisesRegex(repo.ValidationError, "github"):
            autofill.validate_profile({**FAKE, "github": "http://github.com/x"})

    def test_persona_profile_has_github(self):
        data = yaml.safe_load(paths.profile().read_text(encoding="utf-8"))
        self.assertEqual(data["github"], "https://github.example.org/jordan-example")
        self.assertEqual(data["portfolio"], "https://jordan.example.com")


class PanelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = pathlib.Path(self.tmp.name)
        self.profile = d / "profile.yaml"
        write_profile(self.profile, FAKE)
        self.repo = repo.Repo(d / "t.db", sent_dir=d / "sent")
        init_repo(self.repo)
        self.app = create_app(db_path=self.repo.db_path, testing=True, port=5057, sent_dir=d / "sent",
                              out_dir=d / "out", profile_path=self.profile)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def html(self, path="/"):
        r = self.client.get(path, base_url=BASE)
        self.assertEqual(r.status_code, 200, path)
        return r.get_data(as_text=True)

    def test_every_page_has_the_links_button_and_panel(self):
        slugs = [s for _, items in pages.NAV for s, _ in items] + [s for s, _, _ in pages.MORE_PAGES]
        with self.app.test_request_context(base_url=BASE):
            from flask import url_for
            paths = [url_for("ui." + s) for s in slugs]
        for path in paths:
            with self.subTest(path=path):
                body = self.html(path)
                self.assertRegex(body, r'<button type="button"[^>]*aria-expanded="false"[^>]*'
                                       r'aria-controls="links-panel"[^>]*>Links</button>')
                self.assertRegex(body, r'<div id="links-panel"[^>]*hidden')
                self.assertIn("https://github.com/test-person", body)

    def test_panel_lists_links_with_copy_buttons(self):
        body = self.html()
        panel = re.search(r'<div id="links-panel".*?</div>', body, re.S).group(0)
        for label, value in (("LinkedIn", FAKE["linkedin"]), ("GitHub", FAKE["github"]), ("Medium", FAKE["medium"]),
                             ("Website", FAKE["portfolio"]), ("Email", FAKE["email"]), ("Phone", FAKE["phone"])):
            with self.subTest(label=label):
                self.assertIn(f'aria-label="Copy {label}"', panel)
                self.assertIn(f'data-link-copy="{value}"', panel)
        self.assertIn(f'href="{FAKE["github"]}" target="_blank" rel="noopener noreferrer"', panel)
        self.assertIn(f'href="mailto:{FAKE["email"]}"', panel)
        self.assertIn('href="tel:+16175550100"', panel)

    def test_values_come_from_the_profile_file(self):
        write_profile(self.profile, {**FAKE, "github": "https://github.com/someone-else"})
        body = self.html()
        self.assertIn("https://github.com/someone-else", body)
        self.assertNotIn("https://github.com/test-person", body)

    def test_no_profile_says_so(self):
        self.profile.unlink()
        body = self.html()
        self.assertIn('aria-controls="links-panel"', body)
        self.assertIn("No links in content/profile.yaml", body)

    def test_template_hard_codes_no_link_values(self):
        base = (ENGINE / "web" / "templates" / "base.html").read_text(encoding="utf-8")
        for needle in ("github.com", "linkedin.com", "jordan.example.com", "@example.com", "555"):
            self.assertNotIn(needle, base)

    def test_script_and_style_hooks(self):
        js = (STATIC / "app.js").read_text(encoding="utf-8")
        for hook in ("[data-links-toggle]", "[data-link-copy]", '"Escape"', "aria-expanded", "announce(\"Copied "):
            self.assertIn(hook, js)
        css = (STATIC / "app.css").read_text(encoding="utf-8")
        self.assertIn(".links-panel", css)
        self.assertRegex(css, r"\.links-panel[^}]*overflow-wrap:\s*anywhere")


if __name__ == "__main__":
    unittest.main()
