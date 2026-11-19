#!/usr/bin/env python3
"""Shared harness for the Zone Gauge real-scrollbar gate and legacy parity (fix round 1).

Adapted from pbiProgressBarCard/tests (host.js, build.cjs, render.py, scrollbars.build_ref).

  bundles   head  = $ZG_OUT/bundle/visual.js  (node tests/build.cjs)
            main  = a git-archive copy of `main`, built with this directory's build.cjs into $ZG_OUT/ref-main
            dist  = the newest production-GUID package in dist/ (its own content.js + content.css, registered
                    the way Power BI loads it). Nothing is ever written into dist/.
  pages     quirks    = no doctype (the old harness page)
            standards = <!DOCTYPE html> (what Power BI Desktop runs)
  chrome    real scrollbars = launched WITHOUT Playwright's default --hide-scrollbars

CASES is the shared matrix: 9 sizes (90x60 .. 1280x720 plus 110x420) x title on/off x the six gauge
styles (light, realistic data), plus themes (dark, high contrast), extreme data, the empty / landing /
error states, the border card on and the below-minimum size.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT_ROOT = Path(os.environ.get('ZG_OUT', '/tmp/zg-harness'))
CHROME = os.environ.get('ZG_CHROME', str(Path.home() / '.cache/ms-playwright/chromium-1234/chrome-linux64/chrome'))
PROD_GUID = 'codexZoneGaugeF1E2D3C4B5A6F7E8D9C0B1A2F3E4D5C6'

PAGES = {'quirks': '<html><head></head><body style="margin:0"></body></html>',
         'standards': '<!DOCTYPE html><html><head><meta charset="utf-8"></head><body style="margin:0"></body></html>'}

SIZES = [(90, 60), (120, 80), (160, 100), (211, 154), (335, 211), (480, 270), (800, 450), (1280, 720), (110, 420)]
STYLES = ['pressureDial', 'speedometer', 'tachometer', 'progressRing', 'segmentedMeter', 'thermometer']
THEMES = {
    'light': {'pageBackground': '#ffffff'},
    'dark': {'pageBackground': '#07071a', 'objects': {'background': {'backgroundColor': {'solid': {'color': '#11112a'}}, 'transparency': 0}}},
    'hc': {'pageBackground': '#000000', 'highContrast': True},
}
TITLE = 'Regional performance'
LONG_TITLE = 'Regional service performance and quarterly operations review'
LONG_NAME = 'Northern metropolitan operations district 1'

DATA = {
    'realistic': [{'category': 'North', 'value': 72.5, 'target': 80, 'comparison': 65, 'minimum': 0, 'maximum': 100}],
    'long-name': [{'category': LONG_NAME, 'value': 41.2, 'target': 60, 'comparison': 38, 'minimum': 0, 'maximum': 100}],
    'huge': [{'category': LONG_NAME, 'value': 987654321098.7, 'target': 1e12, 'comparison': 5e11}],
    'negative': [{'category': 'Net margin', 'value': -1234.5, 'target': 250, 'comparison': -800, 'minimum': -5000, 'maximum': 5000}],
    'over-max': [{'category': 'Capacity', 'value': 150, 'target': 90, 'minimum': 0, 'maximum': 100}],
    'value-only': [{'value': 0.783}],
    'empty': [],
    'invalid-range': [{'category': 'North', 'value': 50, 'minimum': 100, 'maximum': 0}],
    'blank-value': [{'category': 'North', 'value': None, 'target': 80}],
}
FONTS40 = {'titleSettings': {'titleFontSize': 40}, 'zones': {'zoneLabelFontSize': 40},
           'valueDisplay': {'valueFontSize': 40, 'labelFontSize': 40}}


def deep_merge(a, b):
    out = dict(a or {})
    for key, value in (b or {}).items():
        out[key] = deep_merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def style_objects(style):
    return {'gaugeStyle': {'style': style}}


def title_objects(on, text=TITLE):
    return {'titleSettings': {'showTitle': True, 'titleText': text}} if on else {'titleSettings': {'showTitle': False}}


def _case(name, size, theme='light', data='realistic', objects=None, extra=None):
    return {'name': name, 'size': size, 'theme': theme, 'data': data, 'objects': objects or {}, 'extra': extra or {}}


def cases():
    out = []
    # 1. every size x title on/off x every gauge style (light, realistic; long-name data on title-on so the caption is long)
    for style in STYLES:
        for w, h in SIZES:
            for on in (True, False):
                data = 'long-name' if on else 'realistic'
                out.append(_case(f'{style}__{w}x{h}__title-{"on" if on else "off"}__light__{data}', (w, h), 'light', data,
                                 deep_merge(style_objects(style), title_objects(on, LONG_TITLE if (on and w <= 211) else TITLE))))
    # 2. themes: dark and high contrast, two sizes, title on
    for style in STYLES:
        for theme in ('dark', 'hc'):
            for w, h in ((335, 211), (1280, 720)):
                out.append(_case(f'{style}__{w}x{h}__title-on__{theme}__realistic', (w, h), theme, 'realistic',
                                 deep_merge(style_objects(style), title_objects(True))))
    # 3. extreme data at a small and a mid size
    for style in STYLES:
        for data in ('huge', 'negative', 'over-max', 'value-only'):
            for w, h in ((211, 154), (480, 270)):
                out.append(_case(f'{style}__{w}x{h}__title-on__light__{data}', (w, h), 'light', data,
                                 deep_merge(style_objects(style), title_objects(True))))
    # 4. empty / landing / error states (the gauge style does not matter; default style)
    for data in ('empty', 'invalid-range', 'blank-value'):
        for w, h in ((90, 60), (211, 154), (800, 450), (110, 420)):
            for theme in ('light', 'hc'):
                out.append(_case(f'state-{data}__{w}x{h}__{theme}', (w, h), theme, data, title_objects(True)))
    for w, h in ((211, 154), (800, 450)):
        out.append(_case(f'state-nodataview__{w}x{h}__light', (w, h), 'light', 'empty', {}, {'noDataView': True}))
        out.append(_case(f'state-target-required__{w}x{h}__light', (w, h), 'light', 'value-only',
                         {'zones': {'bandingMode': 'targetRelative'}}))
    # 5. below the 80x60 floor (the visual blanks itself) and the border card on
    for w, h in ((60, 40), (79, 200)):
        out.append(_case(f'state-too-small__{w}x{h}__light', (w, h), 'light', 'realistic', title_objects(True)))
    for style in STYLES:
        out.append(_case(f'{style}__335x211__title-on__light__realistic__border', (335, 211), 'light', 'realistic',
                         deep_merge(deep_merge(style_objects(style), title_objects(True)),
                                    {'visualBorder': {'show': True, 'width': 2, 'radius': 8}})))
    names = [c['name'] for c in out]
    assert len(names) == len(set(names)), 'duplicate case names'
    return out


TITLE_SIZES = [14, 40, 72, 96, 144]
TITLE_TILES = [(90, 60), (120, 80), (110, 420), (300, 200), (617, 335), (1280, 720)]
# short = the reviewer's single descender letter; long = descenders and a width the small tiles must shorten
TITLE_TEXTS = {'short': 'g', 'long': LONG_TITLE}


def title_cases():
    """Fix round 2 matrix: title font size x tile x gauge style x title text (light, realistic data).

    Each case carries 'title' (the full text the accessible name and tooltip must keep)."""
    out = []
    for fs in TITLE_SIZES:
        for w, h in TITLE_TILES:
            for style in STYLES:
                for key, text in TITLE_TEXTS.items():
                    objects = deep_merge(style_objects(style), title_objects(True, text))
                    objects = deep_merge(objects, {'titleSettings': {'titleFontSize': fs}})
                    case = _case(f'title{fs}__{style}__{w}x{h}__{key}', (w, h), 'light', 'realistic', objects)
                    case['title'] = text
                    out.append(case)
    # the drop path: with 40 px Space Below Title no size >= 8 leaves a 60/80 px tile's gauge its 32 px,
    # so these titles must be left out (whole or absent) and keep their tooltip and accessible name
    for fs in (72, 144):
        for w, h in ((90, 60), (120, 80)):
            for key, text in TITLE_TEXTS.items():
                objects = deep_merge(deep_merge(style_objects('pressureDial'), title_objects(True, text)),
                                     {'titleSettings': {'titleFontSize': fs, 'titleSpacing': 40}})
                case = _case(f'title{fs}__pressureDial__{w}x{h}__{key}__spacing40', (w, h), 'light', 'realistic', objects)
                case['title'] = text
                out.append(case)
    # fix round 3 (review 2): a title with no descender whose font box crosses the card while its ink fits
    # (main painted "W" at x=8-57, y=20-56 on the 60 px tile); head must equal main here
    objects = deep_merge(deep_merge(style_objects('pressureDial'), title_objects(True, 'W')),
                         {'titleSettings': {'titleFontSize': 53, 'titleSpacing': 17}})
    case = _case('title53__pressureDial__126x60__W__spacing17', (126, 60), 'light', 'realistic', objects)
    case['title'] = 'W'
    out.append(case)
    for case in out:
        ts = case['objects']['titleSettings']
        case['title_size'], case['title_spacing'] = ts['titleFontSize'], ts.get('titleSpacing', 10)
    names = [c['name'] for c in out]
    assert len(names) == len(set(names)), 'duplicate title case names'
    return out


def strings():
    return json.loads((REPO / 'stringResources' / 'en-US' / 'resources.resjson').read_text())


def config_for(case, fonts40=False):
    theme = THEMES[case['theme']]
    objects = deep_merge(theme.get('objects', {}), case['objects'])
    if fonts40:
        objects = deep_merge(objects, FONTS40)
    w, h = case['size']
    cfg = {'width': w, 'height': h, 'rows': DATA[case['data']], 'objects': objects, 'strings': strings(),
           'pageBackground': theme['pageBackground'], 'highContrast': theme.get('highContrast', False)}
    cfg.update(case['extra'])
    return cfg


def launch(runner, real_scrollbars):
    kw = {'executable_path': CHROME, 'headless': True, 'args': ['--no-sandbox', '--lang=en-US']}
    if real_scrollbars:
        kw['ignore_default_args'] = ['--hide-scrollbars']  # classic 15 px scrollbars, as Desktop paints them
    return runner.chromium.launch(**kw)


def open_case(browser, bundle, mode, case, fonts40=False):
    """New context sized to the tile; mount + settle. Returns (context, page, errors, receipts)."""
    w, h = case['size']
    context = browser.new_context(viewport={'width': w, 'height': h}, device_scale_factor=1, reduced_motion='reduce', locale='en-US')
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_content(PAGES[mode])
    page.add_script_tag(path=str(bundle))
    page.add_script_tag(path=str(HERE / 'host.js'))
    page.add_script_tag(path=str(HERE / 'normalize.js'))
    page.evaluate('c => ZG.mountVisual(c)', config_for(case, fonts40))
    receipts = page.evaluate('ZG.settle()')
    return context, page, errors, receipts


def sha(data):
    return hashlib.sha256(data).hexdigest()


def newest_prod_package():
    pat = re.compile(re.escape(PROD_GUID) + r'\.(\d+)\.(\d+)\.(\d+)\.(\d+)\.pbiviz$')
    found = [(tuple(int(x) for x in m.groups()), p) for p in (REPO / 'dist').iterdir() if (m := pat.match(p.name))]
    return max(found)[1]


def build_ref(kind):
    """Bundle for main (git archive of `main`, built once per sha) or dist (newest production-GUID package)."""
    out = OUT_ROOT / f'ref-{kind}'
    if kind == 'main':
        sha_ = subprocess.run(['git', '-C', str(REPO), 'rev-parse', 'main'], capture_output=True, text=True, check=True).stdout.strip()
        bundle, stamp = out / 'out' / 'bundle' / 'visual.js', out / 'sha.txt'
        if bundle.exists() and stamp.exists() and stamp.read_text().strip() == sha_:
            return bundle
        shutil.rmtree(out, ignore_errors=True)
        src = out / 'src'
        src.mkdir(parents=True)
        archive = subprocess.run(['git', '-C', str(REPO), 'archive', sha_], capture_output=True, check=True).stdout
        subprocess.run(['tar', '-x', '-C', str(src)], input=archive, check=True)
        (src / 'tests').mkdir(exist_ok=True)
        for name in ('build.cjs', 'source-loader.cjs', 'style-loader.cjs'):
            shutil.copy(HERE / name, src / 'tests' / name)
        os.symlink(REPO / 'node_modules', src / 'node_modules')
        subprocess.run(['node', str(src / 'tests' / 'build.cjs')], env=dict(os.environ, ZG_OUT=str(out / 'out')), check=True, capture_output=True)
        stamp.write_text(sha_ + '\n')
        return bundle
    pkg = newest_prod_package()
    out.mkdir(parents=True, exist_ok=True)
    bundle, stamp = out / 'visual.js', out / 'package.txt'
    pkg_sha = sha(pkg.read_bytes())
    # built once per package: rewriting it on every call raced a second worker reading it (seen: 2 harness errors)
    if bundle.exists() and stamp.exists() and stamp.read_text().split()[-1] == pkg_sha:
        return bundle
    with zipfile.ZipFile(pkg) as z:
        name = next(n for n in z.namelist() if n.endswith('.pbiviz.json'))
        doc = json.loads(z.read(name))
    guid = doc['visual']['guid']
    js = ('window.powerbi = window.powerbi || {visuals: {plugins: {}}};\n' + doc['content']['js'] +
          f'\n;(function(){{ const p = window.powerbi.visuals.plugins[{json.dumps(guid)}];'
          ' window.ReviewVisual = { Visual: function (o) { return p.create(o); } };'
          f' const st = document.createElement("style"); st.textContent = {json.dumps(doc["content"]["css"])}; document.head.appendChild(st); }})();\n')
    tmp = out / f'visual.js.{os.getpid()}'
    tmp.write_text(js)
    os.replace(tmp, bundle)  # atomic: a reader never sees a half-written bundle
    stamp.write_text(f'{pkg.name} {doc["visual"]["version"]} {pkg_sha}\n')
    return bundle


def bundle_for(kind):
    if kind == 'head':
        if 'ZG_OUT' not in os.environ:
            raise SystemExit('ZG_OUT is not set: export ZG_OUT=<scratch dir> and run `node tests/build.cjs` '
                             '(or pass --build) before the gate; see tests/README.md')
        b = OUT_ROOT / 'bundle' / 'visual.js'
        if not b.exists():
            raise SystemExit(f'missing bundle {b}: run ZG_OUT={OUT_ROOT} node tests/build.cjs first (or pass --build)')
        return b
    return build_ref(kind)


def build_head():
    """--build: (re)build the head bundle from the working tree into $ZG_OUT before a run."""
    if 'ZG_OUT' not in os.environ:
        raise SystemExit('ZG_OUT is not set: export ZG_OUT=<scratch dir> first; see tests/README.md')
    r = subprocess.run(['node', str(HERE / 'build.cjs')], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f'node tests/build.cjs failed (rc {r.returncode}):\n{r.stdout[-2000:]}{r.stderr[-2000:]}')
