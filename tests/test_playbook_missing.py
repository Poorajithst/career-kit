import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401

import repo  # noqa: E402
from web import create_app  # noqa: E402


class PlaybookMissingTest(unittest.TestCase):
    def test_playbook_says_skill_not_installed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            db = tmp / "t.db"
            repo.Repo(db).init()
            app = create_app(db_path=db, testing=True, out_dir=tmp / "out")
            app.config["PLAYBOOK_DIR"] = tmp / "no-skill-here"
            resp = app.test_client().get("/playbook", base_url="http://127.0.0.1:5057")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("The career skill is not installed yet", resp.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
