# Campaign

## Weekly cadence

Read `weekly_target` (applications and outreach per week) and `milestones` from `me/settings.yaml`.

| When | Do |
|---|---|
| Start of each session | `python3 engine/ct.py due --days 7`: overdue tasks and follow-ups first |
| Each week | Count sends and outreach against `weekly_target`; say plainly if behind and by how much |
| Each week | `python3 engine/ct.py report`: dashboard and playbook page refreshed |
| Before each milestone | Name the milestone and the days left; list what must be done before it |
| After any send or call | Add the follow-up task with its date |

The Today and Overview pages in the web app show the same pace and runway.

## Work-authorization answers

Truthful, short, and by route (`route` in `me/settings.yaml`). The user's own answers live in `me/profile.yaml`.

| Question | Pattern |
|---|---|
| Are you authorized to work in the US? | Answer from the user's current status: yes when they are authorized now |
| Will you now or in the future require sponsorship? | Yes. Always yes for a user who needs H-1B; never shade it |
| Cap-subject route, if they ask more | "I will need H-1B sponsorship through the registration." |
| Cap-exempt route, if they ask more | "I will need H-1B sponsorship. If your organization is cap-exempt, the petition can be filed without the registration. Could you confirm?" |
| Visa type | The user's current status as stated in their profile |

## Application-form rules

| Field | Rule |
|---|---|
| Skill or language level | Honest level; the lower one when in doubt |
| Years of experience | Counted from claims (start and end dates), never rounded up |
| Degree, dates, titles | Exactly as in claims |
| Salary expectation | From the user's own floor in `me/settings.yaml` search, or left for the user |
| Legal attestations | The user answers; Claude never ticks them |
| Free-text questions | Drafted from claims; facts not in claims become `[NEEDS INPUT: …]` |

## Where answers live

| What | Where | Change it with |
|---|---|---|
| Standard answers (authorization, sponsorship, visa type, relocation) | `me/profile.yaml` | `/setup forms` |
| Custom answers for recurring questions | `me/profile.yaml` | `/setup forms` |
| Contact details and links | `me/profile.yaml` | `/setup contact`, `/setup links` |
| Packets for the extension | `me/packets/` | `python3 engine/ct.py packet <posting id> show` |

The extension fills only from the packet and the profile, and submits only packets the user approved. When a fill does not reach the tracker, run `python3 engine/ct.py mira check`: it names the row that is not ok and how to fix it.

## Approval digest

After packets are ready, run `python3 engine/ct.py digest`. Tell the user how many packets wait for approval and send them to http://127.0.0.1:5057/approvals. Only the user approves there; Claude never approves a packet (`ct.py packet <id> approve` refuses and exits 2), and never runs anything that would.

- PURA submits approved Greenhouse, Lever and Ashby packets from the side panel, within the daily cap. Every other ATS stays fill-only: the user submits it.
- Logins are filled by the user's password manager (`automation.password_manager` in `me/settings.yaml`). Claude never types a password.
- The user can revoke an approval on the same page, or with `python3 engine/ct.py packet <posting id> revoke`.
