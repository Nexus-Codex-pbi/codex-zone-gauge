#!/usr/bin/env python3
"""Desktop findings round 3 (owner's Desktop report on build b2de98d).

  N1  Pressure Dial: no scale label is under the needle. For EVERY tick value the needle is set to that value
      (owner's data: $#,##0.00, 0 .. $2,000,000, plus the owner's $1,234,567) and every point of every shown
      label's box must lie outside the needle's painted fill. Drawing the label over the needle does not pass:
      the label must sit outside the needle's sweep.
  H1  The whole gauge is one hit target: a real mouse click on the hub, the needle, the empty dial face, a scale
      label and the readout each selects the gauge's data point; a click on empty space outside the gauge
      clears the selection. Every style: the centre of the instrument and the readout select, the corner clears.

  ZG_OUT=<scratch> python3 tests/needle_hit.py [--build] [--bundle PATH] [--shots DIR] [--show SUBSTR]
Prints "NEEDLE_HIT: P/N pass, F fail, E harness errors" and exits 1 unless F == 0 and E == 0.
"""
import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness  # noqa: E402

CURRENCY = '$#,##0.00'
TICKS = [i * 200000 for i in range(11)]
OWNER = 1234567


def rows(value):
    return [{'category': 'Engineering', 'value': value, 'minimum': 0, 'maximum': 2000000}]


def case(name, size, style, value, theme='light', kind='N1'):
    objects = harness.deep_merge(harness.style_objects(style), harness.title_objects(False))
    return {'name': name, 'size': size, 'theme': theme, 'data': 'realistic', 'objects': objects, 'kind': kind,
            'extra': {'rows': rows(value), 'formats': {r: CURRENCY for r in ('value', 'minimum', 'maximum')}}}


def cases():
    out = []
    for (w, h) in ((400, 300), (760, 400), (400, 250), (160, 100)):
        for v in TICKS + [OWNER]:
            out.append(case(f'N1__pressureDial__{w}x{h}__value-{v}', (w, h), 'pressureDial', v))
    out.append(case('H1__pressureDial__400x300__owner', (400, 300), 'pressureDial', OWNER, kind='H1'))
    for style in harness.STYLES:
        out.append(case(f'H1s__{style}__400x300__owner', (400, 300), style, OWNER, kind='H1s'))
    return out


NEEDLE_JS = r"""() => {
  const alt = document.querySelector('.alt-instrument-group');
  const needle = alt && alt.querySelector('polygon');
  if (!needle) return {error: 'no needle'};
  const svg = needle.ownerSVGElement, inv = needle.getScreenCTM().inverse();
  const labels = [...alt.querySelectorAll('text')].filter(t => t.getAttribute('dominant-baseline') === 'central');
  const under = [];
  for (const t of labels) {
    const r = t.getBoundingClientRect();
    let hit = 0;
    for (let i = 0; i <= 12; i++) for (let j = 0; j <= 6; j++) {
      const p = svg.createSVGPoint();
      p.x = r.left + 0.5 + (r.width - 1) * i / 12; p.y = r.top + 0.5 + (r.height - 1) * j / 6;
      if (needle.isPointInFill(p.matrixTransform(inv))) hit++;
    }
    if (hit) under.push(`${t.textContent} (${hit} pts)`);
  }
  return {labels: labels.map(t => t.textContent), under};
}"""

POINTS_JS = r"""(kind) => {
  const alt = document.querySelector('.alt-instrument-group');
  const c = el => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
  const texts = [...alt.querySelectorAll('text')];
  // the readout: the tallest text that is not a scale label
  const readout = texts.filter(t => t.getAttribute('dominant-baseline') !== 'central' && t.textContent.trim())
    .sort((a, b) => b.getBoundingClientRect().height - a.getBoundingClientRect().height)[0];
  const pts = {};
  if (readout) pts.readout = c(readout);
  const box = alt.getBoundingClientRect();
  pts.centre = [box.left + box.width / 2, box.top + box.height / 2];
  if (kind === 'H1') {
    const needle = alt.querySelector('polygon'), svg = needle.ownerSVGElement, m = needle.getScreenCTM();
    const xy = needle.getAttribute('points').trim().split(/\s+/).map(s => s.split(',').map(Number));
    const [tip, , tail] = xy, cx = xy[1][0], cy = (xy[1][1] + xy[3][1]) / 2;
    const at = (x, y) => { const p = svg.createSVGPoint(); p.x = x; p.y = y; const q = p.matrixTransform(m); return [q.x, q.y]; };
    pts.hub = at(cx, cy);
    pts.needle = at(cx + (tip[0] - cx) * 0.6, cy);
    // the empty dial face: opposite the needle, past its tail, inside the label ring
    pts.face = at(cx - Math.max(30, (cx - tail[0]) + 8), cy);
    const zero = texts.find(t => t.getAttribute('dominant-baseline') === 'central' && t.textContent === '$0');
    if (zero) pts.label = c(zero);
  }
  return pts;
}"""


def run(page, c):
    if c['kind'] == 'N1':
        r = page.evaluate(NEEDLE_JS)
        if 'error' in r:
            return False, r['error']
        if len(r['labels']) < 2:
            return False, f'only {len(r["labels"])} labels'
        return not r['under'], (f'under the needle: {r["under"]}' if r['under'] else f'{len(r["labels"])} labels clear')
    pts = page.evaluate(POINTS_JS, c['kind'])
    bad, seen = [], []
    for name, (x, y) in pts.items():
        page.evaluate('() => { window.ZG_SEL.calls = []; }')
        page.mouse.click(x, y)
        page.wait_for_timeout(30)
        calls = page.evaluate('() => window.ZG_SEL.calls')
        ok = any(k['op'] == 'select' and k['key'] == 'cat:0' for k in calls)
        seen.append(f'{name}@{x:.0f},{y:.0f}:{"select" if ok else calls}')
        if not ok:
            bad.append(name)
        # empty space (the tile corner) clears what the click selected
        page.evaluate('() => { window.ZG_SEL.calls = []; }')
        page.mouse.click(3, 3)
        page.wait_for_timeout(30)
        if ok and not any(k['op'] == 'clear' for k in page.evaluate('() => window.ZG_SEL.calls')):
            bad.append(f'{name}: corner did not clear')
    need = {'H1': {'readout', 'centre', 'hub', 'needle', 'face', 'label'}, 'H1s': {'readout', 'centre'}}[c['kind']]
    missing = need - set(pts)
    if missing:
        bad.append(f'no point for {sorted(missing)}')
    return not bad, (f'FAILED {bad}; ' if bad else '') + ' '.join(seen)


def shots(browser, bundle, out):
    out.mkdir(parents=True, exist_ok=True)
    for theme in ('light', 'dark'):
        for (w, h) in ((760, 400), (400, 250), (160, 100), (400, 300)):
            c = case(f'shot__{w}x{h}__{theme}', (w, h), 'pressureDial', OWNER, theme)
            ctx, page, errors, _ = harness.open_case(browser, bundle, 'standards', c)
            page.screenshot(path=str(out / f'zg_pressureDial_{w}x{h}_{theme}.png'))
            ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', action='store_true')
    ap.add_argument('--bundle', default=None)
    ap.add_argument('--shots', default=None)
    ap.add_argument('--show', default='')
    a = ap.parse_args()
    if a.build:
        harness.build_head()
    bundle = Path(a.bundle) if a.bundle else harness.bundle_for('head')
    passed = failed = errors = 0
    with sync_playwright() as p:
        browser = harness.launch(p, real_scrollbars=True)
        if a.shots:
            shots(browser, bundle, Path(a.shots))
        for c in cases():
            if a.show and a.show not in c['name']:
                continue
            try:
                ctx, page, errs, receipts = harness.open_case(browser, bundle, 'standards', c)
                ok, why = run(page, c)
                if errs or receipts['failed']:
                    ok, why = False, f'page errors {errs} {receipts["failed"]}'
                ctx.close()
            except Exception as e:  # noqa: BLE001
                errors += 1
                print(f'ERROR {c["name"]}: {e}')
                continue
            passed += ok
            failed += not ok
            print(f'{"PASS" if ok else "FAIL"} {c["name"]}: {why}')
        browser.close()
    print(f'NEEDLE_HIT: {passed}/{passed + failed + errors} pass, {failed} fail, {errors} harness errors')
    sys.exit(0 if failed == 0 and errors == 0 else 1)


if __name__ == '__main__':
    main()
