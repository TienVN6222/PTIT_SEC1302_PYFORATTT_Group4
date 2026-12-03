#!/usr/bin/env bash
# Stop everything started by start_all.sh
cd "$(dirname "$0")/.."
for name in dashboard bridge collector; do
  if [ -f "run/$name.pid" ]; then
    kill "$(cat "run/$name.pid")" 2>/dev/null && echo "stopped $name" || echo "$name not running"
    rm -f "run/$name.pid"
  fi
done
