// Normalize text for diacritic-insensitive search: lowercase + NFD + strip combining marks.
function normText(s) {
  return (s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

// ── ADR-184: grand track search ───────────────────────────────────────────────
// The top search bar is the entry point for all of bani-flow: one flat index of
// performances (one row per track). A query is split into tokens and every token
// must be a substring of the row's blob (musician labels AND ids, composer, raga
// name/id/aliases, composition title/id/aliases, musician/composer aliases, recording title/venue/date, segment
// display_title/subject/tala). So "tm krishna" lists all his tracks, then
// "… surutti" narrows to that raga, and "muthuswami dikshitar" to that composer.
// Each row renders the shared chip strip plus play + enqueue.
(function() {
  const input    = document.getElementById('track-search-input');
  const dropdown = document.getElementById('track-search-dropdown');
  const closeBtn = document.getElementById('search-close');
  if (!input || !dropdown) return;

  let _index = null;
  let _activeIdx = -1;
  let _items = [];
  let _lastQuery = '';

  // ADR-208: role-scoped match surfaces drive the result-row chip order. They
  // deliberately live outside the public TrackIndex entry shape (WeakMap keyed
  // by entry) so radio determinism and the entry contract stay unchanged.
  const ROLE_ORDER = {
    musician:    ['musician', 'raga', 'composition', 'composer'],
    raga:        ['raga', 'composition', 'composer', 'musician'],
    composition: ['composition', 'raga', 'composer', 'musician'],
    composer:    ['composer', 'composition', 'raga', 'musician'],
    default:     ['musician', 'raga', 'composition', 'composer'],
  };
  const SEARCH_ROLES = ['musician', 'raga', 'composition', 'composer'];
  const _roleSurfaces = new WeakMap();

  // Resolve a musician/composer id to its display label (cy first, then elements).
  function _labelFor(id) {
    if (!id) return '';
    if (typeof resolveNode === 'function') {
      const n = resolveNode(id);
      if (n) return n.data('label') || '';
    }
    return String(id).replace(/_/g, ' ');
  }

  // ADR-210: alias arrays on musician/composer nodes (nodes are keyed by id).
  function _aliasesForMusician(id) {
    if (!id) return [];
    if (typeof resolveNode === 'function') {
      const n = resolveNode(id);
      if (n && typeof n.data === 'function') {
        const a = n.data('aliases');
        if (Array.isArray(a)) return a;
      }
    }
    if (typeof graphData !== 'undefined' && graphData && graphData.nodes) {
      const n = graphData.nodes.find(x => x.id === id);
      if (n && Array.isArray(n.aliases)) return n.aliases;
    }
    return [];
  }

  // ADR-208: the composers lookup is the canonical composer name; fall back to
  // the musician label when the composer is not in that list.
  function _composerName(id) {
    if (!id) return '';
    if (typeof composers !== 'undefined') {
      const c = composers.find(x => x.id === id);
      if (c && c.name) return c.name;
    }
    return _labelFor(id) || String(id).replace(/_/g, ' ');
  }

  // The ordered chapter list of a recording (for queue-advance boundaries).
  function _recTracks(recId) {
    if (typeof recordings === 'undefined' || !recId) return [];
    const rec = recordings.find(r => r.id === recId);
    if (!rec) return [];
    const out = [];
    (rec.sessions || []).forEach(s => (s.performances || []).forEach(p => {
      out.push({
        offset_seconds: p.offset_seconds || 0,
        display_title:  p.display_title || '',
        raga_id:        p.raga_id || null,
        composition_id: p.composition_id || null,
        tala:           p.tala || null,
      });
    }));
    return out.sort((a, b) => a.offset_seconds - b.offset_seconds);
  }

  // Pick the lead (melodic) performer — the one shown as the row's musician chip.
  const LEAD_ROLES = ['vocal', 'veena', 'violin', 'flute', 'mandolin',
                      'nadaswaram', 'saxophone', 'gottuvadyam', 'chitraveena'];
  function _leadPerformer(ref) {
    const ps = ref.performers || [];
    return ps.find(p => p.musician_id && LEAD_ROLES.indexOf(p.role) >= 0) || ps[0] || null;
  }

  // Normalise a raw string to a space-joined word form: dots fuse initials
  // (T.M. → tm, M.L. → ml) and ids split on underscores. Matching is word-PREFIX,
  // so "tm" matches T.M. Krishna but never the "tm" inside "atma".
  function _normPhrase(s) {
    return normText(String(s)).replace(/\./g, '').replace(/[^a-z0-9]+/g, ' ').trim();
  }
  function _normWords(s) {
    const t = _normPhrase(s);
    return t ? t.split(' ') : [];
  }
  // Build the matching surface for a set of raw strings: a de-duplicated word
  // list (for AND token matching) and a phrase list (for whole-name boosting).
  function _makeMatch(rawParts) {
    const words = new Set(), phrases = new Set();
    rawParts.forEach(p => {
      if (p === null || p === undefined || p === '') return;
      const ph = _normPhrase(p);
      if (!ph) return;
      phrases.add(ph);
      ph.split(' ').forEach(w => { if (w) words.add(w); });
    });
    return { words: Array.from(words), phrases: Array.from(phrases) };
  }

  // ADR-208: build the four role-scoped matching surfaces for one entry.
  function _makeRoleFields(raw) {
    const out = {};
    SEARCH_ROLES.forEach(role => { out[role] = _makeMatch(raw[role] || []); });
    return out;
  }

  // A recording performance → MediaQueue item (same shape the panels enqueue).
  function _itemFromPerf(ref, tracks) {
    const lead = _leadPerformer(ref);
    const comp = ref.composition_id
      ? compositions.find(c => c.id === ref.composition_id) : null;
    const ragaId = ref.raga_id || (comp && comp.raga_id) || null;
    const label = ref.display_title || ref.subject
      || (comp && comp.title) || ref.title || '';
    return {
      media: ref.media,
      startSeconds: ref.offset_seconds || 0,
      concertTitle: ref.title || '',
      label,
      artistName: lead ? _labelFor(lead.musician_id) : '',
      tracks: tracks || [],
      meta: {
        nodeId: (lead && lead.musician_id) || null,
        ragaId,
        compositionId: ref.composition_id || null,
        recId: ref.recording_id,
        end_seconds: null,
      },
    };
  }

  // A musician.youtube[] track → MediaQueue item; `hostId` is the lead musician.
  function _itemFromTrack(t, hostId, comp, ragaId, hostLabel) {
    return {
      media: t.media,
      startSeconds: 0,
      concertTitle: '',
      label: t.label || t.composition_id || '',
      artistName: hostLabel || '',
      tracks: [],
      meta: {
        nodeId: hostId || null,
        ragaId: ragaId || null,
        compositionId: t.composition_id || null,
        recId: null,
        end_seconds: null,
      },
    };
  }

  // ADR-206 D5: the frozen per-track facet record radio samples from. Computed
  // once per entry from the same ids the match surface already resolved.
  function _melaOf(ragaId) {
    if (!ragaId || typeof ragas === 'undefined') return 0;
    const raga = ragas.find(r => r.id === ragaId);
    if (!raga) return 0;
    if (raga.melakarta) return raga.melakarta;
    const parent = raga.parent_raga ? ragas.find(r => r.id === raga.parent_raga) : null;
    return (parent && parent.melakarta) || 0;
  }
  function _makeFacets(item, lead, performerIds, ragaId, compositionId, composerId, concertKey) {
    const seen = new Set();
    const performers = [];
    [lead].concat(performerIds).forEach(id => {
      if (id && !seen.has(id)) { seen.add(id); performers.push(id); }
    });
    const mk = (typeof mediaKey === 'function' && item.media) ? mediaKey(item.media) : '';
    return Object.freeze({
      lead:          lead || null,
      performers:    Object.freeze(performers),
      ragaId:        ragaId || null,
      melaNum:       _melaOf(ragaId),
      compositionId: compositionId || null,
      composerId:    composerId || null,
      concertKey,
      key:           mk + '@' + (item.startSeconds || 0),
    });
  }

  function _entryFromPerf(ref) {
    const tracks = _recTracks(ref.recording_id);
    const parts = [ref.display_title, ref.subject, ref.title, ref.short_title,
                   ref.tala, ref.date];
    const musicianParts = [];
    (ref.performers || []).forEach(p => {
      if (p.musician_id) {
        const label = _labelFor(p.musician_id);
        parts.push(p.musician_id, label);
        musicianParts.push(p.musician_id, label);
        _aliasesForMusician(p.musician_id).forEach(a => { parts.push(a); musicianParts.push(a); });
      }
      if (p.unmatched_name) {
        parts.push(p.unmatched_name);
        musicianParts.push(p.unmatched_name);
      }
    });
    const comp = ref.composition_id
      ? compositions.find(c => c.id === ref.composition_id) : null;
    const composerId = ref.composer_id || (comp && comp.composer_id);
    const composerParts = [];
    if (composerId) {
      const label = _labelFor(composerId);
      const name = _composerName(composerId);
      parts.push(composerId, label);
      composerParts.push(composerId, label, name);
      _aliasesForMusician(composerId).forEach(a => { parts.push(a); composerParts.push(a); });
    }
    const ragaId = ref.raga_id || (comp && comp.raga_id);
    const raga = ragaId ? ragas.find(r => r.id === ragaId) : null;
    const ragaParts = [];
    if (raga) {
      parts.push(raga.name, raga.id);
      ragaParts.push(raga.name, raga.id);
      (raga.aliases || []).forEach(a => { parts.push(a); ragaParts.push(a); });
    } else if (ragaId) {
      ragaParts.push(ragaId);
    }
    const compParts = [];
    if (comp) {
      parts.push(comp.title, comp.id);
      compParts.push(comp.title, comp.id);
      (comp.aliases || []).forEach(a => { parts.push(a); compParts.push(a); });
    } else if (ref.composition_id) {
      compParts.push(ref.composition_id);
    }
    if (ref.composition_id && ref.display_title) compParts.push(ref.display_title);
    const m = _makeMatch(parts);
    const item = _itemFromPerf(ref, tracks);
    const lead = _leadPerformer(ref);
    const entry = {
      words: m.words, phrases: m.phrases,
      sortDate: ref.date || '', sortTitle: ref.title || '', sortOffset: ref.offset_seconds || 0,
      item,
      facets: _makeFacets(item, lead && lead.musician_id,
        (ref.performers || []).map(p => p.musician_id), ragaId,
        ref.composition_id, composerId, 'rec:' + ref.recording_id),
    };
    _roleSurfaces.set(entry, _makeRoleFields({
      musician: musicianParts,
      raga: ragaParts,
      composition: compParts,
      composer: composerParts,
    }));
    return entry;
  }

  function _entryFromTrack(t, hostId) {
    const hostLabel = _labelFor(hostId);
    const parts = [t.label, t.year, t.version, t.tala, hostId, hostLabel];
    const musicianParts = [hostId, hostLabel];
    (t.performers || []).forEach(p => {
      if (p.musician_id) {
        const label = _labelFor(p.musician_id);
        parts.push(p.musician_id, label);
        musicianParts.push(p.musician_id, label);
        _aliasesForMusician(p.musician_id).forEach(a => { parts.push(a); musicianParts.push(a); });
      }
      if (p.unmatched_name) {
        parts.push(p.unmatched_name);
        musicianParts.push(p.unmatched_name);
      }
    });
    const comp = t.composition_id
      ? compositions.find(c => c.id === t.composition_id) : null;
    const composerId = t.composer_id || (comp && comp.composer_id);
    const composerParts = [];
    if (composerId) {
      const label = _labelFor(composerId);
      const name = _composerName(composerId);
      parts.push(composerId, label);
      composerParts.push(composerId, label, name);
      _aliasesForMusician(composerId).forEach(a => { parts.push(a); composerParts.push(a); });
    }
    const ragaId = t.raga_id || (comp && comp.raga_id);
    const raga = ragaId ? ragas.find(r => r.id === ragaId) : null;
    const ragaParts = [];
    if (raga) {
      parts.push(raga.name, raga.id);
      ragaParts.push(raga.name, raga.id);
      (raga.aliases || []).forEach(a => { parts.push(a); ragaParts.push(a); });
    } else if (ragaId) {
      ragaParts.push(ragaId);
    }
    const compParts = [];
    if (comp) {
      parts.push(comp.title, comp.id);
      compParts.push(comp.title, comp.id);
      (comp.aliases || []).forEach(a => { parts.push(a); compParts.push(a); });
    } else if (t.composition_id) {
      compParts.push(t.composition_id);
    }
    if (t.composition_id && t.label) compParts.push(t.label);
    const m = _makeMatch(parts);
    const item = _itemFromTrack(t, hostId, comp, ragaId, hostLabel);
    const mk = t.media_key || (typeof mediaKey === 'function' ? mediaKey(t.media) : '');
    const entry = {
      words: m.words, phrases: m.phrases,
      sortDate: t.year ? String(t.year) : '', sortTitle: t.label || '', sortOffset: 0,
      item,
      facets: _makeFacets(item, hostId, (t.performers || []).map(p => p.musician_id),
        ragaId, t.composition_id, composerId, 'vid:' + mk),
    };
    _roleSurfaces.set(entry, _makeRoleFields({
      musician: musicianParts,
      raga: ragaParts,
      composition: compParts,
      composer: composerParts,
    }));
    return entry;
  }

  function _getIndex() {
    if (_index) return _index;
    const entries = [];
    // 1) Recorded concerts (recordings/*.json), one entry per performance.
    if (typeof perfToPerf !== 'undefined') {
      Object.keys(perfToPerf).forEach(k => {
        const ref = perfToPerf[k] && perfToPerf[k][0];
        if (ref) entries.push(_entryFromPerf(ref));
      });
    }
    // 2) musician.youtube[] recital tracks. A track with performers[] is
    //    cross-linked onto each accompanist's node; keep the HOST's own entry
    //    (no `host_id`) and drop the synthesized duplicates by media_key.
    if (typeof elements !== 'undefined') {
      const trackMap = new Map();
      elements.forEach(el => {
        const d = el.data || el;
        if (!d || d.source || !d.id) return;
        (d.tracks || []).forEach(t => {
          if (!t || !t.media) return;
          const mk = t.media_key || (typeof mediaKey === 'function' ? mediaKey(t.media) : null);
          if (!mk) return;
          const existing = trackMap.get(mk);
          if (!existing || (existing.t.host_id && !t.host_id)) {
            trackMap.set(mk, { t, hostId: t.host_id || d.id });
          }
        });
      });
      trackMap.forEach(({ t, hostId }) => entries.push(_entryFromTrack(t, hostId)));
    }
    _index = entries;
    return _index;
  }

  // ADR-206 D5: radio and search share this one catalogue. Same entries, same
  // order, same media_key de-duplication; each entry carries `item` + `facets`.
  window.TrackIndex = {
    entries() { return _getIndex(); },
    get(i)    { return _getIndex()[i]; },
  };

  function _matchEntries(q) {
    const tokens = _normWords(q);
    if (!tokens.length) return [];
    const qp = tokens.join(' ');
    const idx = _getIndex();
    const matches = [];
    for (let i = 0; i < idx.length; i++) {
      const entry = idx[i];
      let ok = true;
      for (let j = 0; j < tokens.length; j++) {
        const t = tokens[j];
        let hit = false;
        for (let w = 0; w < entry.words.length; w++) {
          if (entry.words[w].startsWith(t)) { hit = true; break; }
        }
        if (!hit) { ok = false; break; }
      }
      if (!ok) continue;
      let boost = 0;
      for (let p = 0; p < entry.phrases.length; p++) {
        if (entry.phrases[p].startsWith(qp)) { boost = 1; break; }
      }
      matches.push({ entry, boost });
    }
    // Whole-name matches win: "tm krishna" lists only T.M. Krishna tracks,
    // never a T.M. accompanist + an unrelated Krishnan. Multi-entity queries
    // (reetigowla tyagaraja) have no single matching name, so they stay broad.
    if (matches.some(m => m.boost)) {
      for (let i = matches.length - 1; i >= 0; i--) if (!matches[i].boost) matches.splice(i, 1);
    }
    matches.sort((a, b) => {
      if (a.boost !== b.boost) return b.boost - a.boost;
      const da = a.entry.sortDate, db = b.entry.sortDate;
      if (da !== db) return da < db ? -1 : 1;
      const ta = a.entry.sortTitle, tb = b.entry.sortTitle;
      if (ta !== tb) return ta.localeCompare(tb);
      return a.entry.sortOffset - b.entry.sortOffset;
    });
    return matches.slice(0, 80).map(m => m.entry);
  }

  function _search(q) {
    return _matchEntries(q).map(entry => entry.item);
  }

  // ADR-208: classify the query against the matched entries' role surfaces and
  // return the chip order for this render. Exact phrase beats phrase-prefix
  // beats token-prefix; matched roles lead, then the primary template fills.
  function _intentOrder(q, entries) {
    const tokens = _normWords(q);
    if (!tokens.length || !entries.length) return ROLE_ORDER.default.slice();
    const qp = tokens.join(' ');
    const stats = {};
    SEARCH_ROLES.forEach(role => {
      stats[role] = { exact: 0, prefix: 0, tokens: 0, first: Infinity, mask: new Set() };
    });
    entries.forEach(entry => {
      const fields = _roleSurfaces.get(entry);
      if (!fields) return;
      SEARCH_ROLES.forEach(role => {
        const field = fields[role];
        if (!field) return;
        const st = stats[role];
        let exact = false, prefix = false;
        for (let p = 0; p < field.phrases.length; p++) {
          const ph = field.phrases[p];
          if (ph === qp) { exact = true; break; }
          if (ph.startsWith(qp)) prefix = true;
        }
        if (exact) st.exact++;
        else if (prefix) st.prefix++;
        for (let j = 0; j < tokens.length; j++) {
          const tok = tokens[j];
          let hit = false;
          for (let w = 0; w < field.words.length; w++) {
            if (field.words[w].startsWith(tok)) { hit = true; break; }
          }
          if (hit) {
            st.tokens++;
            st.mask.add(j);
            if (j < st.first) st.first = j;
          }
        }
      });
    });
    const score = st => st.exact * 10000 + st.prefix * 100 + st.tokens;
    const ranked = SEARCH_ROLES.slice().sort((a, b) => {
      const sa = score(stats[a]), sb = score(stats[b]);
      if (sa !== sb) return sb - sa;
      if (stats[a].first !== stats[b].first) return stats[a].first - stats[b].first;
      return ROLE_ORDER.default.indexOf(a) - ROLE_ORDER.default.indexOf(b);
    });
    const matched = ranked.filter(role => score(stats[role]) > 0);
    if (!matched.length) return ROLE_ORDER.default.slice();
    const primary = matched[0];
    const primaryMask = stats[primary].mask;
    // ADR-208: promote only roles that explain a query token the primary role
    // does not cover. Incidental word matches inside a stronger entity query
    // (e.g. a composition containing "krishna" for "TM Krishna") must not
    // jump ahead of the primary role's template.
    const order = [primary];
    matched.forEach(role => {
      if (role === primary) return;
      const mask = stats[role].mask;
      let uncovered = false;
      mask.forEach(j => { if (!primaryMask.has(j)) uncovered = true; });
      if (uncovered) order.push(role);
    });
    ROLE_ORDER[primary].forEach(role => {
      if (order.indexOf(role) < 0) order.push(role);
    });
    return order;
  }

  function _setActive(i) {
    _activeIdx = i;
    const rows = dropdown.querySelectorAll('.track-result');
    rows.forEach((el, j) => el.classList.toggle('active', j === i));
    if (rows[i]) rows[i].scrollIntoView({ block: 'nearest' });
  }

  function _open() {
    dropdown.style.display = 'block';
    input.setAttribute('aria-expanded', 'true');
  }
  function _close() {
    dropdown.style.display = 'none';
    input.setAttribute('aria-expanded', 'false');
    _activeIdx = -1;
  }

  // ADR-223 D2: on phones the field shares the header row at rest and fills it
  // while in use. The body class does the layout; `--chrome-top` is untouched,
  // so opening search never moves the view behind it.
  const PROMPT_FULL = input.placeholder;
  function _isPhone() {
    return typeof window !== 'undefined' && typeof window.matchMedia === 'function' &&
      window.matchMedia('(max-width: 768px)').matches;
  }
  function _syncPrompt() {
    if (!_isPhone()) { input.placeholder = PROMPT_FULL; return; }
    input.placeholder = document.body.classList.contains('search-open')
      ? 'Musician, raga or composition' : 'Search';
  }
  function _openBar() {
    if (!_isPhone()) return;
    document.body.classList.add('search-open');
    _syncPrompt();
  }
  function _closeBar() {
    if (!document.body || !document.body.classList.contains('search-open')) return;
    document.body.classList.remove('search-open');
    _syncPrompt();
  }
  _syncPrompt();
  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('resize', _syncPrompt);
  }

  // ADR-184: the result list is an ephemeral overlay. `_dismiss` hides it and
  // drops focus (mobile keyboard down) but KEEPS the query, so re-focusing the
  // field recalls the same results. ADR-223: on phones it also returns the
  // field to its resting place in the header row. Every result-row commit
  // (play, enqueue, Enter, chip follow-through) clears the field outright
  // before dismissing; only an outside press still preserves the query.
  function _dismiss() {
    _close();
    input.blur();
    _closeBar();
  }

  // ADR-208: composer chip falls back to the resolved composer name if the
  // shared composers lookup has not registered the id.
  function _buildComposerResultChip(compositionId, composerId) {
    if (!composerId) return null;
    if (typeof buildComposerChip === 'function') {
      const chip = buildComposerChip(compositionId || null, composerId);
      if (chip) return chip;
    }
    const name = _composerName(composerId);
    if (!name) return null;
    const chip = document.createElement('span');
    chip.className = 'composer-chip';
    chip.textContent = name;
    chip.title = name;
    if (typeof applyChipRole === 'function') applyChipRole(chip, 'entity', 'musician', composerId);
    return chip;
  }

  function _buildSearchRowChips(item, entry, order) {
    const base = item.meta || {};
    const facets = (entry && entry.facets) || {};
    const ragaId = base.ragaId || facets.ragaId || null;
    const compId = base.compositionId || facets.compositionId || null;
    const composerId = facets.composerId || base.composerId || null;
    let ragaChip = null, compChip = null;
    if (typeof _buildSubjectChips === 'function') {
      if (ragaId) ragaChip = _buildSubjectChips({ raga_ids: [ragaId] })[0] || null;
      if (compId) compChip = _buildSubjectChips({ composition_ids: [compId] })[0] || null;
    }
    const byRole = {
      musician: (typeof _buildMusicianChipForFooter === 'function')
        ? _buildMusicianChipForFooter(base.nodeId || null, item.artistName || null) : null,
      raga: ragaChip,
      composition: compChip,
      composer: _buildComposerResultChip(compId, composerId),
    };
    const orderList = (order && order.length) ? order : ROLE_ORDER.default;
    const frag = document.createDocumentFragment();
    orderList.forEach(role => {
      const chip = byRole[role];
      if (chip) frag.appendChild(chip);
    });
    const label = item.label || '';
    if (!compId && !ragaChip && label) {
      const lbl = document.createElement('span');
      lbl.className = 'yt-label-chip';
      lbl.textContent = label;
      frag.appendChild(lbl);
    }
    return frag;
  }

  function _render(q) {
    _lastQuery = q;
    const entries = _matchEntries(q);
    _items = entries.map(entry => entry.item);
    const order = _intentOrder(q, entries);
    dropdown.innerHTML = '';
    _activeIdx = -1;
    if (!_items.length) {
      const none = document.createElement('div');
      none.className = 'track-result track-result-empty';
      none.textContent = 'No tracks match';
      dropdown.appendChild(none);
      _open();
      return;
    }
    entries.forEach((entry, i) => {
      const item = entry.item;
      const row = document.createElement('div');
      row.className = 'track-result';
      row.setAttribute('role', 'option');

      const chips = document.createElement('div');
      chips.className = 'track-result-chips';
      chips.appendChild(_buildSearchRowChips(item, entry, order));
      row.appendChild(chips);

      const play = document.createElement('button');
      play.type = 'button'; play.className = 'track-result-play';
      play.title = 'Play'; play.setAttribute('aria-label', 'Play');
      play.textContent = '\u25b6';
      play.addEventListener('mousedown', e => e.preventDefault());
      play.addEventListener('click', e => {
        e.stopPropagation();
        MediaQueue.playContent(item);
        input.value = '';
        _dismiss();
      });
      row.appendChild(play);

      const enq = document.createElement('button');
      enq.type = 'button'; enq.className = 'track-result-enqueue';
      enq.title = 'Add to queue'; enq.setAttribute('aria-label', 'Add to queue');
      enq.textContent = '+';
      enq.addEventListener('mousedown', e => e.preventDefault());
      enq.addEventListener('click', e => {
        e.stopPropagation();
        MediaQueue.addItem(item);
        input.value = '';
        _dismiss();
      });
      row.appendChild(enq);

      row.addEventListener('mousedown', e => e.preventDefault());
      row.addEventListener('click', e => {
        if (e.target.closest('.track-result-play, .track-result-enqueue, .raga-chip, .comp-chip, .musician-chip, .composer-chip, .yt-label-chip')) return;
        MediaQueue.playContent(item);
        input.value = '';
        _dismiss();
      });
      dropdown.appendChild(row);
    });
    _open();
  }

  input.addEventListener('input', () => {
    const q = input.value.trim();
    if (!q) { _close(); return; }
    _render(q);
  });

  // Recall: once dismissed by an outside press, re-focusing or clicking the
  // field restores the same results (the query is preserved by _dismiss).
  // Committing a result clears the field, so it does not return.
  function _reopen() {
    const q = input.value.trim();
    if (!q || dropdown.style.display !== 'none') return;
    if (q === _lastQuery) _open(); else _render(q);
  }
  input.addEventListener('focus', () => { _openBar(); _reopen(); });
  input.addEventListener('click', _reopen);

  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (_activeIdx < _items.length - 1) _setActive(_activeIdx + 1);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (_activeIdx > 0) _setActive(_activeIdx - 1);
    } else if (e.key === 'Enter') {
      if (_activeIdx >= 0 && _activeIdx < _items.length) {
        e.preventDefault();
        MediaQueue.playContent(_items[_activeIdx]);
        input.value = '';
        _dismiss();
      }
    } else if (e.key === 'Escape') {
      input.value = '';
      _dismiss();
    }
  });

  input.addEventListener('blur', () => {
    setTimeout(() => {
      if (document.activeElement === input) return;   // refocused via the cap
      if (dropdown.style.display !== 'none') _close();
      _closeBar();
    }, 150);
  });

  // Any press outside the search field dismisses the list. Capture phase, so
  // it still fires when the pressed element calls preventDefault() on mousedown
  // to hold focus — chips across the app do exactly that, which would otherwise
  // leave the overlay stuck open over the revealed panel.
  document.addEventListener('mousedown', e => {
    const dropdownOpen = dropdown.style.display !== 'none';
    const barOpen = !!(document.body && document.body.classList.contains('search-open'));
    if (!dropdownOpen && !barOpen) return;
    if (e.target.closest('#search-bar')) return;
    if (e.target.closest('#search-close')) return;
    _dismiss();
  }, true);

  // ADR-223 D2: ✕ ends the search outright, like Escape. Holding focus through
  // mousedown keeps the blur timer from collapsing the row under the finger.
  if (closeBtn) {
    closeBtn.addEventListener('mousedown', e => e.preventDefault());
    closeBtn.addEventListener('click', () => {
      input.value = '';
      _dismiss();
    });
  }

  // A result chip navigates away from search and stops propagation, so the
  // row's own handler never sees it. Capture on the dropdown runs first and
  // clears + dismisses the list before the chip opens its panel — the revealed
  // panel, wheel or graph is never occluded by a stale result list, and no
  // leftover query remains in the field after navigating away.
  dropdown.addEventListener('click', e => {
    if (e.target.closest('.raga-chip, .comp-chip, .musician-chip, .composer-chip, .yt-label-chip')) {
      input.value = '';
      _dismiss();
    }
  }, true);

  // ADR-205: a result row's chips scroll sideways when the row is wider than the
  // dropdown, but the horizontal scrollbar is an affordance, not chrome — the CSS
  // keeps it transparent until the strip is hovered or thumbed. Scroll events do
  // not bubble, so listen in the capture phase on the dropdown and clear the
  // marker shortly after the gesture ends.
  let _chipScrollTimer = null;
  dropdown.addEventListener('scroll', e => {
    const strip = e.target;
    if (!strip || !strip.classList || !strip.classList.contains('track-result-chips')) return;
    strip.classList.add('is-scrolling');
    clearTimeout(_chipScrollTimer);
    _chipScrollTimer = setTimeout(() => strip.classList.remove('is-scrolling'), 700);
  }, true);
})();

// ── ADR-190: search-field clear affordance ───────────────────────────────────
// The grand search shell carries a ✕ that CSS reveals only while the field
// holds text. Delegated so the search module's own input listener still runs —
// clearing dispatches a real `input` event, so the dropdown closes exactly as
// if the user had backspaced.
document.addEventListener('click', e => {
  const btn = e.target.closest('.search-clear');
  if (!btn) return;
  const field = btn.closest('.search-field');
  const input = field && field.querySelector('.search-input');
  if (!input) return;
  input.value = '';
  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.focus();
});
