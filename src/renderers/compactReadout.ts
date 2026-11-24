import { applyFont, canvasTokens, clearGroup, fitText, GaugeRenderCtx, TNUM } from "./helpers";

/**
 * A value-only view below the Pressure Dial geometry floor. Keep the numeric
 * reading and main unit intact; trim an ancillary suffix before shrinking the
 * whole text. Value/tooltip/accessibility all retain the full model format.
 */
export function renderCompactReadout(ctx: GaugeRenderCtx): void {
    const group = clearGroup(ctx.group);
    const full = ctx.valueText;
    const available = ctx.width - 8;
    const size = Math.min(14, ctx.valueFont.size || 14);
    const readout = group.append("text")
        .attr("class", "compact-readout")
        .attr("x", ctx.width / 2)
        .attr("y", ctx.height / 2)
        .attr("text-anchor", "middle")
        .attr("dominant-baseline", "central")
        .attr("data-full-text", full)
        .attr("aria-label", full)
        .attr("fill", ctx.hc ? ctx.hcFg : ctx.valueColor || canvasTokens(ctx).val)
        .style("font-feature-settings", TNUM)
        .text(full);
    applyFont(readout, { ...ctx.valueFont, size }, size, "600");

    const node = readout.node()!;
    const fits = () => node.getComputedTextLength() <= available;
    if (!fits()) {
        // A trailing semicolon plus tolerance is ancillary to the reading
        // (for example, "3.00 kPa; ±0.5"). Do not truncate arbitrary units
        // containing semicolons or treat the quoted tolerance as the amount.
        const detail = full.search(/;\s*±\s*[0-9]+(?:[.,][0-9]+)?\s*$/);
        const primary = detail < 0 ? full : full.slice(0, detail).trimEnd() + "…";
        readout.text(primary);
        if (!fits() && ctx.valueTextCompact !== full && detail < 0) {
            readout.text(ctx.valueTextCompact);
        }
        // Keep the whole amount even for exceptionally long authored formats.
        fitText(readout, available, ctx.height - 8);
    }
}
