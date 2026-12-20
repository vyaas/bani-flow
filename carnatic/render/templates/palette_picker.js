// ── ADR-216: PalettePicker — one component, three entry points ──────────────
// A · desktop dial + popover (hover/↑↓ preview, click/Enter commits, Esc/outside reverts)
// B · mobile bottom sheet opened from the ⓘ sheet's Palette row (tap applies)
// C · Appearance strip inside the help dialog
(function () {
  'use strict';

  if (typeof THEME === 'undefined' || typeof THEME.applyPalette !== 'function') return;

  var ERA_ORDER = ['trinity', 'bridge', 'golden_age', 'disseminator', 'living_pillars', 'contemporary'];
  var committedId = THEME.currentPalette();
  var previewId = null;
  var kbId = null;
  var open = false;
  var popEl = null;
  var dialBtn = null;
  var sheetEl = document.getElementById('palette-sheet');
  var sheetScrim = document.getElementById('palette-sheet-scrim');
  var appearanceEl = document.getElementById('palette-appearance');

  function isMobileView() {
    return window.matchMedia('(max-width: 768px)').matches;
  }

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
  function paletteById(id) {
    var list = allPalettes();
    for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
    return list[0];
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
    refreshAll();
  }
  function preview(id) {
    if (previewId === id) return;
    previewId = id;
    THEME.applyPalette(id, { persist: false, announce: true, preview: true });
    updatePopoverSelection();
  }
  function revert() {
    if (previewId === null) return;
    previewId = null;
    THEME.applyPalette(committedId, { persist: false, announce: true, preview: true });
    updatePopoverSelection();
  }

  // ── A · Desktop dial + popover ────────────────────────────────────────────
  function buildDial() {
    var host = document.getElementById('app-title-float');
    if (!host) return;
    dialBtn = document.createElement('button');
    dialBtn.type = 'button';
    dialBtn.id = 'palette-btn';
    dialBtn.className = 'palette-btn';
    dialBtn.title = 'Palette';
    dialBtn.setAttribute('aria-label', 'Palette');
    dialBtn.setAttribute('aria-haspopup', 'listbox');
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
      if (isMobileView()) {
        if (sheetEl && !sheetEl.hidden) closeSheet(); else openSheet();
        return;
      }
      if (open) closePopover(true); else openPopover();
    });
  }

  function buildPopover() {
    popEl = document.createElement('div');
    popEl.id = 'palette-pop';
    popEl.className = 'palette-pop';
    popEl.setAttribute('role', 'listbox');
    popEl.setAttribute('aria-label', 'Palette');
    popEl.hidden = true;
    document.body.appendChild(popEl);

    var h = document.createElement('h4');
    var s1 = document.createElement('span'); s1.textContent = 'Palette';
    var s2 = document.createElement('span'); s2.textContent = 'remembered on this device';
    h.appendChild(s1); h.appendChild(s2);
    popEl.appendChild(h);

    grouped().forEach(function (grp) {
      var gl = document.createElement('div');
      gl.className = 'palette-group';
      gl.textContent = grp.label;
      popEl.appendChild(gl);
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
          closePopover(false);
        });
        popEl.appendChild(row);
      });
    });

    var foot = document.createElement('div');
    foot.className = 'palette-pop-foot';
    var hint = document.createElement('span');
    hint.textContent = '↑↓ preview · ↵ keep · esc revert';
    var reset = document.createElement('button');
    reset.type = 'button';
    reset.className = 'palette-reset';
    reset.textContent = 'Reset';
    reset.addEventListener('click', function (e) {
      e.stopPropagation();
      commit('house');
      closePopover(false);
    });
    foot.appendChild(hint);
    foot.appendChild(reset);
    popEl.appendChild(foot);

    popEl.addEventListener('mouseleave', function () { revert(); });
  }

  function updatePopoverSelection() {
    if (!popEl) return;
    var shown = kbId || previewId || committedId;
    Array.prototype.forEach.call(popEl.querySelectorAll('.palette-opt'), function (row) {
      var id = row.dataset.paletteId;
      row.setAttribute('aria-selected', String(id === committedId));
      row.classList.toggle('is-kb', id === kbId);
      var tick = row.querySelector('.palette-tick');
      if (tick) tick.textContent = id === committedId ? '✓' : '';
    });
    var kbRow = popEl.querySelector('.palette-opt.is-kb');
    if (kbRow && kbRow.scrollIntoView) kbRow.scrollIntoView({ block: 'nearest' });
    return shown;
  }

  function openPopover() {
    if (!popEl) buildPopover();
    open = true;
    kbId = null;
    previewId = null;
    popEl.hidden = false;
    if (dialBtn) dialBtn.setAttribute('aria-expanded', 'true');
    updatePopoverSelection();
  }

  function closePopover(revertFirst) {
    if (revertFirst) revert();
    open = false;
    kbId = null;
    previewId = null;
    if (popEl) popEl.hidden = true;
    if (dialBtn) dialBtn.setAttribute('aria-expanded', 'false');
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
      updatePopoverSelection();
    } else if (e.key === 'Enter' && kbId) {
      e.preventDefault();
      commit(kbId);
      closePopover(false);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      closePopover(true);
      if (dialBtn) dialBtn.focus();
    }
  });

  document.addEventListener('click', function (e) {
    if (!open) return;
    if (popEl && popEl.contains(e.target)) return;
    if (dialBtn && dialBtn.contains(e.target)) return;
    closePopover(true);
  });

  // ── C · Appearance strip in the help dialog ───────────────────────────────
  function renderStrip() {
    if (!appearanceEl) return;
    appearanceEl.innerHTML = '';
    var title = document.createElement('div');
    title.className = 'palette-help-title';
    title.textContent = 'Appearance';
    appearanceEl.appendChild(title);

    var desc = document.createElement('div');
    desc.className = 'palette-help-desc';
    desc.textContent = 'Palette, saved on this device. Colours keep their meaning in every palette: amber = composition, teal = raga, each era keeps its hue.';
    appearanceEl.appendChild(desc);

    var strip = document.createElement('div');
    strip.className = 'palette-strip';
    grouped().forEach(function (g) {
      g.items.forEach(function (pal) {
        var b = document.createElement('button');
        b.type = 'button';
        b.dataset.paletteId = pal.id;
        b.setAttribute('aria-pressed', String(pal.id === committedId));
        b.title = pal.name;
        b.appendChild(makeSwatch(pal));
        var nm = document.createElement('span');
        nm.textContent = pal.name;
        b.appendChild(nm);
        b.addEventListener('click', function () { commit(pal.id); });
        strip.appendChild(b);
      });
    });
    appearanceEl.appendChild(strip);
  }

  function updateStripState() {
    if (!appearanceEl) return;
    Array.prototype.forEach.call(
      appearanceEl.querySelectorAll('.palette-strip button'),
      function (b) {
        b.setAttribute('aria-pressed', String(b.dataset.paletteId === committedId));
      }
    );
  }

  // ── B · Mobile bottom sheet ───────────────────────────────────────────────
  function renderSheet() {
    if (!sheetEl) return;
    sheetEl.innerHTML = '';

    var grab = document.createElement('div');
    grab.className = 'palette-sheet-grab';
    sheetEl.appendChild(grab);

    var head = document.createElement('div');
    head.className = 'palette-sheet-head';
    var tt = document.createElement('span');
    tt.textContent = 'Palette';
    var sub = document.createElement('small');
    sub.textContent = 'remembered on this device';
    var close = document.createElement('button');
    close.type = 'button';
    close.className = 'palette-sheet-close';
    close.setAttribute('aria-label', 'Close palette sheet');
    close.textContent = '×';
    close.addEventListener('click', closeSheet);
    head.appendChild(tt); head.appendChild(sub); head.appendChild(close);
    sheetEl.appendChild(head);

    grouped().forEach(function (g) {
      var gl = document.createElement('div');
      gl.className = 'palette-group';
      gl.textContent = g.label;
      sheetEl.appendChild(gl);
      var cards = document.createElement('div');
      cards.className = 'palette-cards';
      g.items.forEach(function (pal) {
        var card = document.createElement('button');
        card.type = 'button';
        card.className = 'palette-card';
        card.dataset.paletteId = pal.id;
        card.setAttribute('aria-current', String(pal.id === committedId));
        var vis = document.createElement('span');
        vis.className = 'pc-vis';
        vis.style.background = pal.chrome.canvas;
        ERA_ORDER.forEach(function (e, i) {
          var b = document.createElement('b');
          b.style.left = (6 + i * 11) + 'px';
          b.style.background = pal.vocab.era[e];
          vis.appendChild(b);
        });
        var panel = document.createElement('span');
        panel.className = 'pc-panel';
        panel.style.background = pal.chrome.panel;
        panel.style.borderLeftColor = pal.chrome.border;
        vis.appendChild(panel);
        var nm = document.createElement('span');
        nm.className = 'pc-name';
        nm.textContent = pal.name;
        card.appendChild(vis);
        card.appendChild(nm);
        card.addEventListener('click', function () {
          commit(pal.id);
          updateSheetState();
        });
        cards.appendChild(card);
      });
      sheetEl.appendChild(cards);
    });

    // Swipe down on the grab handle to dismiss.
    var startY = null;
    grab.addEventListener('pointerdown', function (e) {
      startY = e.clientY;
      grab.setPointerCapture && grab.setPointerCapture(e.pointerId);
    });
    grab.addEventListener('pointermove', function (e) {
      if (startY === null) return;
      var dy = e.clientY - startY;
      if (dy > 0) sheetEl.style.transform = 'translateY(' + dy + 'px)';
    });
    grab.addEventListener('pointerup', function (e) {
      if (startY === null) return;
      var dy = e.clientY - startY;
      startY = null;
      sheetEl.style.transform = '';
      if (dy > 40) closeSheet();
    });
    grab.addEventListener('pointercancel', function () {
      startY = null;
      sheetEl.style.transform = '';
    });
  }

  function updateSheetState() {
    if (!sheetEl) return;
    Array.prototype.forEach.call(sheetEl.querySelectorAll('.palette-card'), function (c) {
      c.setAttribute('aria-current', String(c.dataset.paletteId === committedId));
    });
  }

  function openSheet() {
    if (!sheetEl) return;
    // ADR-036: one sheet at a time; close the drawers and the help dialog.
    if (typeof window.setPanelState === 'function') window.setPanelState('IDLE');
    if (window.Radio && typeof window.Radio.foldSheet === 'function') window.Radio.foldSheet();
    if (typeof window.closeHelpDialog === 'function') {
      var hd = document.getElementById('help-dialog');
      if (hd && hd.style.display !== 'none') window.closeHelpDialog();
    }
    renderSheet();
    sheetEl.style.transform = '';
    sheetEl.hidden = false;
    if (sheetScrim) sheetScrim.hidden = false;
    if (dialBtn) dialBtn.setAttribute('aria-expanded', 'true');
    var close = sheetEl.querySelector('.palette-sheet-close');
    if (close) close.focus();
  }

  function closeSheet() {
    if (!sheetEl) return;
    sheetEl.hidden = true;
    sheetEl.style.transform = '';
    if (sheetScrim) sheetScrim.hidden = true;
    if (dialBtn) dialBtn.setAttribute('aria-expanded', 'false');
  }

  function refreshAll() {
    updatePopoverSelection();
    updateStripState();
    if (sheetEl && !sheetEl.hidden) updateSheetState();
  }

  // ── Wiring ────────────────────────────────────────────────────────────────
  buildDial();
  buildPopover();
  renderStrip();
  if (sheetScrim) sheetScrim.addEventListener('click', closeSheet);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && sheetEl && !sheetEl.hidden) closeSheet();
  });

  // External palette changes (help strip, sheet, other caller) keep state in sync.
  if (typeof window.addEventListener === 'function') {
    window.addEventListener('bani:palette', function (e) {
      var id = e && e.detail && e.detail.id;
      var isPreview = !!(e && e.detail && e.detail.preview);
      if (id && !isPreview) {
        committedId = id;
        refreshAll();
      }
    });
  }

  window.PalettePicker = {
    open: openPopover,
    close: function () { closePopover(false); },
    openSheet: openSheet,
    closeSheet: closeSheet,
    commit: commit,
    current: function () { return committedId; },
  };
}());
