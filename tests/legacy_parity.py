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
             differs (shared accent cap); a pixel change in such a case fails as UNEXPLAINED in either setup, and so
             does any DOM change other than the inline max-width / max-height on the two accent elements
             (fix round 3: the whole DOM used to be waived, so an accessible-name change passed).

             A group with "kind": "registered-change" (tail round) registers a certified bug fixed on purpose: in
             quirks head may differ from main; with "mask": "label-font-size" only the font sizes of the gauge's
             labels may differ (DOM equal to main's after masking them, else UNEXPLAINED); in standards head must
             equal head's OWN quirks render (DOM and PNG), i.e. the scrollbar fix and nothing more on top of it.
             In the --titles matrix such a group lets a case differ without main's title ink leaving the card; with
             "mask": "label-font-size" only while the DOM outside the title, the gauge transform and the label font
             sizes equals main's (UNEXPLAINED otherwise); without a mask (a named change, e.g. labels thinned) freely.

  main vs dist  must be identical in both setups (proves main renders like the shipped package); any difference
                is printed by name.

  python3 tests/legacy_parity.py [--jobs 2] [--build]
  python3 tests/legacy_parity.py --titles [--jobs 2] [--build]
      fix round 2 title matrix (tests/harness.title_cases()), quirks page, scrollbars hidden, head vs main. A case
      may differ only when registered in a "matrix": "titles" group AND main's title INK was measured outside the
      card in that very render (screenshot difference with only the title hidden; fix round 3) AND the DOM outside
      the title, the gauge fit transform and a left-out title's accessible-name item equals main's. A registered
      case whose ink fitted on main fails as FITTED-ON-MAIN, one that no longer differs as STALE, one where more
      changed as UNEXPLAINED.
  python3 tests/legacy_parity.py --plant
      planted controls for the rules above (aria-label in ZS1, ZT1 and ZT5, a registration whose ink fitted on main).
      With "mask": "label-order" (round 6, ZT5) a titles registered-change may differ only in where the scale labels
      sit in the draw order: the DOM after the title mask with the label elements taken out, sorted and put back
      must equal main's.
Prints "PARITY <setup> <a> vs <b>: N/M identical; R registered; U unregistered; S stale; X unexplained; F findings"
and exits 1 on any unregistered or unexplained difference, a stale registration (a registered case that no longer
differs), a render finding, or a main-vs-dist difference.
"""
import argparse
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness  # noqa: E402

HERE = Path(__file__).resolve().parent
SETUPS = {'quirks': ('quirks', False), 'standards': ('standards', True)}  # setup -> (page, real scrollbars)
# desk13 (coordinator ruling on desk10b): the ZS1 plant's pixel case is retired. Its old case, the 60x40 too-small
# state, now draws "Enlarge…" (registered change ZS2), so its pixels can no longer equal main's and the unplanted
# control was flagged. The aria-label check moved to a state case registered in no quirks group (head equals main),
# judged by the markup-only rule (pixels equal main's AND the DOM equals main's after the accent mask).
ZS1_PLANT_CASE = 'state-empty__90x60__light'
# round 6 (coordinator ruling 3): a ZT1-only, non-dial case; the Pressure Dial ZT1 cases also carry ZT5's label change
ZT1_PLANT_CASE = 'title72__progressRing__90x60__long'
# round 6: a ZT5 (labels over the needle, "mask": "label-order") case, also ZT3 (one label size)
ZT5_PLANT_CASE = 'title144__pressureDial__110x420__long'
FITTED_PLANT_CASE = 'title72__speedometer__120x80__long'  # review 2: main's ellipsis ink at x=12-63, y=65-75
# planted control (fix round 3): an accessible-name change the pixels cannot show
ARIA_PLANT_JS = "() => document.querySelector('svg.zone-gauge-svg').setAttribute('aria-label', 'Incorrect status')"


def accent_mask(dom):
    """Markup-only exception (fix round 3): remove ONLY the inline max-width / max-height the shared accent cap
    writes on the two corner-accent elements; everything else in the DOM must still equal main's."""
    out = []
    for line in dom.split('\n'):
        if 'codex-card-signature' in line:
            line = re.sub(r'\s*max-(?:width|height):\s*[^;"]*;', '', line).replace(' style=""', '')
        out.append(line)
    return '\n'.join(out)


def font_mask(dom):
    """registered-change "mask": "label-font-size": inside the instrument group only, every inline font-size"""
    out, inst = [], None
    for line in dom.split('\n'):
        depth = len(line) - len(line.lstrip(' '))
        if inst is not None and depth <= inst:
            inst = None
        if inst is not None:
            line = re.sub(r'font-size: [\d.]+px;', 'font-size: <fit>;', line)
        if 'class="alt-instrument-group"' in line:
            inst = depth
        out.append(line)
    return '\n'.join(out)


def title_mask(dom, title):
    """Registered title case (fix round 3): remove what the title fix may change -- the title element and its
    text, the gauge's fit transform (and the label font sizes fitted at that scale), and the "Title: ..." item a
    left-out title adds to the accessible name.
    Everything else must still equal main's."""
    out, skip, inst = [], None, None
    for line in dom.split('\n'):
        depth = len(line) - len(line.lstrip(' '))
        if inst is not None and depth <= inst:
            inst = None
        if inst is not None:
            # inside the instrument: a fitted label's font-size follows the gauge scale (fitText measures getBBox,
            # whose width moves with glyph hinting at the rendered size); its text and every other attribute stay
            line = re.sub(r'font-size: [\d.]+px;', 'font-size: <fit>;', line)
        if 'class="alt-instrument-group"' in line:
            inst = depth
        if skip is not None:
            if depth > skip and line.strip():
                continue
            skip = None
        if 'class="zone-gauge-title"' in line:
            skip = depth
            continue
        line = re.sub(r'transform="translate\([^)]*\) scale\([^)]*\)"', 'transform="<gauge fit>"', line)
        line = line.replace(f'aria-label="Title: {title}. ', 'aria-label="')
        out.append(line)
    return '\n'.join(out)


def order_mask(dom):
    """registered-change "mask": "label-order" (round 6, ZT5), applied on top of title_mask: inside the instrument
    group, the scale-label elements (text with dominant-baseline="central", with their text nodes) are taken out
    and put back, sorted, right after the group's opening line. Only where the labels sit in the draw order
    (and their order among themselves) is masked; every attribute and text of every element, and the order of
    everything else, must still equal main's."""
    out, labels, inst, block, at = [], [], None, None, None
    for line in dom.split('\n'):
        depth = len(line) - len(line.lstrip(' '))
        if block is not None:
            if depth > block[0] and line.strip():
                block[1].append(line)
                continue
            labels.append('\n'.join(block[1]))
            block = None
        if inst is not None and depth <= inst:
            inst = None
        if inst is not None and '<text dominant-baseline="central"' in line:
            block = (depth, [line])
            continue
        if 'class="alt-instrument-group"' in line:
            inst = depth
            out.append(line)
            at = len(out)
            continue
        out.append(line)
    if block is not None:
        labels.append('\n'.join(block[1]))
    if at is None:
        return '\n'.join(out)
    return '\n'.join(out[:at] + sorted(labels) + out[at:])


def needle_mask(dom):
    """registered-change "mask": "label-order-needle-length" (Desktop findings round 3, ZT6), applied on top of
    order_mask: the needle -- the first polygon inside the instrument group -- may change its points (its length)
    and nothing else. Every other attribute of the needle (its transform, i.e. the value it points at, its fill)
    and every other element must still equal main's."""
    out, inst, done = [], None, False
    for line in dom.split('\n'):
        depth = len(line) - len(line.lstrip(' '))
        if inst is not None and depth <= inst:
            inst = None
        if inst is not None and not done and line.lstrip().startswith('<polygon '):
            line = re.sub(r' points="[^"]*"', ' points="<needle length>"', line, count=1)
            done = True
        if 'class="alt-instrument-group"' in line:
            inst = depth
        out.append(line)
    return '\n'.join(out)


INK_PAD = 200


def ink_outside(page, w, h):
    """Main's painted title ink: the render with the title shown minus the same render with only the title hidden,
    on a viewport INK_PAD px larger than the tile (the SVG overflows visibly). Returns (outside, bbox)."""
    from io import BytesIO
    import numpy
    from PIL import Image
    page.set_viewport_size({'width': w + INK_PAD, 'height': h + INK_PAD})
    shown = numpy.asarray(Image.open(BytesIO(page.screenshot())).convert('RGB')).astype(int)
    page.evaluate("() => { const t = document.querySelector('.zone-gauge-title'); if (t) t.style.display = 'none'; }")
    hidden = numpy.asarray(Image.open(BytesIO(page.screenshot())).convert('RGB')).astype(int)
    diff = (abs(shown - hidden).sum(axis=2) > 0)
    ys, xs = numpy.nonzero(diff)
    if not len(ys):
        return False, None
    bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
    return bool(bbox[2] >= w or bbox[3] >= h), bbox


def render_batch(batch, plant=None):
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
                    if plant and kind == 'head' and name == plant[0]:
                        page.evaluate(plant[1])
                    dom = page.evaluate('zgSerialize()')
                    png = page.screenshot()
                    context.close()
                    rec = {'dom': harness.sha(dom.encode()), 'png': harness.sha(png), 'dom_accent': harness.sha(accent_mask(dom).encode()),
                           'dom_font': harness.sha(font_mask(dom).encode()),
                           'finding': (f'pageerror {errors[:1]}' if errors else f'renderingFailed {receipts["failed"][:1]}' if receipts['failed'] else None)}
                except Exception as error:
                    rec = {'dom': None, 'png': None, 'dom_accent': None, 'dom_font': None, 'finding': f'HARNESS {str(error).splitlines()[0][:200]}'}
                out.append(((setup, kind, name), rec))
            browser.close()
    return out


def title_batch(items, plant=None):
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
                if plant and kind == 'head' and name == plant[0]:
                    page.evaluate(plant[1])
                dom = page.evaluate('zgSerialize()')
                png = page.screenshot()
                ink = ink_outside(page, *case['size']) if kind == 'main' else (None, None)
                context.close()
                rec = {'dom': harness.sha(dom.encode()), 'png': harness.sha(png),
                       'dom_title': harness.sha(title_mask(dom, case['title']).encode()),
                       'dom_order': harness.sha(order_mask(title_mask(dom, case['title'])).encode()),
                       'dom_needle': harness.sha(needle_mask(order_mask(title_mask(dom, case['title']))).encode()),
                       'box_outside': any(p.startswith('T1') for p in t['problems']), 'outside': ink[0], 'ink': ink[1],
                       'bottom': t['info'].get('bottom'),
                       'finding': (f'pageerror {errors[:1]}' if errors else f'renderingFailed {receipts["failed"][:1]}' if receipts['failed'] else None)}
            except Exception as error:
                rec = {'dom': None, 'png': None, 'dom_title': None, 'outside': None, 'ink': None, 'finding': f'HARNESS {str(error).splitlines()[0][:200]}'}
            out.append(((kind, name), rec))
        browser.close()
    return out


def title_verdict(names, res, registered, changed=None):
    """Title-matrix rule. A case may differ from main only when registered, main's title INK left the card in that
    render (screenshot difference, fix round 3; the font box is no longer the measure), and everything outside the
    title, the gauge's fit transform and the left-out title's accessible-name item equals main (UNEXPLAINED)."""
    same, diff, findings = 0, [], []
    for n in names:
        h, m = res[('head', n)], res[('main', n)]
        for r, k in ((h, 'head'), (m, 'main')):
            if r['finding']:
                findings.append(f'{k} {n}: {r["finding"]}')
        if h['dom'] == m['dom'] and h['png'] == m['png']:
            same += 1
        else:
            diff.append(n)
    unregistered = [n for n in diff if n not in registered]
    stale = [n for n in registered if n in names and n not in diff]
    changed = changed or {}
    fitted = [n for n in registered if n in names and n not in changed and res[('main', n)]['outside'] is not True]
    mask_key = {'order': 'dom_order', 'needle': 'dom_needle'}  # 'font' (and no mask) = the title mask alone
    unexplained = [n for n in diff if n in registered and changed.get(n) != 'any'
                   and res[('head', n)][mask_key.get(changed.get(n), 'dom_title')] != res[('main', n)][mask_key.get(changed.get(n), 'dom_title')]]
    return same, diff, unregistered, stale, fitted, unexplained, findings


TITLE_MODES = {'label-font-size': 'font', 'label-order': 'order',  # the title mask covers label font sizes already
               'label-order-needle-length': 'needle'}
MODE_RANK = {'font': 0, 'order': 1, 'needle': 2, 'any': 3}


def title_mode(entry, prior=None):
    """a title-matrix registered-change's mode; a case in several groups takes the loosest (any > order > font)"""
    mode = TITLE_MODES.get(entry.get('mask'), 'any')
    return mode if prior is None or MODE_RANK[mode] >= MODE_RANK[prior] else prior


def titles_changed(reg):
    changed = {}
    for entry in reg['groups']:
        if entry.get('matrix') == 'titles' and entry.get('kind') == 'registered-change':
            for name in entry['cases']:
                changed[name] = title_mode(entry, changed.get(name))
    return changed


def main_titles(jobs, only=''):
    for kind in ('head', 'main'):
        harness.bundle_for(kind)
    reg = json.loads((HERE / 'registered_deltas.json').read_text())
    registered = {}
    changed = {}  # registered-change: may differ without main's title ink outside; 'font' = title mask must hold
    for entry in reg['groups']:
        if entry.get('matrix') == 'titles':
            for name in entry['cases']:
                registered.setdefault(name, entry['name'])
                if entry.get('kind') == 'registered-change':
                    changed[name] = title_mode(entry, changed.get(name))
    cases = [c['name'] for c in harness.title_cases()]
    unknown = [n for n in registered if n not in cases]
    if only:  # mutant runs: a subset; registrations outside it are not judged
        cases = [n for n in cases if any(k in n for k in only.split(',') if k)]
        if not cases:
            sys.exit(f'--cases {only!r} matched no title case (a dead filter is a harness error)')
        registered = {n: g for n, g in registered.items() if n in cases}
    items = [(k, n) for k in ('head', 'main') for n in cases]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        res = dict(r for part in pool.map(title_batch, [items[i::jobs] for i in range(jobs)]) for r in part)
    same, diff, unregistered, stale, fitted, unexplained, findings = title_verdict(cases, res, registered, changed)
    outside_main = [n for n in cases if res[('main', n)]['outside']]
    box_only = [n for n in cases if res[('main', n)].get('box_outside') and not res[('main', n)]['outside']]
    by_group = {}
    for n in diff:
        if n in registered:
            by_group[registered[n]] = by_group.get(registered[n], 0) + 1
    print(f'PARITY titles quirks head vs main: {same}/{len(cases)} identical; {len(diff) - len(unregistered)} registered; '
          f'{len(unregistered)} unregistered; {len(stale)} stale; {len(fitted)} fitted-on-main; {len(unexplained)} unexplained; '
          f'{len(unknown)} unknown; {len(findings)} findings; main title ink outside the card in {len(outside_main)} '
          f'(scrollbars T1 canvas-ink outside but pixel ink inside in {len(box_only)}); registered by group {by_group}')
    for n in unregistered[:40]:
        print(f'  DIFFERS {n} (main title ink outside card: {res[("main", n)]["outside"]}, ink {res[("main", n)]["ink"]})')
    for n in stale[:20]:
        print(f'  STALE {n}')
    for n in fitted[:20]:
        print(f'  FITTED-ON-MAIN {n}: registered, but main painted all its title ink inside the card (ink {res[("main", n)]["ink"]})')
    for n in unexplained[:20]:
        print(f'  UNEXPLAINED {n}: more than the title, the gauge transform and the title accessible-name item changed')
    for n in box_only[:20]:
        print(f'  INK-INSIDE {n}: scrollbars T1 (canvas ink) crossed the card on main, pixel ink {res[("main", n)]["ink"]}')
    for n in unknown[:5]:
        print(f'  UNKNOWN {n}')
    for f in findings[:5]:
        print('  FINDING', f)
    return 1 if (unregistered or stale or fitted or unexplained or unknown or findings) else 0


def run_plants():
    """Planted controls (fix round 3): an aria-label change the pixels cannot show, in a case judged by the markup-only
    ZS1 rule (desk13: an unregistered state case; the 60x40 case is ZS2)
    and in a registered ZT1 title case. Each must be caught as UNEXPLAINED by the very rule the gate applies."""
    reg = json.loads((HERE / 'registered_deltas.json').read_text())
    markup_only = {n for e in reg['groups'] if e.get('kind') == 'markup-only' for n in e['cases']}
    titles_reg = {}
    for e in reg['groups']:
        if e.get('matrix') == 'titles':
            for n in e['cases']:
                titles_reg.setdefault(n, e['name'])
    changed = titles_changed(reg)
    quirks_reg = {n for e in reg['groups'] if 'quirks' in e.get('setups', []) and e.get('matrix') != 'titles' for n in e['cases']}
    assert ZS1_PLANT_CASE not in quirks_reg, 'ZS1 plant: a case registered in no quirks group (head equals main)'
    assert ZT1_PLANT_CASE in titles_reg, 'plant cases must be registered'
    markup_only = markup_only | {ZS1_PLANT_CASE}  # judged by the markup-only rule for the plant
    assert titles_reg[ZT1_PLANT_CASE].startswith('ZT1') and ZT1_PLANT_CASE not in changed, 'ZT1 plant: a ZT1-only case'
    # Desktop findings round 3: the ZT5 cases also carry ZT6 (needle length), so the plant runs under that mask
    assert changed.get(ZT5_PLANT_CASE) in ('order', 'needle'), f'ZT5 plant: a label-order case, got {changed.get(ZT5_PLANT_CASE)}'
    lines, caught = [], 0
    for planted in (False, True):
        plant = (ZS1_PLANT_CASE, ARIA_PLANT_JS) if planted else None
        res = dict(render_batch([(s, k, ZS1_PLANT_CASE) for s in SETUPS for k in ('head', 'main')], plant))
        bad = cases_unexplained(res, [ZS1_PLANT_CASE], {ZS1_PLANT_CASE}, markup_only)
        same_px = all(res[(st, 'head', ZS1_PLANT_CASE)]['png'] == res[('quirks', 'main', ZS1_PLANT_CASE)]['png'] for st in SETUPS)
        lines.append(f'PLANT zs1-aria-label{"" if planted else " (control, unplanted)"}: '
                     f'{"CAUGHT" if bad else "not flagged"} {bad}; head pixels equal main quirks in both setups: {same_px} '
                     f'(the pre-round-3 markup-only rule judged pixels only)')
        if planted == bool(bad):
            caught += 1
        plant = (ZT1_PLANT_CASE, ARIA_PLANT_JS) if planted else None
        res = dict(title_batch([(k, ZT1_PLANT_CASE) for k in ('head', 'main')], plant))
        verdict = title_verdict([ZT1_PLANT_CASE], res, titles_reg, changed)
        bad = verdict[5]
        lines.append(f'PLANT zt1-aria-label{"" if planted else " (control, unplanted)"}: '
                     f'{"CAUGHT" if bad else "not flagged"} {bad}; registered, differs, main ink outside '
                     f'{res[("main", ZT1_PLANT_CASE)]["outside"]} (all the pre-round-3 title rule checked)')
        if planted == bool(bad):
            caught += 1
        # round 6: an aria-label change in a ZT5 Pressure Dial title render (labels over the needle, label-order mask)
        plant = (ZT5_PLANT_CASE, ARIA_PLANT_JS) if planted else None
        res = dict(title_batch([(k, ZT5_PLANT_CASE) for k in ('head', 'main')], plant))
        verdict = title_verdict([ZT5_PLANT_CASE], res, titles_reg, changed)
        bad = verdict[5]
        lines.append(f'PLANT zt5-aria-label{"" if planted else " (control, unplanted)"}: '
                     f'{"CAUGHT" if bad else "not flagged"} {bad}; registered ({changed[ZT5_PLANT_CASE]} mask), differs from main: '
                     f'{ZT5_PLANT_CASE in verdict[1]}, unregistered {verdict[2]}')
        if planted == bool(bad) and not verdict[2]:
            caught += 1
    # a registration whose title ink fitted on main must fail as FITTED-ON-MAIN (review 2: 7 of 80 did); the
    # control is a registered case whose ink really leaves the card
    res = dict(title_batch([(k, n) for k in ('head', 'main') for n in (FITTED_PLANT_CASE, ZT1_PLANT_CASE)]))
    fitted = title_verdict([FITTED_PLANT_CASE, ZT1_PLANT_CASE], res, {FITTED_PLANT_CASE: 'PLANT', ZT1_PLANT_CASE: 'ZT1'})[4]
    ok_plant, ok_control = FITTED_PLANT_CASE in fitted, ZT1_PLANT_CASE not in fitted
    caught += ok_plant + ok_control
    lines.append(f'PLANT fitted-on-main-registered ({FITTED_PLANT_CASE}, main ink {res[("main", FITTED_PLANT_CASE)]["ink"]}): '
                 f'{"CAUGHT" if ok_plant else "MISSED"}')
    lines.append(f'PLANT fitted-on-main control ({ZT1_PLANT_CASE}, main ink {res[("main", ZT1_PLANT_CASE)]["ink"]}): '
                 f'{"not flagged" if ok_control else "FLAGGED"}')
    print('\n'.join(lines))
    print(f'PARITY PLANTS: {caught}/8 as expected (4 plants caught, 4 unplanted controls clean)')
    return 0 if caught == 8 else 1


def cases_unexplained(res, names, allowed, markup_only, changed=None):
    """Registered-case rule for the main matrix, both setups. Standards: head standards must equal main quirks
    (scrollbar removed). Markup-only (ZS1): pixels equal main's AND the DOM equals main's after removing only the
    accent's inline max-width/max-height (fix round 3; the whole DOM used to be waived)."""
    out = []
    for n in names:
        if n not in allowed:
            continue
        ref = res[('quirks', 'main', n)]
        for setup in SETUPS:
            hd = res[(setup, 'head', n)]
            if changed and n in changed:  # registered-change: n -> 'font' (masked) or 'any'
                own = res[('quirks', 'head', n)]
                if setup == 'standards':
                    ok = hd['dom'] == own['dom'] and hd['png'] == own['png']
                else:
                    ok = changed[n] == 'any' or hd['dom_font'] == ref['dom_font']
            elif n in markup_only:
                ok = hd['dom_accent'] == ref['dom'] and hd['png'] == ref['png']
            elif setup == 'standards':
                ok = hd['dom'] == ref['dom'] and hd['png'] == ref['png']
            else:
                continue
            if not ok:
                out.append(f'{setup}:{n}')
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--titles', action='store_true')
    ap.add_argument('--cases', default='', help='--titles only: comma-separated substrings of title case names (mutant runs)')
    ap.add_argument('--plant', action='store_true', help='fix round 3 planted controls: aria-label change in ZS1 and ZT1')
    ap.add_argument('--build', action='store_true', help='rebuild the head bundle into $ZG_OUT first (node tests/build.cjs)')
    args = ap.parse_args()
    jobs = max(1, min(2, args.jobs))  # at most 2 headless Chromium at a time (one per worker)
    if args.build:
        harness.build_head()
    if args.plant:
        for kind in ('head', 'main', 'dist'):
            harness.bundle_for(kind)
        sys.exit(run_plants())
    if args.titles:
        sys.exit(main_titles(jobs, args.cases))
    for kind in ('head', 'main', 'dist'):
        harness.bundle_for(kind)
    reg = json.loads((HERE / 'registered_deltas.json').read_text())
    registered = {s: {} for s in SETUPS}
    markup_only = set()  # cases whose registered delta is "same pixels as main, accent markup differs"
    changed = {}  # registered-change cases: 'font' (label font sizes only) or 'any'
    for entry in reg['groups']:
        if entry.get('matrix', 'cases') != 'cases':
            continue
        if entry.get('kind') == 'markup-only':
            markup_only.update(entry['cases'])
        if entry.get('kind') == 'registered-change':
            for name in entry['cases']:
                mode = 'font' if entry.get('mask') == 'label-font-size' else 'any'
                changed[name] = 'any' if 'any' in (mode, changed.get(name)) else 'font'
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
            if a == 'head':
                unexplained = [u.split(':', 1)[1] for u in cases_unexplained(res, [n for n, w in diff], allowed, markup_only, changed)
                               if u.startswith(setup + ':')]
            print(f'PARITY {setup} {a} vs {b}: {same}/{len(cases)} identical; {len(diff) - len(unregistered)} registered; '
                  f'{len(unregistered)} unregistered; {len(stale)} stale; {len(unexplained)} unexplained; {len(findings)} findings')
            for n, w in unregistered[:40]:
                print(f'  DIFFERS {n} ({w})')
            for n in stale[:20]:
                print(f'  STALE {n}')
            for n in unexplained[:20]:
                print(f'  UNEXPLAINED {n}: more changed than the registered delta (scrollbar removed / accent cap markup only)')
            for f in findings[:5]:
                print('  FINDING', f)
            if unregistered or stale or unexplained or findings:
                status = 1
    sys.exit(status)


if __name__ == '__main__':
    main()
