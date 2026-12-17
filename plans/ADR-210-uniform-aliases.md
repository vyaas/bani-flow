# ADR-210 — Uniform aliases across ragas, compositions, musicians, and composers

**Status:** Accepted
**Date:** 2026-12-18
**Scope:** data schema, librarian CLI, grand search, Vaak import workflow

## Context

Carnatic names vary widely in transliteration and spelling across concert
listings, archival uploads, and printed sources (e.g. `Sourashtram` /
`Sowrashtram`, `Muthuswamy Dikshitar` / `Muthuswami Dikshitar`,
`Maharajapuram Santhanam` / `Maharajapuram Santanam`, `Narada Guruswamy` /
`naarada guruswaami`). Ragas already carried an `aliases[]` array, but
compositions and musicians/composers did not have a declared field, and the
grand search only indexed raga aliases. Every close-match review in the Vaak
import workflow discovers alternate spellings that should be retained so future
matching improves instead of rediscovering the same gap.

## Decision

1. Every raga, composition, and musician node (composers are musician nodes per
   ADR-110) carries `"aliases": string[]`. Missing values are normalised to
   `[]`; existing aliases are preserved.
2. Aliases are append-only discoveries, managed through
   `python3 carnatic/write_cli.py add-alias --entity <musician|raga|composition> --id <id> --alias "<text>"`
   (idempotent; rejects empty/duplicate aliases). Creation verbs
   `add-musician`, `add-hindustani-musician`, `add-raga`, and `add-composition`
   accept `--aliases <csv>`.
3. `CarnaticWriter.add_alias` is the atomic write path; `patch-*` verbs and
   bundle append ops accept `aliases` as well. `aliases` is in the patchable
   field whitelists and the edit-form spec remains in lockstep.
4. Librarian lookup (`cli.py`) matches aliases for musicians/composers,
   compositions, and ragas (exact alias then prefix/substring as appropriate).
   `get-musician` / `get-composition` summaries include `aliases`.
5. Grand track search (`search.js`) indexes musician aliases, composer aliases,
   composition aliases, and raga aliases in the index blob and role-scoped
   matching surfaces. Musician node `aliases` are emitted into graph elements
   and `graphData`; composer records include aliases.
6. The Vaak import workflow adds the source spelling as an alias whenever a
   close match is confirmed as an existing entity, and records aliases for new
   entities at creation. Ragamalika/viruttam segments use the existing
   placeholder raga id `ragamalika` rather than `null` when no single raga
   applies.

## Consequences

- Future fuzzy matching and search can resolve source spellings without
  creating duplicate nodes.
- All entity JSON files carry the `aliases` key (916 files backfilled with
  `[]` during acceptance; existing non-empty arrays preserved).
- `aliases` is validated as a list of non-empty strings by
  `python3 carnatic/cli.py validate`.
- No node IDs change; aliases are additive metadata only.
