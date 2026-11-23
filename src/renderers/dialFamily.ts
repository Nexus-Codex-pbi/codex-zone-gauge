"use strict";

/* ─── Dial family: Pressure Dial (270°) · Speedometer (240°) · Tachometer ───
 * Geometry constants are the gallery board's own (g1/g2/g3 blocks). */

import {
    GaugeRenderCtx, galleryTokens, canvasTokens, dialTicks, arcPath, faceArcPath,
    needlePoints, needleTransform, polar, clearGroup, fitTransform,
    fraction, dangerSpans, zoneSpans, activeZoneColor, stateVsTarget, ensureGradients,
    domeFill, hubFill, needleFill, applyFont, TNUM, DialCfg, SEGOE, scaleTicks, fitText, fitLabel, fitReadout,
    markGlow, headlineGlow,
} from "./helpers";

interface DialSpec {
    designW: number; designH: number;
    cx: number; cy: number;
    a0: number; span: number;      // start angle + sweep (board orientation)
    cfg: DialCfg;
    face: boolean;                  // dome face plate (speedo/tach)
    needleLen: number;
    bandR: number | null;           // red band radius (null = no band)
    valueY: number; unitY: number;  // text baselines in design space
    valueSize: number;
    /** Scale labels drawn over the needle (Pressure Dial: its needle sweeps
     *  through the label ring, round 4 ruling). */
    labelsOverNeedle?: boolean;
    /** The needle ends inside the scale labels' ring, so no label is ever under
     *  it (Pressure Dial: owner's Desktop report on b2de98d, "$1.2M" under the
     *  needle at 400x300; drawing the label over the needle was not enough). */
    needleInsideLabels?: boolean;
}

/** Report px the needle stays clear of every shown scale label (owner, f661325 report). */
export const NEEDLE_LABEL_GAP_PX = 2.25;

interface Box { x: number; y: number; width: number; height: number; }

function segDist(px: number, py: number, ax: number, ay: number, bx: number, by: number): number {
    const dx = bx - ax, dy = by - ay, l2 = dx * dx + dy * dy;
    const t = l2 > 0 ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / l2)) : 0;
    return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

function segsCross(a: number[], b: number[], c: number[], d: number[]): boolean {
    const o = (p: number[], q: number[], r: number[]) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
    return o(a, b, c) !== o(a, b, d) && o(c, d, a) !== o(c, d, b);
}

/** Distance between two convex polygons (0 when they touch or overlap). */
function polyDist(p: number[][], q: number[][]): number {
    const inside = (pt: number[], poly: number[][]): boolean => {
        let s = 0;
        for (let i = 0; i < poly.length; i++) {
            const a = poly[i], b = poly[(i + 1) % poly.length];
            const c = Math.sign((b[0] - a[0]) * (pt[1] - a[1]) - (b[1] - a[1]) * (pt[0] - a[0]));
            if (c !== 0) { if (s === 0) s = c; else if (c !== s) return false; }
        }
        return true;
    };
    if (inside(p[0], q) || inside(q[0], p)) return 0;
    let best = Infinity;
    for (let i = 0; i < p.length; i++) {
        const a = p[i], b = p[(i + 1) % p.length];
        for (let j = 0; j < q.length; j++) {
            const c = q[j], d = q[(j + 1) % q.length];
            if (segsCross(a, b, c, d)) return 0;
            best = Math.min(best, segDist(a[0], a[1], c[0], c[1], d[0], d[1]), segDist(b[0], b[1], c[0], c[1], d[0], d[1]),
                segDist(c[0], c[1], a[0], a[1], b[0], b[1]), segDist(d[0], d[1], a[0], a[1], b[0], b[1]));
        }
    }
    return best;
}

/** The needle polygon (needlePoints) at length len, rotated as needleTransform(cx, cy, aDeg) draws it. */
function needlePolygon(cx: number, cy: number, len: number, w: number, aDeg: number): number[][] {
    const r = aDeg * Math.PI / 180, c = Math.cos(r), s = Math.sin(r);
    return [[len, 0], [0, -w], [-len * 0.22, 0], [0, w]].map(([x, y]) => [cx + x * c + y * s, cy - x * s + y * c]);
}

/**
 * Longest needle (at most maxLen) whose polygon, at every angle from a0 to a0 - span in
 * quarter-degree steps, stays at least `gap` design px from every box.
 */
export function longestClearNeedle(boxes: Box[], cx: number, cy: number, a0: number, span: number, maxLen: number, gap: number): number {
    const rects = boxes.map(b => [[b.x, b.y], [b.x + b.width, b.y], [b.x + b.width, b.y + b.height], [b.x, b.y + b.height]]);
    const steps = Math.max(1, Math.ceil(Math.abs(span) * 4));
    const clear = (len: number): boolean => {
        for (let k = 0; k <= steps; k++) {
            const poly = needlePolygon(cx, cy, len, 6, a0 - span * k / steps);
            const xs = poly.map(p => p[0]), ys = poly.map(p => p[1]);
            const x0 = Math.min(...xs) - gap, x1 = Math.max(...xs) + gap, y0 = Math.min(...ys) - gap, y1 = Math.max(...ys) + gap;
            for (const rect of rects) {
                if (rect[1][0] < x0 || rect[0][0] > x1 || rect[2][1] < y0 || rect[0][1] > y1) continue;
                if (polyDist(poly, rect) < gap) return false;
            }
        }
        return true;
    };
    if (clear(maxLen)) return maxLen;
    let lo = 0, hi = maxLen;
    for (let i = 0; i < 24; i++) {
        const mid = (lo + hi) / 2;
        if (clear(mid)) lo = mid; else hi = mid;
    }
    return lo;
}

function labelsFor(ctx: GaugeRenderCtx, count: number): string[] {
    return scaleTicks(ctx, count).map(v => ctx.scaleText(v, count));
}

/** Angular margin the face wedge needs past each scale end so the FIRST and LAST
 * scale labels sit wholly inside it.
 *
 * The face is a pie wedge whose two straight edges are RADIAL, at exactly the
 * scale-start and scale-end angles — and those are precisely where the end
 * labels sit. Without a margin each end label is bisected by the boundary: half
 * the glyph on the face, half on the canvas. Invisible when face and canvas are
 * close in tone, glaring when a light face sits on a dark background or vice
 * versa (Neil 2026-07-28: "start and end values wash out").
 *
 * This is NOT the 30° dome spill fixed earlier — that wedge ended 30° past the
 * scale for no reason. This is a measured enclosure margin derived from the
 * label box itself: half-diagonal of the widest end label at rNum, +2° breathing
 * room, so it grows with a 5-digit max and stays tight for "0".
 */
function facePadDeg(labels: string[], rNum: number): number {
    const chars = Math.max(labels[0].length, labels[labels.length - 1].length);
    const halfW = chars * 7.2 / 2;          // 13px / 600-weight digit advance
    const halfDiag = Math.sqrt(halfW * halfW + 7 * 7);
    const deg = Math.asin(Math.min(1, halfDiag / rNum)) * 180 / Math.PI;
    return Math.min(20, Math.max(6, deg + 2));
}

function renderDial(ctx: GaugeRenderCtx, spec: DialSpec, redSpan: { f0: number; f1: number; color: string } | null, stateClr: string | null): void {
    ensureGradients(ctx.defs);
    const t = canvasTokens(ctx);
    const g = clearGroup(ctx.group).append("g")
        .attr("transform", fitTransform(ctx, spec.designW, spec.designH));
    const { cx, cy, a0, span } = spec;
    const hc = ctx.hc, fg = ctx.hcFg, bg = ctx.hcBg;

    // Face plate (speedo/tach) — dome gradient, spec arc highlight.
    // Wedge ends exactly at the scale end: the board's fa(...,210,-30) IS
    // a0 - span, NOT a further -30 (transcription bug caught in Neil's
    // live QA — the dome spilled 30° past the top value).
    // Dial face style (pane; board faceMap port): Auto = dome gradient,
    // flat colours otherwise, None keeps only the outline ring. The three
    // flat faces are DARK — everything sitting ON the face (ticks, numbers,
    // band, target tick, value arc, needle, hub) adapts to the face like
    // text adapts to the Background card (Neil live-QA 2026-07-17: light-
    // canvas tokens washed out on slate/navy/ink faces).
    // Light Grey is the first LIGHT flat face (Neil 2026-07-27) — a pale dial on
    // a dark canvas reads well, but only if everything sitting ON it flips with
    // it. The dark-face path already does exactly this in reverse, so a light
    // face is its mirror: adopt the LIGHT token set so ticks, numbers, needle
    // and value render dark-on-light instead of washing out to invisible.
    const FACE_MAP: Record<string, string> = { slate: "#1b1b3a", deepNavy: "#07223a", ink: "#04040e", lightGrey: "#dfe3ee", none: "transparent" };
    const faceIsDarkFlat = spec.face && !hc && ["slate", "deepNavy", "ink"].indexOf(ctx.dialFace) >= 0;
    const faceIsLightFlat = spec.face && !hc && ["lightGrey"].indexOf(ctx.dialFace) >= 0;
    const ft = faceIsDarkFlat ? galleryTokens("dark") : faceIsLightFlat ? galleryTokens("light")
        : spec.face && ctx.dialFace !== "none" ? galleryTokens(ctx.theme) : t;
    const faceThemeKey = faceIsDarkFlat ? "dark" as const : faceIsLightFlat ? "light" as const : ctx.theme;
    if (spec.face) {
        const faceFill = hc ? bg
            : (ctx.dialFace && ctx.dialFace !== "auto")
                ? (FACE_MAP[ctx.dialFace] ?? domeFill(ctx.theme))
                : domeFill(ctx.theme);
        const pad = facePadDeg(labelsFor(ctx, spec.cfg.majCount), spec.cfg.rNum);
        g.append("path")
            .attr("d", faceArcPath(cx, cy, 112, a0 + pad, a0 - span - pad))
            .attr("fill", faceFill)
            .attr("stroke", hc ? fg : t.dfbd).attr("stroke-width", 1);
        if (!hc) {
            g.append("path")
                .attr("d", arcPath(cx, cy, 100, 152, 28))
                .attr("fill", "none").attr("stroke", "rgba(255,255,255,0.16)")
                .attr("stroke-width", 3).attr("stroke-linecap", "round");
        }
    }

    // Red band (pressure dial / tachometer) — spans the ACTUAL danger
    // zone in its configured colour (see dangerSpan note in helpers).
    // Target-relative banding yields TWO danger runs (below and above target),
    // so every run is drawn. Threshold banding yields one and is unchanged.
    const redRuns = dangerSpans(ctx);
    // Draw EVERY zone, not just danger. Previously only the red runs were
    // painted, so the dial showed one of its three zones and target-relative
    // banding (green at target, amber either side) never appeared at all.
    if (spec.bandR != null) {
        for (const run of zoneSpans(ctx)) {
            const bandClr = hc ? fg : (run.color
                || (run.band === "success" ? ft.sg : run.band === "warning" ? ft.sa : ft.danger));
            g.append("path")
                .attr("d", arcPath(cx, cy, spec.bandR, a0 - span * run.f0, a0 - span * run.f1))
                .attr("fill", "none").attr("stroke", bandClr)
                .attr("stroke-width", 7).attr("stroke-linecap", "round")
                .style("filter", markGlow(ctx, bandClr,
                    (!hc && ctx.theme === "dark") ? `drop-shadow(0 0 6px ${bandClr})` : null));
        }
    }

    // Ticks + numbers
    const values = scaleTicks(ctx, spec.cfg.majCount);
    const cfg: DialCfg = { ...spec.cfg, majCount: values.length,
        labels: labelsFor(ctx, spec.cfg.majCount), fractions: values.map(v => fraction(ctx, v)), redRanges: redRuns };
    const ticks = dialTicks(cx, cy, a0, span, cfg);
    for (const m of ticks.min) {
        g.append("line").attr("x1", m.x1).attr("y1", m.y1).attr("x2", m.x2).attr("y2", m.y2)
            .attr("stroke", hc ? fg : ft.tick).attr("stroke-width", 2).attr("stroke-linecap", "round");
    }
    for (const m of ticks.maj) {
        g.append("line").attr("x1", m.x1).attr("y1", m.y1).attr("x2", m.x2).attr("y2", m.y2)
            .attr("stroke", hc ? fg : (m.red ? ft.danger : ft.maj)).attr("stroke-width", 2.6).attr("stroke-linecap", "round");
    }
    // Scale labels are THINNED until no two overlap (readiness check: labels
    // crowded into each other where the chord between two ticks is shorter
    // than a label is tall, down the sides of the sweep and next to an end
    // tick that sits close to its neighbour). Every k-th label is kept, the
    // first and the last always; k grows from 1 until the kept labels, each
    // fitted to the chord between kept ticks, have no overlapping boxes. The
    // geometry is in design space and the dial scales uniformly, so the same
    // k holds at every tile size. A scale whose labels never touched keeps
    // k = 1 and renders exactly as before. Every major tick mark stays.
    const labelEls = ticks.nums.map(n => g.append("text").attr("x", n.x).attr("y", n.y)
        .attr("text-anchor", "middle").attr("dominant-baseline", "central")
        .attr("fill", hc ? fg : ft.num)
        .style("font-family", SEGOE).style("font-size", "13px").style("font-weight", "600")
        .text(n.label));
    const last = labelEls.length - 1;
    const keptFor = (k: number): number[] => {
        const kept: number[] = [];
        for (let i = 0; i < last; i += k) kept.push(i);
        // The last label always shows; the kept label before it gives way
        // when the two would sit closer than one stride.
        if (kept.length > 1 && last - kept[kept.length - 1] < k) kept.pop();
        kept.push(last);
        return kept;
    };
    // Two label boxes count as overlapping only when they share more than
    // about one design px both ways: the font box carries empty space above
    // and below the digits, so a hairline box contact is no visible overlap
    // and must not cost a label.
    const OVERLAP_TOLERANCE = 1;
    const overlaps = (kept: number[]): boolean => {
        const boxes = kept.map(i => (labelEls[i].node() as SVGTextElement).getBBox());
        for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
            const a = boxes[i], b = boxes[j];
            if (Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x) > OVERLAP_TOLERANCE
                && Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y) > OVERLAP_TOLERANCE) return true;
        }
        return false;
    };
    // Each stride is tried as is, then with the label just before the last
    // left out: an end tick close to its neighbour (1500 | 1501) costs that
    // one label, not every other label on the scale.
    const candidates: number[][] = [];
    for (let k = 1; k <= Math.max(1, last); k++) {
        const base = keptFor(k);
        candidates.push(base);
        if (base.length > 2) candidates.push(base.slice(0, -2).concat(base[base.length - 1]));
    }
    let kept = candidates[0];
    for (const candidate of candidates) {
        kept = candidate;
        const fr = kept.map(i => cfg.fractions[i]);
        const pitch = fr.length > 1 ? Math.min(...fr.slice(1).map((f, i) => f - fr[i])) : 1;
        // Every label on one scale prints at ONE size: the smallest size
        // that every kept label fits at (a per-label fit drew "$8K" large
        // beside a small "$10K").
        let size = 13;
        for (const i of kept) {
            labelEls[i].style("font-size", "13px");
            fitText(labelEls[i], Math.max(8, 2 * spec.cfg.rNum * Math.sin(pitch * span * Math.PI / 360) - 3));
            size = Math.min(size, parseFloat(labelEls[i].style("font-size")));
        }
        for (const i of kept) labelEls[i].style("font-size", `${size}px`);
        if (!overlaps(kept)) break;
    }
    labelEls.forEach((el, i) => { if (kept.indexOf(i) < 0) el.remove(); });

    // Target tick (violet, per board tgt)
    if (ctx.showTarget && ctx.target != null) {
        const aT = a0 - span * fraction(ctx, ctx.target);
        const to = polar(cx, cy, spec.cfg.rOut + 6, aT), ti = polar(cx, cy, spec.cfg.rMajIn - 4, aT);
        g.append("line").attr("x1", to.x).attr("y1", to.y).attr("x2", ti.x).attr("y2", ti.y)
            .attr("stroke", hc ? fg : (ctx.targetColor || ft.tgtc)).attr("stroke-width", 3).attr("stroke-linecap", "round");
    }
    if (ctx.comparison != null) {
        const angle = a0 - span * fraction(ctx, ctx.comparison);
        const outer = polar(cx, cy, spec.cfg.rOut + 6, angle);
        const inner = polar(cx, cy, spec.cfg.rMajIn - 4, angle);
        g.append("line").attr("class", "comparison-indicator")
            .attr("x1", outer.x).attr("y1", outer.y).attr("x2", inner.x).attr("y2", inner.y)
            .attr("stroke", hc ? fg : (ctx.comparisonColor || ft.unit))
            .attr("stroke-width", 2).attr("stroke-dasharray", "3 2");
    }

    // Value Arc (GAUGE-03) — sweep from scale start to the value
    const vFrac = fraction(ctx, ctx.value);
    if (ctx.valueArc.style !== "hidden" && vFrac > 0) {
        const alpha = Math.max(0, Math.min(1, ctx.valueArc.opacity / 100));
        const r = ctx.valueArc.style === "band" ? spec.cfg.rOut + 3 : (spec.cfg.rOut + spec.cfg.rMajIn) / 2;
        const w = ctx.valueArc.style === "band" ? 4 : (spec.cfg.rOut - spec.cfg.rMajIn) + 4;
        // The value arc is a PRIMARY data mark — it gains a flare under Neon
        // (it had no board glow of its own, hence the `null` board case).
        const arcClr = hc ? fg : (ctx.valueArc.ringColor || activeZoneColor(ctx) || ft.prog);
        g.append("path")
            .attr("d", arcPath(cx, cy, r, a0, a0 - span * vFrac))
            .attr("fill", "none").attr("stroke", arcClr)
            .attr("stroke-width", w).attr("stroke-linecap", "round")
            .attr("opacity", (ctx.valueArc.style === "overlay" ? 0.28 : 1) * alpha)
            .style("filter", markGlow(ctx, arcClr, null));
    }

    // Needle + hub
    // Needle + readout follow the ZONE THE VALUE IS IN (Neil 2026-07-27: "the
    // needle and value normally match the zone value") — a cyan needle sitting
    // inside a red band reads as two contradictory signals. Precedence: an
    // explicit pane Needle Colour still wins, then the active zone's colour,
    // then the per-style state colour, then the board token.
    const zoneClr = activeZoneColor(ctx);
    const needleClr = ctx.needleColor ?? zoneClr ?? stateClr ?? null;
    // Needle + hub are the dial's pointer — primary marks, so they flare under
    // Neon. The glow hue is the needle's RESOLVED colour; when the needle is
    // painted with the board gradient there is no single hex to glow, so the
    // face's own needle token stands in for it.
    const needleGlow = markGlow(ctx, needleClr ?? ft.needle, null);
    // The needle is as long as it can be while its painted shape, at EVERY
    // angle of the scale's sweep, stays at least NEEDLE_LABEL_GAP_PX report px
    // clear of every shown label's box (owner's Desktop report on f661325: the
    // e725e15 needle, the nearest point of any label's box less 4 design px,
    // read "slightly stubby at 400x300"). Measured on the needle polygon itself
    // (tip, shoulders and tail) swept in quarter-degree steps, in design px
    // converted from report px through the group's screen scale.
    let needleLen = spec.needleLen;
    if (spec.needleInsideLabels && kept.length) {
        const boxes = kept.map(i => (labelEls[i].node() as SVGTextElement).getBBox());
        const ctm = (g.node() as SVGGElement).getScreenCTM();
        const pxPerUnit = ctm ? Math.hypot(ctm.a, ctm.b) : 1;
        const gap = NEEDLE_LABEL_GAP_PX / Math.max(1e-6, pxPerUnit) + (hc ? 1 : 0);
        needleLen = Math.max(12, Math.min(spec.needleLen, longestClearNeedle(boxes, cx, cy, a0, span, spec.needleLen, gap)));
    }
    g.append("polygon")
        .attr("points", needlePoints(cx, cy, needleLen, 6))
        .attr("transform", needleTransform(cx, cy, a0 - span * vFrac))
        .attr("fill", hc ? fg : (needleClr ?? needleFill(faceThemeKey)))
        .attr("stroke", hc ? bg : null).attr("stroke-width", hc ? 2 : null)
        .style("filter", needleGlow);
    // Hub follows the NEEDLE (Neil 2026-07-27) — a fixed cyan gradient hub under
    // a zone-coloured needle read as a separate signal. Falls back to the board
    // hub gradient only when the needle has no resolved colour of its own.
    g.append("circle").attr("cx", cx).attr("cy", cy).attr("r", 9)
        .attr("fill", hc ? fg : (needleClr ?? hubFill(faceThemeKey)))
        .style("filter", needleGlow);
    if (!hc) g.append("circle").attr("cx", cx - 3).attr("cy", cy - 3).attr("r", 3).attr("fill", "rgba(255,255,255,0.6)");
    g.append("circle").attr("cx", cx).attr("cy", cy).attr("r", 3)
        .attr("fill", hc ? bg : (needleClr ? "#000000" : ft.hubi));
    // Pressure Dial: the needle (86) is longer than the label ring (60), so it
    // swept over the labels and hid the one it pointed at. The labels are drawn
    // after it, in their own ink: no halo colour has to match a background that
    // may be transparent, an image or a forced theme (round 4 ruling).
    if (spec.labelsOverNeedle) labelEls.forEach((el, i) => { if (kept.indexOf(i) >= 0) el.raise(); });

    // Value + unit — pane colour/font overrides win; board look is the auto.
    // These use the CANVAS tokens, not the face tokens: on the 240° dials the
    // readout sits in the wedge's open bottom notch, so it is drawn on the report
    // background, NOT on the dial face. Colouring it like the face washed it out
    // whenever the two were opposite — pale-on-white with a slate face, dark-on-
    // black with a light-grey face (Neil 2026-07-28, same fault family as the end
    // labels above). The pressure dial has no face, so ft === t and nothing moves.
    if (ctx.showValue) {
        const valueInk = hc ? fg : (ctx.valueColor || (ctx.matchNeedleColor ? needleClr : null) || t.val);
        const vt = g.append("text").attr("x", cx).attr("y", spec.valueY).attr("text-anchor", "middle")
            .attr("fill", valueInk)
            .style("font-feature-settings", TNUM)
            .style("filter", headlineGlow(ctx, valueInk))
            .text(ctx.valueText);
        applyFont(vt, ctx.valueFont, spec.valueSize, "700");
        fitReadout(vt, spec.face ? 86 : 110, 34, ctx.valueTextCompact);
        if (ctx.unitText && ctx.showUnit) {
            const ut = g.append("text").attr("x", cx).attr("y", spec.unitY).attr("text-anchor", "middle")
                .attr("fill", hc ? fg : (ctx.unitColor || t.unit))
                .style("letter-spacing", "0.08em")
                .text(ctx.unitText);
            applyFont(ut, ctx.unitFont, 12, "600");
            fitLabel(ut, spec.designW - 30);
        }
    }
}

/** Pressure Dial — 270° sweep, red band from the danger zone. (board g1) */
export function renderPressureDial(ctx: GaugeRenderCtx): void {
    renderDial(ctx, {
        designW: 240, designH: 232, cx: 120, cy: 118, a0: 225, span: 270,
        // rNum pulled 70 -> 60: on a 270° sweep the first and last labels (0 and
        // 100) land at the dial's open bottom lip, and at r70 they sat level with
        // the arc ends and the value readout, reading as spilling OUT of the bowl
        // rather than sitting in it. r60 tucks both ends inside the band.
        // valueY nudged down so the readout clears that same bottom label pair.
        cfg: { rOut: 98, rMajIn: 84, rMinIn: 90, rNum: 60, majCount: 11, minorPer: 1, labels: [] },
        face: false, needleLen: 86, bandR: 101, valueY: 198, unitY: 218, valueSize: 30,
        labelsOverNeedle: true, needleInsideLabels: true,
    }, null, null);
}

/** Speedometer — 240° dome face; needle + readout recolour vs target. (board g2) */
export function renderSpeedometer(ctx: GaugeRenderCtx): void {
    const t = galleryTokens(ctx.theme);
    const st = stateVsTarget(ctx.value, ctx.target, ctx.lowerIsBetter);
    const clr = st === "succ" ? t.sg : st === "warn" ? t.sa : st === "dang" ? t.sm : null;
    renderDial(ctx, {
        designW: 250, designH: 224, cx: 125, cy: 122, a0: 210, span: 240,
        cfg: { rOut: 104, rMajIn: 88, rMinIn: 95, rNum: 74, majCount: 7, minorPer: 3, labels: [] },
        face: true, needleLen: 92, bandR: 104, valueY: 188, unitY: 210, valueSize: 22,
    }, null, clr);
}

/** Tachometer — 240° dome face + redline band from the danger zone. (board g3) */
export function renderTachometer(ctx: GaugeRenderCtx): void {
    renderDial(ctx, {
        designW: 250, designH: 200, cx: 125, cy: 122, a0: 210, span: 240,
        cfg: { rOut: 104, rMajIn: 88, rMinIn: 95, rNum: 74, majCount: 9, minorPer: 1, labels: [] },
        face: true, needleLen: 92, bandR: 107, valueY: 164, unitY: 182, valueSize: 30,
    }, null, null);
}
