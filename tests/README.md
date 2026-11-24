# Zone Gauge test harness

Headless checks for the real-scrollbar round (fix round 1), the title-height round (fix round 2) and the number-format / title-ink round (fix round 3).
Everything runs against a mock Power BI host page (`host.js`) in Playwright Chromium; nothing is written
into the repo, `dist/` or a Sample folder.

## Setup (every command needs it)

```bash
export ZG_OUT=/some/scratch/dir        # bundles, references and JSON results go here; required
export ZG_CHROME=$HOME/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome   # optional, this is the default
node tests/build.cjs                   # builds the head bundle into $ZG_OUT/bundle (or pass --build below)
```

`scrollbars.py` and `legacy_parity.py` stop with a message naming the missing step when `ZG_OUT` is unset or
the head bundle has not been built. `--build` rebuilds the head bundle from the working tree first.
The `main` reference is built automatically from a `git archive` of `main` (cached per sha in `$ZG_OUT/ref-main`).
`build.cjs` is not a typecheck: run `npx tsc --noEmit -p tsconfig.json` separately.

## Commands

| Command | What it checks |
|---|---|
| `python3 tests/scrollbars.py [--build]` | Real-scrollbar gate, 216 cases x quirks/standards x default/40 px fonts (864 renders): S1 no scroll range, S2 text inside the card, S3 a shortened label ends in an ellipsis, S4 no render failure |
| `python3 tests/scrollbars.py --titles [--build]` | Title matrix (fix round 2): title size 14/40/72/96/144 x tiles 90x60, 120x80, 110x420, 300x200, 617x335, 1280x720 x six styles x short ("g") / long title, plus 8 drop-path cases with 40 px Space Below Title, both pages. S1-S4 plus T1 the title's painted ink (baseline -/+ the canvas ink ascent/descent of the shown text; the font box for an underlined title; fix round 3) is inside the card, and S2 judges the title the same way, T2 a drawn title keeps the full text as aria-label and data-full-text, T3 a title left out is in the tooltip items and the visual's aria-label, T4 a title resized or left out leaves the gauge at least 8 px painted height (a default 14 px title on the 60 px tile leaves the segmented meter 9.07 px) and is never drawn below 8 px, T5 a title is left out only when an 8 px title could not leave the gauge 32 px, T6 a shortened title is cut only as far as the width needs |
| `python3 tests/scrollbars.py --plant` | Planted controls (includes a title forced 20 px below the tile); every plant must be caught |
| `python3 tests/legacy_parity.py [--build]` | 216 cases, head vs main vs the newest production package, quirks (scrollbars hidden) and standards (real scrollbars); differences only where `registered_deltas.json` names them |
| `python3 tests/legacy_parity.py --titles [--build] [--cases SUBSTR,...]` | Title matrix (plus the `W` 53 px no-descender case), quirks, scrollbars hidden, head vs main: a render may differ only if registered in a `"matrix": "titles"` group AND main's title INK left the card in that render (screenshot with the title shown minus the same render with only the title hidden, on a viewport 200 px larger than the tile; fix round 3, the font box is no longer the measure) AND everything outside the title, the gauge fit transform and a left-out title's `Title:` accessible-name item equals main (UNEXPLAINED otherwise) |
| `python3 tests/legacy_parity.py --plant` | Planted controls for the parity rules: an aria-label change in a state case judged by the markup-only ZS1 rule (`state-empty__90x60__light`; desk13 retired the 60x40 pixel case, which draws "Enlarge…" under ZS2), in a ZT1-only progress-ring case and in a ZT5 Pressure Dial case (`"mask": "label-order"`: only where the scale labels sit in the draw order may differ; those cases also carry ZT6, `"mask": "label-order-needle-length"`: the needle polygon's points may differ as well, nothing else) (all must be UNEXPLAINED), and a registration of a title whose ink fitted on main (must be FITTED-ON-MAIN); each with an unplanted control (`PARITY PLANTS: 8/8`) |
| `python3 tests/formats.py [--build] [--show SUBSTR] [--rule F2]` | Number-format matrix (fix round 3): formats plain, default, currency, active / quoted / escaped percent, quoted units with digits, long unit, quoted semicolon, sections, empty x data (fraction, matching caption, 3, 0, negative, 1e307) x Decimal Places model/2, head vs main. Differences only in the approved classes (quoted text, quoted percent literal, finite huge percent, text-only zero section); escaped literals fail as UNAPPROVED (owner decision open). Head rules F1 one unit, F2 override leaves literal text, F6a caption once, F6b readout >= 8 px or ellipsis, F6c no Infinity tick; a rule hit in a render byte-identical to main is listed as legacy and does not fail |
| `bash tests/mutants.sh` | One mutant per fix line in a git-archive copy of HEAD; every mutant must be killed (by the named gate: scrollbars.py, `formats.py --rule <F*>`, or `legacy_parity.py --titles --cases`), with no harness errors. `ZG_MUTANTS=MF` runs only the fix round 3 mutants; `ZG_JOBS=1` runs every gate on one Chromium. Round 6 adds MX1 (exponent threshold), MR1/MR2 (compact readout: 8 px, or 1 px larger), MP1/MP2 (Pressure Dial labels over the needle, $0 tick), gate `formatsall FILTER` (any formats.py failure in those cases) and formats rules F6d (ruling 1's $1.23M example), F6e (no display unit on a zero label), F6f (Pressure Dial labels after the needle) |

All runners use at most 2 headless Chromium (`--jobs` is capped at 2). Remove `tests/__pycache__` after a run.

## Coordinator rulings, round desk5b (2026-11-24)

* The shorter Pressure Dial needle (e725e15: it ends inside the scale labels' ring) is accepted; it goes to the owner's Desktop pass and he may veto it.
* (Recorded for the suite) Now vs Then: review rule (c) retired for the Dumbbell; review sequence step 1 re-expected to a one-line title (owner rule).
* formats.py triage: F6b hits where main also drew the 1e307 readout under 8 px (or printed no number, "∞%") are re-expected when head draws the full Value no smaller than main (the number is never cut; every number through the shared formatter); the 8 plain/sections 1e307 renders are registered by name (`REGISTERED`); mutant MR3 guards the readout's number being its FIRST number (a quoted "kPa; ±0.5" after it is words, shortened at 8 px).

## Desktop 24c narrow Pressure Dial

Run `python3 tests/compact_readout.py --baseline <e350fad-bundle>/visual.js` after
building the head bundle. See [the 24c fix note](../docs/desktop-24c-compact-readout.md) for the
baseline reproduction, fixture and native Desktop retest.
