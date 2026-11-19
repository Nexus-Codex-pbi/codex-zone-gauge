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
      an ellipsis ("..." or U+2026). Ellipsis inside a word is accepted (owner's rule).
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
    const b = t.getBoundingClientRect();
    if (b.width <= 0 || b.height <= 0) continue;
    texts++;
    const out = [];
    if (b.left < rb.left - tol) out.push(`left ${(rb.left - b.left).toFixed(1)}`);
    if (b.right > rb.right + tol) out.push(`right ${(b.right - rb.right).toFixed(1)}`);
    if (b.top < rb.top - tol) out.push(`top ${(rb.top - b.top).toFixed(1)}`);
    if (b.bottom > rb.bottom + tol) out.push(`bottom ${(b.bottom - rb.bottom).toFixed(1)}`);
    if (out.length) problems.push(`S2 text "${shown.slice(0, 24)}" (${label(t)}) crosses the card by ${out.join(', ')} px`);
    const full = t.getAttribute('data-full-text');
    if (full !== null && full.trim() !== shown && !/(\.\.\.|…)$/.test(shown))
      problems.push(`S3 text "${shown.slice(0, 24)}" shortened from "${full.slice(0, 24)}" without an ellipsis`);
  }
  return { problems, info: { texts, scrollbarW: window.innerWidth - document.documentElement.clientWidth } };
}"""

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
}


def run_batch(batch):
    items, kind = batch
    bundle = harness.bundle_for(kind)
    by_name = {c['name']: c for c in harness.cases()}
    results = []
    with sync_playwright() as runner:
        browser = harness.launch(runner, real_scrollbars=True)
        for (mode, name, fonts40) in items:
            case = by_name[name]
            try:
                context, page, errors, receipts = harness.open_case(browser, bundle, mode, case, fonts40)
                r = page.evaluate(CHECK_JS)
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
    by_name = {c['name']: c for c in harness.cases()}
    caught, lines = 0, []
    with sync_playwright() as runner:
        browser = harness.launch(runner, real_scrollbars=True)
        for pname, (cname, mode, js, code) in PLANTS.items():
            context, page, errors, _ = harness.open_case(browser, bundle, mode, by_name[cname])
            before = page.evaluate(CHECK_JS)['problems']
            page.evaluate(js)
            after = page.evaluate(CHECK_JS)['problems']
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
    args = ap.parse_args()
    args.jobs = max(1, min(2, args.jobs))  # at most 2 headless Chromium at a time
    t0 = time.perf_counter()
    if args.plant:
        caught, total, lines = run_plants(args.bundle)
        print('\n'.join(lines))
        print(f'SCROLLBAR PLANTS ({args.bundle}): {caught}/{total} caught')
        sys.exit(0 if caught == total else 1)
    harness.bundle_for(args.bundle)  # build main once, before the workers race for it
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
    out = Path(args.out) if args.out else harness.OUT_ROOT / f'scrollbars-{args.bundle}.json'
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
    print(f'SCROLLBARS ({args.bundle}): {len(results)} renders, {len(bad)} failing, {harness_errors} harness errors; '
          f'problems by rule {kinds}; failing by page/font {by_page} of {totals}; {time.perf_counter() - t0:.0f} s')
    for r in bad[:25]:
        print('FAIL', r['case'], r['problems'][:3])
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
