# career-kit

This kit runs a job search for someone who needs an employer to sponsor an H-1B, in a corporate, academic,
healthcare or research role. The user brings a resume and answers a setup interview; the kit keeps a claims ledger
of what is true about them, builds tailored resumes from it, finds sponsors from public DOL filings, sweeps public
job feeds and runs a local tracker web app. The engine holds no person and no field: everything about the user is
read from their own `me/` folder.

## Before anything else

Run `python3 engine/setup_write.py --status`. If it exits non-zero, run the setup interview in
`.claude/commands/setup.md` for the missing sections first (the user can also start it with `/setup`, or re-run one
section with `/setup <section>`).

Setup does not have to be finished in one sitting. When the only rows still missing are **data** (the DOL files
are downloaded by hand) and, if the user chose to stop at the rarely-sponsored warning, the **pack** (data then shows
missing too), do not block: name what is missing, offer `/setup data` or `/setup pack`, and continue with what the
user asked.

## Job-search work

Use the `career` skill (`.claude/skills/career/SKILL.md`) for anything in the search: sweeps, postings, sponsor and
wage checks, tailoring, sending and logging, messages, interviews, offers and the tracker.

## Fixed rules (every user, cannot be turned off)

1. Every resume, CV or form line traces to a claims row; a line with no claims row is not written. New facts go
   into claims first.
2. Claude never types passwords, creates accounts, solves a CAPTCHA, or presses Submit. The browser extension
   submits only packets the user approved, within their daily cap.
3. Sponsors are judged by H-1B filings, not company size. A posting that says no sponsorship, or requires
   citizenship or a clearance, is a skip.
4. No probing or bypassing site protections; human pace in the browser.
5. Every send is logged with the exact file hash.
6. Nothing leaves `me/` except the files the user sends.
7. No LinkedIn Easy Apply automation.

Never ask for, store or repeat a password.

## Where things live

- Everything personal stays in `me/` (or the folder `KIT_HOME` points to): settings, profile, resume source, pack,
  tracker database, downloaded data, built resumes and setup answers. `me/` is never committed.
- Setup answers, drafts and backups live in `me/setup/`. Setup's files (profile, settings, pack, resume source) change
  through `me/setup/answers.yaml` and `engine/setup_write.py`, never by writing them directly.
- The engine, the sector templates and the skill hold no person, employer, school, job code or wage figure.

## Commands

Commands run from this folder. The docs write `python3`; on Windows type `py` instead.
