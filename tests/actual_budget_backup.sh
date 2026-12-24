#!/usr/bin/env bash
# No Docker daemon or real budget data needed.
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export calls=$tmp/calls
docker() {
  [[ $1 == compose && $2 == --project-directory && $4 == -f ]] || return 1
  shift 5
  case $1 in
    ps) if [[ ${!#} != "${offline:-}" ]]; then echo "${!#}"; fi ;;
    start|stop) echo "$1 $2" >> "$calls" ;;
    cp)
      echo "cp $2" >> "$calls"
      [[ $2 != "${fail:-}:/data/." ]] || return 23
      mkdir -p "$3/server-files" "$3/user-files"
      if [[ $2 != "${incomplete:-}:/data/." ]]; then
        echo "$2" > "$3/server-files/account.sqlite"
      fi ;;
    *) return 1 ;;
  esac
}
export -f docker
stage() {
  : > "$calls"
  mkdir "$tmp/$1"
  bash "$repo/scripts/stage-actual-budget.sh" "$tmp/$1"
}
stage both
for svc in actual-budget actual-budget-chiara; do
  grep -Fxq "$svc:/data/." "$tmp/both/$svc/server-files/account.sqlite"
done
diff -u - "$calls" <<'EXPECTED'
stop actual-budget
cp actual-budget:/data/.
start actual-budget
stop actual-budget-chiara
cp actual-budget-chiara:/data/.
start actual-budget-chiara
EXPECTED
offline=actual-budget stage stopped
if grep -Eq '^(stop|start) actual-budget$' "$calls"; then exit 1; fi
if fail=actual-budget-chiara stage failure; then exit 1; fi
[[ $(tail -1 "$calls") == "start actual-budget-chiara" ]]
if incomplete=actual-budget stage missing; then exit 1; fi
[[ $(tail -1 "$calls") == "start actual-budget" ]]
echo "Actual Budget staging tests passed."
