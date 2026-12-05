---
description: "Set up the career kit for a new user, or re-run one setup section: /setup, or /setup about, contact, links, visa, targets, pack, data, forms, mira, automation or tracker."
argument-hint: "[about | contact | links | visa | targets | pack | data | forms | mira | automation | tracker]"
---

# Setup interview

You are setting up this kit for the person in front of you: someone who needs H-1B sponsorship in a corporate,
academic, healthcare or research role. You interview them and record their answers. You never write their files
under `me/` yourself: you fill `me/setup/answers.yaml` one section at a time and run `engine/setup_write.py`, which
checks the answers and writes everything (all or nothing, old copies kept in `me/setup/backups/`).

Every command runs from the kit folder. These steps write `python3`; on Windows type `py` instead.

Arguments: `$ARGUMENTS`

## 1. Start

1. Run `python3 engine/ct.py doctor`. For any line marked `MISSING`, stop and help the user fix it with the `fix:`
   text on that line (it names the install step for their OS). Run it again until nothing is missing.
2. Run `python3 engine/setup_write.py --status`. It prints one row per section: `done`, `missing` or `optional`.
   It exits 0 when nothing required is missing, else 2.
3. Pick where to start:
   - `$ARGUMENTS` names a section (`about`, `contact`, `links`, `visa`, `targets`, `pack`, `data`, `forms`, `mira`, `automation`): run only
     that section, then stop and show `--status` again. Re-running a section is safe: the old file is backed up,
     no claim is duplicated, and a claim the user already verified is never changed.
   - `$ARGUMENTS` is `tracker`: run `python3 engine/ct.py init`, then stop.
   - `$ARGUMENTS` is anything else: list the section names above and ask which one they meant.
   - No arguments: run only the sections `--status` shows as `missing`, in the interview order below. Skip every
     section that is `done`: do not ask its questions again or write it again. On a fresh setup (nothing done
     yet), ask the optional **links** section too.
   - A missing `tracker` row: run `python3 engine/ct.py init` on its own, whether or not the first build is due.
   - The user stopped at the rarely-sponsored warning before (the pack is `missing` and the `pack` section of
     `me/setup/answers.yaml` has `rare_ack: false`): first ask whether they want to revisit that decision. Only on a
     yes, show the warning again and run **pack**; on a no, skip **pack** (and **data**, which needs it) and go on.
   - When the last missing section is done (or the user put **data** off), do the first build, once: only if it
     has not been done yet, that is, there is no built resume in `me/out/pdf/`. It needs a pack: with none, skip
     it, tell the user it was skipped because there is no pack (the resume builder reads the pack's layout rules),
     and say `/setup pack` brings it back.
4. On a fresh setup (nothing done yet), before the first question, show the fixed rules once, in full. Tell the
   user they apply to everyone and cannot be turned off. If they ask to turn one off, say no and explain why that
   rule exists.

Interview order: **about**, **contact**, **links**, **visa**, **targets**, **pack**, **data**, **forms**, **mira**, **automation**, then the
first build.

## Fixed rules (shown once, cannot be turned off)

1. Every resume, CV or form line traces to a claims row; a line with no claims row is not written. New facts go
   into claims first.
2. Claude never types passwords, creates accounts, solves a CAPTCHA, or presses Submit. The browser extension
   submits only packets the user approved, within their daily cap.
3. Sponsors are judged by H-1B filings, not company size. A posting that says no sponsorship, or requires
   citizenship or a clearance, is a skip.
4. No probing or bypassing site protections; human pace in the browser.
5. Every send is logged with the exact file hash.
6. Nothing leaves `me/` except the files the user sends.
7. No LinkedIn Easy Apply automation.

**Passwords.** Setup never asks for a password, and no password is ever written into the answers file or anywhere
under `me/`. If the user offers one, decline it and do not repeat it back.

## 2. How every section runs

- **One question at a time.** Ask, wait for the answer, then ask the next. Offer what you already know (from the
  resume or an earlier answer) as a suggestion the user can accept or correct.
- When a section's answers are complete, write **only that section** into `me/setup/answers.yaml` (create the file
  with `answers_version: 1` the first time; keep the sections already there).
- Run `python3 engine/setup_write.py --section <name> --dry-run`. Show the user, in plain words, what will be
  written and the `would write` lines it prints. Ask them to confirm.
- On a yes, run `python3 engine/setup_write.py --section <name>` (no `--dry-run`) and show its output.
- Exit codes: 0 written (with `--dry-run`, only the plan printed); 1 problems, nothing written: each line reads
  `<section>.<field.path>: <problem>`; fix the answers file (asking the user where the fix is theirs to make) and
  dry-run again; 3 stop for the user's call (see **pack**). Show any `warning:` line to the user word for word.
- Never edit files under `me/` by hand to get past a problem, and never invent an answer the user did not give.

## 3. The answers file

`me/setup/answers.yaml` has this shape. Everything in angle brackets, `YYYY-MM-DD`, `name@example.com` and
`https://example.com/...` is a placeholder for the user's own answer. A section may be left out until its turn.
The writer rejects keys it does not know and says which keys it accepts.

```yaml
answers_version: 1
about:
  owner: "<full name as on the resume>"
  resume_file: "<resume file name, without folders>"
  stated_on: YYYY-MM-DD                    # the day of the interview
  content:                                 # the resume as it is, in the master.yaml shape
    meta: {as_of: YYYY-MM-DD}
    header:
      name: "<full name>"
      headline: "<headline from the resume>"
      contact: ["name@example.com", "<phone>", "<city, state>"]
    summary: "<summary from the resume>"
    skills:
      - {label: "<label>", detail: "<skills, as written>"}
    experience:
      - employer: "<employer>"
        location: "<city, state>"
        positions:
          - title: "<title>"
            dates: "<start> – <end or Present>"
            groups:
              - bullets:
                  - {lead: "<short lead>", text: "<the bullet, as written>"}
    education:
      - {degree: "<degree>", school: "<school>", year: <year>}
  facts:                                   # from "tell me about yourself"; each becomes a claim
    - {claim: "<short name>", value: "<what the user said>", status: candidate_stated}
    - {claim: "<short name>", value: "<something unclear>", status: pending}
contact:
  firstName: "<first name>"
  lastName: "<last name>"
  email: name@example.com
  phone: "<phone>"
  city: "<city>"
  state: "<state>"
  country: "<country>"
  workExperience:                          # optional
    - {company: "<employer>", title: "<title>", location: "<city, state>", startMonth: <1-12>,
       startYear: <year>, current: true}
  education:                               # optional
    - {school: "<school>", degree: "<degree>", fieldOfStudy: "<field>", gradYear: <year>}
  languages:                               # optional
    - {language: "<language>", proficiency: "<Native, Fluent, Advanced, Intermediate or Basic>"}
links:                                     # all optional; https:// addresses only, or null
  linkedin: https://example.com/...
  portfolio: null
  github: null
  scholar: null
  orcid: null
  licenseLookup: null
visa:
  status: "<the permit they hold now, in their words>"
  authorization_end: YYYY-MM-DD            # or null
  cap_counted: false                       # true if counted against the H-1B cap in the last six years
  route: cap_subject                       # cap_subject, cap_exempt or both: the user's confirmed choice
  start: YYYY-MM-DD                        # optional; default today
targets:
  sector: corporate                        # corporate, academia, healthcare or research
  tracks: ["<role track>"]
  locations: ["<city, state>", "Remote"]
  remote: true
  pay_floor: null                          # yearly whole number, or null
  weekly_target: {applications: <n>, outreach: <n>}   # optional
  goal: null                               # optional, the user's own words
  sources: []                              # job feeds, see targets below
pack:
  file: pack-draft.yaml                    # next to the answers file
  rare_ack: false
forms:
  standard: {workAuthorization: true, sponsorshipNeeded: true, visaType: "<a VISA_TYPES label>",
             willingToRelocate: true}
  custom:
    - {match: "<words in the form question>", answer: "<the user's answer>"}
  approved: false
  outbound: ask                            # ask or resume_only
mira:
  install: true                            # false: not now; nothing else allowed
  browser: chrome                          # chrome or edge
  customize: settings                      # no, settings or code
  switches:                                # only with settings or code; only keys PURA has
    skipEeo: true
    overlayDismissMs: 15000                # 4000, 8000, 15000 or null
automation:
  auto_submit: false                       # true only if the user asked for it
  daily_cap: 5                             # 1 to 10; leave out to get 5
  password_manager: browser                # a label only: see the automation section
```

## 4. The sections

### about

1. Ask for their resume file (PDF or DOCX). Read a PDF directly. For a DOCX, run
   `python3 engine/ct.py resume-text <file>` and read its output.
2. Copy the resume into `about.content` as it is: same employers, titles, dates and bullets, no rewording, nothing
   added. Tailoring comes later, through the claims ledger. `owner` is the name on the resume; `resume_file` is the
   file name only; `stated_on` is today.
3. Ask: "Tell me about yourself, in your own words: work, results, anything the resume leaves out." Each fact
   becomes an `about.facts` entry with `status: candidate_stated`. Anything unclear (a number they are not sure of,
   a date they cannot place) goes in with `status: pending`, and you say it will need checking.
4. Fill the section, dry-run, confirm, write. Every resume line and fact becomes a claims row.

### contact

Take name, email, phone and city from the resume and confirm each with the user. `workExperience`, `education`
and `languages` are optional; they help fill application forms. Write the section.

### links

All optional. Ask for LinkedIn, a portfolio and GitHub. For academia and research, also ask for Google Scholar and
ORCID. For healthcare, ask for the public license lookup page that shows their license. Each link must start with
`https://`; the writer refuses `http://`. Leave out anything they do not have. Write the section.

### visa

1. Ask, one at a time: their current status (for example F-1 OPT, F-1 STEM OPT, H-1B, H-4 EAD); the last day of
   their current work authorization (`authorization_end`, or null if none or not known); which sector they aim at,
   if the resume does not make it clear; and whether they were counted against the H-1B cap in the last six years
   (for example a cap-subject H-1B approved in that time); a cap-exempt H-1B (university or affiliated employer)
   does not count — an attorney confirms. Record that answer as `cap_counted`.
   Grace periods are not work authorization: do not count them. Dates they are unsure of are for their DSO.
2. Suggest a route with this table. The user confirms; record their choice, not the suggestion.

| Situation | Suggest | Say |
|---|---|---|
| Already counted against the H-1B cap | `both` | A new employer may be able to file without the lottery; confirm with an immigration attorney. |
| Aiming at academia, research or healthcare | `both` | Some employers there may be cap-exempt; each employer confirms that itself, with the user's DSO or attorney. |
| Aiming at corporate | `cap_subject` | The lottery route, with a sponsoring employer. |

   `cap_exempt` alone means the user will search only employers that may be cap-exempt. The kit only flags likely
   ones; whether an employer is cap-exempt is for that employer, a DSO or an attorney to confirm.
3. Say in one line that other routes exist (O-1, TN, E-3, J-1 waivers) but this kit covers H-1B only.
4. Write the section. Read any warning about the dates with the user; it names who to talk to.

### targets

1. Ask, one at a time: the sector (`corporate`, `academia`, `healthcare` or `research`); the role tracks they want
   (one or more short names); locations; whether remote counts; a yearly pay floor (or none); a weekly target for
   applications and outreach (or the default); and a goal in their own words (or the default the writer builds).
2. `sources` lists job feeds for the sweep. Add only feeds an employer publishes for anyone to read, found from the
   employer's own careers page at human pace; never guess board, tenant or site names. Each entry needs `employer`
   and `kind`, one of `greenhouse` (`board`), `lever` (`company`), `ashby` (`board`), `workday` (`host`, `tenant`,
   `site`), `amazon` (`queries`) or `rss` (`url`, starting with `http://` or `https://`). Empty is fine; feeds can
   be added later. The fields are described in `packs/README.md`.
3. Write the section.

### pack

1. Research the user's profession from public sources at human pace: official occupation pages (job codes and
   titles), the DOL wage library, USCIS pages, and professional bodies for licenses. No probing of employer sites.
2. Draft `me/setup/pack-draft.yaml`: start from `sectors/<sector>.yaml` (its defaults and required fields) and
   the format in `packs/README.md`. Every fact goes into `sources_cited` with its address and the date you read it.
   Pay figures such as `blank_level_floor` are the user's call; propose, explain, and let them decide.
   When the route is `cap_subject` or `both`, explain the two wage sources in one or two sentences: ALC
   (`ALC_Export.csv`) holds the levels cap-subject employers file at; ACWIA (`EDC_Export.csv`) holds the lower
   levels cap-exempt institutions may use. Let the user choose, and recommend `alc` unless they will apply mostly
   to cap-exempt employers. Write their choice into the draft's `wage_source`.
3. Run `python3 engine/ct.py pack check me/setup/pack-draft.yaml`. Fix every problem it lists. Show the user what
   it says and walk them through the draft; they edit what they want, and you check again.
4. If `visa_notes.h1b_fit` is `rare`, `pack check` prints a warning. Say plainly, before going further, that this
   profession rarely gets H-1B sponsorship. Then set `pack: {file: pack-draft.yaml, rare_ack: false}` and dry-run.
5. Exit 3 means the profession is rarely sponsored: read the pack's `visa_notes` with the user (run
   `python3 engine/ct.py pack show me/setup/pack-draft.yaml`) and stop for their call. Set `rare_ack: true` only if
   they choose to go on; otherwise end setup here and say they can come back with `/setup pack`.
6. Write the section.

### data

1. Run `python3 engine/ct.py data check`. For each `MISSING` line, give the user the download page and the folder
   from its `fix:` text: the LCA disclosure files go in `me/data/lca/`, the OFLC wage files in `me/data/oflc/`.
   The DOL sites block scripts, so the user downloads these by hand.
2. Ask whether they want to download the files now or later. If later, the data step can wait: say they can come
   back with `/setup data` once the files are in place, and go on to **forms**. The sponsor list and wage checks
   stay empty until then.
3. If now, wait until the user says the files are in place. Run `python3 engine/ct.py data check` again.
4. Run `python3 engine/ct.py wages-load`, then `python3 engine/discover.py`, and show where the sponsor list was
   written. Remind the user that a cap-exempt mark in the list is a likely signal for the employer to confirm.

### forms

1. Ask, one at a time: are they authorized to work in the US now (`workAuthorization`); will they need sponsorship
   (`sponsorshipNeeded`); the visa type forms should show (`visaType`, one of the `VISA_TYPES` labels in
   `engine/autofill.py`, matching their current status); relocation (`willingToRelocate`,
   `needsRelocationAssistance`); travel (`willingToTravel`). The accepted keys and labels are `STANDARD_KEYS` in
   `engine/autofill.py`; the writer refuses any other. Languages are not a forms key: they live in `contact.languages`, so to change them, write the
   contact section again.
2. Questions their forms ask often that `standard` does not cover go in `custom` as `{match, answer}` entries.
   Answers about their record (years, degrees, languages) must trace to a claims row: a new fact goes into
   `about.facts` and the about section is written again first.
3. EEO questions (gender, race, ethnicity, veteran or disability status and the like) are never stored. The user
   answers them by hand on each form. The writer refuses them.
4. Ask for the outbound choice: `ask` (each draft goes out only when they say so for that item) or `resume_only`
   (only built resumes leave `me/`; messages stay drafts for them to rewrite and send).
5. Write the section with `approved: false`. Ask the user to read `me/profile.yaml`. Only after they have read it
   and said yes, set `approved: true` and write the section again.

### mira

PURA is the browser extension that fills application forms from `me/profile.yaml` and reports each fill to the
tracker. Nothing is typed twice. Claude does not click in the browser: give the user each step, one at a time, and
wait for them to say it is done.

**8a. Install.**

1. Run `python3 engine/ct.py doctor`. Its `chrome` row must be ok (Chrome or Edge). Ask which of the two the user
   will install PURA in; that is the `browser` value (chrome | edge).
2. The web app refuses to start without `tracker.db`. Run `python3 engine/setup_write.py --status`; if its
   `tracker` row is missing, run `python3 engine/ct.py init` first. Then start the tracker with
   `python3 engine/web.py` and leave it running in the background. Run `python3 engine/ct.py mira check` and
   confirm the `extension`, `web` and `profile` rows are ok. For a `MISSING` row among those three, give its
   `fix:` text and run it again. The `token` and `connected` rows are expected to be missing until step 4.
3. Give the user these clicks, one at a time, waiting for each: open `chrome://extensions` (Edge:
   `edge://extensions`); turn on Developer mode; choose Load unpacked; pick this kit's `extension/dist` folder.
4. Run `python3 engine/ct.py autofill-token` to create the token. Ask the user to run
   `python3 engine/ct.py autofill-token --show` in their own terminal window (not through Claude, not with `!`),
   copy the token, and in PURA open Settings, then Tracker, paste it, press Save token, then Test connection. Never
   ask for the token in the chat. If they share it anyway, tell them to run `python3 engine/ct.py autofill-token
   --rotate` and repeat this step with the new token. Never read, open or print `me/.autofill_token` or
   `me/.api_token` yourself.
5. Run `python3 engine/ct.py mira check` until the `connected` row is ok; on any `MISSING` row give its `fix:`
   text. When it is ok, report success with the connection time it shows.

**8b. Customize.** Ask: "Do you want to customize PURA?" and offer three levels:

| Level | Meaning |
|---|---|
| **no** | Kit defaults. |
| **settings** | Switches only, no code. |
| **code** | Changes to PURA itself, in the user's own copy. |

- **settings:** propose switches from earlier answers and ask about one switch at a time. For example `skipEeo:
  true` when the user wants to answer EEO questions by hand, and `skipSalary: true` when `forms.standard` has no
  salary. The accepted keys are `hideOverlay`, `overlayDismissMs`, `skipEeo`, `skipSalary`, `saveApplications`,
  `mlDisabled` and `verboseLogging`. Form answers come from `me/profile.yaml`. Fill `customize: settings` and
  `switches`, then write the section as in **Record the choice** below. Then run
  `python3 engine/ct.py mira check`, show the switch lines it prints (for example set "Skip EEO questions" to on),
  and ask the user to set each one in PURA, Settings.
- **code:** run `python3 engine/ct.py mira check --code`; for a `node` or `pnpm` row that is not ok, give the line it
  prints. Claude edits only files under `extension/`. From `extension/`, run `pnpm install --frozen-lockfile`,
  `pnpm test` and `pnpm build`. Then ask the user to press reload on PURA in `chrome://extensions`, and run
  `python3 engine/ct.py mira check` again. Changes stay in the user's copy; never push them. Sites without a
  dedicated scanner (Taleo, PeopleAdmin, Interfolio) are filled on a best-effort basis, and the fill report lists
  what it left.

**Record the choice.** Every path ends with the `mira` section written through
`python3 engine/setup_write.py --section mira` (dry-run, confirm, write, as in section 2), so `--status` shows it
done. The section holds `install`, and when installed `browser` (chrome | edge, from 8a step 1), `customize` and,
for settings only, `switches`:

| Path | Section |
|---|---|
| install, customize **no** | `install: true`, `browser`, `customize: no` |
| install, customize **settings** | `install: true`, `browser`, `customize: settings`, `switches` |
| install, customize **code** | `install: true`, `browser`, `customize: code` |
| not now | `install: false` |

**Not now.** If the user does not want PURA yet, write `install: false` as above and say they can come back with
`/setup mira`.

### automation

Step 9: whether PURA may press Submit for packets the user approved, how many a day, and which password manager
fills logins. One question at a time. Auto-submit is **off** unless the user turns it on.

Before the first question, say in plain words:

- Claude never presses Submit and never approves a packet. The user approves each packet on the tracker's
  Approvals page.
- PURA submits only Greenhouse, Lever and Ashby forms.
- PURA stops for a CAPTCHA, an empty required field, a legal attestation, or anything it did not fill from the
  packet or the profile.
- A 10-second countdown in the side panel can be cancelled.

1. "Do you want PURA to press Submit for packets you approve? It is off unless you turn it on." Record
   `auto_submit` as true or false.
2. Only if yes: "How many applications at most per day?" Default 5; the answer is a whole number from 1 to 10.
   Record `daily_cap`. If no, leave `daily_cap` out.
3. "Which password manager fills your logins?" Offer: `browser` (the browser's own), `1password`, `bitwarden`,
   `dashlane`, `keeper`, `lastpass`, `proton-pass`, `other`, `none`. Record `password_manager`. Say: Claude never
   types a password and setup never asks for one; the label only tells you which manager to expect on a login page.

**Record the choice.** Write the `automation` section through `python3 engine/setup_write.py --section automation`
(dry-run, confirm, write, as in section 2), so `--status` shows it done. Changing it later is `/setup automation`.

## 5. First build

1. `python3 engine/ct.py init` (creates or updates the tracker and loads the role tracks).
2. `python3 engine/build/build.py`. Read the PDF it writes in `me/out/pdf/` and the report in
   `me/out/checks/<stem>.report.txt`, and explain any problem to the user. A content fix goes through the answers
   file (the about section, written again) or, for one posting, a variant in the `career` skill's loop.
3. `python3 engine/ct.py lint me/out/checks/<stem>.txt`, and fix every hit.
4. Ask the user for one sample posting. Tailor one resume for it through the `career` skill's loop.
5. `python3 engine/sweep.py --dry-run` to preview postings from their feeds.
6. `python3 engine/web.py`, and give them the address http://127.0.0.1:5057.
7. Run `python3 engine/setup_write.py --status` one last time and show it.
