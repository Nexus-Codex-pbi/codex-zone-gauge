#!/usr/bin/env python3
"""Legacy parity for Zone Gauge (real-scrollbar fix round 1).

Renders every case in tests/harness.cases() with three bundles -- head ($ZG_OUT/bundle), main (git archive) and
the newest production-GUID package in dist/ -- in two page setups, and compares the normalised DOM + PNG:

  quirks     no doctype, scrollbars HIDDEN (the old harness page): head must equal main everywhere, except the
             cases tests/registered_deltas.json names for mode "quirks" (expected: none).
  standards  <!DOCTYPE html>, REAL scrollbars (Power BI Desktop): head may differ from main only in registered
             cases, and a registered standards case must be exactly "the scrollbar removed": head's standards
             render must be identical (DOM and PNG) to main's quirks render of the same case, which has no
             scrollbar. Any other change in a registered case fails as UNEXPLAINED.
             A group with "kind": "markup-only" registers cases whose pixels must equal main's while the DOM
             differs (shared accent cap); a pixel change in such a case fails as UNEXPLAINED in either setup.

  main vs dist  must be identical in both setups (proves main renders like the shipped package); any difference
                is printed by name.

  python3 tests/legacy_parity.py [--jobs 2] [--build]
  python3 tests/legacy_parity.py --titles [--jobs 2] [--build]
      fix round 2 title matrix (tests/harness.title_cases(), 360 cases), quirks page, scrollbars hidden, head vs
      main. A case may differ only when registered in a "matrix": "titles" group AND main's title glyph box was
      measured outside the card in that very render (scrollbars.TITLE_JS rule T1); a registered case whose title
      fitted on main fails as FITTED-ON-MAIN, a registered case that no longer differs as STALE.
Prints "PARITY <setup> <a> vs <b>: N/M identical; R registered; U unregistered; S stale; X unexplained; F findings"
and exits 1 on any unregistered or unexplained difference, a stale registration (a registered case that no longer
differs), a render finding, or a main-vs-dist difference.
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness  # noqa: E402

HERE = Path(__file__).resolve().parent
SETUPS = {'quirks': ('quirks', False), 'standards': ('standards', True)}  # setup -> (page, real scrollbars)


def render_batch(batch):
    items = batch
    by_name = {c['name']: c for c in harness.cases()}
    bundles = {k: harness.bundle_for(k) for k in ('head', 'main', 'dist')}
    out = []
    with sync_playwright() as runner:
        for setup in SETUPS:  # one browser at a time per worker
            mode, real = SETUPS[setup]
            browser = harness.launch(runner, real_scrollbars=real)
            for (s, kind, name) in items:
                if s != setup:
                    continue
                try:
                    context, page, errors, receipts = harness.open_case(browser, bundles[kind], mode, by_name[name])
                    dom = page.evaluate('zgSerialize()')
                    png = page.screenshot()
                    context.close()
                    rec = {'dom': harness.sha(dom.encode()), 'png': harness.sha(png),
                           'finding': (f'pageerror {errors[:1]}' if errors else f'renderingFailed {receipts["failed"][:1]}' if receipts['failed'] else None)}
                except Exception as error:
                    rec = {'dom': None, 'png': None, 'finding': f'HARNESS {str(error).splitlines()[0][:200]}'}
                out.append(((setup, kind, name), rec))
            browser.close()
    return out


def title_batch(items):
    import scrollbars
    by_name = {c['name']: c for c in harness.title_cases()}
    bundles = {k: harness.bundle_for(k) for k in ('head', 'main')}
    out = []
    with sync_playwright() as runner:
        browser = harness.launch(runner, real_scrollbars=False)
        for (kind, name) in items:
            case = by_name[name]
            try:
                context, page, errors, receipts = harness.open_case(browser, bundles[kind], 'quirks', case)
                t = page.evaluate(scrollbars.TITLE_JS, {'title': case['title'], 'size': case['title_size'], 'spacing': case['title_spacing']})
                dom = page.evaluate('zgSerialize()')
                png = page.screenshot()
                context.close()
                rec = {'dom': harness.sha(dom.encode()), 'png': harness.sha(png),
                       'outside': any(p.startswith('T1') for p in t['problems']), 'bottom': t['info'].get('bottom'),
                       'finding': (f'pageerror {errors[:1]}' if errors else f'renderingFailed {receipts["failed"][:1]}' if receipts['failed'] else None)}
            except Exception as error:
                rec = {'dom': None, 'png': None, 'outside': None, 'finding': f'HARNESS {str(error).splitlines()[0][:200]}'}
            out.append(((kind, name), rec))
        browser.close()
    return out


def main_titles(jobs):
    for kind in ('head', 'main'):
        harness.bundle_for(kind)
    reg = json.loads((HERE / 'registered_deltas.json').read_text())
    registered = {}
    for entry in reg['groups']:
        if entry.get('matrix') == 'titles':
            for name in entry['cases']:
                registered[name] = entry['name']
    cases = [c['name'] for c in harness.title_cases()]
    unknown = [n for n in registered if n not in cases]
    items = [(k, n) for k in ('head', 'main') for n in cases]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        res = dict(r for part in pool.map(title_batch, [items[i::jobs] for i in range(jobs)]) for r in part)
    same, diff, findings = 0, [], []
    for n in cases:
        h, m = res[('head', n)], res[('main', n)]
        for r, k in ((h, 'head'), (m, 'main')):
            if r['finding']:
                findings.append(f'{k} {n}: {r["finding"]}')
        if h['dom'] == m['dom'] and h['png'] == m['png']:
            same += 1
        else:
            diff.append(n)
    unregistered = [n for n in diff if n not in registered]
    stale = [n for n in registered if n in cases and n not in diff]
    fitted = [n for n in registered if n in cases and res[('main', n)]['outside'] is not True]
    outside_main = [n for n in cases if res[('main', n)]['outside']]
    by_group = {}
    for n in diff:
        if n in registered:
            by_group[registered[n]] = by_group.get(registered[n], 0) + 1
    print(f'PARITY titles quirks head vs main: {same}/{len(cases)} identical; {len(diff) - len(unregistered)} registered; '
          f'{len(unregistered)} unregistered; {len(stale)} stale; {len(fitted)} fitted-on-main; {len(unknown)} unknown; '
          f'{len(findings)} findings; main title outside the card in {len(outside_main)}; registered by group {by_group}')
    for n in unregistered[:40]:
        print(f'  DIFFERS {n} (main title outside card: {res[("main", n)]["outside"]}, bottom {res[("main", n)]["bottom"]})')
    for n in stale[:20]:
        print(f'  STALE {n}')
    for n in fitted[:20]:
        print(f'  FITTED-ON-MAIN {n}: registered, but main drew its title inside the card')
    for n in unknown[:5]:
        print(f'  UNKNOWN {n}')
    for f in findings[:5]:
        print('  FINDING', f)
    return 1 if (unregistered or stale or fitted or unknown or findings) else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--titles', action='store_true')
    ap.add_argument('--build', action='store_true', help='rebuild the head bundle into $ZG_OUT first (node tests/build.cjs)')
    args = ap.parse_args()
    jobs = max(1, min(2, args.jobs))  # at most 2 headless Chromium at a time (one per worker)
    if args.build:
        harness.build_head()
    if args.titles:
        sys.exit(main_titles(jobs))
    for kind in ('head', 'main', 'dist'):
        harness.bundle_for(kind)
    reg = json.loads((HERE / 'registered_deltas.json').read_text())
    registered = {s: {} for s in SETUPS}
    markup_only = set()  # cases whose registered delta is "same pixels as main, accent markup differs"
    for entry in reg['groups']:
        if entry.get('matrix', 'cases') != 'cases':
            continue
        if entry.get('kind') == 'markup-only':
            markup_only.update(entry['cases'])
        for setup in entry['setups']:
            for name in entry['cases']:
                registered[setup].setdefault(name, entry['reason'])
    cases = [c['name'] for c in harness.cases()]
    unknown = [n for s in registered for n in registered[s] if n not in cases]
    items = [(s, k, n) for s in SETUPS for k in ('head', 'main', 'dist') for n in cases]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        res = dict(r for part in pool.map(render_batch, [items[i::jobs] for i in range(jobs)]) for r in part)
    status = 0
    if unknown:
        print(f'PARITY registered_deltas.json names {len(unknown)} cases that do not exist: {unknown[:5]}')
        status = 1
    for setup in SETUPS:
        for a, b in (('dist', 'main'), ('head', 'main')):
            same, diff, findings, unexplained = 0, [], [], []
            for n in cases:
                ra, rb = res[(setup, a, n)], res[(setup, b, n)]
                for r, k in ((ra, a), (rb, b)):
                    if r['finding']:
                        findings.append(f'{k} {n}: {r["finding"]}')
                if ra['dom'] == rb['dom'] and ra['png'] == rb['png']:
                    same += 1
                else:
                    diff.append((n, '+'.join(x for x in ('dom', 'png') if ra[x] != rb[x])))
            allowed = registered[setup] if a == 'head' else {}
            unregistered = [(n, w) for n, w in diff if n not in allowed]
            stale = [n for n in allowed if n not in dict(diff)]
            if a == 'head' and setup == 'standards':
                for n, w in diff:
                    if n in allowed:
                        ref = res[('quirks', 'main', n)]
                        hd = res[('standards', 'head', n)]
                        if not ((n in markup_only or hd['dom'] == ref['dom']) and hd['png'] == ref['png']):
                            unexplained.append(n)
            if a == 'head' and setup == 'quirks':
                # a markup-only delta must leave main's pixels untouched
                unexplained += [n for n, w in diff if n in allowed and n in markup_only and w != 'dom']
            print(f'PARITY {setup} {a} vs {b}: {same}/{len(cases)} identical; {len(diff) - len(unregistered)} registered; '
                  f'{len(unregistered)} unregistered; {len(stale)} stale; {len(unexplained)} unexplained; {len(findings)} findings')
            for n, w in unregistered[:40]:
                print(f'  DIFFERS {n} ({w})')
            for n in stale[:20]:
                print(f'  STALE {n}')
            for n in unexplained[:20]:
                print(f'  UNEXPLAINED {n}: head standards != main quirks (more changed than the scrollbar)')
            for f in findings[:5]:
                print('  FINDING', f)
            if unregistered or stale or unexplained or findings:
                status = 1
    sys.exit(status)


if __name__ == '__main__':
    main()
