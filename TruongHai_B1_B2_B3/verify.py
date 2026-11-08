#!/usr/bin/env python3
"""Run actual unit tests + replay + auto-demo; print measured results only."""
from __future__ import annotations
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from run_demo import run_demo
from watcher import DetectionPipeline, _jsonl_records

ROOT = Path(__file__).resolve().parent


def main() -> int:
    suite = unittest.defaultTestLoader.discover(start_dir=str(ROOT / "tests"), pattern="test_*.py")
    stream = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()):
        result = unittest.TextTestRunner(stream=stream, verbosity=1).run(suite)
    print(f"Unit tests: {result.testsRun - len(result.failures) - len(result.errors)}/{result.testsRun} "
          f"{'PASS' if result.wasSuccessful() else 'FAIL'}")
    if not result.wasSuccessful():
        print(stream.getvalue())
        return 1

    with tempfile.TemporaryDirectory() as temp:
        pipe = DetectionPipeline(Path(temp) / "replay", execution_mode="REPLAY", show_alerts=False)
        for event in _jsonl_records(ROOT / "fixtures/pods.jsonl"):
            pipe.process_pod_event(event)
        for audit in _jsonl_records(ROOT / "fixtures/audit.jsonl"):
            pipe.process_audit_event(audit)
        replay_ok = pipe.by_rule == {"B2": 2, "B3": 1} and pipe.alert_count == 3
        print(f"Replay: B2={pipe.by_rule['B2']}, B3={pipe.by_rule['B3']}, "
              f"alerts={pipe.alert_count} -> {'PASS' if replay_ok else 'FAIL'}")

        with contextlib.redirect_stdout(io.StringIO()):
            demo_ok, path = run_demo(output_dir=Path(temp) / "demo", delay=0, verbose=False)
        measured = json.loads((path / "acceptance.json").read_text(encoding="utf8"))
        print(f"7-step auto demo: events={measured['counts']['events_written']}, "
              f"alerts={measured['counts']['alerts']} -> {'PASS' if demo_ok else 'FAIL'}")
        success = replay_ok and demo_ok
        print("Overall:", "PASS (OFFLINE ONLY)" if success else "FAIL")
        return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
