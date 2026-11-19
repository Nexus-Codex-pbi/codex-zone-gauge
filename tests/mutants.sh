#!/usr/bin/env bash
# Mutants for the real-scrollbar fix round 1 (M1), the title-height fix round 2 (MT*) and fix round 3 (MF*). Each mutant reverts ONE fix line in a throw-away git-archive copy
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
ONLY="${ZG_MUTANTS:-}"  # optional: comma-separated name prefixes to run (e.g. ZG_MUTANTS=MF)
MUTANTS=(
  "M1-svg-display-block|style/visual.less|\\n    display: block;\\n|\\n|--cases standards/default/pressureDial__335x211__title-off,standards/default/state-empty__211x154__light"
  # fix round 2 (title fitted against the card height); "lit:" = literal anchor, src/visual.ts
  "MT1-height-check|src/visual.ts|lit:return box.y + box.height <= height + 0.5;|return true;|--titles --cases standards/default/title72__pressureDial__90x60__short"
  "MT2-gauge-min-room|src/visual.ts|lit:Math.floor(height - TITLE_GAUGE_MIN - 4 - titleSpacing)|Math.floor(height - 4 - titleSpacing)|--titles --cases standards/default/title72__pressureDial__90x60__short"
  "MT3-min-size-floor|src/visual.ts|lit:size >= TITLE_MIN_SIZE;|size >= 1;|--titles --cases quirks/default/title72__pressureDial__120x80__short__spacing40"
  "MT4-loop-full-text|src/visual.ts|lit:.style(\"font-size\", size + \"px\").text(titleCfg.titleText.value);|.style(\"font-size\", size + \"px\");|--titles --cases standards/default/title72__pressureDial__120x80__long"
  "MT5-loop-width-fit|src/visual.ts|lit:                        fitLabel(this.titleEl, Math.max(1, width - 16));\\n                        if (titleFits())|                        if (titleFits())|--titles --cases standards/default/title72__pressureDial__120x80__long"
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
  "MF6c-percent-tick-no-overflow|src/visual.ts|lit:if (modelIsPercent && !isFinite(shown) && isFinite(v)) return formatModelNumber(v, \"0%\", this.host.locale);||formats F6c fmt-percent__huge__dpmodel__pressureDial__617x335"
  "MF3a-fit-on-ink|src/visual.ts|lit:return this.titleInkBottom(titleNode) <= height + 0.5;|return false;|parity title53__pressureDial__126x60__W,title72__speedometer__120x80__long"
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
      ZG_OUT="$dir/out" python3 "$REPO/tests/formats.py" --rule "$rule" --show "$filter" >"$dir/gate.log" 2>&1; rc=$?
      verdict=$(grep -m1 '^FORMATS' "$dir/gate.log" || true)
      clean='(0 harness errors)' ;;
    "parity "*)
      ZG_OUT="$dir/out" python3 "$REPO/tests/legacy_parity.py" --titles --cases "${gate#parity }" >"$dir/gate.log" 2>&1; rc=$?
      verdict=$(grep -m1 '^PARITY titles' "$dir/gate.log" || true)
      clean=' 0 findings' ;;
    *)
      # shellcheck disable=SC2086
      ZG_OUT="$dir/out" python3 "$REPO/tests/scrollbars.py" --bundle head $gate >"$dir/gate.log" 2>&1; rc=$?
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
