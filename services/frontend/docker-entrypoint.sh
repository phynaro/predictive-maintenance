#!/bin/sh
set -e
# Named volume for node_modules can drift from package-lock.json after dependency changes.
STAMP="/app/node_modules/.package-lock.sha"
HASH=$(sha256sum /app/package-lock.json 2>/dev/null | cut -d' ' -f1)
if [ ! -f "$STAMP" ] || [ "$(cat "$STAMP")" != "$HASH" ]; then
  echo "Installing frontend dependencies (package-lock changed)..."
  npm ci
  echo "$HASH" > "$STAMP"
fi
exec "$@"
