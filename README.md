# career-kit

A job-search kit for people who need an employer to sponsor an H-1B, in corporate, academic, healthcare or
research roles. Claude Code runs it. You bring your resume and answer a short setup interview; the kit builds your own
setup from your answers: a claims ledger, tailored resumes, a sponsor list, a job sweep and a local tracker web app.
The kit ships with no one's data in it. Everything about you is created on your machine, in your own `me/` folder.

## Requirements

- Python 3.11 or newer, with `pyyaml`, `jinja2`, `flask`, `python-docx` and `markdown`
  (`python3 -m pip install pyyaml jinja2 flask python-docx markdown`)
- Google Chrome or Chromium (prints resumes to PDF)
- poppler-utils (`pdfinfo`, `pdftotext`), used to check built resumes
- Claude Code

## Get it

```
git clone <this repository> career-kit
cd career-kit
```

## Set up

Open Claude Code in this folder and run `/setup`. *(Coming in Plan 3: the setup interview.)*
Setup asks for your resume, a few lines about you, your links, your visa route and dates, and the roles you want,
and writes everything into `me/`.

## Where your data lives

Everything personal lives in `me/` at the top of this folder: `settings.yaml` (your goal, dates, weekly targets and
role tracks), `profile.yaml` (application form answers), `content/` (your resume source), the tracker database,
built resumes, packets and job descriptions. `me/` is git-ignored and never committed. To keep it somewhere else,
set the environment variable `KIT_HOME` to that folder.

## Why nothing personal ships

The engine holds no person. Every name, date, goal, job code and track is read from `me/` when it is needed. The
tests run the app as two made-up people and check that nothing one of them entered ever appears in the other's
pages or command output; that is how we know nothing is hard-coded.

## Run the tracker

```
python3 engine/ct.py init          # create me/tracker.db and load your role tracks
python3 engine/web.py              # http://127.0.0.1:5057
```

## Run the tests

```
python3 -m unittest discover -s tests -p "test_*.py"
```

## Platforms

Linux is the tested baseline. macOS should work. Windows is **untested** until one full setup has run on a real
Windows machine.

## Credits

Autofill extension: a fork of [Mira](https://github.com/hyunwoo312/mira) (MIT). *(Added in Plan 4.)*

## Licence

MIT. See `LICENSE`.
