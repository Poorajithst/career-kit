# Truth gate

Every resume, CV, cover letter or form line traces to a claims row. This page says which changes keep that true.

## Allowed transforms

| Transform | Example of the move (not of content) |
|---|---|
| Reorder, cut or merge true clauses | Two bullets about the same project become one |
| Internal name to plain function | An in-house tool name becomes what the tool does |
| Count listed items | Items the claims list one by one may be counted |
| A true synonym the posting uses | The posting's word for the same thing, when the claim supports it |
| Spell out an acronym once | Full name first, acronym after |
| A fact the user states this session | Goes into claims first as `candidate_stated`, then into the text |

To add a stated fact:
`python3 engine/ct.py add claims claim="<claim>" value="<value>" source="<where it came from>" status=candidate_stated`

Anything else (a new number, a new scope, a stronger verb, a skill the claims do not show) is not allowed.

## Gaps become questions

When the posting asks for something the claims do not show, write an open question in the draft, not a guess:

`[NEEDS INPUT: did you <do the thing> at <employer>, and how often?]`

The user answers; the answer becomes a claims row; then the line is written. Never estimate a number.

## Never on the resume

Visa status, sponsorship need, salary, age or birth date, photo, marital status or family, and internal codes
(project codes, ticket ids, employee ids).

## Status verbs

| Verb | Allowed when |
|---|---|
| led, managed, owned | The claims row shows the user owned that scope (team, budget, program) |
| built, delivered, launched | The work shipped and the claims row says so |
| contributed to, supported, partnered on | The work was shared, or the user's part is not stated as owned |
| designed, analyzed, wrote | The claims row names the user doing it |

When unsure, use the weaker verb and ask.

## Field vocabulary

Read the pack's `vocabulary` (verbs and terms) with `python3 engine/ct.py pack show`. Prefer those words when they
are true for the claim. A vocabulary word never adds a fact: it only names one the claims already hold.
