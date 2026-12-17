---
name: bani-librarian-vaak
description: Import a Vaak Foundation YouTube concert into the Bani Flow archive with a read-only review-first workflow. Use when the user supplies a Vaak YouTube link (youtu.be/… or youtube.com/watch?v=…), asks to import a Vaak concert/recording, or asks to parse a Vaak tracklist for ragas, compositions, composers, talas, timestamps, performers, and venue; match everything against the existing database; report duplicates/close matches/missing information; and prepare an approval-gated recording JSON. Never writes until the developer explicitly approves.
---

# 🎼 Librarian — Vaak Import (advanced `bani-librarian` function)

Use this skill when the input is a **Vaak Foundation YouTube upload** (full concert
or a single-track Vaak upload). Vaak descriptions are unusually structured:
they usually contain a performer roster and a timestamped tracklist with raga,
composition, tala, and composer.

This workflow is **review-first**. The only automatic action is read-only
metadata retrieval and matching against the current graph. **Nothing is written
to the database — no data files, no `write_cli.py` calls, no commits, no
`OPERATIONS.md` edits — until the developer explicitly approves the proposed
mapping.**

The read-only parser/matcher lives at:
`.agents/skills/bani-librarian-vaak/scripts/vaak_preview.py`

## Hard rules

- **Approval gate first.** Produce the consolidated review report and stop. Do
  not create/edit any data file until the user says to proceed.
- **Never guess missing information.** If a raga, composition, composer, tala,
  performer, date, or venue is absent or uncertain, list the raw source text,
  every close candidate, and ask the developer to resolve it.
- **Never invent entities or sources.** New ragas/composers/musicians/
  compositions require a verifiable source URL; a Vaak description alone is not
  a Wikipedia/verifiable reference page for a new node. Do not add lineage
  edges from a concert listing.
- **IDs are permanent.** Never rename an existing node/recording/composition/
  raga/composition id. A spelling difference (e.g. Vaak's "Maharajapuram
  Santhanam" vs existing id `maharajapuram_santanam`, label "Maharajapuram
  Santanam") is a mapping decision for the developer, not an automatic rename.
- **Record every confirmed spelling as an alias (ADR-210).** When a CLOSE match
  is approved as an existing entity, add the source spelling as an alias via
  `write_cli.py add-alias` if it is not already present. When creating a new
  entity, pass every known alternate spelling in `--aliases`. Aliases are how
  the next Vaak import resolves this spelling automatically.
- **Avoid duplicates.** Always check URL/video_id, existing recordings, and
  entity aliases/spelling variants. Report all close matches, not just the
  first one the matcher finds.
- **Never silently drop an unmatched performer.** They must appear in the
  review; on approved writes, use `musician_id: null` + `unmatched_name` and
  flag them in `carnatic/OPERATIONS.md` → Open questions if still unresolved.
- **Vaak full concerts go into `carnatic/data/recordings/{id}.json`** as a
  structured recording — do **not** add per-track `youtube[]` entries to
  musician nodes. (Single-track Vaak uploads also use a recording file, as with
  existing `brinda_usa_1969_janani_ninnuvina.json`.)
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
   yt-dlp --dump-single-json --skip-download "<url>" > /tmp/vaak_meta.json
   ```
   and re-run the preview with `--metadata-file /tmp/vaak_meta.json`.

## Workflow

### 1. Fetch metadata and run the read-only preview

```bash
python3 .agents/skills/bani-librarian-vaak/scripts/vaak_preview.py "<youtube-url>"
# if metadata was fetched manually:
python3 .agents/skills/bani-librarian-vaak/scripts/vaak_preview.py "<youtube-url>" \
    --metadata-file /tmp/vaak_meta.json
# structured output for debugging:
python3 .agents/skills/bani-librarian-vaak/scripts/vaak_preview.py "<url>" --json
```

The script:
- fetches `yt-dlp` metadata (`id`, `title`, `description`, `uploader`,
  `upload_date`, `duration`);
- parses performer lines (`Vocal: …`, `Violin: …`, `Mridangam: …`, also
  `Name - Role` style) and timestamped track lines;
- matches performers, ragas, compositions, composers, and talas against the
  graph, reporting **exact**, **close**, **ambiguous**, **missing**, and
  **weak** candidates;
- checks for an exact video_id duplicate in `recordings/` and musician
  `youtube[]`;
- lists close existing recordings and existing structured recordings featuring
  the matched performers;
- prints a Markdown report; `--json` prints structured data.

It never writes anywhere. Review its output critically: it is a parsing aid,
not an oracle.

If the report shows an **EXACT URL / video_id duplicate**, stop and show the
existing entry. Do not propose a re-import.

### 2. Librarian review of the raw metadata

Read the raw title and description too (the script's "Event metadata" section is
intentionally incomplete). Fill in and present:

- **Uploader check:** confirm it is Vaak (`Vaak` / `Vaak Foundation`); warn and
  stop if it is not.
- **Date:** prefer an explicit date in title/description, formatted `YYYY-MM-DD`
  or partial (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`, `1960s`). Show source phrase;
  flag conflicting dates.
- **Venue:** canonicalize consistently with existing recordings (e.g. "Music
  Academy, Madras" vs "Madras Music Academy" — show existing variants and ask
  if ambiguous).
- **Occasion:** concise, factual summary from description/title; mark as
  inferred if not stated explicitly.
- **Title / short_title:** propose both; keep faithful to source.
- **Recording id:** propose a permanent snake_case id (e.g.
  `music_academy_1978_maharajapuram_santanam`), check no collision in
  `data/recordings/`, and ask the developer to confirm (IDs are permanent).
- **Sessions:** normally one session for a Vaak upload; if the description
  indicates multiple performer configurations, split sessions explicitly.

### 3. Present the consolidated review report

The report must include all of these sections, in this order:

1. **Source metadata** — URL, video_id, raw title, uploader, upload date,
   duration, description track-line count; warning if not Vaak.
2. **Proposed event metadata** — recording id, title, short_title, date,
   venue, occasion, sources label/type. State which values are inferred.
3. **Performers** — table: raw name | source role | canonical role | match
   status | exact id | all close candidates. Include `role_valid` warning when
   the role is outside `carnatic/render/roles.py` (note `vocal_support` is an
   existing recording convention even though absent from `roles.py`; confirm).
4. **Proposed tracklist** — table: # | timestamp | raw source line/fields |
   raga → match | composition → match | composer → match | tala → match |
   proposed display_title / type / notes | flags. Show exact matched ids and
   all close candidates compactly.
5. **Missing or ambiguous information — needs developer input** — every
   `CLOSE`/`AMBIGUOUS`/`MISSING` item, every missing source field (composer,
   tala, composition title, performer, raga), with raw text and candidate
   metadata (e.g. existing composition's raga/composer/tala; existing
   musician's compositions count). Also list parser warnings (single raga
   token interpreted as alapana, combined tala+composer fields, duplicate raga
   tokens, announcements/tuning, etc.).
6. **Duplicate and close-match report** — exact URL/video_id; close existing
   recordings with matching date/venue/performer/title/repertoire; all
   existing structured recordings featuring matched performers; strong close
   alternatives even for exact matches (e.g. Kanada → `kaanada` vs `kannada`).
7. **Classification summary — existing vs new** — exact existing matches;
   close matches needing confirmation (spelling/alias or false friend);
   ambiguous; new/missing; special non-single entities (e.g. Ragamalika).
8. **Pending entities (only if approved)** — performers, ragas, composers,
   compositions, talas that would need creating or confirming.
9. **Approval request** — explicit line: "No changes have been written. Reply
   with approval and decisions for every CLOSE/MISSING/AMBIGUOUS item."

The script already emits most of this; augment it with your curated event
metadata and judgment. Keep the report consolidated (tables/lists, not prose
essays).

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
   If a composition is a varnam/padam/javali/thillana etc., record that in
   `notes`; preserve disputed/attribution caveats in `notes`.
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
     "id": "music_academy_1978_maharajapuram_santanam",
     "video_id": "W0Zl049vbQM",
     "url": "https://youtu.be/W0Zl049vbQM",
     "title": "…",
     "short_title": "…",
     "date": "1978-10-29",
     "venue": "Music Academy, Madras",
     "occasion": "…",
     "sources": [
       { "url": "https://youtu.be/W0Zl049vbQM", "label": "YouTube — Vaak Foundation", "type": "other" }
     ],
     "sessions": [
       {
         "session_index": 1,
         "performers": [
           { "musician_id": "maharajapuram_santanam", "role": "vocal" },
           { "musician_id": "tn_krishnan", "role": "violin" },
           { "musician_id": "vellore_ramabhadran", "role": "mridangam" }
         ],
         "performances": [
           {
             "performance_index": 1,
             "timestamp": "00:00:00",
             "offset_seconds": 0,
             "composition_id": "…",
             "raga_id": "…",
             "tala": "ata",
             "composer_id": "poochi_srinivasa_iyengar",
             "display_title": "Nera Nammithi",
             "notes": "varnam"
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
     raga/composer; resolve the conflict before writing.
   - Manodharma segments: `composition_id: null`, `composer_id: null`,
     `tala: null`, matched `raga_id`, `type: "alapana"` (or `"tanam"`),
     `display_title: "<Raga> — Alapana"` / `"<Raga> — Thanam"`.
   - `Tani Avarthanam`: `type: "tani"`, `display_title: "Tani Avarthanam"`,
     `tala` if stated (e.g. `adi`; put "(2 Kalai)" in `notes`).
   - RTP pallavi: `type: "pallavi"`, matched raga, tala if stated,
     `composition_id: null`, `display_title: "<Raga> — Pallavi: <line>"`
     (or `<Raga> — Pallavi`), pallavi line in `notes`.
   - Ragamalika / viruttam / sloka without a single raga: use the existing
     placeholder `raga_id: "ragamalika"` (ADR-210 moving-forward convention)
     rather than `null`; put the raga list/context in `notes` and use
     `display_title` like `Ragamalika — Sloka` or
     `Thirandezhudhalai (Viruttam — Ragamalika)`.
   - Announcements/tuning/speech: `type: "misc"` (or similar established
     type), null composition/raga/composer/tala, descriptive `display_title`
     and `notes`.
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
   fields) and note all new/changed IDs with `[RECORDING+]`, `[PERF+]`,
   `[RAGA+]`, `[COMP+]`, `[COMPOSER+]`, `[FLAG]` prefixes.
9. **Commit** only after the approved writes pass validate + render, following
   the standard Bani Flow commit protocol (`data(recording): …`), and only if
   the developer's approval covers committing/pushing (otherwise stop after the
   writes and report the diff).

## Vaak description structure — parsing conventions

Typical Vaak description:

```text
…prose about the concert…

Vocal: <name>
Vocal Support: <name(s)>
Violin: <name>
Mridangam: <name>
Ghatam: <name>

00:00:00 - <Raga> - <Composition> (<type>) - <Tala> - <Composer>
00:04:07 - <Raga> - <Composition> - <Tala> - <Composer>
00:21:33 - <Raga>                       ← single raga token = alapana/prelude
00:25:39 - <Raga> - Alapana|Ragam|Thanam
01:27:32 - <Raga> - <Composition> - Adi (2 Kalai) - <Composer>
02:06:00 - Tani Avarthanam - Adi (2 Kalai)
02:28:38 - <Raga> - Pallavi - <tala> - <pallavi line>
02:56:13 - Ragamalika - <list of ragas> - <Sloka/Viruttam/Padam>
03:33:56 - <Raga> - <Composition> (Mangalam) - Adi - <Composer>
```

Known variations to handle or flag explicitly:
- `Name - Role` and `Role: Name` performer formats; multiple names joined by
  `&` / `and`.
- Role synonyms: `Mrudangam`/`Mridangam`, `Khanjira`/`Kanjira`,
  `Tampura`/`Tanpura`/`Tambura`, `Vocal Support` (`vocal_support`),
  `Vocal & Gejjal`, `Nattuvanar`, `Morsing`; map to canonical roles where
  possible and flag roles outside `carnatic/render/roles.py`.
- Tail field order can be composer-before-tala
  (`… - Arunagirinathar - Adi`), or tala+composer merged in one field
  (`… - Adi (Tisra Nadai) Tarangampadi Panchanada Iyer`); the script attempts
  this split and flags it for verification.
- Duplicate raga token in the middle
  (`Karnataka Behag - Nenendu Vedukudura - Karnataka Behag - Adi - Tyagaraja`);
  script removes it with a note.
- Parentheticals: `(Varnam)`, `(Javali)`, `(Padam)`, `(Thillana)`,
  `(Mangalam)`, `(Sloka)`, `(Viruttam)`, `(Incomplete)`, `(Disputed)`,
  `(Own Composition)`, `(Tuned by …)`, `(2 Kalai)` → move into `notes` (or
  `type`/display_title where existing convention does), do not lose them.
- Tala parsing strips kalai/nadai parentheses to notes
  (`Adi (2 Kalai)` → tala `adi`, note `2 Kalai`).
- `Unknown`/missing composer/tala/composition on a standard composition track
  must be reported as missing, not silently left null.
- `Ragamalika` / `Viruttam` / `Sloka` / `Thirupugazh` returns: there may be no
  single composition/raga/composer; represent what is known and flag what the
  source omits.
- If the description has no timestamped tracklist or no performer block, stop
  and ask the developer for the metadata; do not hallucinate a tracklist from
  prose.

## Helper script quick reference

Path: `.agents/skills/bani-librarian-vaak/scripts/vaak_preview.py`

```bash
python3 .agents/skills/bani-librarian-vaak/scripts/vaak_preview.py <youtube-url>
python3 .agents/skills/bani-librarian-vaak/scripts/vaak_preview.py <youtube-url> --metadata-file <yt-dlp-json>
python3 .agents/skills/bani-librarian-vaak/scripts/vaak_preview.py <youtube-url> --json
```

- Read-only: never writes to `carnatic/data/`.
- Exact/alias matching is based on IDs, names, and aliases (ragas,
  compositions, musicians/composers) from the current `graph.json`; close
  matching uses normalized edit similarity plus a transliteration/phonetic
  key. It reports **all** close candidates above the threshold plus weak
  candidates when there is no match.
- Thresholds are heuristics; the librarian owns the final judgment and must
  never auto-resolve a `CLOSE`/`AMBIGUOUS`/`MISSING` result.
