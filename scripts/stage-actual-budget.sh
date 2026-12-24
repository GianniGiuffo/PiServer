#!/usr/bin/env bash
# Stage both server databases and user files before the encrypted state backup.
set -euo pipefail
umask 077
stage=${1:?Usage: stage-actual-budget.sh EMPTY_DIRECTORY}
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
compose=(docker compose --project-directory "$repo" -f "$repo/compose.yaml")
resume=
resume_actual() {
  if [[ -n $resume ]]; then
    "${compose[@]}" start "$resume" || echo "WARNING: $resume needs a manual restart." >&2
  fi
}
trap resume_actual EXIT

for service in actual-budget actual-budget-chiara; do
  dest=$stage/$service
  mkdir -m 0700 -- "$dest"
  running=$("${compose[@]}" ps --status running --services "$service")
  if [[ $running == "$service" ]]; then
    resume=$service
    "${compose[@]}" stop "$service"
  fi
  "${compose[@]}" cp "$service:/data/." "$dest/"
  if [[ -n $resume ]]; then
    "${compose[@]}" start "$service"
    resume=
  fi
  if [[ ! -s $dest/server-files/account.sqlite || ! -d $dest/user-files ]]; then
    echo "Incomplete Actual Budget backup for $service." >&2
    exit 1
  fi
done
