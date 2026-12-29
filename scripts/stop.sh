#!/bin/sh
# Stop or-simul and its example systems. Nothing is deleted, and a plan that is being made continues after the next start.
# Colima holds most of the memory. It is stopped too, unless other containers are using it.
#   scripts/stop.sh        leave Colima on if other containers are running
#   scripts/stop.sh --all  stop Colima anyway, and those containers with it
set -eu
cd "$(dirname "$0")/.."

all=
case "${1:-}" in
  "") ;;
  --all) all=yes ;;
  *) sed -n '2,5s/^# *//p' "$0"; exit 2 ;;
esac

if ! docker info >/dev/null 2>&1; then
  echo "Docker is not running, so or-simul is not either."
  exit 0
fi

echo "Stopping or-simul. This can take a minute while a plan is being made."
docker compose -f compose.yaml -f compose.demo.yaml stop

if ! command -v colima >/dev/null || [ "$(docker context show)" != colima ]; then
  exit 0
fi
others=$(docker ps --format '{{.Names}}')
if [ -n "$others" ] && [ -z "$all" ]; then
  echo "Colima stays on, because these containers are running:"
  echo "$others" | sed 's/^/  /'
  echo "To stop them and Colima as well: scripts/stop.sh --all"
  exit 0
fi
[ -z "$others" ] || echo "Also stopping:" $others
colima stop
