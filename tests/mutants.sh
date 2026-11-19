#!/usr/bin/env bash
# Mutants for the real-scrollbar fix round 1. Each mutant reverts ONE fix line in a throw-away git-archive copy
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
MUTANTS=(
  "M1-svg-display-block|style/visual.less|\\n    display: block;\\n|\\n|--cases standards/default/pressureDial__335x211__title-off,standards/default/state-empty__211x154__light"
)

killed=0; survived=0; errors=0
for m in "${MUTANTS[@]}"; do
  IFS='|' read -r name file find repl gate <<<"$m"
  dir="$WORK/$name"; mkdir -p "$dir/src"
  git -C "$REPO" archive HEAD | tar -x -C "$dir/src"
  ln -s "$REPO/node_modules" "$dir/src/node_modules"
  if ! python3 - "$dir/src/$file" "$find" "$repl" <<'EOF'
import re, sys
path, find, repl = sys.argv[1], sys.argv[2].encode().decode('unicode_escape'), sys.argv[3].encode().decode('unicode_escape')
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
  # shellcheck disable=SC2086
  ZG_OUT="$dir/out" python3 "$REPO/tests/scrollbars.py" --bundle head $gate >"$dir/gate.log" 2>&1
  rc=$?
  verdict=$(grep -m1 '^SCROLLBARS' "$dir/gate.log" || true)
  if [ -z "$verdict" ] || ! grep -q ', 0 harness errors' <<<"$verdict"; then
    echo "MUTANT $name: HARNESS ERROR (gate gave no clean verdict: ${verdict:-none})"; errors=$((errors+1)); continue; fi
  if [ $rc -ne 0 ]; then echo "MUTANT $name: KILLED ($verdict)"; killed=$((killed+1))
  else echo "MUTANT $name: SURVIVED ($verdict)"; survived=$((survived+1)); fi
done
rm -rf "$REPO/tests/__pycache__"
echo "MUTANTS: $killed killed, $survived survived, $errors harness errors"
[ "$survived" -eq 0 ] && [ "$errors" -eq 0 ]
