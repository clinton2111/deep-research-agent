#!/usr/bin/env bash

set -euo pipefail

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$project_root"

for command_name in docker uv bun node; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    printf '%s is required to start the local app.\n' "$command_name" >&2
    exit 1
  fi
done

if [[ ! -d frontend/node_modules ]]; then
  printf 'Install frontend dependencies first: cd frontend && bun install --frozen-lockfile\n' >&2
  exit 1
fi

docker compose up -d redis

api_pid=''
frontend_pid=''

cleanup() {
  trap - EXIT INT TERM
  printf '\nStopping local app servers...\n'
  [[ -z "$api_pid" ]] || kill "$api_pid" 2>/dev/null || true
  [[ -z "$frontend_pid" ]] || kill "$frontend_pid" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

uv run uvicorn deep_research_agent.api:app --host 127.0.0.1 --port 8000 --reload &
api_pid=$!

(cd frontend && bun run dev) &
frontend_pid=$!

printf 'API: http://127.0.0.1:8000/docs\nFrontend: http://localhost:3000\nPress Ctrl+C to stop the app servers. Redis stays running.\n'
wait -n "$api_pid" "$frontend_pid"
