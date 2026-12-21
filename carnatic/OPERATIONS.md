# Carnatic Guru-Shishya Knowledge Graph — Operating Manual

This is the operating manual: CLI tools, workflows, and the data model reference.
The agent map (hard rules, roles, commit protocol, startup) is `AGENTS.md` at the
project root. Dated learning logs live in `carnatic/LEARNINGS.md` (recall on
demand, not read at session start).

## Project layout
```
carnatic/
  data/musicians.json     ← canonical source of truth (nodes + edges + recordings)
  data/compositions.json  ← ragas[], composers[], compositions[] — bani flow seed data
  render/                 ← render package; entry point: `bani-render` (or `.venv/bin/bani-render`)
  crawl.py                ← Wikipedia scraper (uses disk cache in data/cache/)
  serve.py                ← zero-dep local server, opens http://localhost:8765/graph.html
  graph.html              ← derived artefact — NEVER hand-edit
```


## Context hygiene — HARD RULE (LLM token cost)

**Never `read_file` / `Read` the derived artefacts into context:**

| File | Size | Instead |
|---|---|---|
| `carnatic/graph.html` | ~8 MB | never read — it is generated output |
| `carnatic/data/graph.json` | ~950 KB | query with `python3 carnatic/cli.py ...` |
| `data/musicians.json`, `data/compositions.json` | large | `cli.py stats` / `get-*`; full read only to build an `apply_diff` |

Reading any one of these once can cost 200k+ tokens. Use the CLI queries and
`grep` for everything; reserve full reads of `musicians.json`/`compositions.json`
for the moment you actually need to construct a diff, and even then prefer
`get-musician <id>` for the single field you are changing.

## Virtual environment — HARD RULE

All commands in this project must run inside the project venv (`.venv` or
`.bani-flow`, whichever exists in this checkout):
```bash
source .venv/bin/activate   # once per shell session (or .bani-flow/bin/activate)
# then:
bani-render               # rebuild graph.html
bani-serve                # local dev server
python3 carnatic/cli.py stats
```
If `.venv` is not activated, `bani-render` will not be found on PATH.
Never use the system `python3` or a global `pip` for this project.

## Session startup

See `AGENTS.md` → **Session startup**. In short: activate the venv, orient with
`cli.py stats`, skim **Open questions** below. Use targeted CLI queries before
any full-file read.

> **Full file reads** (`read_file: musicians.json`) are reserved for patching sessions where you need to construct an `apply_diff` block. Even then, use `python3 carnatic/cli.py get-musician <id>` to retrieve the exact current value of a field before constructing the diff — not the whole file. For the canonical data schema, see `carnatic/data/READYOU.md`.

## CLI Tools (ADR-014)
```bash
# Orientation
python3 carnatic/cli.py stats

# Existence checks (exit 0 = found, exit 1 = not found)
python3 carnatic/cli.py musician-exists   <id_or_label>
python3 carnatic/cli.py raga-exists       <id_or_name>
python3 carnatic/cli.py composition-exists <id_or_title>
python3 carnatic/cli.py recording-exists  <id_or_title>
python3 carnatic/cli.py url-exists        <youtube_url>

# Lookup (compact summary; add --json for full object)
python3 carnatic/cli.py get-musician      <id>
python3 carnatic/cli.py get-raga          <id>
python3 carnatic/cli.py get-composition   <id>
python3 carnatic/cli.py gurus-of          <musician_id>
python3 carnatic/cli.py shishyas-of       <musician_id>
python3 carnatic/cli.py lineage           <musician_id>
python3 carnatic/cli.py recordings-for    <musician_id>
python3 carnatic/cli.py compositions-in-raga <raga_id>

# Validation (run after any write or apply_diff patch)
python3 carnatic/cli.py validate
```

## Write CLI Tools (ADR-015)

**Use these commands for all standard write operations.** They are atomic, validate
referential integrity before writing, and are idempotent (safe to run twice).
`write_cli.py` writes only to `musicians.json` and `compositions.json` — never to
`graph.json` (a derived artefact). After any write session, run `bani-render`.

```bash
# Musician graph writes
python3 carnatic/write_cli.py add-musician     --id <id> --label <label> --era <era> \
                                                --instrument <inst> --source-url <url> \
                                                --source-label <label> --source-type <type> \
                                                [--aliases <csv>] [--born <year>] [--died <year>] [--bani <bani>]

python3 carnatic/write_cli.py add-alias        --entity <musician|raga|composition> --id <id> \
                                                --alias "<alternate spelling>"

python3 carnatic/write_cli.py add-edge         --source <guru_id> --target <shishya_id> \
                                                --confidence <float> --source-url <url> \
                                                [--note <text>]

python3 carnatic/write_cli.py add-youtube      --musician-id <id> --url <yt_url> \
                                                --label <label> \
                                                [--composition-id <id>] [--raga-id <id>] \
                                                [--year <int>] [--version <text>]

python3 carnatic/write_cli.py add-source       --musician-id <id> --url <url> \
                                                --label <label> --type <type>

python3 carnatic/write_cli.py remove-edge      --source <guru_id> --target <shishya_id>

python3 carnatic/write_cli.py patch-musician   --id <id> --field <field> --value <value>
# Permitted fields: label, aliases, born, died, era, instrument, bani, traditions, sources (id immutable)

python3 carnatic/write_cli.py patch-edge       --source <guru_id> --target <shishya_id> \
                                                --field <field> --value <value>
# Permitted fields: confidence, source_url, note

# Composition data writes
python3 carnatic/write_cli.py add-raga         --id <id> --name <name> \
                                                --source-url <url> --source-label <label> \
                                                --source-type <type> \
                                                [--aliases <csv>] [--melakarta <int>] \
                                                [--parent-raga <id>] [--notes <text>]

python3 carnatic/write_cli.py add-composer     --id <id> --name <name> \
                                                --source-url <url> --source-label <label> \
                                                --source-type <type> \
                                                [--musician-node-id <id>] \
                                                [--born <year>] [--died <year>]

python3 carnatic/write_cli.py add-composition  --id <id> --title <title> \
                                                --composer-id <id> --raga-id <id> \
                                                [--tala <tala>] [--language <lang>] [--aliases <csv>] \
                                                [--source-url <url>] [--source-label <label>] \
                                                [--source-type <type>] [--notes <text>]
```

**Exit codes:** 0 = written or duplicate-skipped. 1 = validation error (file unchanged).
**Output prefixes:** `[NODE+]` `[EDGE+]` `[EDGE-]` `[EDGE~]` `[YOUTUBE+]` `[RAGA+]` `[RAGA~]` `[COMPOSER+]` `[COMP+]` `[ALIAS+]` `[SOURCE+]` `SKIP (duplicate)` `ERROR`

> **When to use `apply_diff` instead:** Recording files (`recordings/*.json`), adding
> `notes` fields to compositions, or any operation not yet covered by `write_cli.py`.

### YouTube ingestion — mandatory pre-checks (Workflow A + H)
Before adding any YouTube link:
1. `python3 carnatic/cli.py url-exists <url>` — if FOUND, report and stop.
2. `python3 carnatic/cli.py musician-exists "<artist name>"` — note exact id if FOUND; flag if NOT FOUND.
3. `python3 carnatic/cli.py raga-exists "<raga name>"` — note exact id if FOUND; add raga first (`add-raga`) if NOT FOUND, then `bani-render`.
4. `python3 carnatic/cli.py composition-exists "<composition name>"` — note exact id if FOUND; add composition first (`add-composition`) if NOT FOUND, then `bani-render`.
5. `python3 carnatic/write_cli.py add-youtube --musician-id <id> --url <url> --label <label> [--raga-id <id>] [--composition-id <id>] [--year <year>]`

### Playlist ingestion (Workflow H — batch from playlist_meta.py output)
```
Step 0: bani-render  (ensure graph.json is current)
Step 1: For each playlist entry — run pre-checks 1–4 above, then add-youtube.
Step 2: bani-render && python3 carnatic/cli.py validate
```

## Core workflow
1. User drops a Wikipedia URL, YouTube link+title, or verbal correction
2. **Use `write_cli.py` commands** for standard mutations; fall back to `apply_diff` only for operations not covered
3. When tagging recordings: also add `composition_id`, `raga_id`, `year` to youtube entries where identifiable
4. Run `bani-render` — confirm node/edge counts change as expected
5. Run `python3 carnatic/serve.py` to visualise (or remind user to refresh if already running)
6. **End of session**: update Open questions below if anything was resolved or newly blocked, then commit and push (see `AGENTS.md` → Commit protocol, or `/commit` in pi).

## Patching rules
- **Never edit `graph.html` by hand**
- **Prefer `write_cli.py` commands** over hand-constructed `apply_diff` blocks for all covered operations
- `apply_diff` remains valid for recording files and uncovered operations
- Log every change: `[NODE+]`, `[EDGE+]`, `[EDGE-]`, `[EDGE~]`
- Check for duplicate `id` (nodes) and `(source, target)` pair (edges) before appending

## Adding a musician
1. Fetch Wikipedia page; extract infobox `teacher`/`students` + prose lineage patterns
2. Check all existing `label` fields for name variant collisions before creating a node
3. Significance filter: Sangeetha Kalanidhi recipient, or necessary topological link
4. Use `note` to qualify: `"first guru"`, `"principal guru"`, `"gurukula training, N years"`
5. **Do not infer edges from shared bani** — require explicit lineage statement

## Wikipedia URL health — optional audit
Run this at the start of a session (or on request) to surface broken links for human attention.
The agent **reports** broken URLs; it does **not** automatically hunt replacements unless asked.
```bash
python3 -c "
import urllib.request, json, time
with open('carnatic/data/musicians.json') as f: data = json.load(f)
for node in data['nodes']:
    url = node['wikipedia']
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        resp = urllib.request.urlopen(req, timeout=8)
        final = resp.geturl()
        status = 'REDIRECT → ' + final if final != url else 'OK'
    except Exception as e:
        status = '404'
    if status != 'OK':
        print(f\"{status:40s}  {node['id']}  {url}\")
    time.sleep(0.25)
"
```
- **404** lines = stub or wrong title; flag in Open questions below for community attention
- **REDIRECT** lines = URL works but should be updated to the canonical final URL
- Nodes with no own Wikipedia page are valid; their `wikipedia` field should point to the
  page that most prominently mentions them (e.g. a parent's article)

## Adding YouTube recordings
- Links **must be annotated** with the video title (URL alone is not enough)
- Parse title → identify artist(s) → match to existing node `label`
- Extract 11-char video ID; append extended object to node's `youtube` array
- A recording can belong to multiple nodes (duets etc.)
- Flag unmatched artists — do not silently drop or create unevaluated nodes
- **Always tag** `composition_id`, `raga_id`, and `year` where identifiable from the title/metadata
- `composition_id` and `raga_id` must reference IDs in `compositions.json`; add new entries there first if needed

## Adding compositions/ragas
- New ragas: add to `compositions.json` `ragas[]` — require Wikipedia URL and musicological `notes`
- New composers: add to `compositions.json` `composers[]` — set `musician_node_id` if they are also a lineage node
- New compositions: add to `compositions.json` `compositions[]` — require verified `composer_id` and `raga_id`
- IDs are snake_case and permanent once set — never rename
- After any change to `compositions.json`, re-run `bani-render` to rebuild lookup tables

## Data model quick reference
**Node:** `id` (snake_case, never rename), `label`, `aliases[]`, `sources[]`, `born`, `died`, `era`, `instrument`, `bani`, `youtube[]`
**Edge:** `source` (guru id), `target` (shishya id), `confidence` (0–1), `source_url`, `note`
**YouTube entry (extended):** `url`, `label`, `composition_id` (opt), `raga_id` (opt), `year` (opt)
**Era values:** `trinity` · `bridge` · `golden_age` · `disseminator` · `living_pillars` · `contemporary`
**Instrument values:** `vocal` · `veena` · `violin` · `flute` · `mridangam` · `bharatanatyam` (add new freely)
**Confidence:** 0.95–1.0 explicit · 0.85–0.94 cross-confirmed · 0.70–0.84 single source · <0.70 speculative (must have `note`)
**compositions.json raga:** `id`, `name`, `aliases`, `melakarta`, `parent_raga`, `wikipedia`, `notes`
**compositions.json composer:** `id`, `name`, `musician_node_id`, `born`, `died`, `wikipedia`
**compositions.json composition:** `id`, `title`, `aliases[]`, `composer_id`, `raga_id`, `tala`, `language`, `sources[]`, `notes`
**Aliases (ADR-210):** every raga, composition, and musician node carries `aliases: string[]`; add discovered source spellings with `write_cli.py add-alias --entity <musician|raga|composition> --id <id> --alias "<text>"` (composers are musician nodes). Do not create a new node for a spelling variant of an existing entity.

## Change log prefixes
`[NODE+]` · `[EDGE+]` · `[EDGE-]` · `[EDGE~]` · `[YOUTUBE+]` · `[YOUTUBE~]` · `[COMP+]` · `[RAGA+]` · `[COMPOSER+]` · `[FLAG]`

## Server
```bash
python3 carnatic/serve.py        # http://localhost:8765/graph.html
python3 carnatic/serve.py 9000   # custom port
```
YouTube embeds require localhost — never open graph.html as a file:// URL.

---

## Schema changes — ADR convention

No persona needed. To change the schema: write `plans/ADR-NNN-<slug>.md`
(next number after the highest existing ADR), status **Proposed**; get user
approval; mark **Accepted**; implement on a branch `adr/NNN-<slug>` and merge
via PR. Cite `[ADR: ADR-NNN]` in the implementing commits. An ADR that replaces
an older one marks the older one **Superseded**.

---

## Bundle schema (v1)  ← ADR-083 reference

Schema contract for `bani_add_bundle.json` (browser→disk write channel). Full spec: `plans/ADR-083-bani-add-bundle-canonical-write-channel.md`.

**Envelope** (every bundle must have these top-level keys):
```json
{ "schema_version": 1, "generated_at": "<ISO-8601 UTC>", "items": { … } }
```

**Whitelisted item type keys** (in fixed processing order):
`ragas` → `composers` → `musicians` → `compositions` → `recordings` → `edges`

Any other key under `items` is a hard-error: `bani_add.py` exits 1 before processing any items.

**Version gate**: `schema_version > MAX_VERSION (1)` → immediate refusal with upgrade hint.
Additive field additions (new optional field on an existing item) do NOT bump the version.

**`addToBundle(type, obj)`** in `entry_forms.js` throws `Error("addToBundle: unknown type '…'")` on a non-whitelisted type — no silent drops.

**`MusicianItem` discriminator** (`type` field, required):
- `"new"` — create musician node + seed `youtube[]`
- `"youtube_append"` — append `youtube[]` entries to existing musician

**`YoutubeEntryItem`** shape is byte-equivalent to one on-disk `node.youtube[]` element (recital track or lecdem — see ADR-077 for `kind`/`subjects` fields). The ingester forwards all keys to `writer.add_youtube` (transport, not translator).

---

## Open questions  ← living memory of what is unresolved

Only genuinely-open items live here. When an item is resolved, move it to
`plans/open-questions-archive.md` rather than marking it in place.

#### Narada Gana Sabha 1994 — Semmangudi / TN Krishnan editorial gaps (raised 2026-12-21, librarian)
Recording `narada_gana_sabha_1994_semmangudi` (Semmangudi Srinivasa Iyer, TN
Krishnan, Guruvayur Dorai; YouTube `8hLVd8gj8nU`, Events CMANA) added with new
composition `sri_kanta_niyeda` and alias updates; duplicate composition
`anandha_natam_aaduvar` merged into `ananda_natam_aduvar`. The upload
description has performers only; the timestamped tracklist was supplied by the
developer.
- `[FLAG]` `Mangalam` at `01:33:00` is stored as `type: "mangalam"` with
  composition/raga/tala `null`; identity not stated in source.
- `[FLAG]` Source track `1:24:20 "one more song"` skipped at developer request.
- `[FLAG]` Description-only performers Vaikom Gopalakrishnan (ghatam), Palai
  Ramachandran (vocal support), and V Subramaniam (vocal support) omitted at
  developer request; no musician nodes exist.
- `[FLAG]` `divakara_tanujam` catalog tala `Eka` is not registered in
  `talas.json`; performance carries `Eka`.
- `[FLAG]` `sri_kanta_niyeda` language left unset (karnatik.com `c31414.shtml`
  leaves Language blank).

#### MD Ramanathan Adyar 1977 house concert — editorial gaps (raised 2026-12-18, librarian)
Recording `adyar_1977_md_ramanathan` (MD Ramanathan, TN Krishnan, Umayalpuram
Sivaraman; YouTube `6RxkiXGiIXs`, Sarasvathi Gaanam enhanced transfer) added with
new compositions `budham_ashrayami_satatam`, `ni_daya_ravalegaka`, `triloka_mata`
and aliases `UK Sivaraman` (musician), `Navaragamalika Varnam`, `Rama Kata Sudha`,
`Birana Brova` (compositions). Event date 1977-12-27 and venue Adyar, Madras were
supplied by the developer (not in YouTube metadata).

- `[FLAG]` `triloka_mata` tala: karnatik `c8838.shtml` gives `cApu` and no language;
  recorded as `misra_capu`, language omitted. Confirm tala and add language if sourced.
- `[FLAG]` `ramakatha` has no tala in catalog; its corrected source
  `https://www.karnatik.com/c2751.shtml` lists tala `madhyaadi`, which is not in
  `talas.json`; its performance has `tala: null`. Add the tala if confirmed.
- `[FLAG]` `valaci_vacciyunna` has no tala in catalog or source description;
  performance has `tala: null`.
- `[FLAG]` `biranabrova_ide` performance tala: karnatik `c33043.shtml` lists Adi
  while the concert description gives none; performance has `tala: null`.
  (Composer resolved to `tarangampadi_panchanada_iyer`.)

#### KavyaVriksha Syama Sastri concert — editorial gaps (raised 2026-12-18, librarian)
Recording `sunaadalahari_20260904_amritha_murali` (Amritha Murali, R K Shriramkumar,
Manoj Siva; KavyaVriksha upload `D43ooN98kp4`) added with 7 new compositions, the new
raga `kalkada`, the new tala `khanda_matya`, and the new musician `manoj_siva`.
- Karnatik source pages for `janani_natajana`, `parvati_janani`, `na_manavini`,
  `pahi_sri_girirajasute`, `devi_meena_netri`, and `brova_samayamide` do not list a
  language; `parvati_ninnu_ne` lists Telugu. Add languages if a reliable source is found.
- Karnatik title for `na_manavini` is `nA manavini (tv)`; the `(tv)` marker is unexplained
  on the page — verify whether it means tana varnam or another classification.
- The two tanpura performers in the upload description (Aathrayee Krishnaa and Dhanush
  Anatharaman) were omitted from the recording per developer decision.
- `parvati_janani` and `devi_meena_netri` have combined segments under one timestamp
  (gitam/slokam/alapana/tani mentions noted in performance notes); split only if timing
  evidence appears.

#### Vaak Music Academy 1978 — Thirandezhudhalai viruttam (raised 2026-12-18, librarian)
The Vaak upload `W0Zl049vbQM` (Maharajapuram Santhanam, Music Academy, 29 Oct 1978)
contains a Ragamalika viruttam `Thirandezhudhalai` (excerpts from Periya Thirumozhi)
whose source description does not name a composer/author or tala. The recording
`music_academy_1978_maharajapuram_santanam` stores it with `composition_id: null`,
`raga_id: "ragamalika"`, and explanatory notes. Add a composition/source only if a
verifiable reference for the viruttam setting is found.

#### Ramnad Krishnan Centenary 2019 (TM Krishna) — editorial gaps (raised 2026-12-18, librarian)
Recording `ramnad_krishnan_centenary_2019_tm_krishna` (TM Krishna, RK Shriramkumar,
Trichy Sankaran, Anirudh Athreya; YouTube `XCLKYN2Q9lU`, Ramnad Krishnan Jukebox;
date 2019-01-12, Bharatiya Vidya Bhavan, Mylapore) added with new musicians
`trichy_sankaran` and `anirudh_athreya`, new composition `entati_kuluke`, alias
`RK Sriram Kumar`, and `sumasaayaka` source/tala update.
- `[FLAG]` `entati_kuluke` language: karnatik `c16930.shtml` leaves the Language
  field blank (lyrics are Telugu); language omitted from composition JSON.
- `[FLAG]` Viruttam performance at 00:44:58: only ragas Poorvikalyani + Varali
  supplied; verse text/author/tala not stated. Stored with `raga_id: ragamalika`,
  `composition_id: null`.
- `[FLAG]` `sumasaayaka`: catalog raga `karnataka_kapi` retained per developer
  decision despite `https://www.karnatik.com/c30243.shtml` listing raga `kApi` and
  tag `(pv)`; tala set to `rupakam` per developer. The page's `(pv)` classification
  remains unverified.
- `[FLAG]` `ka_va_va` and `thyagaraja_palaya` have no tala in catalog or source;
  their performances keep `tala: null`.
- `[FLAG]` Trichy Sankaran and Anirudh Athreya nodes added; lineage edges for
  Trichy Sankaran (guru Palani Subramaniam Pillai) still to be sourced/added.

#### Wikipedia URL health (last checked 2026-04-07)
Nodes whose `wikipedia` field has no own article — flagged for community attention:
| node id | status | note |
|---|---|---|
| `jayammal` | no own page | points to `Veenai_Dhanammal` (mentioned there) |
| `kamakshi_dhanammal` | no own page | points to `Veenai_Dhanammal` |
| `swaminatha_pillai` | no own page | points to `T._Viswanathan` (mentioned there) |
| `calcutta_ks_krishnamurthi` | no own page | points to `Sanjay_Subrahmanyan` (mentioned there) |
| `subbaraya_sastri` | disambig page | `Subbaraya_Sastri` resolves but is a disambiguation — verify correct target |
| `kanchipuram_naina_pillai` | disambig page | `Kanchipuram_Naina_Pillai` resolves but is a disambiguation — verify correct target |
| `s_gopalakrishnan` | no own page | uses India Art Review profile on Shobhana Rangachari (indiaartreview.com) as reference |

#### Unmatched performers — Shobhana Rangachari AIR Concert
- **Marella Kesava Rao** (violin) — not in graph; assess significance and Wikipedia availability before adding.
- **Varanasi Venkata Subbarama Sastry** (mridangam) — not in graph; assess significance and Wikipedia availability before adding.

#### Unmatched performers — Shanmukhananda 1963
- **B Rajam Iyer** (vocal support, 1963) — not in graph; assess significance and Wikipedia availability before adding.
- **Madurai N Krishnan** (vocal support, 1963) — not in graph; distinct from Madurai Mani Iyer; assess significance.

#### Lineage / data gaps
- **Akkarai Subbulakshmi** (violin, contemporary) — node added 2026-04-12. Primary guru is
  her father Akkarai Swaminathan (no Wikipedia page); also trained under V Janakiraman (no
  Wikipedia page). Both gurus deferred until Wikipedia pages exist. 69 co-performer youtube
  entries added to her node (all 69 fully annotated with raga_id/composition_id/year as of
  2026-04-12). TMK node has 88 youtube entries (5 pre-existing + 50 from ingest_03 + 33 new).
- **T. Ranganathan** (mridangam, 1925–1987) — no Wikipedia article; excluded. Re-check
  periodically; if a page appears, add him under `golden_age` mridangam.
- **Subbaraya Sastri dates** (set to 1803–1876) — verify against a primary source.
- **MS Subbulakshmi bani=dhanammal** — confirmed stylistically via T. Brinda; not a direct
  Dhanammal tutelage. The field is correct but worth a `note` on the node if confusion arises.
- **Madurai Mani Iyer** lineage before Muthiah Bhagavatar — unestablished.
- **Mridangam lineage** underrepresented: Trichy Sankaran node added 2026-12-18 (guru
  Palani Subramaniam Pillai); lineage edges not yet added. Palghat Mani Iyer → Karaikudi
  Mani, Guruvayur Dorai not yet added.
- **C.S. Sankarasivam dates** unknown (`born/died: null`).
- **Sanjay Subrahmanyan** also studied under Semponarkoil S.R.D. Vaidyanathan (2002–2013);
  Vaidyanathan not yet assessed for significance.
- **GNB lineage** downstream of ML Vasanthakumari not yet mapped.
- **Coimbatore N Ramaswamy** (mridangam, golden_age) — node added 2026-04-12. Trained under Palani Subrahmanya Pillai (gurukula; source: brahmanya.wordpress.com). Palani Subrahmanya Pillai not yet a node; add when Wikipedia page confirmed.
- **Lalgudi Jayaraman's guru** (Tirukodikaval Krishna Iyer) not yet a node.
- **Lakshmiratnam** (Dhanammal's third daughter) — taught both Brinda and Muktha after
  Naina Pillai. Not yet a node; assess significance.
- **Walajapet Balakrishna Das ("Padam Baladas")** — taught Dhanammal; repository of
  Kshetrayya padams. Not yet a node; assess significance.
- **Satanur Pancanatha Iyer** — also taught Dhanammal. Not yet a node; assess significance.
- **Abdul Karim Khan** (Kirana Gharana) — learnt Carnatic songs from Dhanammal and released
  discs. Cross-tradition link; assess whether it belongs in this graph.
- **T.S. Sabhesha Iyer** — intermediate between Maha Vaidyanatha Iyer and Musiri Subramania
  Iyer (confirmed by Wikipedia). Currently a 2-hop edge; add as node if significance warrants.
- **Maha Vaidyanatha Iyer lineage** — Wikipedia reveals his students include GNB, K.S.
  Narayanaswamy, S. Ramanathan (via Sabhesha Iyer at Annamalai University). Edges not yet added.

#### S. R. Janakiraman lecdem ingest — three blocked items (raised 2026-05-13, librarian)
- **Sonti Venkatasubbayyar** (composer of Bilahari varnam "Nenarunci Elukora") — no standalone Wikipedia article found; cited in Sangita Sampradaya Pradarshini. Node and composition `nenarunci_elukora_bilahari` cannot be created. Check ibiblio.org's SSP translation, Carnatica.net, or Rasikas.org for a citable reference URL. Video 2 ("Bilahari Varnam") has been ingested with `raga_id: bilahari` but no `composition_id`.
- **Pallavi Doraiswami Iyer** (composer of Arabhi varnam "Sarasija Mukhiro") — no Wikipedia article found. Node and composition cannot be created. Check Karnatik.com composer listing or varnam anthologies for a reference URL. Video 8 ("Arabhi Varnam") ingested with `raga_id: arabhi` but no `composition_id`.
- **T. K. Ramasami Ayyangar** (SRJ's Kalakshetra guru, vocal) — no Wikipedia article found; sourced only from the lecdem video description. Node cannot be created; edge `tk_ramasami_ayyangar → sr_janakiraman` is pending. Re-check periodically.

#### Shivanamayogi — composer identity unverified (raised 2026-04-23, librarian)
Composer of "Enna Punniyam – Huseni – Misra Chapu" (Jamshedpur 1964). No Wikipedia article found. Name sourced solely from the concert listing on the YouTube video description. Added to composers[] with source pointing to Karnatik.com general URL; flagged `"composer details unverified"` in the composition notes. Needs a reliable citation (Karnatik.com composer page, journal article, or notation anthology) before the flag can be cleared.

#### Note for Graph Architect — edit-existing-entry forms (raised 2026-04-22, librarian)
ADR-031/082 cover *creation* forms (new musician, new raga, new composition, new recording, new lecdem) but not *mutation* of already-existing entries. Concrete trigger: tagging the eight existing TM Krishna Manodharma youtube[] entries as lecdems required apply_diff edits in the Librarian seat — there is no in-browser path. Proposed scope for an ADR: a per-entry edit affordance (e.g. pencil-icon next to each youtube row in the musician panel; raga/composition node panels gain an analogous control) that opens the same form pre-filled with the current JSON, with the same combobox/validator hygiene as the create form, and exports a diff-JSON or full-JSON that the librarian merges. This makes the system self-editing through the same JSON-form medium that creates entities — the data is reachable not just appendable.

#### Chevron symbol unification — one chevron component (raised 2026-10-17, surface)
ADR-175 temporarily gave the Playlist Bar's editor toggle and the editor row the
panel chevron glyph (`▶`/`▼`), but the row's play button also uses `▶`, and the
app had several chevron implementations (`.row-accordion-chevron`,
`.section-collapse-btn`, `.concert-chevron`, `.tree-chevron`,
`.mp-queue-collapse`). **ADR-180 retired every panel fold chevron** (row,
section, concert/lecdem bracket, comp-version) — the panels now render detail
inline, so the only surviving chevron is the Playlist Bar's
`.mp-queue-collapse` editor fold. TODO (smaller now): give play a distinct glyph
and, if a single chevron component is still wanted, fold `.mp-queue-collapse`
into it (ADR-128 D10). Deferred to a dedicated surface pass.

#### Radio mode — ADR-206 implemented; four design questions still open (raised 2026-11-29, wheel/graph-view)
Built on `adr/206-radio-mode` (P1–P7); see the ADR's implementation notes. Still
open, as written at the end of the ADR: (1) should the Bani Flow panel list the
station pool when the subject is a swara facet (today it shows an empty trail);
(3) should panel musician chips, not only canvas nodes, retune a graph station;
(4) should repeated Tune-ins ever trim played history (the queue only grows);
(5) is a "weight by library" (uniform) sampling knob worth exposing.

#### Theme system — palette switching beyond meta badges (raised 2026-10-20, surface)
ADR-182 carved the enumeration/help/recording-version badge surface out into
`--chip-meta-bg` / `--chip-meta-fg` / `--chip-meta-border` tokens so a future
theme can restyle it in isolation, but the rest of the UI still reads the single
Gruvbox palette from `theme.py` / `theme.js`. TODO before introducing a second
palette: define the theme-switch contract (runtime token remap via `THEME.set()`
+ `toCSSVars()`, persistence, and a light-theme contrast pass).

---

## Agent learning logs → moved to `carnatic/LEARNINGS.md`

The dated learning-log entries (formerly ~450 lines here) now live in
`carnatic/LEARNINGS.md` to keep this operating manual lean. **Do not read that
archive at session start** — recall from it only when relevant:

```bash
grep -in "<topic>" carnatic/LEARNINGS.md
```

**Appending a new entry**: add one terse dated line to the relevant subsection
in `carnatic/LEARNINGS.md` **only when you hit a reusable pitfall or pattern** —
not every session.
Format: `- YYYY-MM-DD: <one plain-prose sentence>`.
