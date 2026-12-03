import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401

import sweep  # noqa: E402

RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>Jobs</title>
<item><title>Senior Data Analyst</title><link>https://jobs.example/1</link>
<pubDate>Tue, 01 Dec 2026 09:00:00 GMT</pubDate><location>Springfield, IL</location></item>
<item><title>Data Analyst</title><link>https://jobs.example/2</link>
<pubDate>Mon, 30 Nov 2026 09:00:00 GMT</pubDate></item>
</channel></rss>"""

ATOM = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Jobs</title>
<entry><title>Analytics Analyst</title><link href="https://jobs.example/a1"/>
<updated>2026-11-28T10:00:00Z</updated></entry></feed>"""

SRC = {"url": "https://feed.example/jobs.xml", "location": "United States"}


class FetchRssTest(unittest.TestCase):
    def fetch(self, text, src=SRC):
        with mock.patch.object(sweep, "http_text", return_value=text) as h:
            hits = list(sweep.fetch_rss(src))
        h.assert_called_once_with(src["url"])
        return hits

    def test_rss_items(self):
        hits = self.fetch(RSS)
        self.assertEqual(hits, [("Senior Data Analyst", "https://jobs.example/1", "Springfield, IL", "2026-12-01"),
                                ("Data Analyst", "https://jobs.example/2", "United States", "2026-11-30")])

    def test_atom_entry(self):
        self.assertEqual(self.fetch(ATOM), [("Analytics Analyst", "https://jobs.example/a1", "United States",
                                             "2026-11-28")])

    def test_atom_prefers_alternate_link(self):
        text = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title>'
                '<link rel="replies" href="https://jobs.example/replies"/>'
                '<link rel="self" href="https://jobs.example/self"/>'
                '<link rel="alternate" href="https://jobs.example/page"/>'
                '<published>2026-11-20T10:00:00Z</published></entry></feed>')
        self.assertEqual(self.fetch(text), [("T", "https://jobs.example/page", "United States", "2026-11-20")])

    def test_atom_link_without_rel_is_used_and_non_page_links_alone_skip_the_entry(self):
        text = ('<feed xmlns="http://www.w3.org/2005/Atom">'
                '<entry><title>Plain</title><link href="https://jobs.example/p"/></entry>'
                '<entry><title>OnlySelf</title><link rel="self" href="https://jobs.example/s"/></entry></feed>')
        self.assertEqual([h[:2] for h in self.fetch(text)], [("Plain", "https://jobs.example/p")])

    def test_atom_entry_with_only_published(self):
        text = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>P</title>'
                '<link href="https://jobs.example/q"/><published>2026-11-21T08:00:00Z</published></entry></feed>')
        self.assertEqual(self.fetch(text)[0][3], "2026-11-21")

    def test_rss_item_without_link_is_skipped(self):
        text = '<rss><channel><item><title>No link</title></item></channel></rss>'
        self.assertEqual(self.fetch(text), [])

    def test_non_http_urls_are_refused(self):
        for url in ("file:///etc/passwd", "ftp://x/y", "javascript:1", ""):
            with self.assertRaises(ValueError):
                list(sweep.fetch_rss({"url": url}))
            with self.assertRaises(ValueError):
                sweep.http_text(url)

    def test_sweep_never_inserts_an_empty_url(self):
        import ct, os, tempfile, importlib, pack
        from _persona import FIXTURES
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["CT_DB"] = str(Path(tmp) / "t.db")
            try:
                importlib.reload(ct).init()
                s = importlib.reload(sweep)
                fetchers = {"fake": lambda src: iter([("Data Analyst", "", "Springfield, IL", None)])}
                out = s.sweep({"sources": [{"employer": "R", "kind": "fake"}]},
                              pack.load(FIXTURES / "persona" / "me" / "pack.yaml"), fetchers=fetchers)
                self.assertIn("ok     R: 1 fetched, 0 new", out)
                n = ct.connect().execute("SELECT COUNT(*) FROM postings").fetchone()[0]
                self.assertEqual(n, 0)
            finally:
                os.environ.pop("CT_DB", None)

    def test_doctype_refused(self):
        with self.assertRaises(ValueError):
            self.fetch('<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY x "y">]><rss><channel/></rss>')

    def test_doctype_is_reported_as_error_by_sweep(self):
        import ct, os, tempfile, importlib
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["CT_DB"] = str(Path(tmp) / "t.db")
            try:
                importlib.reload(ct).init()
                s = importlib.reload(sweep)
                with mock.patch.object(s, "http_text", return_value="<!DOCTYPE x><rss/>"):
                    import pack
                    from _persona import FIXTURES
                    out = s.sweep({"sources": [{"employer": "R", "kind": "rss", "url": "u"}]},
                                  pack.load(FIXTURES / "persona" / "me" / "pack.yaml"), dry_run=True)
                self.assertIn("error  R: ValueError", out)
            finally:
                os.environ.pop("CT_DB", None)

    def test_rfc2822_iso_date(self):
        self.assertEqual(sweep.iso_date("Tue, 01 Dec 2026 09:00:00 GMT"), "2026-12-01")

    def test_http_text_retries_429(self):
        import io, urllib.error
        import email.message
        class R(io.BytesIO):
            headers = email.message.Message()
            def __enter__(self): return self
            def __exit__(self, *a): return False
        calls = [urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(b"")), R(b"hello")]
        def fake(req, timeout):
            c = calls.pop(0)
            if isinstance(c, Exception):
                raise c
            return c
        with mock.patch.object(sweep.urllib.request, "urlopen", side_effect=fake), mock.patch.object(sweep.time, "sleep") as s:
            self.assertEqual(sweep.http_text("https://x"), "hello")
        self.assertEqual(s.call_count, 1)


if __name__ == "__main__":
    unittest.main()
