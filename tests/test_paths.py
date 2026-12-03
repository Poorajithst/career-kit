import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ROOT  # noqa: E402

import paths  # noqa: E402
import repo  # noqa: E402

CT_VARS = ("KIT_HOME", "CT_DB", "CT_PROFILE", "CT_OUT_DIR", "CT_PACKETS_DIR", "CT_JD_DIR")


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in CT_VARS}
    env.update(extra)
    return mock.patch.dict(os.environ, env, clear=True)


class PathsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="kit home ")  # a space in the name
        self.home = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_everything_lives_under_kit_home(self):
        with clean_env(KIT_HOME=str(self.home)):
            self.assertEqual(paths.home(), self.home)
            self.assertEqual(paths.db(), self.home / "tracker.db")
            self.assertEqual(paths.profile(), self.home / "profile.yaml")
            self.assertEqual(paths.content(), self.home / "content")
            self.assertEqual(paths.settings(), self.home / "settings.yaml")
            for fn in (paths.out, paths.packets, paths.jd, paths.sent, paths.data, paths.api_token,
                       paths.autofill_token, paths.sources):
                self.assertEqual(fn().parent, self.home, fn.__name__)

    def test_default_home_is_repo_me(self):
        with clean_env():
            self.assertEqual(paths.home(), ROOT / "me")

    def test_skill_dir(self):
        self.assertEqual(paths.skill_dir(), ROOT / ".claude" / "skills" / "career")

    def test_ct_db_still_wins(self):
        other = self.home / "elsewhere.db"
        with clean_env(KIT_HOME=str(self.home), CT_DB=str(other)):
            self.assertEqual(repo.Repo().db_path, other)

    def test_repo_defaults_follow_kit_home(self):
        with clean_env(KIT_HOME=str(self.home)):
            r = repo.Repo()
            self.assertEqual(r.db_path, self.home / "tracker.db")


if __name__ == "__main__":
    unittest.main()
