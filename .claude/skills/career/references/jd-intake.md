# Posting intake

Read the whole posting, then the claims (`python3 engine/ct.py ls claims`) and the pack
(`python3 engine/ct.py pack show`). Save the posting text under `me/jd/` so the packet can cite it.

## 1. Fit table

One row per ask in the posting. The pack's credentials come first as must-have rows.

| Ask | Required or Preferred | Evidence (claims id) | Met, Partial or Gap |
|---|---|---|---|
| `<credential from the pack>` | Required | `<claims id>` or none | Met |
| `<ask from the posting>` | Preferred | `<claims id>` | Partial |

A row with no claims id is a Gap, however likely the user is to have it. Ask; do not assume.

## 2. Sponsor and wage gate

Read `route` from `me/settings.yaml`. With `both`, run both columns and say which one the employer falls under.

| Check | `cap_subject` | `cap_exempt` |
|---|---|---|
| Sponsor evidence | The employer's H-1B filings for this kind of role (`python3 engine/discover.py`, the Employers page) | A cap-exempt label (university, affiliated hospital, nonprofit research) is a signal only |
| Label meaning | Filings, not size or fame | `possibly: … confirm` and `likely` are never a yes; only the employer's own page or a DSO/attorney makes it yes |
| Wage | `python3 engine/ct.py wage <SOC> <area>` gives the level line (its first line names the wage source); compare the posted pay with it. If `pack show` says ACWIA, the level read is overstated for cap-subject employers, which file at ALC levels: say so and treat it as an upper bound of the required level (the ALC level for that wage may be lower) | Note the level; no level filter |
| Pass when | The pay reaches a level the pack accepts (`python3 engine/ct.py pack check` lists them) | The user has confirmed, or plans to confirm, cap-exempt status with the employer |

Skip at once, whatever the fit: the posting says no sponsorship, requires citizenship or permanent residence, or
requires a security clearance. Record the reason in the posting's notes.

## 3. Fit score and action

| Score | Meaning | Action |
|---|---|---|
| 5 | Every required ask Met; gate passed | Tailor today |
| 4 | One required ask Partial; gate passed | Tailor; name the gap in the cover note |
| 3 | Several Partial, or the gate is unclear | Ask the user; check the gate first |
| 2 | A required ask is a Gap | Skip unless the user says otherwise |
| 1 | Wrong field or level, or the gate failed | Skip |

Record it: `python3 engine/ct.py set postings <id> fit=<n> status=tailoring` (or `status=skipped`).

## 4. Keyword triage

Take the posting's repeated words and the pack's `vocabulary` terms. Sort each one:

| Keyword | Group | Claims id | Action |
|---|---|---|---|
| `<term>` | True and present | `<id>` | Keep |
| `<term>` | True but missing | `<id>` | Add through the truth gate |
| `<term>` | Not true | none | Left out; never added |

The "true but missing" rows go to [truth-gate](truth-gate.md) before any edit.
