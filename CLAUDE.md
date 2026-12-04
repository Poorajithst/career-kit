# career-kit

This kit runs a job search for someone who needs an employer to sponsor an H-1B, in a corporate, academic,
healthcare or research role. The user brings a resume and answers a setup interview; the kit keeps a claims ledger
of what is true about them, builds tailored resumes from it, finds sponsors from public DOL filings, sweeps public
job feeds and runs a local tracker web app. The engine holds no person and no field: everything about the user is
read from their own `me/` folder.

## Before anything else

Run `python3 engine/setup_write.py --status`. Then:

- **Setup has not started** (there is no `me/` folder, or the `about` row is `missing`): run the setup interview in
  `.claude/commands/setup.md` before anything else.
- **Setup has started** and `--status` exits non-zero: name the missing rows in one line, offer `/setup <section>`
  for each, and carry on with what the user asked. Never block their request: setup does not have to be finished in
  one sitting (the DOL files are downloaded by hand, and a user may stop at a pack warning).

The user can start setup any time with `/setup`, or re-run one section with `/setup <section>`.

## Job-search work

Use the `career` skill (`.claude/skills/career/SKILL.md`) for anything in the search: sweeps, postings, sponsor and
wage checks, tailoring, sending and logging, messages, interviews, offers and the tracker.

## Fixed rules (every user, cannot be turned off)

1. Every resume, CV or form line traces to a claims row; a line with no claims row is not written. New facts go
   into claims first.
2. Claude never types passwords, creates accounts, solves a CAPTCHA, or presses Submit. The browser extension
   submits only packets the user approved, within their daily cap. Claude never approves a packet for
   auto-submit and never runs anything that would; the user approves on the Approvals page.
   `.claude/settings.json` also denies `curl` and `wget` commands that mention `approvals`; that is a
   tripwire, not the boundary. This rule is the boundary.
3. Sponsors are judged by H-1B filings, not company size. A posting that says no sponsorship, or requires
   citizenship or a clearance, is a skip.
4. No probing or bypassing site protections; human pace in the browser.
5. Every send is logged with the exact file hash.
6. Nothing leaves `me/` except the files the user sends.
7. No LinkedIn Easy Apply automation.

Never ask for, store or repeat a password.

Never read, open or print `me/.autofill_token` or `me/.api_token`. The user copies the token with
`python3 engine/ct.py autofill-token --show` in their own terminal.

## Where things live

- Everything personal stays in `me/` (or the folder `KIT_HOME` points to): settings, profile, resume source, pack,
  tracker database, downloaded data, built resumes and setup answers. `me/` is never committed.
- Setup answers, drafts and backups live in `me/setup/`. Setup's files (profile, settings, pack, resume source) change
  through `me/setup/answers.yaml` and `engine/setup_write.py`, never by writing them directly.
- The engine, the sector templates and the skill hold no person, employer, school, job code or wage figure.

## Commands

Commands run from this folder. The docs write `python3`; on Windows type `py` instead.

| Command | What it does |
|---|---|
| `python3 engine/setup_write.py --status` | Which setup sections are done or missing |
| `python3 engine/ct.py doctor` | Checks Python, packages, Chrome or Edge, and poppler |
| `python3 engine/ct.py data check` | Are the downloaded DOL files in `me/data/` and loaded? |
| `python3 engine/ct.py mira check` | Is the Mira extension built, the tracker running and Mira connected? (`--code` also checks Node and pnpm) |
| `python3 engine/web.py` | Starts the tracker web app at http://127.0.0.1:5057 |
| `python3 engine/build/build.py` | Builds the resume (PDF, DOCX and a text check) from `me/content/master.yaml` into `me/out/` |
