# Tracker ↔ extension contract (career-kit)

**kit-1.5, copied from the upstream fork's v1.2 (changes in §12). Changes need a kit maintainer's sign-off** (record them in §12 with date and reason; the tracker and the extension are both updated to match).

The tracker serves exactly this; the extension builds against it, and its tests use a mock made from §11's fixtures.

---

## 1. Transport, auth, envelope

| Item                        | Value                                                                                                                                                                                                                                                                                                                      |
| --------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Base URL                    | `http://127.0.0.1:5057/api/v1` (hard-coded in the extension; not configurable)                                                                                                                                                                                                                                             |
| Auth                        | `Authorization: Bearer <token>`. The extension stores the scoped token `me/.autofill_token` (0600, created by `engine/ct.py autofill-token`), accepted ONLY on the six endpoints §3.1–§3.6; the full API token `me/.api_token` is also accepted there (CLI). Any other endpoint with the scoped token → 401 `unauthorized` |
| Caller                      | the extension's **background service worker only** (never a content script or page)                                                                                                                                                                                                                                        |
| Connection log              | **kit-1.3:** the tracker logs the first authenticated call per scoped token as an `events` note (actor `extension`, summary `PURA connected to the tracker (token <12 hex of sha256>)`); the token is shown only in a terminal (`engine/ct.py autofill-token --show`)                                                      |
| Host header                 | must be `127.0.0.1:5057` or `localhost:5057`, otherwise 400 `bad_host` (existing guard)                                                                                                                                                                                                                                    |
| CSRF                        | not applied to `/api/` (existing; header-only token makes the API CSRF-safe)                                                                                                                                                                                                                                               |
| Request bodies              | `Content-Type: application/json`, a JSON object; otherwise 400 `validation` (existing `_body()`)                                                                                                                                                                                                                           |
| Body size                   | ≤ 2 MB, otherwise 413 `too_large` (existing `MAX_CONTENT_LENGTH`)                                                                                                                                                                                                                                                          |
| Timestamps                  | UTC ISO-8601 with `Z`, seconds precision: `2026-11-29T21:04:05Z`                                                                                                                                                                                                                                                           |
| Dates (posting/application) | local `YYYY-MM-DD` (existing convention, unchanged)                                                                                                                                                                                                                                                                        |

**Envelope (every JSON response):**

```json
{"ok": true,  "data": <payload>, "error": null}
{"ok": false, "data": null | <object>, "error": {"code": "<code>", "message": "<plain words>"}}
```

`data` on an error is `null` except where this contract says otherwise (only `ambiguous_match`).
`security.api_error` gains an optional `data=None` argument for that case.

**401 body (all endpoints), header `WWW-Authenticate: Bearer realm="career-campaign"`:**

```json
{
  "ok": false,
  "data": null,
  "error": {
    "code": "unauthorized",
    "message": "send the header 'Authorization: Bearer <token>'; the token is in me/.api_token"
  }
}
```

**Error codes used by the new endpoints**

| HTTP | code                   | When                                                                                                                                                                                  |
| ---- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 400  | `validation`           | bad query/body (missing `url`, not http(s), report shape wrong, list too long)                                                                                                        |
| 401  | `unauthorized`         | missing/wrong token                                                                                                                                                                   |
| 404  | `not_found`            | packet id does not exist                                                                                                                                                              |
| 404  | `no_packet`            | no packet has this page's `match_key`                                                                                                                                                 |
| 404  | `no_open_packet`       | packets match, but none is `ready`, `prefilled` or `approved` (message names the packet and its status)                                                                               |
| 404  | `resume_missing`       | the frozen resume file is gone from disk                                                                                                                                              |
| 409  | `profile_not_approved` | `me/profile.yaml` has `approved: false` (or no `approved` key)                                                                                                                        |
| 409  | `profile_invalid`      | `profile.yaml` missing, unparsable, or fails §4 validation (message says which key)                                                                                                   |
| 409  | `ambiguous_match`      | ≥2 open packets have this `match_key`, or none has it and ≥1 open packet is on the tab's host (kit-1.5); `data.candidates` is filled                                                  |
| 409  | `resume_sha_mismatch`  | frozen file's current SHA-256 ≠ `resume_sha256`                                                                                                                                       |
| 409  | `packet_closed`        | write to a packet whose status is `submitted`, `abandoned` or `draft` (message gives status); approve or `/claim` when the posting is already applied (§7)                            |
| 409  | `conflict`             | `/submitted` when the posting already has an `applications` row the packet did not create                                                                                             |
| 409  | `auto_submit_off`      | `/claim`: `me/settings.yaml` says `automation.auto_submit: false`, or the `automation` section is invalid (the message says which: it names the bad key, e.g. `automation.daily_cap`) |
| 409  | `not_approved`         | `/claim`: the packet is not `approved` (the user has not approved it, or approval was revoked or cleared by a rebuild)                                                                |
| 409  | `auto_submit_ats`      | `/claim`: the packet's ATS is not `greenhouse`, `lever` or `ashby`                                                                                                                    |
| 409  | `daily_cap`            | `/claim`: today's slots are used up; message `daily cap reached: 5 of 5 used today`                                                                                                   |
| 409  | `not_claimed`          | `/submitted` with `mode: "auto"` when the packet is not `approved` or holds no claim                                                                                                  |

---

## 2. Enums

| Field                                                            | Values                                                                                                                 |
| ---------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| `packets.status`                                                 | `draft` `ready` `prefilled` `approved` `submitted` `abandoned`                                                         |
| `packets.submit_mode`                                            | `manual` `auto` (null until submitted)                                                                                 |
| `packets.ats`                                                    | `greenhouse` `lever` `ashby` `workday` `icims` `eightfold` `google` `amazon` `other`                                   |
| generic ATS (side panel shows "generic fill: check every field") | `eightfold` `google` `amazon` `other`                                                                                  |
| `packets.source`                                                 | `linkedin` `feed` `referral` `other` (nullable)                                                                        |
| `events.kind`                                                    | `sweep` `score` `skip` `packet` `prefilled` `submitted` `stage` `note`                                                 |
| `events.actor`                                                   | `claude` `user` `extension`                                                                                            |
| fill report `unmatched[].reason`                                 | `no-value` `no-option-match` `no-dropdown` `select-failed` `element-error` `wrong-type` `file-on-text` `hidden` (v1.2) |

Actor rule: CLI and generic API writes → `claude`; HTML UI writes (including approving and revoking a packet) → `user`;
`POST /packets/<id>/prefilled`, `/submitted` and `/claim` → `extension`.

---

## 3. Endpoints

### 3.1 `GET /api/v1/profile`

No query, no body. Reads `me/profile.yaml` on every request (no cache; approving takes effect at once).

| Status | Body                                                       |
| ------ | ---------------------------------------------------------- |
| 200    | `data` = profile object (§4), including `"approved": true` |
| 401    | §1                                                         |
| 409    | `profile_not_approved` / `profile_invalid`                 |

### 3.2 `GET /api/v1/packets/match?url=<tab url>[&packet_id=<id>]`

`url`: required, the raw tab URL, URL-encoded, ≤ 2048 chars, scheme `http` or `https`.
`packet_id`: optional; used only to pick one of the `ambiguous_match` candidates (including site candidates, kit-1.5).

Check order: 401 → 400 (`url`) → 409 profile (`profile_not_approved` / `profile_invalid`) → match.

Match: `key = match_key(url)` (§6). Open = status `ready`, `prefilled` or `approved`.

- 0 packets with `key`, and no open packet whose `apply_url` has the tab's host (§6 rule 0) → 404 `no_packet`.
- 0 packets with `key`, ≥1 open packet on the tab's host, no `packet_id` → 409 `ambiguous_match` with those packets
  as candidates, message `"no packet has this page's address; N open packet(s) on <host>: pick the one you are
applying to"` (kit-1.5: employer sites often put the form on another address than the saved job page).
- ≥1 with `key`, 0 open → 404 `no_open_packet`, message e.g. `"packet #12 for this page is submitted"`.
- 1 open → 200.
- ≥2 open, no `packet_id` → 409 `ambiguous_match` with candidates.
- `packet_id` given → 200 if that packet is open **and** has `key`; or, when no packet has `key`, if it is open and
  its `apply_url` has the tab's host (a site pick, kit-1.5: `automation.eligible` is always `false`, so a site pick is
  fill-only). Otherwise 404 `no_packet` (never serves a packet from another host, nor one the user did not pick).

**200 `data`** (merged packet + profile; §11.2 is the full fixture):

```json
{
  "packet": {
    "id": 12, "posting_id": 36, "status": "ready", "ats": "greenhouse", "generic": false,
    "employer": "Example Research Institute", "title": "Senior Data Analyst",
    "apply_url": "https://job-boards.greenhouse.io/example-research/jobs/1234500001",
    "match_key": "greenhouse/1234500001",
    "account_email": null,
    "prepared_at": "2026-11-29T21:04:05Z", "prefilled_at": null, "approved_at": null, "pressed_at": null,
    "resume": {"filename": "Jordan_Example_Resume.pdf",
               "sha256": "<64 lowercase hex>", "size": 123456,
               "url": "/api/v1/packets/12/resume"}
  },
  "profile": { ...§4 identity fields only: no "approved", "version", "standard", "custom"... },
  "answers": {"standard": { ...merged §5.1... }, "custom": [ ...merged §5.2... ]},
  "automation": {"auto_submit": false, "daily_cap": 5, "used_today": 0, "eligible": false}
}
```

**`automation`** (kit-1.4) is read from `me/settings.yaml` on every request. `auto_submit` is the user's switch
(false when the section is absent or invalid). `daily_cap` is 1–10 (default 5). `used_today` counts today's claims (local
day; a slot stays used even if the page then fails, and revoking or rebuilding does not return it). `eligible` is true
only when `auto_submit` is on, the packet is `approved`, its ATS is `greenhouse`, `lever` or `ashby`, the packet has not
been claimed under this approval (`auto_claimed_at` unset; PURA presses Submit at most once per approval), and a slot is
free, and the posting is not done (no `applications` row, status not `applied` or `closed`; §7).
`packet.approved_at` is the UTC time the user approved it, else null. `packet.pressed_at` (kit-1.4, always present) is the
UTC time PURA last pressed Submit for this packet, under any approval, else null: the latest row of the append-only
claims log, so a revoke or a rebuild does not clear it.
An `approved` packet is served like any open packet; approval does not change what is filled.

**Merge (server side, once):**

- `answers.standard` = `{**profile.standard, **packet.answers_json.standard}`: **packet wins** per key.
- `answers.custom` = `packet.custom` followed by `profile.custom`; the extension uses the **first** entry whose
  `match` hits a field, so packet entries win.
- Identity fields (`profile`) come only from `profile.yaml`; packets cannot override them.
- `account_email` is display-only ("sign in with …"); it is never used to fill the form's email field.

**409 `ambiguous_match` body:**

```json
{
  "ok": false,
  "data": {
    "candidates": [
      {
        "packet_id": 12,
        "posting_id": 36,
        "employer": "Example Research Institute",
        "title": "Senior Data Analyst",
        "status": "ready",
        "ats": "greenhouse",
        "prepared_at": "2026-11-29T21:04:05Z"
      },
      {
        "packet_id": 15,
        "posting_id": 40,
        "employer": "Example Research Institute",
        "title": "Senior Data Analyst (Remote)",
        "status": "prefilled",
        "ats": "greenhouse",
        "prepared_at": "2026-11-30T14:00:00Z"
      }
    ]
  },
  "error": { "code": "ambiguous_match", "message": "2 packets match this page; pick one" }
}
```

Candidates ordered by `prepared_at` descending.

### 3.3 `GET /api/v1/packets/<id>/resume`

Serves the **frozen copy** `me/packets/<id>/<filename>` (§8). Any packet status.

| Status | Body / headers                                                                                                                                                   |
| ------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 200    | raw PDF bytes; `Content-Type: application/pdf`; `Content-Disposition: attachment; filename="<filename>"`; `X-Resume-SHA256: <64 hex>`; `Cache-Control: no-store` |
| 401    | §1                                                                                                                                                               |
| 404    | `not_found` (no packet) / `resume_missing` (file gone)                                                                                                           |
| 409    | `resume_sha_mismatch`, message `"frozen resume changed on disk (expected 1a2b3c4d5e6f…, found 9f8e7d6c5b4a…); rebuild the packet"`                               |

The extension **also** computes SHA-256 of the received bytes and compares it with both `packet.resume.sha256` from
the match response and `X-Resume-SHA256`. Any difference → abort the whole fill, attach nothing, POST nothing,
side panel says "Resume does not match the packet; nothing was filled."

### 3.4 `POST /api/v1/packets/<id>/prefilled`

Allowed while status is `ready`, `prefilled` or `approved` (repeatable: Workday is multi-page, and re-fills happen).

Request body:

```json
{
  "url": "https://job-boards.greenhouse.io/example-research/jobs/1234500001",
  "filled": [
    { "label": "First Name", "category": "firstName", "value": "Jordan", "source": "static-map" },
    {
      "label": "Resume/CV",
      "category": "resume",
      "value": "Jordan_Example_Resume.pdf",
      "source": "static-map"
    }
  ],
  "unmatched": [
    { "label": "Why Example Research Institute?", "category": null, "reason": "no-value" },
    { "label": "Gender", "category": "gender", "reason": "no-value" }
  ]
}
```

Element shapes (all keys required; `null` allowed where shown):

| List      | Key        | Type           | Limit                                                                         |
| --------- | ---------- | -------------- | ----------------------------------------------------------------------------- |
| filled    | `label`    | string         | 1–300 chars                                                                   |
| filled    | `category` | string or null | ≤ 60 (PURA category / fill-map key)                                           |
| filled    | `value`    | string         | ≤ 2000; for a file field the **file name only**, never bytes                  |
| filled    | `source`   | string or null | one of `static-map` `options` `heuristic` `ml` `answer-bank` `rescan` or null |
| unmatched | `label`    | string         | 1–300                                                                         |
| unmatched | `category` | string or null | ≤ 60                                                                          |
| unmatched | `reason`   | enum §2        |                                                                               |

`url`: required string, http(s), ≤ 2048. Each list ≤ 500 elements; both may be empty.

Effect (one transaction): status → `prefilled`, except that an `approved` packet **stays `approved`** (a fill never
removes the user's approval); `prefilled_at` set **only if null** (first fill time kept);
`fill_report_json` becomes `{"runs": [..., {"at": "<ts>", "url": "...", "filled": [...], "unmatched": [...]}]}`
(append; keep the last 20 runs); event `prefilled`, actor `extension`, summary
`"prefilled 14 fields, 3 left for you (greenhouse)"`. Posting status unchanged (stays `ready`).

| Status | Body                                                                                                                                                                                |
| ------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 200    | `data` = `{"packet_id": 12, "status": "prefilled", "prefilled_at": "<ts>", "runs": 2}`; `status` is `approved` for an approved packet (it stays approved) and `prefilled` otherwise |
| 400    | `validation`                                                                                                                                                                        |
| 401    | §1                                                                                                                                                                                  |
| 404    | `not_found`                                                                                                                                                                         |
| 409    | `packet_closed` (status `draft`, `submitted`, `abandoned`)                                                                                                                          |

### 3.5 `POST /api/v1/packets/<id>/submitted`

The **only** HTTP path that marks an application submitted. Triggered by the side-panel "I submitted this" button
after a confirm dialog, or, for an auto-submit only, by a confirmation page within 30 s of PURA's own press (§9, D5,
`mode: "auto"`). Submit detection alone never logs a send the user made. After PURA's press, "I submitted this" sends
`mode: "auto"`; if the tracker answers 409 `not_claimed` (the approval was revoked or the packet rebuilt since), the
extension sends it once more with `mode: "manual"`.

Request body: `{"url"?: string, "mode"?: "manual" | "auto"}` (`{}` is valid; `mode` defaults to `manual`; any other
key or value → 400 `validation`). `mode: "auto"` needs status `approved` **and** a claim from §3.6, otherwise 409
`not_claimed`; `manual` works from every open status. The mode is stored in `packets.submit_mode`. The response is
unchanged.

Effect (one transaction, file copy last so a failed copy rolls back): verify the frozen copy's SHA (409 on mismatch,
nothing logged) → existing log-send on the frozen copy (`applications` row with `resume_file` = filename and
`resume_sha256`, posting status `applied`, byte copy `me/sent/<sha[:12]>_<filename>`) → packet status
`submitted`, `submitted_at` → event `submitted`, actor `extension`, with `posting_id` and `application_id`.

| Status                           | Body                                                                                                                                                                                                                                                                                                       |
| -------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 200 (first call)                 | `data` = `{"packet_id": 12, "posting_id": 36, "application_id": 7, "status": "submitted", "submitted_at": "<ts>", "sha256": "<hex>", "sent_copy": "sent/1a2b3c4d5e6f_<filename>", "already_submitted": false}`                                                                                             |
| 200 (packet already `submitted`) | same shape, the **original** values, `"already_submitted": true`; no new row, copy or event                                                                                                                                                                                                                |
| 401                              | §1                                                                                                                                                                                                                                                                                                         |
| 404                              | `not_found` / `resume_missing`                                                                                                                                                                                                                                                                             |
| 409                              | `not_claimed` (`mode: "auto"` without an approved, claimed packet); `resume_sha_mismatch`; `packet_closed` (status `draft` or `abandoned`); `conflict` if the posting already has an `applications` row but the packet is not `submitted` (message: "posting #36 already has application #5; fix by hand") |

`sent_copy` is relative to `me/`.

Idempotency: second and later calls return 200 `already_submitted: true`. The extension treats both 200s as
success and shows "Logged as submitted".

### 3.6 `POST /api/v1/packets/<id>/claim`

Takes one of today's auto-submit slots for an approved packet. The extension calls it once, just before it presses the
page's Submit button (§9); it never writes anything else.

Request body: `{}` or `{"url": "<tab url>"}`. `url` must be a string; it is validated and **not stored**. Any other key →
400 `validation`.

Check order: 401 → 404 `not_found` → 409 `auto_submit_off` (settings say off, or `automation` is invalid) → 409
`not_approved` → 409 `packet_closed` (the posting already has an `applications` row or is `applied` / `closed`, e.g. a
send logged by hand; message `"posting #36 is already applied; PURA will not submit it again"`) → 409 `auto_submit_ats`
→ resume check (409 `resume_sha_mismatch` / 404 `resume_missing`) → (a packet already claimed under this approval, on
any day, returns 200 `already_claimed: true` with its original `claimed_at`; it writes nothing and uses no slot) → 409
`daily_cap` → claim.

Effect (one transaction, so two tabs cannot both take the last slot): packets `auto_claimed_at` := now; one row appended to
the append-only claims log that the cap counts; event `packet`, actor `extension`, summary
`"auto-submit claimed: 2 of 5 today (greenhouse)"`. A slot is used when the claim succeeds, even if the page then fails;
revoking or rebuilding the packet does not return it. The cap counts per local day. A packet is pressed at most once per
approval: revoking or rebuilding clears `auto_claimed_at`, and only a new approval (then a new claim, which uses a new
slot) allows another attempt. The extension treats `already_claimed: true` as a stop and never presses.

| Status | Body                                                                                                                   |
| ------ | ---------------------------------------------------------------------------------------------------------------------- |
| 200    | `data` = `{"packet_id": 12, "claimed_at": "<ts>", "used_today": 1, "daily_cap": 5, "already_claimed": false}` (§11.7)  |
| 400    | `validation`                                                                                                           |
| 401    | §1                                                                                                                     |
| 404    | `not_found` / `resume_missing`                                                                                         |
| 409    | `auto_submit_off` / `not_approved` / `packet_closed` / `auto_submit_ats` / `daily_cap` (§11.8) / `resume_sha_mismatch` |

No endpoint, CLI command or token approves a packet: only the user, on the tracker's Approvals page (actor `user`).

### 3.7 Unchanged

Generic `GET /api/v1/packets`, `GET /api/v1/packets/<id>`, `GET /api/v1/events` (list/get) work through
`repo.TABLES`. **Generic writes to `packets` are refused** (400 `validation`, "packets are written by engine/ct.py packet and
the packet endpoints only"). `events`: generic POST allowed (a note), PATCH/DELETE refused (append-only log).

---

## 4. Profile (`me/profile.yaml` → `GET /profile`)

Field names are PURA's `Profile` names from `src/lib/schema.ts` (`types/profile.ts` holds only section ids). Unknown top-level keys → `profile_invalid`, so EEO keys cannot
creep in.

| Key               | Type                                                                                                                                                                                 | Required | Notes                                                                    |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------- | ------------------------------------------------------------------------ |
| `version`         | int                                                                                                                                                                                  | yes      | `1`                                                                      |
| `approved`        | bool                                                                                                                                                                                 | yes      | only `true` serves; the tracker writes `false`                           |
| `firstName`       | string                                                                                                                                                                               | yes      |                                                                          |
| `lastName`        | string                                                                                                                                                                               | yes      |                                                                          |
| `preferredName`   | string                                                                                                                                                                               | no       |                                                                          |
| `email`           | string (email)                                                                                                                                                                       | yes      | the resume email                                                         |
| `phone`           | string ≤ 20                                                                                                                                                                          | yes      |                                                                          |
| `address1`        | string ≤ 200                                                                                                                                                                         | no       | street line; Workday "Address Line 1"                                    |
| `address2`        | string ≤ 200                                                                                                                                                                         | no       | apartment / unit                                                         |
| `city`            | string                                                                                                                                                                               | yes      |                                                                          |
| `state`           | string                                                                                                                                                                               | no       | full name (dropdowns match better)                                       |
| `zipCode`         | string                                                                                                                                                                               | no       |                                                                          |
| `phoneDeviceType` | `Mobile` or `Landline`                                                                                                                                                               | no       | the extension fills Workday's Phone Device Type only for `Mobile`        |
| `country`         | string                                                                                                                                                                               | yes      | `United States`                                                          |
| `linkedin`        | URL string                                                                                                                                                                           | no       | absolute `https://` URL (PURA validates URLs)                            |
| `portfolio`       | URL string                                                                                                                                                                           | no       | the website                                                              |
| `github`          | URL string                                                                                                                                                                           | no       | absolute `https://` URL; shown in the tracker's Links panel              |
| `medium`          | URL string                                                                                                                                                                           | no       | absolute `https://` URL; shown in the tracker's Links panel              |
| `workExperience`  | list of `{company, title, location, startMonth, startYear, current}` (+ optional `endMonth`, `endYear`, `description` ≤ 2000 chars, multi-line; Workday's required Role Description) | no       | first entry = current employer/title; newest first                       |
| `education`       | list of `{school, degree, fieldOfStudy, gradYear}` (+ optional `gradMonth`)                                                                                                          | no       |                                                                          |
| `languages`       | list of `{language, proficiency}`; proficiency is one of `Native`, `Fluent`, `Advanced`, `Intermediate`, `Basic`                                                                     | no       | fills Workday's Languages section; Native/Fluent also tick "I am fluent" |
| `standard`        | object §5.1                                                                                                                                                                          | no       | defaults for every packet                                                |
| `custom`          | list §5.2                                                                                                                                                                            | no       | defaults for every packet                                                |

**Never present:** `gender`, `transgender`, `sexualOrientation`, `race`, `veteranStatus`, `disabilityStatus`,
`lgbtq`, `communities`, `isHispanic`, `pronouns`, `dateOfBirth`, `skipEeo`, `smsConsent`, any password or credential.
`/profile` returns the validated file as is (no keys added); `/packets/match` returns identity keys only under
`profile` (`version`, `approved`, `standard`, `custom` removed).

---

## 5. `answers_json`

Stored on the packet as text; shape `{"standard": {...}, "custom": [...]}`, both keys required (may be empty).
Validated by the tracker on packet create/update (`engine/ct.py packet --answers file.json`) → errors are CLI errors.

### 5.1 `standard` (allow-list; PURA `Profile` key names verbatim, values in tracker form)

| Key                         | Type / allowed values                                                                                         | PURA fill-map keys it feeds       |
| --------------------------- | ------------------------------------------------------------------------------------------------------------- | --------------------------------- |
| `workAuthorization`         | bool                                                                                                          | `workAuth`                        |
| `sponsorshipNeeded`         | bool                                                                                                          | `sponsorship`                     |
| `willingToRelocate`         | bool                                                                                                          | `relocate`, `canWorkFromLocation` |
| `needsRelocationAssistance` | bool                                                                                                          | `relocationAssistance`            |
| `willingToTravel`           | bool                                                                                                          | `willingToTravel`                 |
| `workArrangement`           | list ⊆ `Remote`, `Hybrid`, `On-site`                                                                          | `workArrangement`                 |
| `salaryMin`                 | string of digits, USD/year, e.g. `"120000"`                                                                   | `salaryMin`, `salaryRange`        |
| `salaryMax`                 | string of digits                                                                                              | `salaryMax`, `salaryRange`        |
| `earliestStartMonth`        | int 1–12 (needs `earliestStartYear`)                                                                          | `startDate`                       |
| `earliestStartYear`         | int, this year to this year + 4                                                                               | `startDate`                       |
| `noticePeriod`              | label: `Immediately` `2 weeks` `1 month` `2 months` `3+ months`                                               | `noticePeriod`, `startDate`       |
| `visaType`                  | label: `US Citizen` `Green Card / Permanent Resident` `H-1B` `L-1` `O-1` `TN` `E-2` `OPT` `CPT` `F-1` `Other` | `visaType`                        |
| `securityClearance`         | label: `None` `Confidential` `Secret` `Top Secret` `TS/SCI`                                                   | `securityClearance`               |

Labels are the exact strings of PURA's `field-options.ts`; the extension maps a label to PURA's 0-based index.
A key that is absent stays absent: **the extension never substitutes PURA's default** (e.g. absent
`needsRelocationAssistance` must not become "No"). Unknown key, wrong type or EEO key → validation error.

### 5.2 `custom`

List (≤ 50) of `{"match": "<question substring>", "answer": "<text>"}`.

- `match`: 3–200 chars, stored lowercase, whitespace-collapsed.
- `answer`: 1–2000 chars.
- Refused if `match` contains an EEO word: `gender`, `race`, `ethnic`, `hispanic`, `latino`, `veteran`, `disab`,
  `sexual orientation`, `transgender`, `pronoun` (400 / CLI error "EEO answers are never stored").
- **Matching rule (extension):** normalize both with `lower → replace [^a-z0-9\s] with '' → collapse spaces → trim`;
  a field matches when `normalize(label).includes(normalize(match))`. One direction only; no ML fallback; first entry
  wins. Custom answers fill only free-text widgets (`plain-text`, `datepicker`), as upstream's answer bank does.
  Anything else stays blank and appears in `unmatched`.

---

## 6. `match_key` (tracker computes it; extension sends the raw tab URL)

`match_key(url: str) -> str`, pure, in `engine/match_key.py`. Applied to `apply_url` at packet save and to `?url=`
at match. Rules in order; the first that applies wins:

0. Parse; scheme must be `http`/`https` (else `ValueError` → 400). Host lowercased, leading `www.` and any port
   removed. Path lowercased, repeated `/` collapsed.
1. **Greenhouse.** (a) query `gh_jid=<digits>` on **any** host → `greenhouse/<digits>`. (b) host `greenhouse.io` or
   `*.greenhouse.io` and path `/<board>/jobs/<digits>[/...]` → `greenhouse/<digits>`. (c) same hosts, path
   `/embed/job_app`, query `token=<digits>` → `greenhouse/<digits>`.
2. **Ashby.** (a) query `ashby_jid=<uuid>` on any host → `ashby/<uuid>`. (b) host `jobs.ashbyhq.com`, path
   `/<org>/<uuid>[/...]` → `ashby/<uuid>`.
3. **Workday.** host ends with `.myworkdayjobs.com` or `.myworkdaysite.com`, and a path segment after `/job/` ends
   with `_<req>` where `<req>` matches `[a-z0-9][a-z0-9-]*` → `<host>/_<req>`. The last such segment wins. No `_<req>`
   → fall through to rule 7.
4. **iCIMS.** host ends with `.icims.com`, path starts `/jobs/<digits>` → `<host>/jobs/<digits>`.
5. **Amazon.** host `amazon.jobs` or `*.amazon.jobs`, path contains `/jobs/<digits>` → `amazon.jobs/jobs/<digits>`.
6. **Eightfold** (Microsoft's portal). host `apply.careers.microsoft.com` or `*.eightfold.ai`: path
   `/careers/job/<digits>` or query `pid=<digits>` → `<host>/job/<digits>`.
7. **Generic** (Lever, Google, everything else): `<host><path>` with query and fragment dropped, trailing `/`
   dropped, then trailing segments `apply` / `application` dropped repeatedly, then trailing `/` dropped again.

Worked examples (each is a test case in `tests/test_match_key.py` and in the extension's `posting-key.test.ts`; the URLs are synthetic, in the real shape of each ATS):

| #   | URL                                                                                                                                | `match_key`                                                                  |
| --- | ---------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| 1   | `https://job-boards.greenhouse.io/example-research/jobs/1234500001`                                                                | `greenhouse/1234500001`                                                      |
| 2   | `https://boards.greenhouse.io/example-research/jobs/1234500001?gh_src=abc#app`                                                     | `greenhouse/1234500001`                                                      |
| 3   | `https://www.example.test/careers/jobs?gh_jid=1234500001`                                                                          | `greenhouse/1234500001`                                                      |
| 4   | `https://boards.greenhouse.io/embed/job_app?for=example-research&token=1234500001`                                                 | `greenhouse/1234500001`                                                      |
| 5   | `https://jobs.ashbyhq.com/acme/0a1b2c3d-1111-4222-8333-444455556666/application`                                                   | `ashby/0a1b2c3d-1111-4222-8333-444455556666`                                 |
| 6   | `https://jobs.ashbyhq.com/acme/7e8f9a0b-5555-4666-8777-888899990000`                                                               | `ashby/7e8f9a0b-5555-4666-8777-888899990000`                                 |
| 7   | `https://acme.example.test/careers/x?ashby_jid=0a1b2c3d-1111-4222-8333-444455556666`                                               | `ashby/0a1b2c3d-1111-4222-8333-444455556666`                                 |
| 8   | `https://example.wd1.myworkdayjobs.com/External_Career_Site/job/Springfield/Senior-Data-Analyst_26-0001`                           | `example.wd1.myworkdayjobs.com/_26-0001`                                     |
| 9   | `https://example.wd1.myworkdayjobs.com/en-US/External_Career_Site/job/Springfield/Senior-Data-Analyst_26-0001/apply/applyManually` | `example.wd1.myworkdayjobs.com/_26-0001`                                     |
| 10  | `https://jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666/apply?lever-source=LinkedIn`                                      | `jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666`                    |
| 11  | `https://careers-acme.icims.com/jobs/12345/data-analyst/job?in_iframe=1`                                                           | `careers-acme.icims.com/jobs/12345`                                          |
| 12  | `https://careers-acme.icims.com/jobs/12345/data-analyst/login`                                                                     | `careers-acme.icims.com/jobs/12345`                                          |
| 13  | `https://www.amazon.jobs/en/jobs/1234500013`                                                                                       | `amazon.jobs/jobs/1234500013`                                                |
| 14  | `https://apply.careers.microsoft.com/careers/job/1234500014`                                                                       | `apply.careers.microsoft.com/job/1234500014`                                 |
| 15  | `https://www.google.com/about/careers/applications/jobs/results/1234500015-data-analyst/`                                          | `google.com/about/careers/applications/jobs/results/1234500015-data-analyst` |
| 16  | `HTTPS://Jobs.Lever.co/Acme/abc/`                                                                                                  | `jobs.lever.co/acme/abc`                                                     |
| 17  | `ftp://example.com/x`                                                                                                              | `ValueError` (→ 400 `validation`)                                            |

`detect_ats(url) -> ats enum` (same module, used when `ct.py packet` has no `--ats`): rule 1 → `greenhouse`,
2 → `ashby`, 3 → `workday`, 4 → `icims`, 5 → `amazon`, 6 → `eightfold`, host `jobs.lever.co` → `lever`,
host `google.com` with path `/about/careers` → `google`, else `other`.

Known limit (check during integration): Google, Amazon and Microsoft apply pages may live at a different URL from
the posting. If the tab does not match, update the packet with the apply page's URL
(`engine/ct.py packet <posting_id> <pdf> --url <apply page>`); no wildcard matching.

---

## 7. Status rules and posting sync

```
(create, --status draft) → draft
(create/update)          → ready          posting.status := 'ready'
ready | prefilled  --POST /prefilled-->   prefilled   (posting unchanged)
ready | prefilled  --Approvals page (user)--> approved   (approved_at; needs automation.auto_submit on)
approved --revoke (Approvals page, user)--> prefilled (or ready, when it was never filled)   (approved_at cleared)
approved --POST /prefilled--> approved   (the fill is recorded; the approval stays)
approved --POST /claim--> approved   (auto_claimed_at set; one slot used; once per approval)
ready | prefilled | approved --POST /submitted or ct.py packet <posting_id> submitted--> submitted
                                           posting.status := 'applied', applications row (log-send), submit_mode
draft | ready | prefilled | approved --ct.py packet <posting_id> abandon--> abandoned   (posting unchanged)
draft | ready | prefilled | approved | abandoned --update (re-run ct.py packet ... <pdf>)--> ready (new frozen resume;
                                           approved_at and auto_claimed_at are cleared, so the approval is gone)
submitted is terminal: any create/update/abandon → 409 / CLI error.
```

**No CLI command, API endpoint or token approves a packet.** Only the HTML Approvals page does (CSRF, actor `user`):
Claude does not approve; only you do, on the Approvals page. Its approve and revoke POSTs also need the fetch-metadata
headers of a form the user clicked in a browser (`Sec-Fetch-Site: same-origin`, `Sec-Fetch-Mode: navigate`,
`Sec-Fetch-User: ?1`); without them the tracker answers 403 "Approve from the Approvals page in your browser." and
changes nothing.
Rebuilding an approved packet clears its approval and its claim, so a tab filled from the old version cannot auto-submit
(`/claim` → 409 `not_approved`). The daily cap is counted from an append-only claims log, so revoking or rebuilding never
returns a used slot. Approving is refused while auto-submit is off.

A packet whose posting is done (it has an `applications` row, or posting status `applied` or `closed`, for example a send
logged by hand with `ct.py sent` or the Resumes page, which leave the packet's own status alone) is closed for
auto-submit: approving it and claiming it answer 409 `packet_closed` ("posting #36 is already applied; PURA will not
submit it again"), `automation.eligible` is false, and the Approvals page and `ct.py digest` do not list it.

Packet create/update refused (409 `conflict` / CLI error) when the posting already has an `applications` row, or
posting status is `applied` or `closed`. Every transition writes one event (`packet` for create/update/abandon/approve/revoke/claim,
`prefilled`, `submitted`).

Existing write paths that also append an event (actor per §2): score (`score`, or `skip` when decision is skip),
bulk skip (`skip`, one per posting), log-send via `ct.py sent` or Resumes page (`submitted`), application stage
change through any path (`stage`, only when the value changes), sweep with `dry_run` false (`sweep`, summary
`"sweep added N postings"`), `ct.py note` (`note`).

---

## 8. Resume freezing

- `engine/ct.py packet` takes a PDF that must resolve inside `me/out/`, end `.pdf`, start with `%PDF-`, ≤ 5 MB
  (PURA's `MAX_FILE_SIZE`).
- On create/update the tracker copies it to `me/packets/<packet_id>/<filename>` (directory created 0700, any
  older PDF in it removed first) and stores the copy's SHA-256 in `resume_sha256`. `resume_file` stores the source
  path relative to `me/` (e.g. `out/Jordan_Example_Resume.pdf`) for provenance only.
- `/resume` and `/submitted` use only the frozen copy. Rebuilding `out/` never changes a packet.
- JD snapshot: `--jd <file.txt>` copied to `me/jd/<posting_id>-<YYYY-MM-DD>.txt` (local date); `jd_snapshot`
  stores `me/jd/<name>`. Required unless `--status draft`.

---

## 9. Extension rules that depend on this contract

- Tracker mode is on when a token is saved in settings (`chrome.storage.local` key `mira_tracker_token`). In tracker
  mode every fill (side-panel button, shortcut, context menu) goes through §3.2; PURA's stored preset profile is never
  used. 404 / 409 / network failure → message, **no fill**.
- Fill map = PURA's `profileToFillMap` on a profile built from the match response, then **filtered to this allow-list**
  (a key survives only if the tracker data behind it is present):
  `firstName lastName fullName preferredName email phone phoneDigits phoneCountryCode phoneDeviceType address1 address2 city state zipCode
country location locatedInUS linkedin portfolio profileLinks websiteUrl company jobTitle workLocation workStartDate
workStartMonth workStartYear currentRole school degree fieldOfStudy eduGradMonth eduGradYear graduationDate workAuth
sponsorship relocate canWorkFromLocation relocationAssistance willingToTravel workArrangement salaryMin salaryMax
salaryRange noticePeriod startDate visaType securityClearance resume`.
  Everything else PURA derives (`hearAbout`, `referral`, `consent`, `isOver18`, `exportControl`, `communities`, all EEO
  keys, ...) is dropped.
- Resume blob handed to PURA: `fillMap.resume = JSON.stringify({name, type: "application/pdf", data:
"data:application/pdf;base64,<b64>"})` (same format as PURA's `StoredFile.data`).
- Network: the extension's only network destination is `http://127.0.0.1:5057`.

### Auto-submit (kit-1.4)

Spec §6.6 rule 2 stands: Claude never types passwords, creates accounts, solves CAPTCHAs, or presses Submit. The extension
submits only packets the user approved, within their daily cap.

**Eligibility** (`data.automation` and `data.packet` of §3.2): `automation.auto_submit` is on, `packet.status` is
`approved`, `packet.ats` is `greenhouse`, `lever` or `ashby`, a slot is free (`automation.eligible`), and the last fill
report was saved. Every other ATS stays fill-only.

**Start.** Only from the open side panel, after a 10 s countdown with a Cancel button. A fill from the shortcut or the
context menu never submits, and the panel shows the filled form for the whole countdown.

**Sequence:** page check, then claim (§3.6), then press Submit, then a confirmation page within 30 s, then `/submitted`
(§3.5) with `mode: "auto"`. If no confirmation page follows within 30 s, PURA logs nothing and the panel asks the user to
confirm: a `clicked` run older than 30 s reads "No confirmation page within 30 s. Check the employer's site; if the
application went through, press I submitted this." A click is not proof that the employer received the form.

**Earlier press.** A filled view whose `packet.pressed_at` is set shows "PURA pressed Submit for this packet on <local date
and time>. Check the employer's site before you submit it again." (eligibility is unchanged: `automation.eligible`
decides). The Approvals page and `ct.py digest` show "PURA pressed Submit on <local date and time>; no confirmation
logged. Check the employer's site before approving again." on every listed packet with a press.

**Run state** (kept in the tab's session record, so a reload of the panel or a service-worker restart leaves a trace):
`running` from the start of the run; `clicked` ("PURA may have pressed Submit. Waiting for the confirmation page…") is
written **before** Submit is pressed; `stopped` replaces it only when the page answers that it did not press. A press
whose answer is lost or malformed keeps `clicked`. `logged` after the auto log. Any of these states ends the countdown
offer for that fill; a new fill starts a new offer. A packet is pressed at most once per approval.

**Stop list.** Any of these stops the run with a plain message that ends "Check the form and submit it yourself." The
stops before the claim use no slot; a stop after the claim keeps the slot used.

| Stop              | When                                                                                                                                |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| `off`             | `automation.auto_submit` is false; or `/claim` answers `auto_submit_off`                                                            |
| `not-approved`    | `packet.status` is not `approved`; or `/claim` answers `not_approved`                                                               |
| `ats`             | the packet's ATS is not `greenhouse`, `lever` or `ashby`                                                                            |
| `cap`             | `automation.eligible` is false (only the cap is left); or `/claim` answers `daily_cap`                                              |
| `report`          | the last fill report was not saved, or the tracker's reply to it was lost                                                           |
| `page-changed`    | the tab URL differs from the page that was filled, or the frame's `documentId` changed, or the page check could not reach the frame |
| `stale`           | more than 120 s since the fill                                                                                                      |
| `captcha`         | a visible CAPTCHA is on the page                                                                                                    |
| `required-empty`  | a required field is empty                                                                                                           |
| `not-from-packet` | a required field has no filled item of the same label in the last report, or its `source` is `ml` (a guessed match)                 |
| `attestation`     | the page has a legal attestation the profile does not answer                                                                        |
| `resume`          | the last report has no filled item with category `resume`                                                                           |
| `submit-control`  | the page does not have exactly one Submit control                                                                                   |
| `already-claimed` | `/claim` answers `already_claimed: true`: PURA already pressed Submit for this packet under this approval                           |
| `cancelled`       | the user pressed Cancel                                                                                                             |
| `tracker`         | the claim failed for any other reason                                                                                               |

**Decide order** (first hit wins): `off`, `not-approved`, `ats`, `cap`, `report`, `page-changed`, `stale`, `captcha`,
`required-empty`, `not-from-packet`, `attestation`, `resume`, `submit-control`. No claim is made until every one has
passed; then the claim is made, and only after it succeeds is Submit pressed.

**Page-check rules:**

- **Form root** (used only for Submit controls): the `<form>` holding the most visible fields, provided it holds at least
  2; `document.body` when no form qualifies, or when the visible fields outside any form outnumber those in that form.
- **Submit controls:** visible elements inside the root that are `button[type=submit]`, `input[type=submit]`, a `button`
  without `type` inside a `<form>`, or a `button` / `[role=button]` whose normalised text is one of `submit`,
  `submit application`, `submit your application`, `apply`, `apply now`, `send application`. Deduplicated. Exactly one is
  required to press.
- **CAPTCHA:** a visible (non-zero box) `iframe` whose `src` matches `/recaptcha|hcaptcha|challenges\.cloudflare\.com|turnstile|arkoselabs|funcaptcha/i`
  and does not contain `size=invisible`, or a visible `.h-captcha`, `.cf-turnstile`, or
  `.g-recaptcha:not([data-size="invisible"])`. Anything inside `.grecaptcha-badge` does not count: an invisible reCAPTCHA
  badge is not a stop. If the site then shows a challenge, no confirmation follows and the user takes over.
- **Visible field** (for required fields and attestations): no ancestor hides the control (`display:none`,
  `visibility:hidden`, `[hidden]`), and the control, its label, or a container up to 3 levels up has a visible box. The
  control itself may be `display:none`, transparent or clipped (select2 / Chosen selects, styled inputs).
- **Required:** scanned over the whole document, not only the form root. Visible fields with `required`,
  `aria-required="true"`, or a required marker: `*` or `✱` (U+2731, Lever) at the end of the trimmed text of any of the
  field's labels: `label[for]`, the wrapping label, the fieldset legend, the `aria-labelledby` target, Lever's
  `.application-label`, or the resolved label. Empty means: a text, textarea or select with no value, a file input with no
  file, a radio group with none checked, an unchecked checkbox. The label is the field's label text, normalised, with the
  marker stripped.
- **Attestations:** scanned over the whole document. A field label / legend matching
  `/\b(i certify|i attest|i hereby|i acknowledge|i affirm|i agree|i understand that|under penalty|true,? (and|&) (complete|correct|accurate)|electronic signature|e-?signature|signature)\b/i`.
  A checkbox or radio attestation is always listed; a text attestation is listed only when empty.

**The daily cap.** A slot is used when the claim succeeds, even if the page then fails; revoking or rebuilding does not
return it. The cap counts per local day.

---

## 10. Database (additive; for reference, the tracker owns it)

Two tables `packets`, `events` (DDL in the tracker's schema), both in `repo.TABLES`. No other table's columns change.

kit-1.4 adds to `packets`: status `approved`, `approved_at`, `auto_claimed_at`, `submit_mode`; and an append-only
`auto_claims` table (`packet_id`, `claimed_at`) that the daily cap counts. Existing databases are rebuilt once, keeping
every row.

---

## 11. Fixtures (copy verbatim into tests on both sides)

### 11.1 `profile.json` (`GET /profile` 200 `data`)

```json
{
  "version": 1,
  "approved": true,
  "firstName": "Jordan",
  "lastName": "Example",
  "preferredName": "",
  "email": "jordan@example.com",
  "phone": "+1 555 555 0100",
  "city": "Springfield",
  "state": "Illinois",
  "zipCode": "",
  "country": "United States",
  "linkedin": "https://linkedin.example.org/in/jordan-example",
  "portfolio": "https://jordan.example.com",
  "workExperience": [
    {
      "company": "Acme Analytics",
      "title": "Data Analyst",
      "location": "Springfield, IL",
      "startMonth": 10,
      "startYear": 2024,
      "current": true
    }
  ],
  "education": [
    {
      "school": "Example State University",
      "degree": "Master of Science",
      "fieldOfStudy": "Data Science",
      "gradYear": 2024
    },
    {
      "school": "Example University",
      "degree": "Bachelor of Science",
      "fieldOfStudy": "Statistics",
      "gradYear": 2019
    }
  ],
  "standard": {
    "workAuthorization": true,
    "sponsorshipNeeded": true,
    "willingToRelocate": true,
    "workArrangement": ["Hybrid", "On-site"],
    "visaType": "H-1B"
  },
  "custom": []
}
```

### 11.2 `match-200.json` (`GET /packets/match` 200 `data`)

```json
{
  "packet": {
    "id": 12,
    "posting_id": 36,
    "status": "ready",
    "ats": "greenhouse",
    "generic": false,
    "employer": "Example Research Institute",
    "title": "Senior Data Analyst",
    "apply_url": "https://job-boards.greenhouse.io/example-research/jobs/1234500001",
    "match_key": "greenhouse/1234500001",
    "account_email": null,
    "prepared_at": "2026-11-29T21:04:05Z",
    "prefilled_at": null,
    "approved_at": null,
    "pressed_at": null,
    "resume": {
      "filename": "resume.pdf",
      "sha256": "3e1c5e8b0d8a2b0c1b9b6c2a1f1d7f0f6b8e2c5d4a3b2c1d0e9f8a7b6c5d4e3f",
      "size": 13,
      "url": "/api/v1/packets/12/resume"
    }
  },
  "profile": {
    "firstName": "Jordan",
    "lastName": "Example",
    "preferredName": "",
    "email": "jordan@example.com",
    "phone": "+1 555 555 0100",
    "city": "Springfield",
    "state": "Illinois",
    "zipCode": "",
    "country": "United States",
    "linkedin": "https://linkedin.example.org/in/jordan-example",
    "portfolio": "https://jordan.example.com",
    "workExperience": [
      {
        "company": "Acme Analytics",
        "title": "Data Analyst",
        "location": "Springfield, IL",
        "startMonth": 10,
        "startYear": 2024,
        "current": true
      }
    ],
    "education": [
      {
        "school": "Example State University",
        "degree": "Master of Science",
        "fieldOfStudy": "Data Science",
        "gradYear": 2024
      }
    ]
  },
  "answers": {
    "standard": {
      "workAuthorization": true,
      "sponsorshipNeeded": true,
      "willingToRelocate": true,
      "workArrangement": ["Hybrid", "On-site"],
      "visaType": "H-1B",
      "salaryMin": "120000"
    },
    "custom": [
      {
        "match": "are you open to working in-person",
        "answer": "Yes"
      }
    ]
  },
  "automation": {
    "auto_submit": false,
    "daily_cap": 5,
    "used_today": 0,
    "eligible": false
  }
}
```

The fixture's resume bytes are the 13 ASCII bytes `%PDF-1.4 test`; the extension test computes their real SHA-256 and
overwrites `sha256` in its copy of the fixture before use (the hex above is a placeholder of the right shape).

### 11.3 `ambiguous-409.json`: the body in §3.2.

### 11.4 `prefilled-request.json`: the body in §3.4.

### 11.5 `submitted-200.json` / `submitted-again-200.json`: the two 200 bodies in §3.5 with `<ts>` =

`2026-11-29T22:10:00Z`, `<hex>` = 64 × `a`, filename `resume.pdf`, `already_submitted` false / true.

### 11.6 `match-approved-200.json` (`GET /packets/match` 200 `data`, kit-1.4)

§11.2 with `status` `approved`, `approved_at`, a `pressed_at` from an earlier approval (revoked, then approved again) and a
live `automation` block:

```json
{
  "packet": {
    "id": 12,
    "posting_id": 36,
    "status": "approved",
    "ats": "greenhouse",
    "generic": false,
    "employer": "Example Research Institute",
    "title": "Senior Data Analyst",
    "apply_url": "https://job-boards.greenhouse.io/example-research/jobs/1234500001",
    "match_key": "greenhouse/1234500001",
    "account_email": null,
    "prepared_at": "2026-11-29T21:04:05Z",
    "prefilled_at": null,
    "approved_at": "2026-11-29T21:30:00Z",
    "pressed_at": "2026-11-29T20:45:00Z",
    "resume": {
      "filename": "resume.pdf",
      "sha256": "3e1c5e8b0d8a2b0c1b9b6c2a1f1d7f0f6b8e2c5d4a3b2c1d0e9f8a7b6c5d4e3f",
      "size": 13,
      "url": "/api/v1/packets/12/resume"
    }
  },
  "profile": {
    "firstName": "Jordan",
    "lastName": "Example",
    "preferredName": "",
    "email": "jordan@example.com",
    "phone": "+1 555 555 0100",
    "city": "Springfield",
    "state": "Illinois",
    "zipCode": "",
    "country": "United States",
    "linkedin": "https://linkedin.example.org/in/jordan-example",
    "portfolio": "https://jordan.example.com",
    "workExperience": [
      {
        "company": "Acme Analytics",
        "title": "Data Analyst",
        "location": "Springfield, IL",
        "startMonth": 10,
        "startYear": 2024,
        "current": true
      }
    ],
    "education": [
      {
        "school": "Example State University",
        "degree": "Master of Science",
        "fieldOfStudy": "Data Science",
        "gradYear": 2024
      }
    ]
  },
  "answers": {
    "standard": {
      "workAuthorization": true,
      "sponsorshipNeeded": true,
      "willingToRelocate": true,
      "workArrangement": ["Hybrid", "On-site"],
      "visaType": "H-1B",
      "salaryMin": "120000"
    },
    "custom": [
      {
        "match": "are you open to working in-person",
        "answer": "Yes"
      }
    ]
  },
  "automation": {
    "auto_submit": true,
    "daily_cap": 5,
    "used_today": 1,
    "eligible": true
  }
}
```

### 11.7 `claim-200.json` (`POST /packets/<id>/claim` 200 body)

```json
{
  "ok": true,
  "data": {
    "packet_id": 12,
    "claimed_at": "2026-11-29T22:05:00Z",
    "used_today": 2,
    "daily_cap": 5,
    "already_claimed": false
  },
  "error": null
}
```

### 11.8 `claim-cap-409.json` (`POST /packets/<id>/claim` 409 body)

```json
{
  "ok": false,
  "data": null,
  "error": {
    "code": "daily_cap",
    "message": "daily cap reached: 5 of 5 used today"
  }
}
```

The fixture files in `src/lib/tracker/__tests__/fixtures/` are the source of truth; §11.1, §11.2 and §11.6–§11.8 repeat them.

---

## 12. Change log

| Date       | Change                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | Signed off      |
| ---------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------- |
| 2026-11-29 | v1 frozen in the upstream fork                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | fork maintainer |
| 2026-11-29 | **v1.1**. (1) §1 auth: scoped token, valid only on §3.1–§3.5; generated by `ct.py autofill-token` (0600). (2) §3.2/§6: a match made ONLY through a query id (`gh_jid`, `ashby_jid`; rules 1a/2a) on a tab host that is neither the ATS host (`*.greenhouse.io`, `jobs.ashbyhq.com`) nor the host of the packet's `apply_url` returns **409 `ambiguous_match`** with that single candidate, even when exactly one packet matches; the extension already lists candidates and re-calls with `packet_id` after the user picks. A `packet_id` re-call on such a page returns 200. Examples 3 and 7 yield 409 on first call unless the packet's `apply_url` is on that host. No new error codes. Reason: a query id alone on a third-party host is too weak to fill without asking.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | fork maintainer |
| 2026-11-29 | **v1.2**. Fill report `unmatched[].reason` gains `hidden`: the extension skips invisible fields (hidden inputs, display:none, zero-size, aria-hidden, hidden native selects/file inputs) in tracker fills and reports them. Tracker adds `hidden` to `UNMATCHED_REASONS`. Reason: a person cannot check a value they cannot see.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | fork maintainer |
| 2026-12-03 | **kit-1.2**. Copied into career-kit: paths under `me/` and `engine/`, actor `user`, persona fixtures (§11) and synthetic §6 examples. No behaviour change.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | kit maintainer  |
| 2026-12-03 | **kit-1.3**. §1: the tracker logs the first authenticated call per scoped token as an `events` note (actor `extension`); the token is shown only in a terminal. §5.1: `earliestStartYear` is this year to this year + 4 (was fixed 2026–2030).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| 2026-12-03 | **kit-1.4**. Auto-submit (Plan 5). §1: the scoped token also opens `POST /packets/<id>/claim` (six endpoints); new 409 codes `auto_submit_off`, `not_approved`, `auto_submit_ats`, `daily_cap`, `not_claimed`. §2: `packets.status` gains `approved`; `packets.submit_mode`. §3.2: open includes `approved`; 200 `data.automation`; `packet.approved_at`. §3.4: an approved packet stays approved. §3.5: body `mode` (`manual` default, `auto`). New §3.6 `/claim`. §7: approval, revoke, claim and rebuild rules; no CLI command, API endpoint or token approves. §3.6/§7: a packet is pressed at most once per approval (`already_claimed` for a claim on any day; not `eligible` once claimed). §9: auto-submit rules, run state, stop list (incl. `already-claimed`), page-check rules. §11: fixtures 11.6–11.8. Final review: §3.5 auto log and the `not_claimed` → `manual` retry; the Approvals page POSTs need a user-clicked form's `Sec-Fetch-*` headers (§7); `packet.pressed_at` (§3.2, §11.2, §11.6) and the earlier-press warnings; the 30 s no-confirmation message (§9); a packet whose posting is already applied or closed (e.g. a send logged by hand) is never approved, claimed (409 `packet_closed`, §3.6 check order) or `eligible`, and is not listed for approval (§3.2, §7). Reason: let the user turn on auto-submit for packets they approved, within a daily cap, without letting Claude approve or press Submit unchecked. | kit maintainer  |
| 2026-12-05 | **kit-1.5**. §3.2: when no packet has the tab's `match_key`, the open packets whose `apply_url` is on the tab's host are offered as `ambiguous_match` candidates; a picked one is served with `automation.eligible: false`. Reason: finding F2 (5 Dec 2026), an employer site whose apply form lives at another address than the job page the packet was saved with never matched. The extension already reuses a pick on the same tab, so later form steps fill without a new pick. No schema change.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
