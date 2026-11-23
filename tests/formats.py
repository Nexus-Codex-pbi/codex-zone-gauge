#!/usr/bin/env python3
"""Number-format matrix for Zone Gauge (fix round 3).

Renders every case below with head ($ZG_OUT/bundle) and main (git archive) on the quirks page, scrollbars hidden,
and compares the normalised DOM + PNG. A case may differ from main ONLY in one of the approved classes:

  quoted-text      the format carries quoted text, which head prints (shared round 1)
  quoted-percent   a quoted/escaped-free literal percent `0.0"%"` prints as text and scales nothing
  huge-percent     a finite reading whose percentage overflowed binary64 (main printed "∞%" / "Infinity%")
  zero-section     a text-only zero section (`0.0;(0.0);"Nil"` at 0) prints its text
  readout-min-size (readout round, coordinator ruling) main drew the readout under 8 px; head draws it at >= 8 px
                   (display units Auto compact text, else shortened with an ellipsis at 8 px), full text in
                   data-full-text, Value / aria-label / tooltip equal to main's
  huge-exponent    (ruling 1, round 4) no model format: a value from 1e15 up prints exponent notation at Decimal
                   Places ("1.0E+307", "1.00E+307" at 2 places) where main's toFixed printed "1e+307"; approved ONLY
                   when the Value, the readout text (drawn at >= 8 px), the aria-label and every tooltip item carry
                   that text and main's Value is toFixed's exponent text
  ticks-in-model-format  (tail round, owner ruling) the scale labels print through the model format (shared
                   formatter; Auto K/M/B/T from the thousands): approved ONLY when the readout (text and px), the
                   aria-label and every tooltip item equal main's, so nothing but the tick text changed
  readout-compact-larger  (round 6, coordinator ruling 1) main drew the full readout under 8 px; head draws the
                   display-units compact text ("$1.23M") still under 8 px but at least 1 px larger than main's text,
                   full text in data-full-text, Value / aria-label / tooltip equal to main's
  accepted         (round 6, coordinator ruling 2) a case the coordinator accepted as rendered, by name, with the
                   reason in ACCEPTED; its head-rule hits are listed as accepted and do not fail

Any other difference fails as UNAPPROVED -- including escaped literals (`0.0\\%`), which wait on an owner decision
and are listed as such. Head is also checked on its own (rules apply to every case, whatever main did):

  F1  one unit: a readout that prints a percent unscaled (0.25 -> "0.3%") has ticks that are not scaled x100
  F2  Decimal Places touches numeric placeholders only: value 3, `0" B0"`, 2 places -> "3.00 B0";
      `0.0" kPa; ±0.5"`, 2 places -> "3.00 kPa; ±0.5" (a quoted semicolon is not a section break)
  F6a a category caption equal to the unit text the readout prints is shown once
  F6b the readout is drawn at >= 8 px, or shortened with an ellipsis and its full text in the tooltip and aria-label
  F6c no percent tick label reads Infinity% / NaN% (a plain tick that overflows reads "Infinity" on main too: open)
  F6d (round 6, ruling 1's example) $1,234,567.00 under $#,##0.00 on the 160x100 card draws the compact "$1.23M"
  F6e (round 5 fix 4) a zero scale label carries no display unit ("$0", not "$0K"/"$0T")
  F6f (round 5 fix 4) the Pressure Dial draws every shown scale label after the needle (over it)
  An F6b hit whose readout is the compact text drawn at least 1 px larger than main's readout is ruling 1's rule.
  (desk5b, class b) An F6b hit where main ALSO drew its readout under 8 px and head draws the full Value (the number is
  never cut: round-5 ruling) at no smaller a size than main's is the certified size: re-expected, listed, not failed
  (the 1e307 readouts under a model format, 0.2-0.8 px on head and main alike). Where main printed no number at all
  ("\u221e%" for 1e307 under a percent format) head's full Value is the owner rule (every number through the shared
  formatter), so the same re-expect applies.
  A head-rule hit in a case whose render is byte-identical to main is certified behaviour: it is listed as legacy
  (with counts) and does not fail this gate; a hit in a case that differs from main fails. An F6b hit whose readout
  main draws with the same text at the same px (to 0.01) is the certified readout too (tail round): legacy.

  python3 tests/formats.py [--jobs 2] [--build] [--show SUBSTR] [--rule F2]
Prints "FORMATS head vs main: N/M identical; A approved (by class); U unapproved; H head-rule failures; F findings"
and exits 1 on any unapproved difference, head-rule failure, render finding or harness error.
"""
import argparse
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness  # noqa: E402

FORMATS = {
    'plain': '0.00',
    'default': '#,0.0',
    'currency': '$#,##0.00',
    'percent': '0.0%',
    'percent-quoted': '0.0"%"',
    'percent-escaped': '0.0\\%',
    'units-digits': '0" B0"',
    'quoted-unit': '0.0" kg"',
    'long-unit': '0.0" kilogrammes per cubic metre"',
    'sections': '0.0;(0.0);"Nil"',
    'quoted-semicolon': '0.0" kPa; ±0.5"',
    'empty': '',
}
QUOTED = {'units-digits', 'quoted-unit', 'long-unit', 'quoted-semicolon'}
DATA = {
    'fraction': [{'category': 'North', 'value': 0.25, 'target': 0.25, 'minimum': 0, 'maximum': 1}],
    'caption-kg': [{'category': 'kg', 'value': 0.25, 'target': 0.25, 'minimum': 0, 'maximum': 1}],
    'three': [{'category': 'North', 'value': 3, 'target': 3, 'minimum': 0, 'maximum': 10}],
    'zero': [{'category': 'North', 'value': 0, 'target': 0.5, 'minimum': 0, 'maximum': 1}],
    'negative': [{'category': 'North', 'value': -0.25, 'target': 0.25, 'minimum': -1, 'maximum': 1}],
    'huge': [{'category': 'North', 'value': 1e307, 'target': 1e307, 'minimum': 0, 'maximum': 2e307}],
    'million': [{'category': 'North', 'value': 1234567, 'target': 1500000, 'minimum': 0, 'maximum': 2000000}],
}
# (round 6) the million row runs only in the readout cases below, not across the whole matrix
MATRIX_DATA = [k for k in DATA if k != 'million']
READOUT_FORMATS = ('currency', 'default')
READOUT_SIZES = ((160, 100), (400, 250))
# (round 6, coordinator ruling 2) renders accepted as they are: case -> (readout text, px, reason); accepted only
# while head still draws exactly that readout (text, px to 0.01)
ACCEPTED = {
    'fmt-empty__huge__dp2__pressureDial__110x420': ('1.00E+307', 7.94,
        'coordinator ruling 2 (round 6): "1.00E+307" at 7.94 px on the 110x420 card is accepted as is (exponent '
        'text at Decimal Places 2, 0.06 px short of 8 px; no code change)'),
}


def accepted_ok(name, hx):
    """(ruling 2) a named accepted case still drawing the readout it was accepted with"""
    if name not in ACCEPTED or hx is None or not hx.get('readout'):
        return False
    text, px, _ = ACCEPTED[name]
    return hx['readout']['text'] == text and abs(hx['readout']['px'] - px) <= 0.01
# (desk5b, class c) correct renders registered by name, each shot looked at: 1e307 under '0.00' / '0.0;(0.0);"Nil"' prints
# the full ungrouped digits (the format has no thousands comma; main grouped them) and the zero tick of the sections
# format prints its zero section "Nil". Approved only while head's Value is exactly those digits at the case's places.
REGISTERED = {f'fmt-{fk}__huge__{dp}__pressureDial__{size}': (fk, dp)
              for fk in ('plain', 'sections') for dp in ('dpmodel', 'dp2') for size in ('617x335', '110x420')}


def registered_ok(name, hx):
    if name not in REGISTERED or hx is None or not hx.get('value'):
        return False
    fk, dp = REGISTERED[name]
    places = 2 if (dp == 'dp2' or fk == 'plain') else 1
    return hx['value'] == '1' + '0' * 307 + '.' + '0' * places


OTHER_STYLES = ['speedometer', 'tachometer', 'progressRing', 'segmentedMeter', 'thermometer']


def cases():
    out = []
    for fk, fmt in FORMATS.items():
        for dk in MATRIX_DATA:
            for dp in (False, True):
                for (w, h) in ((617, 335), (110, 420)):
                    objects = harness.deep_merge(harness.style_objects('pressureDial'), harness.title_objects(False))
                    if dp:
                        objects = harness.deep_merge(objects, {'valueDisplay': {'decimalPlaces': 2}})
                    out.append(_case(f'fmt-{fk}__{dk}__{"dp2" if dp else "dpmodel"}__pressureDial__{w}x{h}', (w, h), fk, dk, dp, objects))
        for style in OTHER_STYLES:
            objects = harness.deep_merge(harness.style_objects(style), harness.title_objects(False))
            out.append(_case(f'fmt-{fk}__fraction__dpmodel__{style}__335x211', (335, 211), fk, 'fraction', False, objects))
            objects = harness.deep_merge(harness.style_objects(style), harness.title_objects(False))
            out.append(_case(f'fmt-{fk}__caption-kg__dpmodel__{style}__335x211', (335, 211), fk, 'caption-kg', False, objects))
    for fk in READOUT_FORMATS:  # (round 6) ruling 1: the compact readout where it draws >= 1 px larger
        for (w, h) in READOUT_SIZES:
            objects = harness.deep_merge(harness.style_objects('pressureDial'), harness.title_objects(True))
            objects = harness.deep_merge(objects, {'valueArc': {'arcStyle': 'overlay'}, 'valueDisplay': {'showLabel': False, 'matchNeedleColor': True}})
            out.append(_case(f'fmt-{fk}__million__dpmodel__pressureDial__{w}x{h}', (w, h), fk, 'million', False, objects))
    names = [c['name'] for c in out]
    assert len(names) == len(set(names)), 'duplicate format case names'
    return out


def _case(name, size, fk, dk, dp, objects):
    fmt = FORMATS[fk]
    c = {'name': name, 'size': size, 'theme': 'light', 'data': 'realistic', 'objects': objects,
         'extra': {'rows': DATA[dk], 'formats': {r: fmt for r in ('value', 'target', 'comparison', 'minimum', 'maximum')}},
         'fk': fk, 'dk': dk, 'dp': dp}
    return c


def same_readout(hx, mx):
    """head draws the readout exactly as main does: same text, same px (to 0.01)"""
    hr, mr = (hx or {}).get('readout'), (mx or {}).get('readout')
    return hr is not None and mr is not None and hr['text'] == mr['text'] and abs(hr['px'] - mr['px']) <= 0.01


def ticks_only(hx, mx):
    """only the tick text changed: readout (text, px), aria-label and tooltip items equal main's"""
    return (hx is not None and mx is not None and hx['value'] == mx['value'] and same_readout(hx, mx)
            and hx['aria'] == mx['aria'] and hx['tips'] == mx['tips'])


def readout_min_size(hx, mx):
    """(readout round, coordinator ruling) main drew the readout under 8 px; head draws it at >= 8 px, compact or
    shortened, with the full text in data-full-text; the Value, aria-label and every tooltip item equal main's"""
    hr, mr = (hx or {}).get('readout'), (mx or {}).get('readout')
    return (hr is not None and mr is not None and mr['px'] < 8 - 0.01 and hr['px'] >= 8 - 0.01
            and hr['full'] == hx['value'] and hx['value'] == mx['value'] and hx['aria'] == mx['aria'] and hx['tips'] == mx['tips'])


def certified_size(hx, mx):
    """(desk5b, class b) main drew its readout under 8 px too; head draws the full Value, uncut (owner/coordinator
    rule: the number is never cut), at no smaller a size than main's (to 0.01 px)"""
    hr, mr = (hx or {}).get('readout'), (mx or {}).get('readout')
    main_wrong = mr is not None and ('\u221e' in mr['text'] or 'Infinity' in mr['text'])  # main printed no number
    return (hr is not None and mr is not None and (mr['px'] < 8 - 0.01 or main_wrong) and hr['text'] == hx['value']
            and (main_wrong or hr['px'] >= mr['px'] - 0.01))


def compact_larger(hx, mx):
    """(round 6, ruling 1) main's full readout under 8 px; head draws the display-units compact text (a K/M/B/T
    after a digit, full text in data-full-text) at least 1 px larger than main's, still under 8 px"""
    hr, mr = (hx or {}).get('readout'), (mx or {}).get('readout')
    return (hr is not None and mr is not None and mr['px'] < 8 - 0.01 and hr['px'] < 8 - 0.01
            and hr['px'] - mr['px'] >= 1 - 0.01 and re.search(r'\d[KMBT]', hr['text']) is not None
            and hr['full'] == hx['value'] and hx['value'] == mx['value'] and hx['aria'] == mx['aria'] and hx['tips'] == mx['tips'])


def huge_exponent(case, hx, mx, min_px=8):
    """(ruling 1) no model format, value 1e307: head prints "1.0E+307" (Decimal Places 1) / "1.00E+307" (2) in the
    Value, readout (>= 8 px), aria-label and tooltip; main printed toFixed's "1e+307" """
    if case['fk'] != 'empty' or case['dk'] != 'huge' or hx is None or mx is None:
        return False
    want = '1.00E+307' if case['dp'] else '1.0E+307'
    r = hx.get('readout') or {}
    return (hx['value'] == want and mx['value'] == '1e+307' and r.get('text') == want and r.get('px', 0) >= min_px - 0.01
            and f'Value: {want}' in (hx['aria'] or '') and all(i['value'] == want for i in hx['tips'] if i['displayName'] in ('Value', 'Target')))


def approved_class(case, hx=None, mx=None):
    fk, dk = case['fk'], case['dk']
    if huge_exponent(case, hx, mx):
        return 'huge-exponent'
    if fk in QUOTED:
        return 'quoted-text'
    if fk == 'percent-quoted':
        return 'quoted-percent'
    if fk == 'percent' and dk == 'huge':
        return 'huge-percent'
    if fk == 'sections' and dk == 'zero':
        return 'zero-section'
    if fk != 'percent-escaped' and readout_min_size(hx, mx):
        return 'readout-min-size'
    if fk != 'percent-escaped' and compact_larger(hx, mx):
        return 'readout-compact-larger'
    if accepted_ok(case['name'], hx) and huge_exponent(case, hx, mx, min_px=0):
        return 'accepted'
    if registered_ok(case['name'], hx):
        return 'registered-desk5b'
    if fk != 'percent-escaped' and ticks_only(hx, mx):  # escaped literals stay open (owner decision)
        return 'ticks-in-model-format'
    return None


EXTRACT_JS = r"""() => {
  const root = document.getElementById('host');
  const inst = ZG.instances.host;
  const tips = (inst && inst.visual && inst.visual.currentTooltipItems) || [];
  const svg = root.querySelector('svg.zone-gauge-svg') || root.querySelector('svg');
  const g = root.querySelector('.alt-instrument-group');
  const value = (tips.find(i => i.displayName === 'Value') || {}).value || null;
  const texts = [];
  let readout = null;
  if (g) for (const t of g.querySelectorAll('text')) {
    if (!t.getClientRects().length || getComputedStyle(t).display === 'none') continue;
    const m = t.getScreenCTM();
    const px = parseFloat(getComputedStyle(t).fontSize) * (m ? Math.hypot(m.a, m.b) : 1);
    const rec = { text: t.textContent, px: +px.toFixed(2), full: t.getAttribute('data-full-text') };
    texts.push(rec);
    // the readout is the LARGEST text showing the Value (a tick can print the same digits, e.g. "0.3")
    const isValue = value !== null && (rec.text === value || rec.full === value || (rec.text.endsWith('...') && value.startsWith(rec.text.slice(0, -3))));
    if (isValue && (readout === null || rec.px > readout.px)) readout = rec;
  }
  // (round 6) F6f: every shown scale label comes after the needle polygon in the draw order
  const needle = g && g.querySelector('polygon');
  const labels = g ? Array.from(g.querySelectorAll('text[dominant-baseline="central"]')).filter(t => t.getClientRects().length && getComputedStyle(t).display !== 'none') : [];
  const labelsAfterNeedle = needle && labels.length ? labels.every(t => needle.compareDocumentPosition(t) & Node.DOCUMENT_POSITION_FOLLOWING) : null;
  return { value, readout, texts, aria: svg ? svg.getAttribute('aria-label') : null, tips, labelsAfterNeedle };
}"""


def head_rules(case, x):
    """Rules head must meet on its own, whatever main did."""
    problems = []
    style = case['objects']['gaugeStyle']['style']
    texts = [t['text'] for t in x['texts']]
    value = x['value'] or ''
    bad_pct = [t for t in texts if t.endswith('%') and ('Infinity' in t or 'NaN' in t)]
    if bad_pct:  # percent ticks (the brief's scope); a plain tick overflowing reads "Infinity" on main too
        problems.append(f'F6c percent tick reads Infinity/NaN: {[t[:20] for t in bad_pct][:2]}')
    if case['dk'] in ('fraction', 'caption-kg') and style != 'progressRing' and value.endswith('%'):
        scaled = value.startswith('25')  # 0.25 at a percent that scales reads 25...
        tops = [t for t in texts if t.endswith('%') and t != value]
        hundred = any(t.startswith('100') for t in tops)
        if tops and scaled != hundred:
            problems.append(f'F1 two units: readout "{value}" with ticks {tops[:1]}..{tops[-1:]}')
    if case['fk'] == 'units-digits' and case['dk'] == 'three' and case['dp']:
        if value != '3.00 B0':
            problems.append(f'F2 Decimal Places rewrote literal text: readout "{value}", expected "3.00 B0"')
    if case['fk'] == 'quoted-semicolon' and case['dk'] == 'three' and case['dp']:
        if value != '3.00 kPa; ±0.5':
            problems.append(f'F2 Decimal Places split a quoted semicolon: readout "{value}", expected "3.00 kPa; ±0.5"')
    if case['dk'] == 'caption-kg' and style != 'progressRing' and 'kg' in value:
        if any(t.strip() == 'kg' for t in texts):
            problems.append(f'F6a caption "kg" repeats the unit the readout prints ("{value}")')
    zero_unit = [t for t in texts if re.fullmatch(r'[^\d]*0(?:[.,]0+)?[KMBT]', t)]
    if zero_unit:
        problems.append(f'F6e zero scale label carries a display unit: {zero_unit[:2]}')
    if style == 'pressureDial' and x.get('labelsAfterNeedle') is False:
        problems.append('F6f a Pressure Dial scale label is drawn under the needle')
    if case['dk'] == 'million' and case['fk'] == 'currency' and tuple(case['size']) == (160, 100):
        r0 = x['readout'] or {}
        if r0.get('text') != '$1.23M':
            problems.append(f'F6d readout "{r0.get("text")}" ({r0.get("px")} px), expected the compact "$1.23M" (ruling 1 example)')
    r = x['readout']
    if r is not None and r['px'] < 8 - 0.01:
        problems.append(f'F6b readout "{r["text"][:20]}" drawn at {r["px"]} px (< 8)')
    if r is not None and value and r['text'] != value:
        # (readout round) the full readout under 8 px draws in display units Auto ("$1.23M"): no ellipsis, the
        # full text in data-full-text, a K/M/B/T unit after a digit
        compact = r['full'] == value and re.search(r'\d[KMBT]', r['text']) is not None
        if not (r['text'].endswith('...') or r['text'].endswith('…') or compact):
            problems.append('F6b shortened readout has no ellipsis')
        if not any(i['value'] == value for i in x['tips']) or value not in (x['aria'] or ''):
            problems.append('F6b shortened readout lost its full text from the tooltip or aria-label')
    return problems


def render_batch(items):
    by_name = {c['name']: c for c in cases()}
    bundles = {k: harness.bundle_for(k) for k in ('head', 'main')}
    out = []
    with sync_playwright() as runner:
        browser = harness.launch(runner, real_scrollbars=False)
        for (kind, name) in items:
            case = by_name[name]
            try:
                context, page, errors, receipts = harness.open_case(browser, bundles[kind], 'quirks', case)
                x = page.evaluate(EXTRACT_JS)
                dom = page.evaluate('zgSerialize()')
                png = page.screenshot()
                context.close()
                rec = {'dom': harness.sha(dom.encode()), 'png': harness.sha(png), 'x': x,
                       'finding': (f'pageerror {errors[:1]}' if errors else f'renderingFailed {receipts["failed"][:1]}' if receipts['failed'] else None)}
            except Exception as error:
                rec = {'dom': None, 'png': None, 'x': None, 'finding': f'HARNESS {str(error).splitlines()[0][:200]}'}
            out.append(((kind, name), rec))
        browser.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--build', action='store_true')
    ap.add_argument('--rule', default='', help='mutant runs: exit 1 only on hits of this head rule (e.g. F2), counted in every case')
    ap.add_argument('--show', default='', help='print head and main readouts/ticks for cases whose name contains this')
    args = ap.parse_args()
    jobs = max(1, min(2, args.jobs))  # at most 2 headless Chromium at a time
    if args.build:
        harness.build_head()
    for kind in ('head', 'main'):
        harness.bundle_for(kind)
    all_cases = cases()
    names = [c['name'] for c in all_cases]
    if args.show:
        names = [n for n in names if args.show in n]
        if not names:
            sys.exit(f'--show {args.show!r} matched no case')
    by_name = {c['name']: c for c in all_cases}
    items = [(k, n) for k in ('head', 'main') for n in names]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        res = dict(r for part in pool.map(render_batch, [items[i::jobs] for i in range(jobs)]) for r in part)
    same, approved, unapproved, rule_fail, findings = 0, {}, [], [], []
    no_literal_diff = []
    legacy = []
    accepted = []
    reexpected = []
    rule_summary = {}
    for n in names:
        h, m = res[('head', n)], res[('main', n)]
        for r, k in ((h, 'head'), (m, 'main')):
            if r['finding']:
                findings.append(f'{k} {n}: {r["finding"]}')
        if h['x'] is None:
            continue
        identical = h['dom'] == m['dom'] and h['png'] == m['png']
        for p in head_rules(by_name[n], h['x']):
            if p.startswith('F6b readout ') and same_readout(h['x'], m['x']):
                identical_readout = True
            else:
                identical_readout = False
            if identical or identical_readout:  # certified behaviour (whole render, or the F6b readout itself)
                legacy.append(f'{n}: {p}')
                continue
            if accepted_ok(n, h['x']) or (p.startswith('F6b readout ') and compact_larger(h['x'], m['x'])):  # ruling 2 / ruling 1
                accepted.append(f'{n}: {p}')
                continue
            if p.startswith('F6b readout ') and certified_size(h['x'], m['x']):  # desk5b class b
                reexpected.append(f'{n}: {p}')
                continue
            rule_fail.append(f'{n}: {p}')
            key = f'{p.split(" ")[0]} {by_name[n]["fk"]}/{by_name[n]["dk"]}'  # noqa: E501
            rule_summary[key] = rule_summary.get(key, 0) + 1
        if args.show:
            for k, r in (('main', m), ('head', h)):
                ticks = [t['text'][:24] for t in r['x']['texts']] if r['x'] else None
                rd = r['x']['readout'] if r['x'] else None
                print(f'SHOW {k} {n}: readout {rd and rd["text"][:40]!r} ({rd and rd["px"]} px); texts {ticks}; aria {r["x"] and (r["x"]["aria"] or "")[:80]!r}')
        if h['dom'] == m['dom'] and h['png'] == m['png']:
            same += 1
            continue
        cls = approved_class(by_name[n], h['x'], m['x'])
        if by_name[n]['fk'] not in QUOTED and by_name[n]['fk'] not in ('percent-quoted', 'percent-escaped', 'sections'):
            no_literal_diff.append(n)
        if cls:
            approved[cls] = approved.get(cls, 0) + 1
        else:
            unapproved.append(n)
    harness_errors = sum(1 for f in findings if 'HARNESS' in f)
    print(f'FORMATS head vs main: {same}/{len(names)} identical; {sum(approved.values())} approved {approved}; '
          f'{len(unapproved)} unapproved; {len(rule_fail)} head-rule failures; {len(legacy)} head-rule hits identical to main (legacy); {len(accepted)} head-rule hits accepted by ruling; {len(reexpected)} F6b hits at the certified size of main (re-expected, desk5b); {len(findings)} findings ({harness_errors} harness errors); '
          f'formats with no quoted or escaped text differing: {len(no_literal_diff)}')
    for n in unapproved[:40]:
        tag = ' (escaped literal: open, owner decision)' if by_name[n]['fk'] == 'percent-escaped' else ''
        print(f'  UNAPPROVED {n}{tag}')
    print(f'  head-rule failures by rule and format/data: {dict(sorted(rule_summary.items()))}')
    leg = {}
    for p in legacy:
        name, rule = p.split(': ', 1)
        k = f'{rule.split(" ")[0]} {by_name[name]["fk"]}/{by_name[name]["dk"]}'
        leg[k] = leg.get(k, 0) + 1
    print(f'  legacy head-rule hits (same render on main) by rule and format/data: {dict(sorted(leg.items()))}')
    for p in accepted:
        print(f'  ACCEPTED {p} ({ACCEPTED.get(p.split(": ", 1)[0], (0, 0, "ruling 1: compact text >= 1 px larger than main"))[2]})')
    for p in rule_fail[:40]:
        print(f'  HEAD-RULE {p}')
    for f in findings[:5]:
        print('  FINDING', f)
    if args.rule:
        hits = [p for p in rule_fail + legacy if p.split(': ', 1)[1].startswith(args.rule + ' ')]
        print(f'FORMATS RULE {args.rule}: {len(hits)} hits in {len(names)} cases')
        sys.exit(1 if (hits or findings) else 0)
    sys.exit(1 if (unapproved or rule_fail or findings) else 0)


if __name__ == '__main__':
    main()
