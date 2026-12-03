# Job sweep

## Division of work

| Claude | The user |
|---|---|
| Finds postings, scores them, drafts the tailored resume and messages | Decides what to apply to |
| Fills forms only from the packet and profile | Signs in, solves any CAPTCHA, presses Submit |
| Logs what happened | Sends every message |

## 1. Script sweep

Run the feeds in `me/sources.yaml` (public feeds only, set up in `/setup targets`):

1. `python3 engine/sweep.py --dry-run` prints what would be added. Read it; drop obvious misses with the user.
2. `python3 engine/sweep.py` adds the new postings with status found.

A failing source is reported and skipped; say which one and move on. The Sweep page in the web app does the same.

## 2. Browser sweep

For the pack's `sites` (`python3 engine/ct.py pack show`, section Sites), and only when the user is present:

- Human pace: open a page, read it, move on. No bulk opening, no rapid paging.
- Use the site's own search and filters. No probing, no guessing URLs, no bypassing a login or a block.
- Stop at any sign-in wall or CAPTCHA and hand it to the user.
- No LinkedIn Easy Apply automation. A LinkedIn posting is found and scored here; the user applies.

Add a posting found by hand:
`python3 engine/ct.py add postings employer_id=<id> title="<title>" url=<url> location="<place>"`
(add the employer first with `python3 engine/ct.py add employers name="<employer>"` if it is new).

## 3. Score

Run every new posting through [jd-intake](jd-intake.md): fit table, sponsor and wage gate, fit score.

## 4. Shortlist

Show the user one table, best first:

| Id | Employer | Title | Location | Fit | Sponsor verdict | Wage line or cap-exempt label | Why |
|---|---|---|---|---|---|---|---|
| `<id>` | `<employer>` | `<title>` | `<place>` | `<1 to 5>` | `<verdict>` | `<level>` or `<label>` | `<one line>` |

The user picks; Claude tailors the picks through the loop on the main playbook page.

## Cadence

Read `weekly_target` in `me/settings.yaml` (applications and outreach per week). Sweep often enough to keep the
shortlist at least that long; say when the week is behind. See [campaign](campaign.md).
