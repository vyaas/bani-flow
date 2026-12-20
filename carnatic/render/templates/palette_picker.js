// ── ADR-216: PalettePicker — shared help dialog host ─────────────────────────
// The palette dial opens the same modal dialog as ⓘ and the Playlist Editor
// (ADR-195): static title bar, scrollable body (#hd-body). Rows preview live
// (hover / ↑↓), click or Enter commits, Escape / scrim / ✕ reverts previews.
(function () {
  'use strict';

  if (typeof THEME === 'undefined' || typeof THEME.applyPalette !== 'function') return;

  var ERA_ORDER = ['trinity', 'bridge', 'golden_age', 'disseminator', 'living_pillars', 'contemporary'];
  var committedId = THEME.currentPalette();
  var previewId = null;
  var kbId = null;
  var open = false;
  var dialogCard = null;
  var dialBtn = null;

  function allPalettes() {
    return THEME.palettes().filter(function (p) { return p.offered; });
  }
  function grouped() {
    var list = allPalettes();
    return [
      { label: 'Dark', items: list.filter(function (p) { return p.isDark; }) },
      { label: 'Light', items: list.filter(function (p) { return !p.isDark; }) },
    ];
  }

  // Swatch strip: canvas · panel · ink · six era dots.
  function makeSwatch(pal) {
    var sw = document.createElement('span');
    sw.className = 'palette-swatch';
    var cols = [pal.chrome.canvas, pal.chrome.panel, pal.chrome.fg];
    ERA_ORDER.forEach(function (e) { cols.push({ c: pal.vocab.era[e], dot: true }); });
    cols.forEach(function (entry) {
      var dot = typeof entry === 'object';
      var i = document.createElement('i');
      if (dot) i.className = 'dot';
      i.style.background = dot ? entry.c : entry;
      sw.appendChild(i);
    });
    return sw;
  }

  function commit(id) {
    committedId = THEME.applyPalette(id, { persist: true, announce: true });
    previewId = null;
    kbId = null;
    refreshSelection();
  }
  function preview(id) {
    if (previewId === id) return;
    previewId = id;
    THEME.applyPalette(id, { persist: false, announce: true, preview: true });
    updateSelection();
  }
  function revert() {
    if (previewId === null) return;
    previewId = null;
    THEME.applyPalette(committedId, { persist: false, announce: true, preview: true });
    updateSelection();
  }

  // ── Shared dialog contents ────────────────────────────────────────────────
  function buildDialog() {
    dialogCard = document.createElement('div');
    dialogCard.id = 'palette-dialog';
    dialogCard.className = 'palette-dialog';

    var note = document.createElement('div');
    note.className = 'palette-dialog-note';
    note.textContent = 'Remembered on this device';
    dialogCard.appendChild(note);

    var list = document.createElement('div');
    list.className = 'palette-dialog-list';
    list.setAttribute('role', 'listbox');
    list.setAttribute('aria-label', 'Palette');
    dialogCard.appendChild(list);

    grouped().forEach(function (grp) {
      var gl = document.createElement('div');
      gl.className = 'palette-group';
      gl.textContent = grp.label;
      list.appendChild(gl);
      grp.items.forEach(function (pal) {
        var row = document.createElement('button');
        row.type = 'button';
        row.className = 'palette-opt';
        row.dataset.paletteId = pal.id;
        row.setAttribute('role', 'option');
        row.setAttribute('aria-selected', String(pal.id === committedId));
        var tick = document.createElement('span');
        tick.className = 'palette-tick';
        tick.textContent = pal.id === committedId ? '✓' : '';
        var nm = document.createElement('span');
        nm.className = 'palette-name';
        nm.textContent = pal.name;
        row.appendChild(tick);
        row.appendChild(makeSwatch(pal));
        row.appendChild(nm);
        row.addEventListener('mouseenter', function () { preview(pal.id); });
        row.addEventListener('focus', function () { kbId = pal.id; preview(pal.id); });
        row.addEventListener('click', function (e) {
          e.stopPropagation();
          commit(pal.id);
          closePalette();
        });
        list.appendChild(row);
      });
    });

    list.addEventListener('mouseleave', function () {
      if (!kbId) revert();
    });

    var foot = document.createElement('div');
    foot.className = 'palette-dialog-foot';
    var hint = document.createElement('span');
    hint.textContent = '↑↓ preview · ↵ keep · esc revert';
    var reset = document.createElement('button');
    reset.type = 'button';
    reset.className = 'palette-reset';
    reset.textContent = 'Reset';
    reset.addEventListener('click', function (e) {
      e.stopPropagation();
      commit('house');
      closePalette();
    });
    foot.appendChild(hint);
    foot.appendChild(reset);
    dialogCard.appendChild(foot);
  }

  function updateSelection() {
    if (!dialogCard) return;
    Array.prototype.forEach.call(dialogCard.querySelectorAll('.palette-opt'), function (row) {
      var id = row.dataset.paletteId;
      row.setAttribute('aria-selected', String(id === committedId));
      row.classList.toggle('is-kb', id === kbId);
      var tick = row.querySelector('.palette-tick');
      if (tick) tick.textContent = id === committedId ? '✓' : '';
    });
    var kbRow = dialogCard.querySelector('.palette-opt.is-kb');
    if (kbRow && kbRow.scrollIntoView) kbRow.scrollIntoView({ block: 'nearest' });
  }

  function refreshSelection() {
    if (open) updateSelection();
  }

  function openPalette() {
    if (typeof window.openHelpDialog !== 'function') return;
    if (!dialogCard) buildDialog();
    open = true;
    kbId = null;
    previewId = null;
    window.openHelpDialog('Palette', dialogCard);
    if (dialBtn) dialBtn.setAttribute('aria-expanded', 'true');
    updateSelection();
  }

  function closePalette() {
    if (typeof window.closeHelpDialog === 'function') window.closeHelpDialog();
  }

  function syncClosed() {
    revert();
    open = false;
    kbId = null;
    previewId = null;
    if (dialBtn) dialBtn.setAttribute('aria-expanded', 'false');
  }

  // ── Dial ──────────────────────────────────────────────────────────────────
  function buildDial() {
    var host = document.getElementById('app-title-float');
    if (!host) return;
    dialBtn = document.createElement('button');
    dialBtn.type = 'button';
    dialBtn.id = 'palette-btn';
    dialBtn.className = 'palette-btn';
    dialBtn.title = 'Palette';
    dialBtn.setAttribute('aria-label', 'Palette');
    dialBtn.setAttribute('aria-haspopup', 'dialog');
    dialBtn.setAttribute('aria-expanded', 'false');
    var dial = document.createElement('span');
    dial.className = 'palette-dial';
    dial.setAttribute('aria-hidden', 'true');
    dialBtn.appendChild(dial);
    var helpBtn = document.getElementById('help-btn');
    if (helpBtn && helpBtn.parentNode === host) host.insertBefore(dialBtn, helpBtn);
    else host.appendChild(dialBtn);
    dialBtn.addEventListener('click', function (e) {
      e.stopPropagation();
      if (open) closePalette(); else openPalette();
    });
  }

  function callbackIds() {
    var ids = [];
    grouped().forEach(function (g) { g.items.forEach(function (p) { ids.push(p.id); }); });
    return ids;
  }

  document.addEventListener('keydown', function (e) {
    if (!open) return;
    var ids = callbackIds();
    var cur = kbId || previewId || committedId;
    var at = ids.indexOf(cur);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      var step = e.key === 'ArrowDown' ? 1 : -1;
      var next = ids[(at + step + ids.length) % ids.length];
      kbId = next;
      preview(next);
      updateSelection();
    } else if (e.key === 'Enter' && kbId) {
      e.preventDefault();
      commit(kbId);
      closePalette();
    }
  });

  window.addEventListener('helpdialogclosed', function (e) {
    var node = e && e.detail ? e.detail.node : null;
    if (dialogCard && node === dialogCard) syncClosed();
  });

  window.addEventListener('helpdialogopened', function (e) {
    var node = e && e.detail ? e.detail.node : null;
    if (open && node !== dialogCard) syncClosed();
  });

  // External palette changes keep state in sync.
  window.addEventListener('bani:palette', function (e) {
    var id = e && e.detail && e.detail.id;
    var isPreview = !!(e && e.detail && e.detail.preview);
    if (id && !isPreview) {
      committedId = id;
      refreshSelection();
    }
  });

  buildDial();

  window.PalettePicker = {
    open: openPalette,
    close: closePalette,
    commit: commit,
    current: function () { return committedId; },
  };
}());
