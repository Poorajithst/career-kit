# Shared packs

A profession pack describes one field: which job titles and job codes count, how a resume in that field is laid out,
and what to know about H-1B sponsorship for it. Your own pack is `me/pack.yaml`. Packs in this folder are shared
examples that anyone can copy into `me/pack.yaml` and adjust.

A shared pack holds no personal data: no names, contact details, employers, schools or dates about a person. Only
facts about the field, each with a source in `sources_cited`.

Check a pack before you use it:

```
python3 engine/ct.py pack check packs/<file>.yaml
python3 engine/ct.py pack check            # checks me/pack.yaml
```

The check lists every problem as `field.path: problem`, or shows what the pack says when it is valid.

## Format

The four files in `sectors/` (`corporate`, `academia`, `healthcare`, `research`) fill in sensible defaults for the
`sector` you name. Anything you write in your pack wins over the template. A template can also require a field, for
example `credentials` in healthcare.

```yaml
pack_version: 1
name: "Registered nurse"                 # shown in discover output and by `pack check`
sector: healthcare                       # corporate | academia | healthcare | research
occupations:                             # at least one; soc is XX-XXXX or XX-XXXX.XX
  - {soc: "29-1141", title: "Registered Nurses"}
titles_include: ["registered nurse"]     # whole words or phrases, any capitals; at least one
titles_exclude: ["travel nurse"]         # optional: titles to skip
relevance_terms: ["intensive care"]      # optional: ranks matches higher, never hides any
level_rule:                              # used for the cap-subject (lottery) list only
  accept_levels: [II, III, IV]           # at least one of I, II, III, IV
  blank_level_floor: 85000               # yearly pay that counts when a filing has no wage level; null drops those
search: {queries: ["registered nurse"]}  # default search text for feeds with a search box (workday, amazon)
sources:
  feeds: [greenhouse, workday]           # feed kinds the job sweep can read for this field
  sites: [{name: "...", url: "https://...", note: "..."}]   # sites to browse by hand, at human pace
resume:
  format: resume                         # resume | cv
  max_pages: 2                           # a number, or null for no limit
  sections: [summary, experience, skills, education, licenses]   # order on the page
  required: [experience, education, licenses]                    # must have entries in your resume source
  headings: {licenses: "Licenses"}       # optional: replace a default heading
  keywords: ["patient care"]             # default keyword list for the ATS check
  lints: [filler, first_person]          # built-in checks to run
  custom_lints: [{name: "...", pattern: "...", why: "..."}]      # your own regex checks
vocabulary: {verbs: [], terms: []}       # words the writing helper prefers
credentials: [{name: "RN license", required: true, note: "..."}]
visa_notes:
  h1b_fit: possible                      # common | possible | rare
  specialty_occupation: "..."
  cap_exempt: "..."
  pitfalls: []
area_aliases: [{city: "...", state: "XX", area: "..."}]   # optional: city to wage-area name (a part of it is enough)
packet_documents: [cover_letter]         # documents in an application packet
wage_source: alc                         # alc (ALC_Export.csv) | acwia (EDC_Export.csv); academia and research default to acwia
sources_cited: [{fact: "...", url: "https://...", date: 2026-12-02}]   # at least one
```

`wage_source` says which DOL wage file `wages-load` reads. ACWIA is the lower prevailing wage that institutions of
higher education, their affiliated nonprofits and nonprofit or government research organizations may use; a pack aimed
at cap-subject employers should keep `alc`.

## Job sweep sources

The feeds the sweep reads are listed in `me/sources.yaml` (kinds: amazon, greenhouse, lever, workday, ashby, rss). A
feed can be a plain RSS 2.0 or Atom address:

```yaml
sources:
  - {employer: "Example Hospital", kind: rss, url: "https://jobs.example.org/feed.xml", location: "Springfield, IL"}
```

- `kind: rss` and `url` (must start with `http://` or `https://`) are required.
- `location` is the default place for items that do not name one; an item with its own location keeps it.
- `queries` is not used by rss feeds.
- An item without a link is skipped. For Atom, the entry's `rel="alternate"` link (or a link with no `rel`) is the page.
- `min_relevance` now defaults to 0: the pack's title words decide which postings are kept, and `relevance_terms` only
  rank them. Set `min_relevance` on the file or on a source if you want a stricter cut.

Resume sections you can use, with their default headings: `summary` Summary, `highlights` Selected Results,
`experience` Professional Experience, `graduate_experience` (takes its heading from its own `heading` field),
`skills` Core Skills, `leadership` Community Leadership, `education` Education, `certifications` Certifications,
`licenses` Licenses, `publications` Publications, `presentations` Presentations, `grants` Grants and Funding,
`teaching` Teaching, `research` Research Experience, `service` Service.

Built-in lints: `first_person` flags a capital I standing alone, and my, we and our in any capitals (not "Level I", "Phase I/II", "Type I", "i.e." or an address like my.name@example.com); `filler` flags phrases such as
"responsible for", "helped", "results-driven" and "team player". Add your own under `custom_lints`.
