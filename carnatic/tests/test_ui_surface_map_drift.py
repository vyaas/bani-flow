"""
test_ui_surface_map_drift.py — ADR-174 drift-guard.

Asserts that the DOM ids, entry-point functions, and state globals claimed by
carnatic/render/UIMAP.md still exist in the templates (and Python modules)
they are attributed to.

Failure here means a symbol was renamed or removed in code while the map still
points at it. Fix: update UIMAP.md (and this test's table) in the same commit
as the code change, then re-run bani-render.
"""
from __future__ import annotations

from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
TEMPLATES = PROJECT_ROOT / "carnatic" / "render" / "templates"
RENDER = PROJECT_ROOT / "carnatic" / "render"

# ── The claim table: file → symbols UIMAP.md attributes to it ────────────────
# Keep in lockstep with UIMAP.md sections §1–§6. One entry per load-bearing
# claim; comments note the UIMAP section each group serves.

CLAIMS: dict[str, list[str]] = {
    "base.html": [
        # §1 bani-flow panel
        'id="bani-flow-panel"', 'id="bani-scroll"', 'id="bani-sticky"',
        'id="bani-subject-popup"', 'id="bani-add-btn"', 'id="panel-add-btn"',
        'id="left-panel-toggle"', 'id="left-sidebar"',
        # §2 musician panel
        'id="right-sidebar"', 'id="musician-panel"', 'id="recordings-panel"',
        'id="recordings-list"', 'id="edge-info"', 'id="node-info"',
        'id="rec-filter"', 'id="trail-filter"', 'id="lineage-popup"', 'id="right-panel-toggle"',
        # §3 guru-shishya view
        'id="cy"', 'id="cy-radio-flow"', 'id="cy-labels"', 'id="timeline-ruler"',
        # §4 mela-janya view
        'id="raga-wheel"', 'id="wheel-detail-panel"', 'id="wheel-comp-panel"',
        'id="wheel-rec-panel"', 'id="wheel-nav-frame"', 'id="wheel-radio-flow"',
        # §4 — arohana swara strip in the WDP header
        'wdp-swaras', 'wdp-swara', 'wdp-swara-part',
        # §5 media player
        'id="mp-copy-toast"',
        # §5 media player — ADR-184 grand track search + ADR-223 close
        'id="search-bar"', 'id="track-search-input"', 'id="track-search-dropdown"',
        'id="icon-filter"',
        'id="search-close"', 'has-history', 'panel-nav-label',
        # §5 media player — ADR-175 persistent Playlist Bar + ADR-195 editor
        'id="playlist-bar"', 'id="pb-count"', 'id="pb-now-playing"',
        'id="pb-prev"', 'id="pb-next"', 'id="pb-play"', 'id="pb-stop"',
        'id="pb-copy"', 'id="pb-share"', 'id="pb-watch"', 'id="pb-volume"',
        # §5 media player — ADR-186 film-strip video toggle
        'id="pb-video-toggle"',
        # §5 — ADR-206 radio chrome (strip in the bay, mobile tab + sheet)
        'id="radio-strip"', 'id="radio-toggle"', 'id="radio-sheet"', 'id="tab-radio"',
        'radio-march-ring',
        # §6.3 — ADR-216 palette picker hosted by the shared dialog
        'id="help-dialog"', 'id="hd-body"',
        # §6.4 — ADR-217 desktop app shell (header / footer rows)
        'id="app-header"', 'id="app-footer"', '--shell-columns', '--view-bottom-inset',
    ],
    "bani_flow.js": [
        # §1
        "function applyBaniFilter", "function clearBaniFilter",
        "function triggerBaniSearch", "function buildListeningTrail",
        "function buildTrailItem", "window.getBaniTrail",
        "function _renderBaniFlowPlaylists", "function _renderBaniFlowLecdemStrip",
        "activeBaniFilter",
        # §4 — ADR-193 shared row pipeline re-used by the recordings leaf
        "function _collectTrailRows", "function buildRecordingsTrail",
        "window.buildRecordingsTrail",
    ],
    "graph_view.js": [
        # §2 (header/selection half of the musician panel)
        "function selectNode", "function buildLineagePanel",
        "window.clearMusicianPanel", "function panelBack", "function panelForward",
        "window.getCurrentPanelNode", "function gurusOf", "function shishyasOf",
        "function _openMusicianPanelForTransit",
        # §3
        "cytoscape(", "function orientToNode", "function focusNode",
        "function applyTrinityTriangleLayout", "function relayout",
        "function buildFilterDropdowns", "function applyChipFilters",
        "function scheduleCyChipSync", "function applyZoomLabels",
        "function openMetaInspector",
        # §3 — ADR-206 radio on the canvas
        "window.updateRadioHalo", "window.renderRadioGraphFlow",
    ],
    "timeline_view.js": [
        # §3
        "function applyTimelineLayout", "currentLayout",
    ],
    "raga_wheel.js": [
        # §4 — view switching lives here (not in graph_view.js)
        "function switchView", "function showRagaWheel", "function hideRagaWheel",
        "function vpToggleTimeline",
        # §4 — ADR-206 radio: shared mela-set helper, dial scale, needle, flow
        "window.melasForFacet", "window.renderRadioDial", "window.updateRadioNeedle",
        "window.renderRadioWheelFlow", "window.renderRadioWheelBoxFlow",
        # §4 — geometry core
        "function polar", "function sectorPath", "function solveRingLayout",
        "function _labelWithBg",
        # §4 — expansion chain + WDP
        "function _expandMela", "function _expandComps", "function _expandMusicians",
        "function _collapseAll", "function _openWheelDetailPanel",
        # §4 — mela-ring navigation frame (global operators, outside the WDP)
        "function _buildWdpNav", "function _renderWheelNav", "function _navigateToMela",
        "function _melaPrev", "function _melaNext", "function _melaOpposite",
        # §4 — arohana swara strip in the WDP header
        "function _buildWdpSwaras", "function _melaArohana",
        "function _applyWdpSwaraFacet",
        "window._closeWheelDetailPanel", "function _openCompPanel",
        "window._closeWheelCompPanel", "window._positionCompPanel",
        "function _wdpSelectJanya", "_wdpCompRaga",
        # §4 — ADR-193 composition pair rows + recordings leaf
        "function _wdpRenderCompRows", "function _openRecPanel",
        "window._closeWheelRecPanel", "window._positionRecPanel", "_wdpRecComp",
        "function _panChainIntoView",
        # §4 — population mala (sketch D)
        "function _buildMelaPopulation", "function _melaPopulationFraction",
        "function _malaOrbitMaxima", "function _malaOrbitRadii",
        "function _malaBeadRadius", "function _renderMalaLayer",
        "mela-mala", "mala-bead",
        # §4 — light-up + sync
        "function _lightUpMelas", "window.lightUpSpine",
        "window.clearWheelLightUp", "function syncRagaWheelToFilter",
        "window.syncWheelFromBaniSubject", "function orientRagaWheel",
        "window.drawRagaWheel", "_wdpData", "currentView",
    ],
    "media_player.js": [
        # §5 — player lifecycle
        "function openOrFocusPlayer", "function createPlayer",
        "function mountPlayer", "function openPlayer", "function closePlayer",
        "function resolveMedia",
        # §5 — queue model + UI
        "const MediaQueue", "shuffle(rand)", "removeWhere(pred)", "snapshot()", "insertAfterCurrent(item)", "function _renderQueueCmd", "mp-queue-cmd", "window.startMediaQueue", "window.registerQueueItem",
        "function collectQueueItems", "function buildQueuePanel",
        "function _renderQueuePanel", "function _refreshQueuePanels",
        # §5 — ADR-215 parent-concert disclosure in the Playlist Editor
        "function _concertForQueueItem", "function _concertListingRows",
        "function _buildConcertPerfChips", "function _concertQueueItemFor",
        "mp-concert-track-play", "mp-concert-track-add",
        "function _buildConcertListingTree", "function _buildConcertToggle",
        "_openConcertTrees", "mp-concert-toggle", "mp-concert-tree",
        # §5 — ADR-175 persistent Playlist Bar
        "function _initPlaylistBar", "function _renderPlaylistBar",
        "function _pbPlayPauseCurrent", "function _pbExpandPlayer",
        "function _pbStopCurrent",
        "function _dockPlayer", "function _snapPlayerIfNearBar",
        "function _playlistUiRect", "function _avoidUIOverlap",
        "function _uiObstacleRects", "function _resolveNonOverlap",
        "function _clampPlayerWidthToColumn", "function _repositionPlayers",
        "function _syncViewTopInset",
        # §6.4 — ADR-217 desktop shell geometry
        "function _desktopShell", "function _syncDesktopShellInsets",
        "function _openPlaylistEditor", "function _closePlaylistEditor",
        "function _togglePlaylistEditor",
        "function _syncPlaylistStack", "function _playlistInfoRect",
        "function _pbSetPaused", "function _isCurrentPlaying",
        "function _applyPlayPauseButton", "function _syncPlaybackState",
        "function _pbCopyLink", "function _pbShareLink", "function _pbWatchOnYouTube",
        # §5 — ADR-186 film-strip video toggle + ADR-204 whole-bar toggle
        "function _currentPlayerInst", "function _videoVisible",
        "function _toggleVideoVisibility",
        "function _onPlaylistBarClick", "function _isPlaylistBarControl",
        "function _copyMediaLink", "function _copyMediaPermalink", "function _openMediaOnYouTube",
        # §5 — ADR-194/ADR-209 Plyr-language chrome icons (external play = Plyr sprite)
        "_ICON_PLAYER_MIN", "_ICON_PLAYER_MAX",
        "_ICON_PLAYER_WATCH", "_ICON_PLAYER_COPY", "_ICON_PLAYER_PERMALINK",
        "plyr-logo-youtube",
        "function _pbCurrentTarget",
        "function _setPlayerVolume", "function _syncVolumeControls",
        "window._initPlaylistBar",
        # §5 — chrome
        "function buildPlayerBar", "function buildPlayerRail",
        "function updatePlayerRail", "function buildPlayerTrackList",
        # §5 — recordings body (musician panel split, §2)
        "function buildRecordingsList", "function buildRagaTree",
        "function buildConcertBracket",
        # §5 — mobile paths
        "function _openMobilePlayer", "window._collapseMobilePlayer",
        "function showMiniPlayer", "function hideMiniPlayer",
        # §5 — spawn/z state
        "function nextSpawnPosition", "function bringToFront",
        "function refreshPlayingIndicators",
    ],
    "media_providers.js": [
        # §5 — provider registry (ADR-154)
        "parseMediaUrl", "mediaKey", "embedSource",
    ],
    "archive.js": [
        # §5 — ADR-222 offline playback resolver (after providers, before player)
        "window.Archive", "resolvePlayback:", "entryFor:",
        "isOffline:", "showUnavailable:", "markFailed:",
    ],
    "search.js": [
        # §5 — ADR-184 grand track search (index over performances + youtube[])
        "function _getIndex", "function _entryFromPerf", "function _entryFromTrack",
        "window.TrackIndex",
        "getElementById('track-search-input')",
        # §5 — ADR-208 intent-ordered row chips + composer chip
        "function _intentOrder", "function _buildSearchRowChips",
        "function _buildComposerResultChip",
        # §5 — ADR-223 mobile full-row search
        "function _openBar", "function _closeBar",
        "getElementById('search-close')",
    ],
    "radio.js": [
        # §5 — ADR-206 radio mode (queue half)
        "window.Radio", "Radio.sample", "Radio.tuneIn", "Radio.pool",
        "Radio.station", "Radio.onQueueChange",
        # §3 — ADR-206 graph stations
        "Radio.onGraphNode", "Radio.onGraphBackground", "Radio.setReach",
        "Radio.reaches", "Radio.flowScope",
        # §5 — ADR-206 chrome + editor commands
        "Radio.provenance", "Radio.retune", "Radio.foldSheet",
        # §5 — ADR-206 mobile: the sheet suppresses selection-driven panels
        "Radio.suppressesPanels",
        # §5 — ADR-206 sharing
        "Radio.shareState", "Radio.restore",
        # §4 — ADR-206 wheel stations
        "Radio.onWheelFacet", "Radio.onWheelBackground", "Radio.melaRuns",
        "Radio.wheelBoxScope",
    ],
    "panel_components.js": [
        # §6.5 — shared panel/chip constructors (ADR-128)
        "function buildPanelHeader", "function buildSection",
        "function buildSubjectGroup", "function buildRowAccordion",
        "function tagUntaggedChips", "function applyChipRole",
        # §6.5 — unified panel content filter (ADR-178)
        "function applyPanelContentFilter", "CONTENT_FILTER_ZONES",
    ],
    "palette_picker.js": [
        # §6.3 — ADR-216 palette picker component (shared help dialog)
        "window.PalettePicker", "applyPalette", "palette-btn",
        "palette-dialog", "openHelpDialog", "closeHelpDialog", "bani:palette",
    ],
    "mobile.js": [
        # §6.4 — drawer state machine
        "function setPanelState", "function peekBottomSheet",
        "function dismissBottomSheet",
        # §6.4 — ADR-176 view-window refit hook
        "window.refitViewWindow",
    ],
}

PY_CLAIMS: dict[str, list[str]] = {
    # §6.3 — theme single source of truth (ADR-028)
    "theme.py": ["TOKENS", "def css_vars"],
    # §6.3 — ADR-216 palette compiler + audit
    "palettes.py": ["def resolve", "def chrome", "def fit_ramp", "def compile_all", "def audit", "def validate_palettes"],
    # §3 — canvas styling lives in Python
    "graph_builder.py": ["ERA_COLORS", "NODE_SIZES"],
    # §6.1 — load-order contract owner
    "html_generator.py": ["def render_html", "INJECT_SCRIPTS"],
}


def _missing(path: Path, symbols: list[str]) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [s for s in symbols if s not in text]


@pytest.mark.parametrize("filename", sorted(CLAIMS))
def test_template_symbols_exist(filename: str) -> None:
    missing = _missing(TEMPLATES / filename, CLAIMS[filename])
    assert not missing, (
        f"{filename}: UIMAP.md claims these symbols but they are gone: "
        f"{missing}. Update carnatic/render/UIMAP.md + this test in the same "
        f"commit as the rename/removal (ADR-174)."
    )


@pytest.mark.parametrize("filename", sorted(PY_CLAIMS))
def test_python_symbols_exist(filename: str) -> None:
    missing = _missing(RENDER / filename, PY_CLAIMS[filename])
    assert not missing, (
        f"render/{filename}: UIMAP.md claims these symbols but they are gone: "
        f"{missing}. Update carnatic/render/UIMAP.md + this test in the same "
        f"commit as the rename/removal (ADR-174)."
    )


def test_uimap_exists_and_indexes_five_elements() -> None:
    uimap = RENDER / "UIMAP.md"
    assert uimap.exists(), "carnatic/render/UIMAP.md is missing (ADR-174)"
    text = uimap.read_text(encoding="utf-8")
    for heading in (
        "## 1. Bani-flow panel",
        "## 2. Musician panel",
        "## 3. Guru-shishya view",
        "## 4. Mela-janya view",
        "## 5. Media player",
    ):
        assert heading in text, f"UIMAP.md lost its section: {heading}"
