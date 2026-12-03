"""Let pytest import every team member's package from the repo root.

mini_siem/ and ui/ live in Dashboard_Collector/Mini_SOC (Truong Hai),
detection_engine/ at the root (Vu Anh), responder/ and attack_sim/ at the root.
Scripts get the same paths from PYTHONPATH (see scripts/env.sh).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "Dashboard_Collector" / "Mini_SOC"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
