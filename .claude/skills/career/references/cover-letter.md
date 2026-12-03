# Cover letters

Every fact comes from a claims row; anything else is `[NEEDS INPUT: …]`. No visa content: no status, no
sponsorship, no dates of authorization. The outbound rule in `me/settings.yaml` applies: with `ask`, the letter
leaves `me/` only when the user says so for that application.

## Which one

| Use | When |
|---|---|
| Cover note | A form field or short message; the posting does not ask for a letter |
| Full letter | The posting or the pack's `packet_documents` ask for a cover letter |
| Statements | Academia and research: research statement and teaching statement when `packet_documents` list them |

Read `packet_documents` with `python3 engine/ct.py pack show`.

## Cover note (three sentences)

1. The role and the one reason the user fits it, from the posting's top ask.
2. One proof from claims, with its number or scope as the claim states it.
3. A close asking for the next step.

## Full letter

| Part | Content |
|---|---|
| Hook | Why this employer and this role, from the posting or the employer's own pages; no flattery |
| One proof | One claim told as a short story: the situation, what the user did, the result as the claim states it |
| Fit and gap | Two or three asks the claims meet; one gap named honestly with how the user closes it |
| Close | Availability and the request for a conversation |

Length: one page. Address it to a named person when the posting or the user gives one; otherwise to the hiring
team.

## Research and teaching statements

| Statement | Shape |
|---|---|
| Research | Questions pursued, methods, results from claims (publications, grants as listed), the next agenda and how it fits the department |
| Teaching | Courses taught or supported (from claims), approach with one example, mentoring, courses the user could teach there |

Statements follow the pack's `vocabulary` and the department's own wording. Gaps become `[NEEDS INPUT: …]`.
