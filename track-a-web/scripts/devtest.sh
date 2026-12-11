#!/usr/bin/env sh
# Run backend tests with the Compose service settings and the current source tree.
set -eu
cd "$(dirname "$0")/.."
docker compose up -d --wait db
exec docker compose run --rm --no-deps --build \
  -v "$(pwd)/backend:/app/backend" -v "$(pwd)/protocol:/app/protocol:ro" \
  app python -m pytest -p no:cacheprovider "$@"
