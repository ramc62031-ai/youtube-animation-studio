#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${STUDIO_PORT:-8000}"
HOST="${STUDIO_HOST:-127.0.0.1}"

if [ -f "${ROOT_DIR}/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "${ROOT_DIR}/.env"
  set +a
fi

cd "${ROOT_DIR}/backend"
echo "Starting Autonomous YouTube 3D Animation AI Studio on http://${HOST}:${PORT}"
exec python3 -m uvicorn app.main:app --host "${HOST}" --port "${PORT}"
