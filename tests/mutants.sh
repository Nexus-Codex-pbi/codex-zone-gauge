#!/usr/bin/env bash
# Mutants for the real-scrollbar fix round 1 (M1), the title-height fix round 2 (MT*), fix round 3 (MF*), round 6 (MX1, MR*, MP*), Desktop round 3 (MN1, MH1) and desk10b (MN2, MN3, MB1). Each mutant reverts ONE fix line in a throw-away git-archive copy
# of HEAD (the working tree is never touched), rebuilds the harness bundle from that copy and runs the gate
# that must catch it. A mutant SURVIVES when the gate passes; a HARNESS ERROR is a mutant whose edit anchor is
# missing, whose edit changed nothing, whose bundle failed to build, or whose gate died without a verdict.
#   ZG_OUT=... bash tests/mutants.sh
# Prints "MUTANTS: N killed, S survived, E harness errors" and exits 1 unless S == 0 and E == 0.
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${ZG_OUT:?set ZG_OUT}"
WORK="$OUT/mutants"
rm -rf "$WORK"; mkdir -p "$WORK"

# name | file | python regex to find (must match exactly once) | replacement | gate args (scrollbars.py)
JOBS="${ZG_JOBS:-2}"  # headless Chromium per gate (ZG_JOBS=1 when another agent shares the machine)
ONLY="${ZG_MUTANTS:-}"  # optional: comma-separated name prefixes to run (e.g. ZG_MUTANTS=MF)
MUTANTS=(
  "M1-svg-display-block|style/visual.less|\\n    display: block;\\n|\\n|--cases standards/default/pressureDial__335x211__title-off,standards/default/state-empty__211x154__light"
  # fix round 2 (title fitted against the card height); "lit:" = literal anchor, src/visual.ts
  # MT1-height-check retired in round 6: its anchor (the box-height check) was rewritten by fix round 3's ink rule
  "MT2-gauge-min-room|src/visual.ts|lit:Math.floor(height - TITLE_GAUGE_MIN - 4 - titleSpacing)|Math.floor(height - 4 - titleSpacing)|--titles --cases standards/default/title72__pressureDial__90x60__short"
  "MT3-min-size-floor|src/visual.ts|lit:size >= TITLE_MIN_SIZE;|size >= 1;|--titles --cases quirks/default/title72__pressureDial__120x80__short__spacing40"
  "MT4-loop-full-text|src/visual.ts|lit:.style(\"font-size\", size + \"px\").text(titleCfg.titleText.value);|.style(\"font-size\", size + \"px\");|--titles --cases standards/default/title72__pressureDial__90x60__long"
  "MT5-loop-width-fit|src/visual.ts|lit:                        fitLabel(this.titleEl, Math.max(1, width - 16));\\n                        if (titleFits())|                        if (titleFits())|--titles --cases standards/default/title72__pressureDial__90x60__long"
  "MT6-drawn-size|src/visual.ts|lit:titleDrawnSize = size; ||--titles --cases standards/default/title72__pressureDial__90x60__short"
  "MT7-found-not-dropped|src/visual.ts|lit:titleDropped = false; break;|break;|--titles --cases standards/default/title72__pressureDial__90x60__short"
  "MT8-dropped-until-found|src/visual.ts|lit:                    titleDropped = true;\\n||--titles --cases quirks/default/title72__pressureDial__120x80__short__spacing40"
  "MT9-hide-dropped|src/visual.ts|lit:if (titleDropped) this.titleEl.style(\"display\", \"none\");||--titles --cases quirks/default/title72__pressureDial__120x80__short__spacing40"
  "MT10-no-room-for-dropped|src/visual.ts|lit:const titleHeight = titleShown ?|const titleHeight = showTitle ?|--titles --cases quirks/default/title72__pressureDial__120x80__short__spacing40"
  "MT11-dropped-in-tooltip|src/visual.ts|lit:if (titleDropped) this.currentTooltipItems.unshift|if (false) this.currentTooltipItems.unshift|--titles --cases quirks/default/title72__pressureDial__120x80__short__spacing40"
  # fix round 3. Gate "formats RULE FILTER" runs tests/formats.py --rule RULE --show FILTER (killed only by that named rule); "parity " runs legacy_parity.py --titles --cases <filter>.
  "MF2a-override-skips-literals|src/visual.ts|lit:const placeholder = (i: number): boolean => !literal[i] && |const placeholder = (i: number): boolean => |formats F2 units-digits__three__dp2"
  "MF2b-sections-from-shared-splitter|src/visual.ts|lit:return numericSections(format).map(section => {\n        const literal|return format.split(\";\").map(section => {\n        const literal|formats F2 quoted-semicolon__three__dp2"
  "MF2c-quoted-runs-are-literal|src/visual.ts|lit:for (let k = i; k <= Math.min(end, section.length - 1); k++) mask[k] = true;||formats F2 units-digits__three__dp2"
  "MF6a-caption-shown-once|src/visual.ts|lit:return numericSections(format).some(section => literalSpans(section).text.trim() === wanted);|return false;|formats F6a quoted-unit__caption-kg__dpmodel__pressureDial"
  # MF6c-percent-tick-no-overflow retired in round 6: its anchor went with the ticks-in-model-format change
  "MF3a-fit-on-ink|src/visual.ts|lit:return this.titleInkBottom(titleNode) <= height + 0.5;|return false;|parity title53__pressureDial__126x60__W,title72__speedometer__120x80__long"
  # round 6: one mutant per fix of rounds 3f05c2a (exponent threshold), ff49677 + a212174 (compact readout rule)
  # and 6fd011a (labels over the needle, $0 tick). Gate "formatsall FILTER" runs tests/formats.py --show FILTER
  # and is killed by any unapproved difference, head-rule failure or finding in those cases.
  "MX1-exponent-threshold|src/visual.ts|lit:Math.abs(n) >= 1e15 && (!format|Math.abs(n) >= 1e308 && (!format|formatsall fmt-empty__huge"
  "MR1-compact-only-at-8px-else-full|src/renderers/helpers.ts|lit:        sel.text(full).style(\"font-size\", size0);\n        fitText(sel, width, height);\n    }\n    const text = full;|        sel.attr(\"data-full-text\", full);\n        return;\n    }\n    const text = full;|formatsall fmt-currency__huge"
  "MR2-compact-1px-larger|src/renderers/helpers.ts|lit:compactPx - fullPx >= COMPACT_GAIN_PX|false|formats F6d fmt-currency__million"
  "MP1-labels-over-needle|src/renderers/dialFamily.ts|lit:        labelsOverNeedle: true, needleInsideLabels: true,|        needleInsideLabels: true,|formats F6f fmt-plain__three__dpmodel__pressureDial__617x335"
  "MP2-zero-tick-no-unit|src/visual.ts|lit:return tickUnit.divisor > 1 && v !== 0|return tickUnit.divisor > 1|formats F6e fmt-currency__huge"
  # desk5b: the readout's number is the FIRST number; digits inside the quoted words after it are words (F6b at 110x420)
  "MR3-number-is-the-first-number|src/renderers/helpers.ts|lit:const lastDigit = num ? num[0].length - 1 : -1;|const lastDigit = num ? text.search(/\\d[^\\d]*$/) : -1;|formatsall fmt-quoted-semicolon__three__dpmodel__pressureDial__110x420"
  # Desktop findings round 3 (b2de98d). Gate "needlehit FILTER" runs tests/needle_hit.py --show FILTER.
  "MN1-needle-inside-labels|src/renderers/dialFamily.ts|lit:labelsOverNeedle: true, needleInsideLabels: true,|labelsOverNeedle: true,|needlehit N1__pressureDial__400x300__value-1200000"
  "MH1-instrument-box-hit-target|src/visual.ts|lit:return box.width > 0 && box.height > 0|return false && box.width > 0 && box.height > 0|needlehit H1__pressureDial__400x300"
  # desk10b (owner's Desktop report on f661325)
  "MN2-needle-gap-not-stubby|src/renderers/dialFamily.ts|lit:export const NEEDLE_LABEL_GAP_PX = 2.25;|export const NEEDLE_LABEL_GAP_PX = 6;|needlehit N2__pressureDial__400x300"
  "MN3-needle-gap-at-least-2px|src/renderers/dialFamily.ts|lit:export const NEEDLE_LABEL_GAP_PX = 2.25;|export const NEEDLE_LABEL_GAP_PX = 1;|needlehit N2__pressureDial__400x300"
  # The 24c compact fallback now owns 75x200; 75x40 still exercises the Enlarge branch.
  "MB1-enlarge-not-blank|src/visual.ts|lit:this.renderEmpty(width, height, \"Visual_NoRoom\", 11);|this.gaugeGroup.style(\"display\", \"none\");|needlehit B1__pressureDial__75x40"
  "MF3b-ink-descent-not-font-descent|src/visual.ts|lit:metrics.actualBoundingBoxDescent;|metrics.fontBoundingBoxDescent;|parity title53__pressureDial__126x60__W,title72__speedometer__120x80__long"
)

killed=0; survived=0; errors=0
for m in "${MUTANTS[@]}"; do
  IFS='|' read -r name file find repl gate <<<"$m"
  if [ -n "$ONLY" ]; then keep=0; IFS=',' read -ra pre <<<"$ONLY"; for x in "${pre[@]}"; do [[ "$name" == "$x"* ]] && keep=1; done; [ $keep -eq 1 ] || continue; fi
  dir="$WORK/$name"; mkdir -p "$dir/src"
  git -C "$REPO" archive HEAD | tar -x -C "$dir/src"
  ln -s "$REPO/node_modules" "$dir/src/node_modules"
  if ! python3 - "$dir/src/$file" "$find" "$repl" <<'EOF'
import re, sys
path, find, repl = sys.argv[1], sys.argv[2].encode().decode('unicode_escape'), sys.argv[3].encode().decode('unicode_escape')
if find.startswith('lit:'):  # literal anchor (fix round 2): no regex escaping in the table
    find = re.escape(find[4:])
text = open(path).read()
n = len(re.findall(find, text))
if n != 1:
    sys.exit(f'anchor matched {n} times')
new = re.sub(find, lambda _m: repl, text)
if new == text:
    sys.exit('edit changed nothing')
open(path, 'w').write(new)
EOF
  then echo "MUTANT $name: HARNESS ERROR (anchor)"; errors=$((errors+1)); continue; fi
  if ! ZG_OUT="$dir/out" node "$dir/src/tests/build.cjs" >"$dir/build.log" 2>&1; then
    echo "MUTANT $name: HARNESS ERROR (build, see $dir/build.log)"; errors=$((errors+1)); continue; fi
  # type-only errors count as harness errors: tsc must stay clean on the mutated copy
  if ! (cd "$dir/src" && npx tsc --noEmit -p tsconfig.json >"$dir/tsc.log" 2>&1); then
    echo "MUTANT $name: HARNESS ERROR (tsc, see $dir/tsc.log)"; errors=$((errors+1)); continue; fi
  mkdir -p "$dir/out"; [ -d "$OUT/ref-main" ] && ln -sfn "$OUT/ref-main" "$dir/out/ref-main"
  case "$gate" in
    "formats "*)
      read -r _ rule filter <<<"$gate"
      ZG_OUT="$dir/out" python3 "$REPO/tests/formats.py" --jobs "$JOBS" --rule "$rule" --show "$filter" >"$dir/gate.log" 2>&1; rc=$?
      verdict=$(grep -m1 '^FORMATS' "$dir/gate.log" || true)
      clean='(0 harness errors)' ;;
    "formatsall "*)
      ZG_OUT="$dir/out" python3 "$REPO/tests/formats.py" --jobs "$JOBS" --show "${gate#formatsall }" >"$dir/gate.log" 2>&1; rc=$?
      verdict=$(grep -m1 '^FORMATS' "$dir/gate.log" || true)
      clean='(0 harness errors)' ;;
    "needlehit "*)
      ZG_OUT="$dir/out" python3 "$REPO/tests/needle_hit.py" --show "${gate#needlehit }" >"$dir/gate.log" 2>&1; rc=$?
      verdict=$(grep -m1 '^NEEDLE_HIT' "$dir/gate.log" || true)
      clean=' 0 harness errors' ;;
    "parity "*)
      ZG_OUT="$dir/out" python3 "$REPO/tests/legacy_parity.py" --jobs "$JOBS" --titles --cases "${gate#parity }" >"$dir/gate.log" 2>&1; rc=$?
      verdict=$(grep -m1 '^PARITY titles' "$dir/gate.log" || true)
      clean=' 0 findings' ;;
    *)
      # shellcheck disable=SC2086
      ZG_OUT="$dir/out" python3 "$REPO/tests/scrollbars.py" --jobs "$JOBS" --bundle head $gate >"$dir/gate.log" 2>&1; rc=$?
      verdict=$(grep -m1 '^SCROLLBARS' "$dir/gate.log" || true)
      clean=', 0 harness errors' ;;
  esac
  if [ -z "$verdict" ] || ! grep -qF -- "$clean" <<<"$verdict"; then
    echo "MUTANT $name: HARNESS ERROR (gate gave no clean verdict: ${verdict:-none})"; errors=$((errors+1)); continue; fi
  if [ $rc -ne 0 ]; then echo "MUTANT $name: KILLED ($verdict)"; killed=$((killed+1))
  else echo "MUTANT $name: SURVIVED ($verdict)"; survived=$((survived+1)); fi
done
rm -rf "$REPO/tests/__pycache__"
echo "MUTANTS: $killed killed, $survived survived, $errors harness errors"
[ "$survived" -eq 0 ] && [ "$errors" -eq 0 ]
