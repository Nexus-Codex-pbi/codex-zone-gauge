# Desktop 24c: Zone Gauge narrow Pressure Dial

## Evidence / previous behavior

The exact Dev package for `e350fad` passed the 400×300 needle/label check but showed only the localized Enlarge notice at a nominal Desktop width of 110. The report screenshot at 58% zoom shows an interior about 44 screen pixels wide (~76 CSS px), consistent with the host reporting a narrower drawable viewport than the outer tile. The actual host viewport was not instrumented during that Desktop case. In the real visual renderer's Chromium host at 76×270, the base reproduces the notice.

## Change and boundaries

A Pressure Dial with data and Show Value enabled now uses a value-only view when its drawable viewport is 60–79 CSS px wide and at least 60 px high. The normal dial path starts at 80 px as before. Empty/too small/hidden value and other styles keep the existing size notice. This adds no pane properties, data roles, schema or shared number formatter changes. The compact path preserves the same visual data interpretation, formatting, selection, tooltip and SVG accessibility label. The compact layout may shorten a trailing `; ±…` tolerance to an ellipsis when the full text does not fit, but the full formatted value remains in the tooltip and accessible name. It uses the authored value font and explicit value ink or the theme's normal text ink; it does not try to match the colour of a needle not drawn in this mode. The title and decorative corner accents are not painted in the fallback; a configured title is still reported accessibly.

Approved scope is the narrow Pressure Dial; this is not an owner-wide decision about colour or escaped-literal formatting. Rollback: discard/revert the isolated branch and use the original test package; neither old package nor certification branch is modified.

## Tests and remaining Desktop gate

`ZG_OUT=/tmp/pbi-zone-24c-head node tests/build.cjs`; build a separate `e350fad` bundle with the same harness and then run `ZG_OUT=/tmp/pbi-zone-24c-head python3 tests/compact_readout.py --baseline <base>/bundle/visual.js`. The focused test mounts the actual renderer with 24c's quoted model mask; measures bounds and rendered px; verifies full tooltip/ARIA, click selection, and a same-instance narrow/wide resize; protects boundary, empty-space and no-value cases and proves unchanged full render at 80×300, 110×300 and 400×300 by same-engine screenshot equality. The needle/selection suite remains useful in addition to the focused gate. Before acceptance, import the exact new Dev into a working Desktop report, verify the artifact identity, recheck nominal 110×300 with the fixture's default chrome and authored model format, and recheck the 400×300 needle sweep/labels. The headless renderer cannot certify the outer-tile-to-inner-viewport mapping in Power BI Desktop.
