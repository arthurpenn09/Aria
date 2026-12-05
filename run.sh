#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

echo "=== Starting Aria ==="

# Build frontend if dist doesn't exist
if [ ! -d "$DIR/frontend/dist" ]; then
    echo "Building frontend static bundle..."
    cd "$DIR/frontend"
    npm run build
    cd "$DIR"
fi

if [ -f "$DIR/.venv/bin/activate" ]; then
    source "$DIR/.venv/bin/activate"
elif [ -f "$DIR/backend/.venv/bin/activate" ]; then
    source "$DIR/backend/.venv/bin/activate"
else
    echo "No virtualenv found. Create one with: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
    exit 1
fi

PORT=${PORT:-8000}
HOST=${HOST:-127.0.0.1}

echo "Aria listening at http://localhost:$PORT"
echo "There is no login. Keep HOST on localhost unless you add your own access control."
exec uvicorn main:app --app-dir "$DIR/backend" --host "$HOST" --port "$PORT"
