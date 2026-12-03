# source scripts/env.sh  -> make every module importable from the repo root
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$ROOT:$ROOT/Dashboard_Collector/Mini_SOC${PYTHONPATH:+:$PYTHONPATH}"
