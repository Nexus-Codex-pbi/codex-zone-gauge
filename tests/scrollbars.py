#!/usr/bin/env python3
"""Real-scrollbar gate for Zone Gauge (fix round 1, permanent).

Chromium is launched WITHOUT --hide-scrollbars (classic scrollbars, as Power BI Desktop paints them) and every
render of tests/harness.cases() is checked in a quirks AND a standards (<!DOCTYPE html>) page, at default fonts
and with every font-size property at 40 px:

  S1  no scroll range: the visual root (options.element) and every ancestor up to <html> has
      scrollWidth <= clientWidth and scrollHeight <= clientHeight, and none uses overflow:scroll.
      A gauge is a chart: it scales down and never scrolls.
  S2  no text is drawn outside the card or cut: every painted <text> (display not none, non-empty) lies wholly
      inside the root's border box (0.5 px tolerance). An SVG <text> is never clipped with an ellipsis by CSS, so
      a text box crossing the card edge is text cut by the tile without an ellipsis.
  S3  a shortened label says so: a <text> carrying data-full-text that differs from its displayed text ends in
      an ellipsis ("..." or U+2026). Ellipsis inside a word is accepted (owner's rule). The display-units form of
      the full text ("987.7B" for "987,654,321,098.7") is an approved shortening (round 4 ruling, as formats.py
      F6b): same text around the number, the number times K/M/B/T within the rounding of its shown digits.
  S4  the render did not fail: no page error, no renderingFailed.

  python3 tests/scrollbars.py [--bundle head|main|dist] [--jobs 2] [--cases SUBSTR,...] [--out FILE]
  python3 tests/scrollbars.py --plant      planted controls; every plant must be caught (exit 0 when all are)
Prints "SCROLLBARS (<bundle>): N renders, F failing ..." and exits 1 on any failure.
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness  # noqa: E402

CHECK_JS = r"""() => {
// Fix round 3: the TITLE is judged on painted ink, not its font box (the box includes the font's whole descent,
// so "W" or a shortened "Regional..." crossed the card while painting nothing outside it). Vertical extent =
// baseline -/+ the canvas ink ascent/descent of the shown text in the computed font; horizontal = the box.
// An underlined title keeps the box. legacy_parity.py --titles measures main's ink independently, by pixels.
const ZG_INK_BOX = t => {
  const b = t.getBoundingClientRect();
  const cs = getComputedStyle(t);
  if (!t.classList.contains('zone-gauge-title') || /underline/.test(cs.textDecorationLine || cs.textDecoration)) return b;
  const ctx = document.createElement('canvas').getContext('2d');
  ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  const m = ctx.measureText(t.textContent || '');
  const ctm = t.getScreenCTM();
  const base = ctm.f + ctm.d * parseFloat(t.getAttribute('y') || '0');
  return { left: b.left, right: b.right, width: b.width, top: base - m.actualBoundingBoxAscent * ctm.d,
           bottom: base + m.actualBoundingBoxDescent * ctm.d, height: (m.actualBoundingBoxAscent + m.actualBoundingBoxDescent) * ctm.d };
};
  const problems = [];
  const root = document.getElementById('host');
  const label = e => e === document.documentElement ? 'html' : e === document.body ? 'body' : e === root ? 'root'
      : (e.tagName.toLowerCase() + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/).join('.') : ''));
  // S1: root and every ancestor
  for (let e = root; e; e = e.parentElement) {
    const cs = getComputedStyle(e);
    if (cs.overflowX === 'scroll' || cs.overflowY === 'scroll') problems.push(`S1 ${label(e)}: overflow:scroll`);
    if (e.scrollWidth > e.clientWidth) problems.push(`S1 ${label(e)}: scrollWidth ${e.scrollWidth} > clientWidth ${e.clientWidth}`);
    if (e.scrollHeight > e.clientHeight) problems.push(`S1 ${label(e)}: scrollHeight ${e.scrollHeight} > clientHeight ${e.clientHeight}`);
  }
  const rb = root.getBoundingClientRect();
  const tol = 0.5;
  let texts = 0;
  for (const t of root.querySelectorAll('text')) {
    const shown = (t.textContent || '').trim();
    if (!shown) continue;
    // painted? (display:none anywhere up the chain gives no client rects)
    if (!t.getClientRects().length) continue;
    let hidden = false;
    for (let a = t; a && a !== root; a = a.parentElement) {
      const cs = getComputedStyle(a);
      if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') { hidden = true; break; }
    }
    if (hidden) continue;
    const b = ZG_INK_BOX(t);
    if (b.width <= 0 || b.height <= 0) continue;
    texts++;
    const out = [];
    if (b.left < rb.left - tol) out.push(`left ${(rb.left - b.left).toFixed(1)}`);
    if (b.right > rb.right + tol) out.push(`right ${(b.right - rb.right).toFixed(1)}`);
    if (b.top < rb.top - tol) out.push(`top ${(rb.top - b.top).toFixed(1)}`);
    if (b.bottom > rb.bottom + tol) out.push(`bottom ${(b.bottom - rb.bottom).toFixed(1)}`);
    if (out.length) problems.push(`S2 text "${shown.slice(0, 24)}" (${label(t)}) crosses the card by ${out.join(', ')} px`);
    // (round 4, coordinator ruling) the display-units form of the full text is an approved shortening, as
    // formats.py F6b accepts it: "987.7B" for "987,654,321,098.7", "$1.23M" for "$1,234,567.00" -- same text
    // before and after the number, and the number times K/M/B/T within the rounding of its shown digits.
    const unitForm = (a, b) => {
      const m = a.match(/^(\D*?)(-?[\d.,]*\d)([KMBT])(.*)$/), f = b.match(/^(\D*?)(-?[\d.,]*\d)(.*)$/);
      if (!m || !f || m[1] !== f[1] || m[4] !== f[3]) return false;
      const mult = { K: 1e3, M: 1e6, B: 1e9, T: 1e12 }[m[3]];
      const shownN = parseFloat(m[2].replace(/,/g, '')) * mult, fullN = parseFloat(f[2].replace(/,/g, ''));
      const dec = (m[2].split('.')[1] || '').length;
      return isFinite(shownN) && isFinite(fullN) && Math.abs(shownN - fullN) <= 0.5 * Math.pow(10, -dec) * mult + 1e-9 * Math.abs(fullN);
    };
    const full = t.getAttribute('data-full-text');
    if (full !== null && full.trim() !== shown && !/(\.\.\.|…)$/.test(shown) && !unitForm(shown, full.trim()))
      problems.push(`S3 text "${shown.slice(0, 24)}" shortened from "${full.slice(0, 24)}" without an ellipsis`);
  }
  return { problems, info: { texts, scrollbarW: window.innerWidth - document.documentElement.clientWidth } };
}"""

TITLE_JS = r"""(spec) => {
// Fix round 3: the TITLE is judged on painted ink, not its font box (the box includes the font's whole descent,
// so "W" or a shortened "Regional..." crossed the card while painting nothing outside it). Vertical extent =
// baseline -/+ the canvas ink ascent/descent of the shown text in the computed font; horizontal = the box.
// An underlined title keeps the box. legacy_parity.py --titles measures main's ink independently, by pixels.
const ZG_INK_BOX = t => {
  const b = t.getBoundingClientRect();
  const cs = getComputedStyle(t);
  if (!t.classList.contains('zone-gauge-title') || /underline/.test(cs.textDecorationLine || cs.textDecoration)) return b;
  const ctx = document.createElement('canvas').getContext('2d');
  ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  const m = ctx.measureText(t.textContent || '');
  const ctm = t.getScreenCTM();
  const base = ctm.f + ctm.d * parseFloat(t.getAttribute('y') || '0');
  return { left: b.left, right: b.right, width: b.width, top: base - m.actualBoundingBoxAscent * ctm.d,
           bottom: base + m.actualBoundingBoxDescent * ctm.d, height: (m.actualBoundingBoxAscent + m.actualBoundingBoxDescent) * ctm.d };
};
  const full = spec.title, setSize = spec.size, spacing = spec.spacing;
  // Fix round 2 (title against the card's height). The title's glyph box (getBoundingClientRect of an SVG
  // <text> spans the font's ascent + descent, so descenders count) must lie inside the root's border box.
  const problems = [];
  const root = document.getElementById('host');
  const svg = root.querySelector('svg.zone-gauge-svg') || root.querySelector('svg');
  const t = root.querySelector('.zone-gauge-title');
  const rb = root.getBoundingClientRect();
  const tol = 0.5;
  const inst = ZG.instances.host;
  const tips = (inst && inst.visual && inst.visual.currentTooltipItems) || [];
  const drawn = !!t && getComputedStyle(t).display !== 'none' && t.getClientRects().length > 0 && (t.textContent || '').trim() !== '';
  const info = { drawn, size: drawn ? parseFloat(getComputedStyle(t).fontSize) : null, shown: drawn ? t.textContent : null };
  if (drawn) {
    const b = ZG_INK_BOX(t);
    const out = [];
    if (b.left < rb.left - tol) out.push(`left ${(rb.left - b.left).toFixed(1)}`);
    if (b.right > rb.right + tol) out.push(`right ${(b.right - rb.right).toFixed(1)}`);
    if (b.top < rb.top - tol) out.push(`top ${(rb.top - b.top).toFixed(1)}`);
    if (b.bottom > rb.bottom + tol) out.push(`bottom ${(b.bottom - rb.bottom).toFixed(1)}`);
    if (out.length) problems.push(`T1 title ink leaves the card by ${out.join(', ')} px`);
    info.bottom = +(b.bottom - rb.top).toFixed(2);
    if (t.getAttribute('aria-label') !== full) problems.push(`T2 drawn title aria-label "${(t.getAttribute('aria-label') || '').slice(0, 24)}" is not the full title`);
    if (t.getAttribute('data-full-text') !== full) problems.push('T2 drawn title data-full-text is not the full title');
    // (a width-shortened title keeps exactly what main gives it: the full text as the element's aria-label and
    // data-full-text. Adding a tooltip item there would change renders whose title fitted on main.)
    // T6: shortened only as far as the width needs: one more character before the ellipsis would not fit
    const shown = t.textContent;
    if (shown !== full && /(\.\.\.|…)$/.test(shown)) {
      const keep = shown.replace(/(\.\.\.|…)$/, '').length;
      const probe = t.cloneNode(false);
      probe.textContent = full.slice(0, keep + 1) + '...';
      t.parentNode.appendChild(probe);
      const len = probe.getComputedTextLength();
      probe.remove();
      if (keep < full.length && len <= Math.max(1, rb.width - 16) + 0.01)
        problems.push(`T6 title shortened to ${keep} characters although ${keep + 1} fit (${len.toFixed(1)} <= ${rb.width - 16})`);
    }
    if (info.size < setSize - 0.01 && info.size < 8 - 0.01) problems.push(`T4 resized title drawn at ${info.size} px, below the 8 px floor`);
  } else {
    // a dropped title keeps the full text in the tooltip and the visual's accessible name
    if (!tips.some(i => i.value === full)) problems.push('T3 dropped title missing from the tooltip items');
    if (!(svg.getAttribute('aria-label') || '').includes(full)) problems.push('T3 dropped title missing from the visual aria-label');
  }
  // T4: a title resized or left out for height leaves the gauge real room inside the card
  const resized = !drawn || info.size < setSize - 0.01;
  const g = root.querySelector('.alt-instrument-group');
  const gb = g ? g.getBoundingClientRect() : null;
  info.gauge = gb ? +gb.height.toFixed(2) : null;
  if (resized && (!gb || gb.height < GAUGE_MIN_PX)) problems.push(`T4 title resized/dropped but the gauge is only ${gb ? gb.height.toFixed(1) : 'absent'} px tall`);
  // T5: absent only when no size >= 8 px can be drawn leaving the gauge its 32 px under the set Space Below Title
  if (!drawn && rb.height - spacing - 4 - 32 >= 8) problems.push(`T5 title left out although an 8 px title leaves the gauge 32 px (tile ${rb.height} px, spacing ${spacing})`);
  return { problems, info };
}""".replace('GAUGE_MIN_PX', '8')  # measured: a default 14 px title on the 60 px tile leaves the segmented meter 9.07 px

PLANTS = {
    # name: (case name, page mode, JS run after render, the problem prefix that must catch it)
    'forced-20px-overflow': ('pressureDial__335x211__title-off__light__realistic', 'standards',
                             "() => { const r = document.getElementById('host'); const d = document.createElement('div');"
                             " d.style.cssText = 'display:block;width:10px;height:20px'; r.appendChild(d); }", 'S1 '),
    'forced-20px-overflow-quirks': ('speedometer__800x450__title-on__light__long-name', 'quirks',
                                    "() => { const s = document.querySelector('.zone-gauge-svg');"
                                    " s.style.height = (s.getBoundingClientRect().height + 20) + 'px'; }", 'S1 '),
    'forced-clipped-label': ('pressureDial__480x270__title-on__light__long-name', 'standards',
                             "() => { const t = document.querySelector('.zone-gauge-title');"
                             " t.textContent = t.getAttribute('data-full-text'); t.style.fontSize = '60px'; }", 'S2 text'),
    'forced-clipped-caption': ('thermometer__335x211__title-off__light__realistic', 'quirks',
                               "() => { const t = Array.from(document.querySelectorAll('.alt-instrument-group text')).pop();"
                               " t.setAttribute('x', '600'); }", 'S2 text'),
    'shortened-no-ellipsis': ('pressureDial__211x154__title-on__light__long-name', 'standards',
                              "() => { const t = document.querySelector('.zone-gauge-title'); t.textContent = t.textContent.replace(/(\\.\\.\\.|\\u2026)$/, '');"
                              " if (t.textContent === t.getAttribute('data-full-text')) t.textContent = t.textContent.slice(0, 6); }", 'S3 '),
    # round 4: a display-units text that does not equal its full text is still caught (wrong magnitude)
    'unit-form-wrong-magnitude': ('pressureDial__211x154__title-on__light__huge', 'quirks',
                                  "() => { const t = Array.from(document.querySelectorAll('.alt-instrument-group text'))"
                                  ".find(e => e.getAttribute('data-full-text')); t.textContent = '987.7M'; }", 'S3 '),
    # fix round 2: a title whose glyph box starts 20 px below the tile must be caught by the title rule
    'title-forced-20px-below': ('title14__pressureDial__300x200__long', 'standards',
                                "() => { const t = document.querySelector('.zone-gauge-title');"
                                " const h = document.getElementById('host').getBoundingClientRect().height;"
                                " const top = t.getBoundingClientRect().top - document.getElementById('host').getBoundingClientRect().top;"
                                " t.setAttribute('y', parseFloat(t.getAttribute('y')) + (h - top) + 20); }", 'T1 '),
}


def all_cases():
    return {c['name']: c for c in harness.cases() + harness.title_cases()}


def check(page, case):
    r = page.evaluate(CHECK_JS)
    if 'title' in case:
        t = page.evaluate(TITLE_JS, {'title': case['title'], 'size': case['title_size'], 'spacing': case['title_spacing']})
        r['problems'] += t['problems']
        r['info']['title'] = t['info']
    return r


def run_batch(batch):
    items, kind = batch
    bundle = harness.bundle_for(kind)
    by_name = all_cases()
    results = []
    with sync_playwright() as runner:
        browser = harness.launch(runner, real_scrollbars=True)
        for (mode, name, fonts40) in items:
            case = by_name[name]
            try:
                context, page, errors, receipts = harness.open_case(browser, bundle, mode, case, fonts40)
                r = check(page, case)
                if receipts['failed']:
                    r['problems'].append(f'S4 renderingFailed {receipts["failed"][:1]}')
                if errors:
                    r['problems'].append(f'S4 page errors {errors[:2]}')
                context.close()
            except Exception as error:  # a crash is a failure, never a pass
                r = {'problems': [f'HARNESS {str(error).splitlines()[0][:200]}'], 'info': {}}
            results.append({'case': f'{mode}/{"font40" if fonts40 else "default"}/{name}', **r})
        browser.close()
    return results


def run_plants(kind):
    bundle = harness.bundle_for(kind)
    by_name = all_cases()
    caught, lines = 0, []
    with sync_playwright() as runner:
        browser = harness.launch(runner, real_scrollbars=True)
        for pname, (cname, mode, js, code) in PLANTS.items():
            context, page, errors, _ = harness.open_case(browser, bundle, mode, by_name[cname])
            before = check(page, by_name[cname])['problems']
            page.evaluate(js)
            after = check(page, by_name[cname])['problems']
            new = [p for p in after if p not in before]
            hit = any(p.startswith(code) for p in new)
            caught += hit
            lines.append(f'PLANT {pname}: {"CAUGHT" if hit else "MISSED"} by "{code}" ({len(before)} problems before, {len(new)} new; {new[:1]})')
            context.close()
        browser.close()
    return caught, len(PLANTS), lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bundle', default='head', choices=('head', 'main', 'dist'))
    ap.add_argument('--plant', action='store_true')
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--cases', default='', help='comma-separated substrings of "<mode>/<font>/<case>"; keep only matches')
    ap.add_argument('--out', default='')
    ap.add_argument('--titles', action='store_true',
                    help='fix round 2 title matrix (5 title sizes x 6 tiles x 6 styles x short/long x both pages) instead of the main matrix')
    ap.add_argument('--build', action='store_true', help='rebuild the head bundle into $ZG_OUT first (node tests/build.cjs)')
    args = ap.parse_args()
    if args.build:
        harness.build_head()
    args.jobs = max(1, min(2, args.jobs))  # at most 2 headless Chromium at a time
    t0 = time.perf_counter()
    if args.plant:
        caught, total, lines = run_plants(args.bundle)
        print('\n'.join(lines))
        print(f'SCROLLBAR PLANTS ({args.bundle}): {caught}/{total} caught')
        sys.exit(0 if caught == total else 1)
    harness.bundle_for(args.bundle)  # build main once, before the workers race for it
    if args.titles:  # title sizes are set per case; the font40 overlay would overwrite them
        items = [(mode, c['name'], False) for mode in harness.PAGES for c in harness.title_cases()]
    else:
        items = [(mode, c['name'], f40) for mode in harness.PAGES for f40 in (False, True) for c in harness.cases()]
    if args.cases:
        keys = [k for k in args.cases.split(',') if k]
        items = [i for i in items if any(k in f'{i[0]}/{"font40" if i[2] else "default"}/{i[1]}' for k in keys)]
        if not items:
            sys.exit(f'--cases {args.cases!r} matched no case (a dead filter is a harness error)')
    batches = [(items[i::args.jobs], args.bundle) for i in range(args.jobs)]
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        results = [r for part in pool.map(run_batch, batches) for r in part]
    results.sort(key=lambda r: r['case'])
    bad = [r for r in results if r['problems']]
    out = Path(args.out) if args.out else harness.OUT_ROOT / f'scrollbars{"-titles" if args.titles else ""}-{args.bundle}.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=1))
    kinds, by_page = {}, {}
    for r in bad:
        for p in r['problems']:
            k = p.split(' ')[0]
            kinds[k] = kinds.get(k, 0) + 1
        pg = '/'.join(r['case'].split('/')[:2])
        by_page[pg] = by_page.get(pg, 0) + 1
    totals = {}
    for r in results:
        pg = '/'.join(r['case'].split('/')[:2])
        totals[pg] = totals.get(pg, 0) + 1
    harness_errors = sum(1 for r in bad if any(p.startswith('HARNESS') for p in r['problems']))
    if args.titles:
        tinfo = [r['info'].get('title', {}) for r in results]
        print(f'TITLES ({args.bundle}): {sum(1 for t in tinfo if t.get("drawn"))} drawn, '
              f'{sum(1 for t in tinfo if t and not t.get("drawn"))} dropped of {len(results)}')
    print(f'SCROLLBARS{" TITLES" if args.titles else ""} ({args.bundle}): {len(results)} renders, {len(bad)} failing, {harness_errors} harness errors; '
          f'problems by rule {kinds}; failing by page/font {by_page} of {totals}; {time.perf_counter() - t0:.0f} s')
    for r in bad[:25]:
        print('FAIL', r['case'], r['problems'][:3])
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
