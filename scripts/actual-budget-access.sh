#!/usr/bin/env bash
set -euo pipefail

# Read only the protected access journal. No HTTP endpoint or budget access.
exec docker exec -e NODE_OPTIONS= raspberry-server-actual-budget-1 node /opt/actual-access.cjs "$@"
