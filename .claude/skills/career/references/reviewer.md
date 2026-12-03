# Reviewer check

A new variant (not a rebuild of one already reviewed) gets one review by a fresh-context reader before the user
sends it. The reviewer has not seen the tailoring conversation, so it cannot be anchored on it.

## Brief for the reviewer

Give the reviewer these, and nothing else:

| Input | Where |
|---|---|
| The built text | `me/out/checks/<stem>.txt` (and the PDF in `me/out/pdf/` for layout) |
| The posting | the saved posting text in `me/jd/` |
| The claims | `python3 engine/ct.py ls claims` |
| The pack's resume rules and sector | `python3 engine/ct.py pack check` and `python3 engine/ct.py pack show` |

Role to give it: "You are a hiring reviewer in `<sector>` for `<title>`. Read the resume as that reviewer would.
Report findings only; do not rewrite."

## Checks

| Check | Fails when |
|---|---|
| Every line traces to a claim | A number, scope, title or date has no claims row, or is stronger than the row |
| Page cap | Over the pack's page cap |
| Sections | A section the pack requires is missing, or the order differs from the pack |
| Field conventions | `cv` format: not in CV order (education, appointments, publications and so on as the pack lists); healthcare: licenses missing or without state and status |
| Verbs | led or managed without owned scope in claims (see [truth-gate](truth-gate.md)) |
| No visa content | Visa status, sponsorship, salary, age, photo or marital status appears |
| Posting match | A required ask that claims support is not visible in the top third |
| Build report | `me/out/checks/<stem>.report.txt` lists a problem, including `employer missing from the text` |

## Findings format

| Severity | Line | Finding | Fix |
|---|---|---|---|
| Critical | `<line text>` | Untraceable claim, visa content, or a dropped role | Remove or trace to a claim |
| High | `<line text>` | Required ask hidden, page cap, verb stronger than claims | `<fix>` |
| Medium | `<line text>` | Order, wording, a keyword that is true but missing | `<fix>` |

Fix every Critical and High, rebuild, and lint again before the user sends.
