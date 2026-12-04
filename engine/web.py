#!/usr/bin/env python3
"""Launch the Career Campaign web app on this machine only.

  python3 engine/web.py               -> http://127.0.0.1:5057
  python3 engine/web.py --port 5060

Database: $CT_DB, else me/tracker.db; brought up to date on start, like `ct.py init`. API token: $CT_API_TOKEN_FILE,
else me/.api_token (created on first run, permissions 0600; shown on the Settings page, never printed here).
"""
import argparse
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import paths  # noqa: E402
import repo  # noqa: E402
from web import create_app  # noqa: E402  (the engine/web/ package, not this file)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Career Campaign local web app")
    ap.add_argument("--port", type=int, default=5057, help="port on 127.0.0.1 (default 5057)")
    args = ap.parse_args(argv)
    if not 1024 <= args.port <= 65535:
        raise SystemExit("--port must be between 1024 and 65535")
    db = pathlib.Path(os.environ.get("CT_DB") or paths.db())
    if not db.exists():
        raise SystemExit(f"{db} not found; run: python3 engine/ct.py init")
    repo.Repo(db).init()        # a database made by an earlier version gets its new tables and columns first
    app = create_app(db_path=db, port=args.port)
    print(f"Career Campaign on http://127.0.0.1:{args.port}/  (database {db}; API token file "
          f"{app.config['TOKEN_FILE']})", flush=True)
    app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
