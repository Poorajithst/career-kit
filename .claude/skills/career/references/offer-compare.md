# Offer comparison

Put every offer side by side, one column per offer, before the user answers any of them. Read the authorization
end date and milestones from `me/settings.yaml`; read the wage levels with `python3 engine/ct.py wage <SOC> <area>`.

| Row | `<employer A>` | `<employer B>` |
|---|---|---|
| Base salary | | |
| Bonus (target and how paid) | | |
| Equity (amount, vesting, cliff) | | |
| Signing bonus (and clawback) | | |
| Start date | | |
| Start date against authorization end | before or after, by how many days | |
| Job code (SOC) the employer will use | | |
| Wage level from `ct.py wage` for that code and area | | |
| Base salary against that level | meets level `<n>` | |
| Route | cap-subject or cap-exempt (confirmed by the employer?) | |
| Written commitment | to register (cap-subject) or to file the petition (cap-exempt), by when | |
| Who pays legal and filing fees | | |
| If not selected in the registration | offer kept, deferred, remote abroad, or ended | |
| Other (location, remote, relocation, benefits) | | |

## Reading it

| Signal | Meaning |
|---|---|
| No written commitment | Treat the sponsorship as unconfirmed; ask with the offer-stage template in [communications](communications.md) |
| Start date after authorization end | A gap in status; take it to the DSO or an attorney before accepting |
| Base below the level for the stated job code | Ask the employer which code and level they will file; the filing must meet the prevailing wage |
| Cap-exempt not confirmed in writing | Not a cap-exempt offer yet |
| The user is asked to pay the H-1B fees | Take it to an attorney; some fees must be paid by the employer |

## Negotiating

Counter with facts: the other offer's numbers (if the user agrees to share them), the wage level for the code, and
the user's claims for the role's top asks. Claude drafts; the user decides and sends. Record the outcome on the
application: `python3 engine/ct.py set applications <id> base_offer=<amount> wage_level=<level> fee_payer=<who>`.
