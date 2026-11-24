#!/usr/bin/env python3
"""Actual renderer checks for the 24c Pressure Dial width fallback."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright
import harness
from needle_hit import KPA, blank_case


DOM = r"""() => {
  const svg = document.querySelector('.zone-gauge-svg');
  const node = svg.querySelector('.compact-readout');
  const box = node && node.getBoundingClientRect();
  const view = svg.getBoundingClientRect();
  return {
    text: node?.textContent, full: node?.getAttribute('data-full-text'),
    aria: svg.getAttribute('aria-label'), px: node && parseFloat(getComputedStyle(node).fontSize),
    inside: box && box.width > 0 && box.height > 0 && box.left >= view.left &&
      box.right <= view.right && box.top >= view.top && box.bottom <= view.bottom,
    needle: !!svg.querySelector('.alt-instrument-group polygon'),
  };
}"""


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument('--baseline', type=Path, required=True)
    ap.add_argument('--shots', type=Path)
    args = ap.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = harness.launch(playwright, real_scrollbars=True)
        head = harness.bundle_for('head')

        def open_fixture(bundle, width, height, theme='light', *, value_shown=True, style='pressureDial', fmt=KPA):
            case = blank_case(width, height)
            case['theme'] = theme
            case['objects']['valueDisplay']['showValue'] = value_shown
            case['objects']['gaugeStyle']['style'] = style
            case['extra']['formats']['value'] = fmt
            context, page, errors, receipts = harness.open_case(browser, bundle, 'standards', case)
            assert not errors and not receipts['failed'], (errors, receipts)
            return context, page

        base, page = open_fixture(args.baseline, 76, 270, 'dark')
        assert 'Enlarge' in page.evaluate(DOM)['aria']
        base.close()
        for width, height, theme in [(60, 60, 'light'), (76, 270, 'dark'), (79, 300, 'light')]:
            context, page = open_fixture(head, width, height, theme)
            result = page.evaluate(DOM)
            assert result['text'] == '3.00 kPa…', result
            assert result['full'] == '3.00 kPa; ±0.5' and 'Value: 3.00 kPa; ±0.5' in result['aria'], result
            assert result['px'] >= 8 and result['inside'] and not result['needle'], result
            # Actual SVG event → inherited visual tooltip path. The visible
            # ellipsis must never change the reported data or selection.
            page.evaluate("""() => {
              const inst = ZG.instances.host;
              inst.host.tooltipService.show = args => {window.compactTip = args;};
              document.querySelector('.compact-readout').dispatchEvent(new MouseEvent('mousemove', {bubbles: true}));
            }""")
            assert page.evaluate("window.compactTip.dataItems.find(item => item.displayName === 'Value').value") == result['full']
            page.locator('.compact-readout').click()
            assert page.evaluate("window.ZG_SEL.calls.some(c => c.op === 'select' && c.key === 'cat:0')")
            if args.shots:
                page.screenshot(path=args.shots / f'compact-{width}x{height}-{theme}.png', animations='disabled')
            if width == 76:
                # Compact → normal → compact in one host. There must not be
                # stale markup or an Enlarge/blank flash after either update.
                page.evaluate("""() => {
                  const i = ZG.instances.host; i.root.style.width = '400px';
                  i.visual.update({...i.options, viewport: {width: 400, height: 270}});
                }""")
                assert page.evaluate(DOM)['needle'] and page.evaluate(DOM).get('text') is None
                page.evaluate("""() => {
                  const i = ZG.instances.host; i.root.style.width = '76px';
                  i.visual.update(i.options);
                }""")
                assert page.evaluate(DOM)['text'] == '3.00 kPa…'
            context.close()
            print(f'PASS {width}×{height} {theme}: {result["text"]} at {result["px"]:.1f}px; full tooltip/ARIA; click selects')

        ctx, page = open_fixture(head, 76, 270, fmt='0.00 "kPa; lab"')
        r = page.evaluate(DOM)
        assert r['text'] == '3.00 kPa; lab' and r['inside'], r
        ctx.close()
        print('PASS non-tolerance quoted semicolon retained')

        for width, height, show, style in [(59, 270, True, 'pressureDial'), (76, 59, True, 'pressureDial'),
                                          (76, 270, False, 'pressureDial'), (76, 270, True, 'speedometer')]:
            ctx, page = open_fixture(head, width, height, value_shown=show, style=style)
            r = page.evaluate(DOM)
            assert r.get('text') is None and 'Enlarge' in r['aria'], r
            ctx.close()
        print('PASS prior hard floor, hidden value and other style remain unchanged')

        for width, height in [(80, 300), (110, 300), (400, 300)]:
            old, old_page = open_fixture(args.baseline, width, height, 'dark')
            new, new_page = open_fixture(head, width, height, 'dark')
            assert new_page.evaluate(DOM)['needle']
            assert old_page.screenshot(animations='disabled') == new_page.screenshot(animations='disabled')
            old.close()
            new.close()
            print(f'PASS {width}×{height}: full Pressure Dial pixels unchanged from e350fad')
        browser.close()


if __name__ == '__main__':
    run()
