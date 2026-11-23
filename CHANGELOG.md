# Changelog

## Unreleased

- Pressure Dial: the needle ends inside the ring of scale labels, so no label is ever under it whatever the value (Desktop build b2de98d drew "$1.2M" under the needle at 400x300).
- Selection behaves as in Power BI's own visuals: a click on the gauge selects it, Ctrl or Shift adds, a click on empty space clears, and a gauge whose data point is not in the selection dims (also after a bookmark restore).
- Dial scale labels (Pressure Dial, Speedometer, Tachometer) no longer overlap: where two would visibly overlap (by more than about 1 px), labels are thinned and the first and last always show.
- Scale labels print in the measure's own format through the shared number formatter (a currency scale reads $5K, not 5000); a scale reaching the thousands takes a K, M, B or T display unit.
- Dial scale labels (Pressure Dial, Speedometer, Tachometer) print at one size per scale: the smallest size every label fits at (they were sized one by one, so a currency scale drew $8K large beside a small $10K; since 98c2b1a, first certified in 1.1.0.34).
- High contrast: the zone word under the gauge prints in Segoe UI like the rest of the gauge, not the browser serif.
- A value readout that would draw under 8 px prints in display units (Auto: $1.23M for $1,234,567.00) where that text reaches 8 px or draws at least 1 px larger than the full text (otherwise it keeps its full text as certified), and one still too long because of a long unit is shortened with an ellipsis inside the unit at 8 px (the number itself is never cut); the tooltip and the accessible name keep the full value (a $1,234,567.00 reading drew at 6 px on a narrow card in certified 1.1.0.34). On the smallest cards the readout can still draw under 8 px (a 160x100 card draws $1.23M at 6.21 px where the full text drew at 3.45 px).
- A value from 1e15 up with no model format (or General) prints in exponent notation at the card's decimal places (1.0E+307) in the readout, tooltip and accessible name, and such a scale's labels read 2E+306 … 2E+307, not 300 digits (certified 1.1.0.34 printed 1e+307 with Infinity scale labels; the shared-formatter round printed every digit).
- Pressure Dial: the scale labels are drawn over the needle, so the label it points at stays readable; a zero scale label prints without a display unit ($0, not $0K) on every style; a format with a long unit (more than 4 characters, such as " kilogrammes per cubic metre") prints only the number on the scale labels and keeps the unit in the readout (certified 1.1.0.34 drew the needle over the labels).
