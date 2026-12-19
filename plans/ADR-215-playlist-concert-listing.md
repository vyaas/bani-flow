# ADR-215 — Parent-concert disclosure in the Playlist Editor

**Status**: Accepted (user directive)
**Date**: 2026-12-19
**Author**: pi (`player` skill)
**Depends on**: ADR-195 (Playlist Editor modal rows), ADR-196 (two-line row
ceiling), ADR-209 (persistent Playlist Bar split chrome), ADR-214 (mobile row
action alignment).

---

## Decision

Every queued item that belongs to a concert recording resolves its parent
recording (`meta.recId`, falling back to a media-key match against `recordings`)
and renders a clickable parent-concert entity — `.mp-concert-toggle` — in the
editor row. Pressing it expands an inline `.mp-concert-tree` under the row:
the entire concert programme across all sessions, offset-sorted, indented with
`--hier-indent-step` and a parent rail. The tree marks the row's own track, any
other queued track from that concert, and (on the current row) the track
actually sounding plus the track immediately after it ("Up next"), read from the
live playhead so a last-in-queue item running on into later concert chapters
shows what is coming next.

Each track row renders the musician-panel chip vocabulary through one shared
`_buildConcertPerfChips(perf)` builder (raga ◈ · composition ♩ or fallback
recording-label chip · composer ♯), also used by `buildConcertBracket`, so a
concert track reads identically in the panel and in the editor listing. The
status flag ("Playing" / "Up next") uses the ADR-182 meta-badge tokens.

Each listing track row also carries the musician-panel action pair: **play**
(`.mp-concert-track-play` → `MediaQueue.playContent`, starting that track
immediately and appending it to the queue only if absent) and **+**
(`.mp-concert-track-add` → `MediaQueue.insertAfterCurrent`, a queue mutation
that splices the canonical concert item at `index + 1`, keeping the current
item playing and its index fixed while dropping playlist/radio provenance).
`_concertQueueItemFor(rec, track, sourceItem)` builds the canonical item with
the full concert chapter list and next-track `end_seconds` boundary. The editor
overrides the preface's `#hd-body` chip sizing so its chips keep the exact app
chip geometry seen in the musician panel.

Expansion state is kept in a module-level `_openConcertTrees` set keyed by
recording + queued item identity, so live re-renders (`activeChapter` crossings,
queue edits) do not collapse an open tree; opening the editor fresh clears it.
Queue-item producers fill `meta.recId` where they know the recording (concert
bracket, single/multi/misc recording thunks), and `+` playlist saves preserve
`recording_id`, while the media-key fallback covers older queued items.

On phones the current row places the concert toggle in the free space
immediately left of the right-justified action buttons (`.mp-concert-toggle`
takes `margin-left: auto`, `.mp-queue-play` drops its auto spacer via
`:has(.mp-concert-toggle)`). Non-playing rows add a `concert` grid cell between
the chips and `play` on the lower line; the tree spans a new full-width grid
row beneath. The toggle is excluded from the blanket 44px touch floor and
carries an off-layout hit expansion.

## Consequences

- Users can scan a queued recording's concert context without leaving the
  playlist editor and see what the concert plays next.
- Rows without a parent concert render unchanged.
- No schema change: `recordings` is already injected; `meta.recId` /
  playlist `recording_id` already existed.
