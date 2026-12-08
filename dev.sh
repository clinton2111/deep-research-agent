#!/usr/bin/env bash

set -euo pipefail

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$project_root"

if ! command -v docker >/dev/null 2>&1; then
  printf 'Docker is required to start the local app.\n' >&2
  exit 1
fi

docker compose up --build
