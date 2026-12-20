"""Regenerate the TiddlyWiki palette data embedded in palette-theme-sketches.html.

Usage: python3 plans/sketches/palette-theme-extract.py empty_tw.html
Replaces the <script id="tw-data"> payload in place. Sketch-only; the
production extractor is ADR-216 Phase 1 (carnatic/render/vendor/tiddlywiki/).
"""
import re, json, sys
src = sys.argv[1]
s = open(src, encoding='utf-8').read()
m = re.search(r'<script class="tiddlywiki-tiddler-store" type="application/json">(.*?)</script>', s, re.S)
store = json.loads(m.group(1))
core = [t for t in store if t.get('title') == '$:/core'][0]
version = core.get('version')
tids = json.loads(core['text'])['tiddlers']
raw = {}
for title, t in tids.items():
    if not title.startswith('$:/palettes/'):
        continue
    d = {}
    for line in t['text'].splitlines():
        if ':' in line:
            k, v = line.split(':', 1)
            d[k.strip()] = v.strip()
    raw[title.split('/')[-1]] = dict(meta={k: t.get(k) for k in ('name', 'description', 'color-scheme')}, d=d)

MAC = re.compile(r'<<colour\s+([\w-]+)\s*>>')
def resolve(pid, key, depth=0):
    for src_id in (pid, 'Vanilla'):
        v = raw[src_id]['d'].get(key)
        if v not in (None, ''):
            mm = MAC.fullmatch(v)
            if mm and depth < 12:
                return resolve(pid, mm.group(1), depth + 1)
            return v
    return None

KEYS = ['page-background', 'background', 'foreground', 'muted-foreground', 'very-muted-foreground',
        'sidebar-foreground', 'sidebar-muted-foreground', 'sidebar-controls-foreground',
        'tiddler-editor-background', 'tiddler-border', 'table-border', 'tab-border', 'tab-divider',
        'tab-background', 'dropdown-background', 'dropdown-border', 'primary', 'external-link-foreground',
        'selection-background', 'alert-background', 'dirty-indicator', 'tiddler-title-foreground',
        'message-background', 'tag-background', 'code-foreground', 'modal-backdrop',
        'sidebar-tiddler-link-foreground', 'download-background', 'stability-stable',
        'stability-deprecated', 'stability-experimental', 'stability-legacy', 'notification-border',
        'external-link-foreground-visited', 'diff-insert-background', 'diff-delete-background']
out = {}
for pid, p in sorted(raw.items()):
    res = {k: resolve(pid, k) for k in KEYS}
    # every literal colour value in the palette (for native-hue harvesting)
    # native colours: the palette's OWN keys only (no Vanilla fallback), minus
    # utility keys whose colours are signals, not part of the palette's look.
    SKIP = re.compile(r'^(stability-|highlight-|diff-|testcase-|download-|wikilist-|network-|toolbar-|dropzone|notification-)')
    lits = {}
    for k in p['d']:
        if SKIP.match(k):
            continue
        v = resolve(pid, k)
        if v and (v.startswith('#') or v.startswith('rgb')):
            lits.setdefault(v, k)
    own = sorted(k for k in KEYS if p['d'].get(k) not in (None, ''))
    out[pid] = dict(name=p['meta']['name'], description=p['meta']['description'],
                    scheme=p['meta']['color-scheme'], keys=res, own=own, literal_keys=lits)
payload = json.dumps(dict(source='TiddlyWiki ' + str(version) + ' core palettes ($:/palettes/*), BSD-3-Clause',
                          palettes=out), indent=0, separators=(',', ':')).replace('</', '<\\/')
import pathlib
sketch = pathlib.Path(__file__).with_name('palette-theme-sketches.html')
html = sketch.read_text(encoding='utf-8')
html = re.sub(r'(<script id="tw-data" type="application/json">).*?(</script>)',
              lambda m: m.group(1) + payload + m.group(2), html, count=1, flags=re.S)
sketch.write_text(html, encoding='utf-8')
print(len(out), 'palettes;', version)
