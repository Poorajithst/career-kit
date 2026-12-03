# Interview preparation

Stories live in the tracker: `python3 engine/ct.py ls stories` (the Stories page in the web app). Each story names
its claims ids, so every number in an answer traces to a claim.

## Map the interview

| Competency (from the posting) | Likely question | Story id | Gap |
|---|---|---|---|
| `<competency>` | `<question>` | `<story id>` | none, or what is missing |

A competency with no story: draft a skeleton with the user
(`python3 engine/ct.py add stories title="<title>" competencies="<competency>" status=skeleton`) and fill it from
claims. A story with no claims behind it is not told.

## Three lengths for each story

| Length | Shape |
|---|---|
| 2 minutes | Situation, task, action (most of the time), result as the claim states it, what the user learned |
| 60 seconds | One line of situation, two of action, one of result |
| 15 seconds | The result and the user's part, in one sentence |

## Standard answers

| Question | Built from |
|---|---|
| Tell me about yourself | Present role, one result, why this role (60 seconds) |
| Why this employer | The posting and the employer's own pages |
| A failure or conflict | A story with a real setback and what changed after |
| Strengths and a weakness | Claims for the strengths; a true weakness with the step being taken |
| Questions for us | The table below |

## Questions to ask

| Interviewer | Ask about |
|---|---|
| Recruiter | Process, timeline, who decides, the team's sponsorship history |
| Hiring manager | The first months' goals, how success is measured, the team's hardest problem |
| Peer | How work is shared, a typical week, what they would change |
| Senior leader | Where the group is heading, what they need from this role |

## Sponsorship question

Answer by route (`route` in `me/settings.yaml`), truthfully and briefly; the wording is in
[communications](communications.md) under the first recruiter call. Raise it with the recruiter, not in a
technical round, unless asked.
