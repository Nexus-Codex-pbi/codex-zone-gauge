# Changelog

## Unreleased

- Selection behaves as in Power BI's own visuals: a click on the gauge selects it, Ctrl or Shift adds, a click on empty space clears, and a gauge whose data point is not in the selection dims (also after a bookmark restore).
- Dial scale labels (Pressure Dial, Speedometer, Tachometer) no longer overlap: where two would visibly overlap (by more than about 1 px), labels are thinned and the first and last always show.
- Scale labels print in the measure's own format through the shared number formatter (a currency scale reads $5K, not 5000); a scale reaching the thousands takes a K, M, B or T display unit.
- Dial scale labels (Pressure Dial, Speedometer, Tachometer) print at one size per scale: the smallest size every label fits at (they were sized one by one, so a currency scale drew $8K large beside a small $10K; since 98c2b1a, first certified in 1.1.0.34).
- High contrast: the zone word under the gauge prints in Segoe UI like the rest of the gauge, not the browser serif.
- A value readout that would draw under 8 px prints in display units (Auto: $1.23M for $1,234,567.00) where that text reaches 8 px (otherwise it keeps its full text as certified), and one still too long because of a long unit is shortened with an ellipsis inside the unit at 8 px (the number itself is never cut); the tooltip and the accessible name keep the full value (a $1,234,567.00 reading drew at 6 px on a narrow card in certified 1.1.0.34). On the smallest cards the readout can still draw under 8 px.
