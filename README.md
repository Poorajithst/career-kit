# career-kit

A job-search kit for people who need an employer to sponsor an H-1B, in corporate, academic, healthcare or
research roles. Claude Code runs it. You bring your resume and answer a short setup interview; the kit builds your own
setup from your answers: a claims ledger, tailored resumes, a sponsor list, a job sweep and a local tracker web app.
The kit ships with no one's data in it. Everything about you is created on your machine, in your own `me/` folder.

## Requirements

- Python 3.11 or newer, with `pyyaml`, `jinja2`, `flask`, `python-docx`, `markdown` and `openpyxl`
  (`python3 -m pip install pyyaml jinja2 flask python-docx markdown openpyxl`)
- Google Chrome, Chromium or Microsoft Edge (prints resumes to PDF)
- poppler-utils (`pdfinfo`, `pdftotext`), used to read and check resumes
- Claude Code

Check them with `python3 engine/ct.py doctor`: it lists anything missing and how to install it on your system. The
commands here write `python3`; on Windows type `py` instead.

## Get it

```
git clone <this repository> career-kit
cd career-kit
```

## Set up

Open Claude Code in this folder and run `/setup` (Claude also offers it on its own while setup is not finished).
Claude interviews you one question at a time, in this order:

| Section | What it asks | What it writes in `me/` |
|---|---|---|
| about | Your resume (PDF or DOCX) and "tell me about yourself" | `content/master.yaml`, your claims ledger |
| contact | Name, email, phone, city (taken from the resume; you confirm), and optionally work history, education and languages for forms | `profile.yaml` |
| links | LinkedIn, portfolio, GitHub; Scholar and ORCID; a license lookup (all optional) | `profile.yaml` |
| visa | Your status, work-authorization end date, H-1B history, and your route | `settings.yaml` route and dates |
| targets | Sector, role tracks, locations, remote, pay floor, weekly targets, job feeds | `settings.yaml`, `sources.yaml` |
| pack | Claude drafts your profession pack from public sources, each fact dated; you review it | `pack.yaml` |
| data | You download the DOL files by hand; setup checks and loads them | `data/`, wage table, sponsor list |
| forms | Work authorization, sponsorship, visa type, relocation, travel, what may leave `me/` | `profile.yaml`, `settings.yaml` |
| mira | Installs the PURA autofill extension, connects it to the tracker, and asks whether to customize it | `settings.yaml` |

Then it builds your first resume, tailors one for a sample posting, previews the job sweep and starts the tracker.

Claude never writes these files directly. It records your answers in `me/setup/answers.yaml` and runs
`python3 engine/setup_write.py`, which checks every answer and writes all of it or none of it; a file it replaces
is copied to `me/setup/backups/` first. Setup never asks for a password. To see what is done, run
`python3 engine/setup_write.py --status`; to redo one section, run `/setup <section>` (for example `/setup pack`).

Auto-submit (off by default): `/setup automation` sets whether PURA may submit packets you approved, a daily cap
and your password manager. You approve each packet yourself on the tracker's Approvals page; Claude never does.

## Autofill (PURA)

PURA is a browser extension that fills application forms from your `me/profile.yaml` and reports each fill to the
tracker. It presses Submit only for packets you approved on the tracker's Approvals page, after a 10-second countdown
you can cancel, within your daily cap; auto-submit is off by default. It is a fork of
[Mira](https://github.com/hyunwoo312/mira) by Hyunwoo Kim (MIT).

- Install: run `/setup mira`. You load the prebuilt extension unpacked from the kit's `extension/dist` folder in
  `chrome://extensions` (Edge: `edge://extensions`), so no Node is needed. Claude walks you through each click.
- Check it any time with `python3 engine/ct.py mira check`; it lists what is missing and how to fix it.
- To change PURA's code you need Node and pnpm (`python3 engine/ct.py mira check --code` checks them). Edit only
  `extension/`, then run `pnpm install --frozen-lockfile`, `pnpm test` and `pnpm build` in that folder.

## Where your data lives

Everything personal lives in `me/` at the top of this folder: `settings.yaml` (your goal, dates, weekly targets and
role tracks), `profile.yaml` (application form answers), `content/` (your resume source), the tracker database,
built resumes, packets and job descriptions. `me/` is git-ignored and never committed. To keep it somewhere else,
set the environment variable `KIT_HOME` to that folder.

## Why nothing personal ships

The engine holds no person. Every name, date, goal, job code and track is read from `me/` when it is needed. The
tests run the app as two made-up people, each with their own pack, and check that nothing one of them entered ever
appears in the other's pages or command output; that is how we know nothing is hard-coded.

## Profession packs

A pack tells the kit about your field: which job titles and job codes count, how a good resume in your field is laid
out, and what to know about visas for it. The engine has no field built in. Your pack lives in `me/pack.yaml`; setup
writes it for you from one of four sector templates in `sectors/`: `corporate`, `academia`, `healthcare` and `research`.
Edit it by hand any time, then check it:

```
python3 engine/ct.py pack check            # checks me/pack.yaml and shows what it says
```

The sponsor search, the job sweep, the wage page and the resume builder all read the pack. A missing or broken pack is
reported, never silently replaced. The format is described in `packs/README.md`.

**Wages.** Load wage levels for your job codes from the Department of Labor's OFLC wage library. Download the two files
by hand (the DOL site blocks scripts): `ALC_Export.csv` and `Geography.csv`. Put both in `me/data/oflc/`, then run:

```
python3 engine/ct.py wages-load           # or: ct.py wages-load FOLDER
```

The pack's `wage_source` picks the file: `alc` (the default) reads `ALC_Export.csv`; `acwia` reads `EDC_Export.csv`.
ACWIA is the lower prevailing wage that institutions of higher education, their affiliated nonprofits and nonprofit or
government research organizations may use. The academia and research templates default to it; a pack aimed at
cap-subject employers should keep `alc`. `pack check` shows which source the pack uses.

**Sponsor search.** Put the LCA disclosure `.xlsx` files from the DOL in `me/data/lca/`, then run
`python3 engine/discover.py`. It writes `me/out/sponsor-discovery.md` and `.csv` with two lists: cap-subject employers
(the lottery route; the pack's level rule applies) and cap-exempt employers (no level filter). If your route in
`me/settings.yaml` is cap-exempt, only the cap-exempt list is shown. Cap-exempt is a likely signal: confirm with the
employer before relying on it. A name that only says university or college is a weaker signal (`possibly:`): that
employer is listed in both lists.

**Job sweep.** The sweep reads the feeds in `me/sources.yaml`; the pack's title words decide what is kept. Its
`min_relevance` now defaults to 0, so relevance words only rank postings. RSS and Atom feed fields are described in
`packs/README.md`.

## Run the tracker

```
python3 engine/ct.py init          # create me/tracker.db and load your role tracks
python3 engine/web.py              # http://127.0.0.1:5057
```

Upgrading: `ct.py init` and the web app's start both bring an older `me/tracker.db` up to date, keeping every row.

## Run the tests

```
python3 -m unittest discover -s tests -p "test_*.py"
```

## Platforms

Linux is the tested baseline. macOS should work. Windows is **untested** until one full setup has run on a real
Windows machine.

## Credits

Autofill extension: a fork of [Mira](https://github.com/hyunwoo312/mira) (MIT).

## Licence

MIT. See `LICENSE`.
