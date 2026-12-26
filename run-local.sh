#!/bin/sh
# PlayHub on this machine: http://localhost:8540 (from Windows: http://<the WSL address>:8540).
# Its data is in a workspace of its own, outside the repository. A world to come in from:
#
#   NEST_PLAYHUB__VOUCH__VOUCH_FROM="voievodate-alfa | Voievodate | http://localhost:8541/playhub/ask | on | the Alfa world" \
#   NEST_PLAYHUB__VOUCH__KEYS="voievodate-alfa=<the key of both>" \
#   NEST_PLAYHUB__PLAYHUB_SITE__WORLD_URLS="voievodate = http://localhost:8541" ./run-local.sh
#
# The team: uv run nest auth create-user . <email> --role admin  (with the same NEST_APP_WORKSPACE)
set -eu
cd "$(dirname "$0")"
export NEST_APP_WORKSPACE="${NEST_APP_WORKSPACE:-$(cd .. && pwd)/.work/playhub-ws}"
export NEST_PLAYHUB__PLAYHUB_SITE__ADDRESS="${NEST_PLAYHUB__PLAYHUB_SITE__ADDRESS:-http://localhost:${PORT:-8540}}"  # a poll sent to a room
mkdir -p "$NEST_APP_WORKSPACE"
exec ${NEST:-uv run nest} run . --host 0.0.0.0 --port "${PORT:-8540}"
