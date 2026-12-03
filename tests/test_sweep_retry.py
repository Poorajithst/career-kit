"""http_json retries HTTP 429 with backoff instead of dropping the feed (no network, no real sleeping)."""
import io
import pathlib
import sys
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _root  # noqa: E402,F401

import sweep  # noqa: E402


def _429():
    return urllib.error.HTTPError("u", 429, "Too Many Requests", {}, io.BytesIO(b""))


class _Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


class RetryTest(unittest.TestCase):
    def test_retries_429_then_succeeds(self):
        calls = [_429(), _429(), _Resp(b'{"ok": 1}')]
        def fake(req, timeout):
            c = calls.pop(0)
            if isinstance(c, Exception):
                raise c
            return c
        with mock.patch.object(sweep.urllib.request, "urlopen", side_effect=fake), \
             mock.patch.object(sweep.time, "sleep") as sleep:
            self.assertEqual(sweep.http_json("https://x"), {"ok": 1})
        self.assertEqual(sleep.call_count, 2)

    def test_gives_up_after_max_tries(self):
        with mock.patch.object(sweep.urllib.request, "urlopen", side_effect=lambda r, timeout: (_ for _ in ()).throw(_429())), \
             mock.patch.object(sweep.time, "sleep"):
            with self.assertRaises(urllib.error.HTTPError):
                sweep.http_json("https://x")

    def test_other_http_errors_are_not_retried(self):
        err = urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO(b""))
        with mock.patch.object(sweep.urllib.request, "urlopen", side_effect=err) as op, \
             mock.patch.object(sweep.time, "sleep") as sleep:
            with self.assertRaises(urllib.error.HTTPError):
                sweep.http_json("https://x")
        self.assertEqual((op.call_count, sleep.call_count), (1, 0))


if __name__ == "__main__":
    unittest.main()
