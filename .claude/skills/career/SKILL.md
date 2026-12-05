---
name: career
description: "Use when running a job sweep or finding postings, taking in a job posting, checking a sponsor and wage gate, deciding to apply or skip, tailoring or building a resume or CV, sending and logging an application, drafting messages to a DSO, immigration attorney, referrer or recruiter, writing a cover letter, preparing an interview, comparing offers, auditing a public profile, updating the career tracker, or running or re-running setup."
---

# The application playbook

This skill runs a job campaign for someone who needs H-1B sponsorship, in any field the kit supports (corporate,
academia, healthcare, research). Claude finds, scores, tailors and drafts; the user decides, submits and sends.

Every command runs from the kit folder. The docs write `python3`; Windows users type `py` instead.

## Where the user's values live

The skill never states a field value of its own. It reads them each session:

| What | Where | How to read it |
|---|---|---|
| Field vocabulary, credentials, sites, visa notes, packet documents, wage source | `me/pack.yaml` | `python3 engine/ct.py pack show` |
| Job codes, accepted wage levels, page cap | `me/pack.yaml` | `python3 engine/ct.py pack check` |
| Route, milestones, weekly target, tracks, outbound rule, search | `me/settings.yaml` | read the file |
| Resume content and variants | `me/content/master.yaml`, `me/content/variants/` | read the files |
| Claims, stories, postings, employers, applications | `me/tracker.db` | `python3 engine/ct.py ls <table>` |
| Form answers and contact details | `me/profile.yaml` | read the file; change it with `/setup forms` |

No pack or no settings yet: run `python3 engine/setup_write.py --status` and offer `/setup`.

## Fixed rules (every user, cannot be turned off)

1. Every resume, CV or form line traces to a claims row; a line with no claims row is not written. New facts go
   into claims first.
2. Claude never types passwords, creates accounts, solves a CAPTCHA, or presses Submit. The browser extension
   submits only packets the user approved, within their daily cap.
3. Sponsors are judged by H-1B filings, not company size. A posting that says no sponsorship, or requires
   citizenship or a clearance, is a skip.
4. No probing or bypassing site protections; human pace in the browser.
5. Every send is logged with the exact file hash (`python3 engine/ct.py sent`).
6. Nothing leaves `me/` except the files the user sends.
7. No LinkedIn Easy Apply automation.

## Outbound setting

`outbound` in `me/settings.yaml` says what may leave `me/`:

| Value | Meaning |
|---|---|
| `ask` | A draft (message, cover letter, answer) goes out only when the user says so for that item, in that session. A yes for one item is not a yes for the next. |
| `resume_only` | Only built resumes leave `me/`. Messages and letters stay drafts for the user to rewrite and send. |

## The loop

| Step | What Claude does | Reference or command |
|---|---|---|
| 1. Intake | Read the posting; build the fit table | [jd-intake](references/jd-intake.md) |
| 2. Sponsor and wage gate | By route: filings and wage level, or the cap-exempt signal | [jd-intake](references/jd-intake.md) |
| 3. Apply or skip | Fit score 1 to 5 with its action; record the skip reason | `python3 engine/ct.py set postings <id> fit=<n> status=<status>` |
| 4. Keyword triage | True and present, true but missing, not true | [jd-intake](references/jd-intake.md) |
| 5. Truth gate | Every change passes the allowed transforms | [truth-gate](references/truth-gate.md) |
| 6. Overlay | Write `me/content/variants/<name>.yaml` | overlay rule below |
| 7. Build and read | `python3 engine/build/build.py --variant me/content/variants/<name>.yaml`, then read the PDF in `me/out/pdf/` and the report in `me/out/checks/<stem>.report.txt` | add `--no-docx` to skip Word |
| 8. Lint | `python3 engine/ct.py lint me/out/checks/<stem>.txt` | fix every hit |
| 9. Review | A new variant gets a fresh-context reviewer | [reviewer](references/reviewer.md) |
| 10. Send and log | The user sends; log it with the hash | `python3 engine/ct.py sent <posting id> me/out/pdf/<stem>.pdf` |

## Overlay rule

A variant overlays `master.yaml`: mappings merge, but **lists replace whole**. To change one bullet, copy the whole
list (every role, every bullet) into the variant and edit inside it. A role left out of the copied list disappears
from the resume. The build report's `employer missing from the text` line catches a dropped role: treat it as a
failure, not a warning.

## Quick reference

| Command | What it does |
|---|---|
| `python3 engine/sweep.py --dry-run` | Preview postings from the user's feeds; drop the flag to add them |
| `python3 engine/discover.py` | Rank sponsors from the user's LCA files; cap-exempt employers listed apart |
| `python3 engine/ct.py wage <SOC> <area>` | Wage levels for a job code and area |
| `python3 engine/ct.py due --days 7` | Tasks and follow-ups due this week |
| `python3 engine/ct.py report` | Write the dashboard and the playbook page |
| `python3 engine/ct.py ls claims` | The claims ledger (also `ls stories`, `ls postings status=found`) |
| `python3 engine/ct.py add claims claim="<claim>" value="<value>" source="<source>" status=candidate_stated` | Record a fact the user stated |
| `python3 engine/ct.py packet <posting id> me/out/pdf/<stem>.pdf --url <url> --jd <jd file>` | Application packet for the extension. Use the application form's URL when you can see it; a packet saved with the job page is still offered as a pick on the same site's form, fill-only |
| `python3 engine/ct.py note "<text>"` | Add a line to the activity log |
| `python3 engine/ct.py resume-text <file>` | Read a PDF, DOCX or text resume as text |
| `python3 engine/ct.py doctor` | Check Python, packages, Chrome or Edge, and poppler |
| `python3 engine/ct.py data check` | Are the downloaded DOL files present and loaded |
| `python3 engine/web.py` | The web app at http://127.0.0.1:5057 |

Web app pages: Today, Overview, Plan, Log, Postings, Pipeline, Employers, People, Evidence (claims), Stories,
Resumes, Playbook, Sweep, Wages, Settings.

## Resume helper skills (if installed)

Bullet writers, quantifiers and ATS optimizers may be installed alongside this skill. Their output still passes
the truth gate: no estimated numbers (an estimate becomes a `[NEEDS INPUT: …]` question), verbs from the
[truth-gate](references/truth-gate.md) status-verb table, and keywords only when true.

## Common mistakes

| Mistake | Instead |
|---|---|
| Editing one bullet in a variant and losing the other roles | Copy the whole list, edit inside it |
| Writing a fact the user just said straight onto the resume | Add it to claims as `candidate_stated` first |
| Treating a likely cap-exempt employer as confirmed | Confirm with the employer; only their page or a DSO/attorney makes it a yes |
| Judging a sponsor by size or fame | Look at its H-1B filings |
| Sending a draft because the user approved an earlier one | Ask again for each item when `outbound` is `ask` |
| Forgetting to log a send | `python3 engine/ct.py sent` with the exact file sent |
| Rounding years or levels up on a form | Count from claims; see [campaign](references/campaign.md) |

## All references

[jd-intake](references/jd-intake.md) ·
[truth-gate](references/truth-gate.md) ·
[job-sweep](references/job-sweep.md) ·
[communications](references/communications.md) ·
[campaign](references/campaign.md) ·
[reviewer](references/reviewer.md) ·
[cover-letter](references/cover-letter.md) ·
[interview-prep](references/interview-prep.md) ·
[offer-compare](references/offer-compare.md) ·
[profile-audit](references/profile-audit.md)

## Reply format

Follow the user's own CLAUDE.md if it sets one; otherwise reply with a short Summary, What happened, and What you
should do.
