---
name: bani-librarian-misc
description: Import a loosely-structured (non-Vaak) Carnatic concert YouTube upload into the Bani Flow archive with a read-only, review-first workflow. Use when the user supplies a concert/track YouTube link whose description is free prose or non-Vaak (KavyaVriksha, festival channels, artist channels, etc.) and asks to identify tracks, match performers/ragas/compositions/composers/talas against the database, report duplicates/close candidates/missing fields, and prepare an approval-gated recording. Never writes until the developer explicitly approves.
---

# 🎼 Librarian — Loose Concert Import (advanced `bani-librarian` function)

Use this skill for a **non-Vaak, loosely-structured YouTube concert upload**
(full concert or thematic presentation). Descriptions are free prose rather than
a fixed Vaak template: performer lines may use different separators, and track
lines are prose like:

```text
00:25:34  raga alapana followed by pahi sri giriraja sute in raga Ananda Bhairavi, tala Rupakam
01:42:15 raga alapana followed by devi meena netri in raga Sankarabharanam and tani avartanam, tala Adi
```

If the upload is actually a structured Vaak Foundation description, prefer
`/skill:bani-librarian-vaak`.

This workflow is **review-first**. The only automatic action is read-only
metadata retrieval and matching against the current graph. **Nothing is written
to the database — no data files, no `write_cli.py` calls, no commits, no
`OPERATIONS.md` edits — until the developer explicitly approves the proposed
mapping.**

The read-only parser/matcher lives at:
`.agents/skills/bani-librarian-misc/scripts/misc_preview.py`

## Hard rules

- **Approval gate first.** Produce the consolidated review report and stop. Do
  not create/edit any data file until the user says to proceed.
- **Never guess missing information.** If a raga, composition, composer, tala,
  performer, date, or venue is absent or uncertain, list the raw source text,
  every close candidate, and ask the developer to resolve it. In particular:
  a **thematic concert title** ("the genius of Syama Sastri", "compositions of
  Tyagaraja") is a context hint, **not** proof of each track's composer. The
  script reports `Thematic composer hint` separately and flags every track with
  `composer not given in source`. Never apply the hint to `composer_id` without
  explicit developer confirmation per track (or a blanket confirmation that
  the theme applies to all unnamed tracks).
- **Never invent entities or sources.** New ragas/composers/musicians/
  compositions require a verifiable source URL; a YouTube description alone is
  not a verifiable reference page for a new node. Do not add lineage edges from
  a concert listing.
- **IDs are permanent.** Never rename an existing node/recording/composition/
  raga/composition id. A spelling difference (e.g. "Syama Sastri" vs id
  `shyama_shastri`, "Sankarabharanam" vs `shankarabharanam`) is a mapping
  decision for the developer, not an automatic rename.
- **Record every confirmed spelling as an alias (ADR-210).** When a CLOSE match
  is approved as an existing entity, add the source spelling as an alias via
  `write_cli.py add-alias` if it is not already present. When creating a new
  entity, pass every known alternate spelling in `--aliases`. Aliases are how
  the next import resolves this spelling automatically.
- **Avoid duplicates.** Always check URL/video_id, existing recordings, and
  entity aliases/spelling variants. Report all close matches, not just the
  first one the matcher finds. A similar composition title in a **different
  raga** is usually a false friend (the script flags this); a close candidate
  whose catalog raga matches the parsed raga (`raga✓`) is usually the real one.
- **Never silently drop an unmatched performer.** They must appear in the
  review; on approved writes, use `musician_id: null` + `unmatched_name` and
  flag them in `carnatic/OPERATIONS.md` → Open questions if still unresolved.
- **Full concerts go into `carnatic/data/recordings/{id}.json`** as a
  structured recording — do **not** add per-track `youtube[]` entries to
  musician nodes.
- You never edit code files (`.py`, `.js`, `.html`). The helper script is
  read-only tooling; do not modify it during a curation session.

## Preconditions

1. Activate the project venv: `source .bani-flow/bin/activate` (or `.venv`).
2. Check orientation: `python3 carnatic/cli.py stats` (optional but cheap).
3. The preview reads `carnatic/data/graph.json`, which is rebuilt by
   `bani-render`. If data files have changed since the last render, run
   `bani-render` first (it refreshes derived artefacts only) so matching is
   current.
4. `yt-dlp` is available in the venv. If live fetching fails, save metadata:
   ```bash
   yt-dlp --dump-single-json --skip-download "<url>" > /tmp/misc_meta.json
   ```
   and re-run the preview with `--metadata-file /tmp/misc_meta.json`.

## Workflow

### 1. Fetch metadata and run the read-only preview

```bash
python3 .agents/skills/bani-librarian-misc/scripts/misc_preview.py "<youtube-url>"
# if metadata was fetched manually:
python3 .agents/skills/bani-librarian-misc/scripts/misc_preview.py "<youtube-url>" \
    --metadata-file /tmp/misc_meta.json
# structured output for debugging:
python3 .agents/skills/bani-librarian-misc/scripts/misc_preview.py "<url>" --json
```

The script:
- fetches `yt-dlp` metadata (`id`, `title`, `description`, `uploader`,
  `upload_date`, `duration`);
- parses performer lines in several formats (`Vocal: …`, `Name - Role`,
  `Name-Role`, `Name – Role`, `Tanpura: A and B`, etc.);
- parses loose timestamped track lines (`HH:MM:SS <prose>`, with or without a
  dash) into item type, raga, composition, composer, tala, prelude/tani notes;
- matches performers, ragas, compositions, composers, and talas against the
  graph, reporting **exact**, **close**, **ambiguous**, **missing**, and
  **weak** candidates;
- when a composition title does not match, lists catalog compositions **in the
  parsed raga** as review suggestions (never auto-resolved) and flags likely
  false friends;
- detects thematic composer mentions in the title/description as context hints
  only;
- checks for an exact video_id duplicate in `recordings/` and musician
  `youtube[]`;
- lists close existing recordings and existing structured recordings featuring
  the matched performers;
- prints a Markdown report; `--json` prints structured data.

It never writes anywhere. Review its output critically: it is a parsing aid,
not an oracle. Free-prose descriptions can omit the composer entirely or fold
multiple items (alapana + kriti, slokam + kriti, kriti + tani) under one
timestamp; the script flags these for review.

If the report shows an **EXACT URL / video_id duplicate**, stop and show the
existing entry. Do not propose a re-import.

### 2. Librarian review of the raw metadata

Read the raw title and description too (the script's "Event metadata" section is
intentionally incomplete). Fill in and present:

- **Uploader check:** report the channel; confirm it is not a Vaak upload (if it
  is, switch to `bani-librarian-vaak`).
- **Date:** prefer an explicit date in title/description, formatted `YYYY-MM-DD`
  or partial (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`, `1960s`). Show source phrase;
  flag conflicting dates. The script understands abbreviated months and
  ordinals (e.g. `Sep 4th, 2026`). Distinguish the upload date from the event
  date.
- **Venue:** canonicalize consistently with existing recordings (e.g. "Music
  Academy, Madras" vs "Madras Music Academy" — show existing variants and ask
  if ambiguous). The script catches `recorded live at <Name>` even when the
  venue name has no hall/sabha suffix.
- **Occasion:** concise, factual summary from description/title; mark as
  inferred if not stated explicitly. Thematic presentations ("Sangita and
  Sahitya — the genius of Syama Sastri") are useful occasion text.
- **Title / short_title:** propose both; keep faithful to source.
- **Recording id:** propose a permanent snake_case id (e.g.
  `sunaadalahari_20260904_amritha_murali`), check no collision in
  `data/recordings/`, and ask the developer to confirm (IDs are permanent).
  The script emits an inferred `Proposed recording id` when date + venue +
  matched vocalist are available.

### 3. Present the consolidated review report

The report must include all of these sections, in this order:

1. **Source metadata** — URL, video_id, raw title, uploader, upload date,
   duration, description track-line count; note channel if non-Vaak.
2. **Proposed event metadata** — recording id, title, short_title, date,
   venue, occasion, sources label/type. State which values are inferred.
   Include any thematic composer hint labelled **context only**.
3. **Performers** — table: raw name | source role | canonical role | match
   status | exact id | all close candidates. Include `role_valid` warning when
   the role is outside `carnatic/render/roles.py` (note `vocal_support` is an
   existing recording convention even though absent from `roles.py`; confirm).
4. **Proposed tracklist** — table: # | timestamp | raw source line/fields |
   raga → match | composition → match | composer → match | tala → match |
   proposed display_title / type / notes | flags. Show exact matched ids and
   all close candidates compactly. Include catalog raga/composer/tala for exact
   composition matches so conflicts are visible.
5. **Missing or ambiguous information — needs developer input** — every
   `CLOSE`/`AMBIGUOUS`/`MISSING` item, every missing source field (composer,
   tala, composition title, performer, raga), with raw text and candidate
   metadata (e.g. existing composition's raga/composer/tala; raga-compatible
   catalog compositions; existing musician's compositions count). Also list
   parser warnings (combined prelude/kriti or slokam/kriti, tani mention inside
   a composition line, tala qualifiers moved to notes, announcements/tuning,
   etc.).
6. **Duplicate and close-match report** — exact URL/video_id; close existing
   recordings with matching date/venue/performer/title/repertoire; all
   existing structured recordings featuring matched performers; strong close
   alternatives even for exact matches.
7. **Classification summary — existing vs new** — exact existing matches;
   close matches needing confirmation (spelling/alias or false friend);
   ambiguous; new/missing; special non-single entities (e.g. Ragamalika).
8. **Pending entities (only if approved)** — performers, ragas, composers,
   compositions, talas that would need creating or confirming.
9. **Approval request** — explicit line: "No changes have been written. Reply
   with approval and decisions for every CLOSE/MISSING/AMBIGUOUS item."

Keep the report consolidated (tables/lists, not prose essays).

### 4. Stop — do not write

Wait for the developer's explicit approval and decisions. A general "looks
okay" on a report that still has unanswered CLOSE/MISSING/AMBIGUOUS items is
**not** sufficient — ask for those specific choices. If the user corrects
metadata manually, re-run the preview (or recompute matches) and re-present the
affected section before writing.

### 5. Only after explicit approval — write in dependency order

Record the developer's approved mapping in the session reply before mutating.

1. **New ragas** (only if approved and source URL verifiable):
   ```bash
   python3 carnatic/write_cli.py add-raga --id <id> --name "<name>" \
       --source-url "<url>" --source-label "<label>" --source-type <type> \
       [--aliases "<csv>"] [--melakarta <n>] [--parent-raga <id>] [--notes "<text>"]
   ```
2. **New composers / musicians** (only if approved and verifiable source URL;
   historical composers may have `instrument: null`, `era: null`):
   ```bash
   python3 carnatic/write_cli.py add-musician --id <id> --label "<label>" \
       --source-url "<url>" --source-label "<label>" --source-type <type> \
       [--era <era>] [--instrument <instrument>] [--born <year>] [--died <year>] \
       [--bani <bani>] [--aliases "<csv>"]
   ```
3. **New compositions** (requires verified `composer_id` and `raga_id`):
   ```bash
   python3 carnatic/write_cli.py add-composition --id <id> --title "<title>" \
       --composer-id <id> --raga-id <id> [--tala <tala>] [--language <lang>] \
       [--aliases "<csv>"] \
       [--source-url "<url>"] [--source-label "<label>"] [--source-type <type>] \
       [--notes "<text>"]
   ```
   If a composition is a varnam/gitam/padam/javali/thillana/svarajati etc.,
   record that in `notes`; preserve disputed/attribution caveats in `notes`.
4. **New talas** (only if genuinely missing from `carnatic/data/talas.json`):
   `python3 carnatic/write_cli.py add-tala --id <id> --label "<label>" [--search-terms "<terms>"]`
5. **Aliases for every confirmed close match / new entity** (ADR-210):
   ```bash
   python3 carnatic/write_cli.py add-alias --entity <musician|raga|composition> \
       --id <existing_id> --alias "<source spelling>"
   ```
   Composers are musician entities. Add each spelling once (idempotent), and do
   not create a new node for a spelling variant of an existing entity.
6. **New recording file** `carnatic/data/recordings/{id}.json` — there is no
   `write_cli.py` recording-create verb, so use an atomic Python script
   (temp file in `recordings/` + `os.replace`) or the `bani_add.py` bundle
   channel; never hand-edit JSON in place and never edit `graph.json`.
   Use this shape (bare object, no wrapper, `id` must equal filename):
   ```json
   {
     "id": "sunaadalahari_20260904_amritha_murali",
     "video_id": "D43ooN98kp4",
     "url": "https://youtu.be/D43ooN98kp4",
     "title": "…",
     "short_title": "…",
     "date": "2026-09-04",
     "venue": "Sunaadalahari",
     "occasion": "…",
     "sources": [
       { "url": "https://youtu.be/D43ooN98kp4", "label": "YouTube — KavyaVriksha", "type": "other" }
     ],
     "sessions": [
       {
         "session_index": 1,
         "performers": [
           { "musician_id": "amritha_murali", "role": "vocal" },
           { "musician_id": "rk_shriramkumar", "role": "violin" },
           { "musician_id": "manoj_siva", "role": "mridangam" }
         ],
         "performances": [
           {
             "performance_index": 1,
             "timestamp": "00:00:00",
             "offset_seconds": 0,
             "composition_id": "…",
             "raga_id": "…",
             "tala": "adi",
             "composer_id": "…",
             "display_title": "…",
             "type": "kriti",
             "notes": "…"
           }
         ]
       }
     ]
   }
   ```
   Mapping conventions for performances:
   - `timestamp` canonical `HH:MM:SS`; `offset_seconds` exact integer.
   - `composition_id`, `raga_id`, `tala`, `composer_id`: only IDs that exist
     in the graph after step 1–4; otherwise `null` + explanatory `notes` and
     the item stays in Open questions / approved pending list.
   - Do not duplicate a composition match with a conflicting catalog
     raga/composer/tala; resolve the conflict before writing.
   - Manodharma segments: `composition_id: null`, `composer_id: null`,
     `tala: null`, matched `raga_id`, `type: "alapana"` (or `"tanam"`),
     `display_title: "<Raga> — Alapana"` / `"<Raga> — Thanam"`.
   - **Combined prelude + composition under one timestamp** (e.g. "raga alapana
     followed by <kriti>"): keep one performance at that timestamp with the
     composition id, `type: "kriti"`, and a `notes` entry such as
     `"raga alapana precedes (combined in source; no separate timestamp)"`;
     flag for the developer. If separate timestamps are known, split them.
     The import CANNOT invent timestamps that the description does not give.
   - **Slokam/viruttam + composition under one timestamp** (e.g. "slokam
     followed by <kriti>"): one performance with the composition id and a
     `notes` entry recording the slokam prefix; flag for the developer.
   - **Tani avartanam mentioned inside a composition line** (e.g. "… composition
     … and tani avartanam, tala Adi"): record the composition performance and
     add a `notes` entry `"tani avartanam follows in same line/timestamp; split
     when timing known"`; do not invent a separate timestamp. If a standalone
     tani timestamp exists, use `type: "tani"`, `display_title: "Tani
     Avarthanam"`, tala if stated.
   - Passing mention of `alapana`/`ragam`/`thanam` without a separate timestamp
     is a note, not a separate performance.
   - Tala qualifiers (`Chatusra Ata`, `Adi Tisra Nadai`, `Adi (2 Kalai)`) →
     canonical tala id/name (`ata`, `adi`) + modifier in `notes`; do not lose
     the qualifier.
   - Ragamalika / viruttam / sloka without a single raga: use the existing
     placeholder `raga_id: "ragamalika"` (ADR-210 moving-forward convention)
     rather than `null`; put the raga list/context in `notes` and use
     `display_title` like `Ragamalika — Sloka`.
   - Item types: use the existing convention (`varnam`, `swarajathi`,
     `gitam`, `sloka`, `viruttam`, `thillana`, `padam`, `javali`, `pallavi`,
     `tani`, `kriti`, etc.) as approved.
   - Composer missing in source: keep `composer_id: null` + `notes` explaining
     the theme/composer hint, **unless** the developer explicitly confirmed the
     thematic attribution applies.
   - Unmatched performer: `musician_id: null`, `unmatched_name` exact raw name,
     optional `note`; never silently omit.
7. **Validate and render:**
   ```bash
   python3 carnatic/cli.py validate
   bani-render
   python3 carnatic/cli.py validate   # re-check after render/index update
   ```
8. **Flag unresolved items** in `carnatic/OPERATIONS.md` → Open questions
   (e.g. unmatched performer, unverified composer, editorially missing source
   fields, combined segments awaiting timestamps) and note all new/changed IDs
   with `[RECORDING+]`, `[PERF+]`, `[RAGA+]`, `[COMP+]`, `[COMPOSER+]`,
   `[FLAG]` prefixes.
9. **Commit** only after the approved writes pass validate + render, following
   the standard Bani Flow commit protocol (`data(recording): …`), and only if
   the developer's approval covers committing/pushing (otherwise stop after the
   writes and report the diff).

## Loose description structure — parsing conventions

Typical free-form description (KavyaVriksha / artist channel style):

```text
<prose about the concert and theme, date, venue>

Artists
<Name1>-Vocal
<Name2> – Violin
<Name3> - Mridangam
<Name4> and <Name5> - Tanpura

00:00:00  slokam followed by <comp> in raga <Raga>, tala <Tala> (note composed by <Composer>)
00:09:16 gitam - <comp>, raga <Raga>, tala <Tala>
00:14:42  varnam <comp>, raga <Raga> , tala <Tala>
00:25:34  raga alapana followed by <comp> in raga <Raga>, tala <Tala>
01:22:08 svarajati <comp>, raga <Raga>, tala <Tala>
01:35:12 <comp>, vivaadi raga <Raga>, tala <Tala>
01:42:15 raga alapana followed by <comp> in raga <Raga> and tani avartanam, tala <Tala>
02:37:27  <comp>, raga <Raga>, tala <Tala>
02:45:02 <comp> in raga <Sri>, tala <Tala>
```

Known variations to handle or flag explicitly:
- Performer separators: `:`, `-` (with or without spaces), `–`, `—`, `=`;
  `Role: Name` and `Name-Role`; multiple names joined by `and`, `&`, `,`, `with`.
- Case and diacritics vary (`Sankarabharanam` vs `Shankarabharanam`,
  `Syama Sastri` vs `Shyama Shastri`, `Lalita` vs `Lalitha`). These become
  `EXACT` only via existing aliases; otherwise `CLOSE` — never auto-resolve;
  add an alias after approval.
- Free-prose track lines may omit the separator after the timestamp and may
  wrap across lines. If a track line is wrapped, rejoin it manually before
  trusting the parse (and report it).
- Raga appears as `in raga X`, `raga X`, `ragam X`, or `vivaadi raga X`;
  `raga alapana followed by ...` is a prelude, not a raga name.
- Tala may appear as `tala X`, `talam X`, or `in X tala`. Qualifiers (`Tisra
  Nadai`, `Chatusra Ata`, `2 Kalai`) are notes, not part of the canonical tala
  id. Unknown talas (e.g. `Khanda Matya`) must be flagged, not silently mapped.
- Composer appears only when explicitly stated (`composed by X`, `composer: X`,
  or inside a parenthetical note). If absent, flag it and surface the thematic
  composer hint separately; do **not** silently copy the title's theme into
  every track.
- Combined items under a single timestamp (`alapana + kriti`, `slokam + kriti`,
  `kriti + tani`) must be flagged, not split with invented timestamps.
- Item-type keywords at the start (`slokam`, `gitam`, `varnam`, `svarajati`,
  `kriti`, etc.) go to `type`/`notes`; preserve them. Parentheticals
  (`(very first kriti composed by ...)`, `(Varnam)`, `(Disputed)`,
  `(2 Kalai)`) move into `notes`; mine them for explicit composer credit.
- Ragamalika / viruttam / sloka without a single raga: use the `ragamalika`
  placeholder convention (ADR-210) and list what is known in `notes`.
- Announcements/tuning/speech: `type: "misc"`.
- If the description has no timestamped tracklist or no performer block, stop
  and ask the developer for the metadata; do not hallucinate a tracklist from
  prose. Thematic prose describing compositions is not a tracklist.

## Helper script quick reference

Path: `.agents/skills/bani-librarian-misc/scripts/misc_preview.py`

```bash
python3 .agents/skills/bani-librarian-misc/scripts/misc_preview.py <youtube-url>
python3 .agents/skills/bani-librarian-misc/scripts/misc_preview.py <youtube-url> --metadata-file <yt-dlp-json>
python3 .agents/skills/bani-librarian-misc/scripts/misc_preview.py <youtube-url> --json
```

- Read-only: never writes to `carnatic/data/`.
- Exact/alias matching is based on IDs, names, and aliases (ragas,
  compositions, musicians/composers) from the current `graph.json`; close
  matching uses normalized edit similarity plus a transliteration/phonetic
  key. It reports **all** close candidates above the threshold plus weak
  candidates when there is no match.
- Composition suggestions list catalog compositions in the parsed raga when a
  title is missing or close; these are **review hints**, not matches.
- Thresholds are heuristics; the librarian owns the final judgment and must
  never auto-resolve a `CLOSE`/`AMBIGUOUS`/`MISSING` result.
