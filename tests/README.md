# Zone Gauge test harness

Headless checks for the real-scrollbar round (fix round 1) and the title-height round (fix round 2).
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
| `python3 tests/scrollbars.py --titles [--build]` | Title matrix (fix round 2): title size 14/40/72/96/144 x tiles 90x60, 120x80, 110x420, 300x200, 617x335, 1280x720 x six styles x short ("g") / long title, plus 8 drop-path cases with 40 px Space Below Title, both pages. S1-S4 plus T1 the title's glyph box (ascent + descent) is inside the card, T2 a drawn title keeps the full text as aria-label and data-full-text, T3 a title left out is in the tooltip items and the visual's aria-label, T4 a title resized or left out leaves the gauge at least 8 px painted height (a default 14 px title on the 60 px tile leaves the segmented meter 9.07 px) and is never drawn below 8 px, T5 a title is left out only when an 8 px title could not leave the gauge 32 px, T6 a shortened title is cut only as far as the width needs |
| `python3 tests/scrollbars.py --plant` | Planted controls (includes a title forced 20 px below the tile); every plant must be caught |
| `python3 tests/legacy_parity.py [--build]` | 216 cases, head vs main vs the newest production package, quirks (scrollbars hidden) and standards (real scrollbars); differences only where `registered_deltas.json` names them |
| `python3 tests/legacy_parity.py --titles [--build]` | Title matrix, quirks, scrollbars hidden, head vs main: a render may differ only if registered in a `"matrix": "titles"` group AND main's title glyph box was measured outside the card in that render |
| `bash tests/mutants.sh` | One mutant per fix line in a git-archive copy of HEAD; every mutant must be killed, with no harness errors |

All runners use at most 2 headless Chromium (`--jobs` is capped at 2). Remove `tests/__pycache__` after a run.
