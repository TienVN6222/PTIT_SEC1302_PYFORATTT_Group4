#!/usr/bin/env bash
# Start the Mini SIEM pipeline in the background:
#   collector -> (detection engine inside collector) -> responder bridge -> dashboard
# Usage:  DEMO_MODE=on scripts/start_all.sh     (on = really pause the Deployment)
#         scripts/start_all.sh                  (default off = dry-run, only logs)
set -euo pipefail
cd "$(dirname "$0")/.."
DEMO=${DEMO_MODE:-off}
PORT=${DASHBOARD_PORT:-8502}
DB=${SIEM_DB:-data/mini_siem.db}
mkdir -p data run
source scripts/env.sh

start() {
  local name=$1; shift
  if [ -f "run/$name.pid" ] && kill -0 "$(cat "run/$name.pid")" 2>/dev/null; then
    echo "$name already running (pid $(cat "run/$name.pid"))"; return
  fi
  nohup "$@" >"data/$name.log" 2>&1 &
  echo $! >"run/$name.pid"
  echo "started $name (pid $!, log data/$name.log)"
}

start collector .venv/bin/python -m mini_siem.collector --db "$DB" \
  --namespaces demo --selector app=ping-web --interval 5
start bridge env DEMO_MODE="$DEMO" .venv/bin/python -m responder.bridge --db "$DB" run
start dashboard env SIEM_DB="$DB" .venv/bin/streamlit run Dashboard_Collector/Mini_SOC/ui/app.py \
  --server.address 127.0.0.1 --server.port "$PORT" --server.headless true
echo "responder mode: DEMO_MODE=$DEMO   dashboard: http://127.0.0.1:$PORT"
