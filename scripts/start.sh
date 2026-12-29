#!/bin/sh
# Start or-simul, and Colima first if it is not running.
#   scripts/start.sh             the app
#   scripts/start.sh --examples  also the example ERP, workforce planner and TMS, with their dates moved to next week
set -eu
cd "$(dirname "$0")/.."

examples=
case "${1:-}" in
  "") ;;
  --examples) examples=yes ;;
  *) sed -n '2,4s/^# *//p' "$0"; exit 2 ;;
esac

if ! docker info >/dev/null 2>&1; then
  if ! command -v colima >/dev/null || [ "$(docker context show)" != colima ]; then
    echo "Docker is not running. Start it, then try again." >&2
    exit 1
  fi
  echo "Starting Colima. Other containers that were running when it stopped may start too."
  colima start
fi

compose() { docker compose -f compose.yaml -f compose.demo.yaml "$@"; }

echo "Starting or-simul"
compose up -d --wait api worker connectors
if [ -n "$examples" ]; then
  echo "Starting the example systems. The very first time takes a few minutes."
  compose up -d --wait erp example-systems
  compose run --rm example-data
fi
echo "Ready: http://localhost:$(compose port api 8000 | sed 's/.*://')"
