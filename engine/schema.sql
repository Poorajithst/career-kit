-- Career campaign tracker (SQLite). Local only. Enums are enforced by CHECK constraints.
PRAGMA foreign_keys = ON;

-- The user's own role tracks (e.g. "Data analytics"), written from settings.yaml by `ct.py init`.
CREATE TABLE IF NOT EXISTS tracks (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS employers (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  segment TEXT,
  track INTEGER REFERENCES tracks(id),                   -- the user's own role tracks, see the tracks table
  h1b_count TEXT,                                        -- as reported, with year, e.g. "4,644 initial FY2025"
  h1b_source TEXT,
  verdict TEXT NOT NULL DEFAULT 'UNSCREENED'
    CHECK (verdict IN ('SPONSORS', 'LIKELY', 'UNCLEAR', 'AVOID', 'UNSCREENED')),
  restrictions TEXT,                                     -- citizenship, clearance, "no sponsorship" notes
  priority INTEGER CHECK (priority IN (1, 2, 3)),
  likely_soc TEXT,
  cap_exempt TEXT NOT NULL DEFAULT 'unknown'
    CHECK (cap_exempt IN ('yes', 'likely', 'no', 'unknown')),   -- yes only from the employer or a DSO/attorney
  cap_exempt_source TEXT,                                -- where the cap-exempt call came from, with a date
  notes TEXT,
  updated TEXT DEFAULT (date('now'))
);

CREATE TABLE IF NOT EXISTS contacts (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  employer_id INTEGER REFERENCES employers(id),
  relation TEXT CHECK (relation IN ('alumni', 'vendor', 'former_colleague', 'recruiter',
                                    'hiring_manager', 'friend', 'other')),
  channel TEXT,
  status TEXT NOT NULL DEFAULT 'to_contact'
    CHECK (status IN ('to_contact', 'asked', 'replied', 'referred', 'declined', 'cold')),
  last_contact TEXT,
  next_date TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS postings (
  id INTEGER PRIMARY KEY,
  employer_id INTEGER NOT NULL REFERENCES employers(id),
  title TEXT NOT NULL,
  url TEXT,
  location TEXT,
  level TEXT,                                            -- e.g. L5, Manager, AVP
  soc TEXT,
  wage_level TEXT CHECK (wage_level IN ('I', 'II', 'III', 'IV')),
  fit INTEGER CHECK (fit BETWEEN 1 AND 5),
  status TEXT NOT NULL DEFAULT 'found'
    CHECK (status IN ('found', 'tailoring', 'ready', 'applied', 'closed', 'skipped')),
  variant TEXT,
  found TEXT DEFAULT (date('now')),                      -- when the tracker recorded it
  notes TEXT,
  posted TEXT                                            -- when the employer posted it (YYYY-MM-DD), if known
);

CREATE TABLE IF NOT EXISTS applications (
  id INTEGER PRIMARY KEY,
  posting_id INTEGER NOT NULL UNIQUE REFERENCES postings(id),
  applied TEXT DEFAULT (date('now')),
  resume_file TEXT,
  resume_sha256 TEXT,
  referral_contact_id INTEGER REFERENCES contacts(id),
  stage TEXT NOT NULL DEFAULT 'applied'
    CHECK (stage IN ('applied', 'recruiter_screen', 'hm_screen', 'loop', 'offer',
                     'accepted', 'rejected', 'withdrawn', 'ghosted')),
  sponsor_confirmed INTEGER NOT NULL DEFAULT 0 CHECK (sponsor_confirmed IN (0, 1)),
  soc TEXT,
  wage_level TEXT CHECK (wage_level IN ('I', 'II', 'III', 'IV')),
  base_offer INTEGER,
  fee_payer TEXT,
  next_action TEXT,
  next_date TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS interactions (
  id INTEGER PRIMARY KEY,
  date TEXT NOT NULL DEFAULT (date('now')),
  contact_id INTEGER REFERENCES contacts(id),
  application_id INTEGER REFERENCES applications(id),
  kind TEXT NOT NULL CHECK (kind IN ('message', 'call', 'email', 'interview', 'referral',
                                     'follow_up', 'other')),
  summary TEXT
);

-- Claims ledger: every number, title, date and status on any resume, LinkedIn or site line.
CREATE TABLE IF NOT EXISTS claims (
  id INTEGER PRIMARY KEY,
  claim TEXT NOT NULL UNIQUE,
  value TEXT,
  source TEXT NOT NULL,
  source_date TEXT,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('verified', 'candidate_stated', 'pending', 'retired')),
  verifier TEXT,
  used_in TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS stories (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL UNIQUE,
  situation TEXT,
  task TEXT,
  action TEXT,
  result TEXT,
  claim_ids TEXT,
  competencies TEXT,                                     -- e.g. <employer> principles: <principle>, <principle>
  status TEXT NOT NULL DEFAULT 'skeleton'
    CHECK (status IN ('skeleton', 'draft', 'rehearsed', 'ready')),
  gaps TEXT
);

CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY,
  due TEXT,
  title TEXT NOT NULL UNIQUE,
  track TEXT,
  owner TEXT,
  status TEXT NOT NULL DEFAULT 'todo'
    CHECK (status IN ('todo', 'doing', 'done', 'blocked', 'dropped')),
  source TEXT,
  notes TEXT
);

-- DOL OFLC prevailing wages (annual = hourly x 2080) for the user's job codes (SOC), loaded from the OFLC files in
-- me/data/. Lookup: python3 engine/ct.py wage <SOC> <city>
CREATE TABLE IF NOT EXISTS wages (
  area TEXT NOT NULL,
  area_name TEXT,
  soc TEXT NOT NULL,
  level1 INTEGER, level2 INTEGER, level3 INTEGER, level4 INTEGER,
  PRIMARY KEY (area, soc)
);

-- Application packets (autofill-design.md 7.1). Written only by Repo packet methods.
CREATE TABLE IF NOT EXISTS packets (
  id INTEGER PRIMARY KEY,
  posting_id INTEGER NOT NULL UNIQUE REFERENCES postings(id),
  apply_url TEXT NOT NULL,
  match_key TEXT NOT NULL,
  ats TEXT NOT NULL CHECK (ats IN ('greenhouse', 'lever', 'ashby', 'workday', 'icims', 'eightfold', 'google', 'amazon',
                                  'taleo', 'peopleadmin', 'interfolio', 'other')),
  resume_file TEXT NOT NULL,                             -- source, relative to the user's folder (provenance only)
  resume_sha256 TEXT NOT NULL,                           -- of the frozen copy packets/<id>/<name>
  answers_json TEXT NOT NULL DEFAULT '{"standard": {}, "custom": []}',
  account_email TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'ready', 'prefilled', 'approved', 'submitted',
                                                         'abandoned')),
  prepared_at TEXT NOT NULL,                             -- UTC ISO-8601 ...Z
  prefilled_at TEXT,
  submitted_at TEXT,
  approved_at TEXT,                                      -- UTC; set only on the Approvals page (actor user)
  auto_claimed_at TEXT,                                  -- UTC; the auto-submit slot this packet took
  submit_mode TEXT CHECK (submit_mode IN ('manual', 'auto')),
  jd_snapshot TEXT,
  applicant_count INTEGER,
  source TEXT CHECK (source IN ('linkedin', 'feed', 'referral', 'other')),
  fill_report_json TEXT,
  notes TEXT
);
CREATE INDEX IF NOT EXISTS packets_match_key ON packets(match_key);

-- Auto-submit slots taken (Plan 5, D4). Append-only, one row per new claim; the daily cap counts these rows, so a
-- revoked or rebuilt packet never gives a used slot back. No foreign key: a packets rebuild must not trip it.
CREATE TABLE IF NOT EXISTS auto_claims (
  id INTEGER PRIMARY KEY,
  packet_id INTEGER NOT NULL,
  claimed_at TEXT NOT NULL                               -- UTC ISO-8601 ...Z
);
CREATE INDEX IF NOT EXISTS auto_claims_day ON auto_claims (claimed_at);

-- Activity log (autofill-design.md 7.1). Append-only.
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  kind TEXT NOT NULL CHECK (kind IN ('sweep', 'score', 'skip', 'packet', 'prefilled', 'submitted', 'stage', 'note')),
  posting_id INTEGER REFERENCES postings(id),
  application_id INTEGER REFERENCES applications(id),
  actor TEXT NOT NULL CHECK (actor IN ('claude', 'user', 'extension')),
  summary TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
