#!/bin/sh
# 1-command local quickstart for Simulora (single PostgreSQL RLS architecture).
# Generates strong local secrets in .env automatically if missing, starts the stack,
# and prints your browser URL plus the one-time setup code for the first account.
#
# Usage:
#   ./scripts/quickstart.sh                # build locally and start
#   ./scripts/quickstart.sh --prebuilt     # pull prebuilt multi-arch GHCR images (no build)
#   ./scripts/quickstart.sh --examples     # also start the live Odoo 18 + Workforce + TMS demo
set -eu
cd "$(dirname "$0")/.."

prebuilt=
examples=
for arg in "$@"; do
  case "$arg" in
    --prebuilt) prebuilt=yes ;;
    --examples) examples=yes ;;
    -h|--help) sed -n '2,10s/^# *//p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; sed -n '6,10s/^# *//p' "$0" >&2; exit 2 ;;
  esac
done

if ! docker info >/dev/null 2>&1; then
  colima_sock="${HOME}/.colima/default/docker.sock"
  if [ -S "$colima_sock" ]; then
    export DOCKER_HOST="unix://${colima_sock}"
  elif command -v colima >/dev/null 2>&1; then
    echo "Starting Colima..."
    colima start
    if [ -S "$colima_sock" ] && ! docker info >/dev/null 2>&1; then
      export DOCKER_HOST="unix://${colima_sock}"
    fi
  fi
  if ! docker info >/dev/null 2>&1; then
    echo "Docker is not running or not reachable (active context: $(docker context show 2>/dev/null || echo unknown))." >&2
    echo "If using Colima, run: docker context use colima" >&2
    exit 1
  fi
fi

rand_hex() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 24
  else
    python3 -c "import secrets; print(secrets.token_hex(24))"
  fi
}

rand_fernet() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -base64 32 | tr '+/' '-_'
  else
    python3 -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
  fi
}

if [ ! -f .env ]; then
  echo "Creating .env with strong random local secrets..."
  umask 077
  cat > .env <<EOF
# Generated automatically by scripts/quickstart.sh — keep a copy of SECRET_KEY!
POSTGRES_PASSWORD=$(rand_hex)
APP_DB_PASSWORD=$(rand_hex)
SECRET_KEY=$(rand_fernet)
# SIMULORA_PORT=8080
# PUBLIC_URL=https://plan.example.org
# BLOCK_PRIVATE_NETWORKS=true
EOF
fi

if [ -n "$prebuilt" ]; then
  if [ -n "$examples" ]; then
    compose() { docker compose -f compose.yaml -f compose.quickstart.yaml -f compose.demo.yaml "$@"; }
  else
    compose() { docker compose -f compose.yaml -f compose.quickstart.yaml "$@"; }
  fi
  echo "Pulling prebuilt Simulora images and starting stack..."
  compose up -d --wait api worker connectors
else
  if [ -n "$examples" ]; then
    compose() { docker compose -f compose.yaml -f compose.demo.yaml "$@"; }
  else
    compose() { docker compose -f compose.yaml "$@"; }
  fi
  echo "Building and starting Simulora..."
  compose up -d --build --wait api worker connectors
fi

if [ -n "$examples" ]; then
  echo "Starting live Odoo 18 + Workforce + TMS demo systems (first start takes ~3 minutes)..."
  compose up -d --wait erp example-systems
  compose run --rm example-data
fi

port=$(compose port api 8000 | sed 's/.*://')
echo ""
echo "Simulora is ready: http://localhost:${port}"
echo "API docs:          http://localhost:${port}/docs"
code=$(compose logs api 2>/dev/null | grep "setup code" | tail -n 1 || true)
if [ -n "$code" ]; then
  echo ""
  echo "First-account setup code:"
  echo "  $code"
fi
