#!/usr/bin/env bash
set -euo pipefail

# Read only the protected access journal. No HTTP endpoint or budget access.
service=actual-budget
if [[ ${1:-} == --chiara ]]; then
  service=actual-budget-chiara
  shift
fi
exec docker exec -e NODE_OPTIONS= "raspberry-server-${service}-1" node /opt/actual-access.cjs "$@"
