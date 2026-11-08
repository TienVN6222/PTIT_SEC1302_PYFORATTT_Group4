#!/usr/bin/env python3
"""Read-only prerequisite checks for B1/B2/B3 LIVE mode (no resource changes)."""
from __future__ import annotations
import argparse
import importlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

AUDIT_PATH = "/var/log/kubernetes/kube-apiserver-audit.log"


def report(state: str, message: str) -> None:
    print(f"[{state}] {message}", flush=True)


def check(args: argparse.Namespace) -> int:
    problems = []
    try:
        from kubernetes import client, config
        report("OK", "Kubernetes Python Client installed")
    except ImportError:
        report("FAIL", "Missing kubernetes client. Install: python3 -m pip install -r requirements.txt")
        return 1

    try:
        try:
            config.load_kube_config()
        except config.config_exception.ConfigException:
            config.load_incluster_config()
        api = client.CoreV1Api()
        api.list_pod_for_all_namespaces(limit=1, _request_timeout=args.timeout)
        report("OK", "Kubernetes API reachable; list Pods cluster-wide authorized (B1/B2)")
        if not args.no_k8s_events:
            api.list_event_for_all_namespaces(limit=1, _request_timeout=args.timeout)
            report("OK", "Kubernetes Event API readable (B1)")
    except Exception as exc:
        report("FAIL", f"Kubernetes API/RBAC check failed: {type(exc).__name__}: {exc}")
        problems.append("API client connection and RBAC list/watch permissions")

    if args.audit_source == "docker":
        if not shutil.which("docker"):
            report("FAIL", "docker command not found. Run on Kind Docker host, or use --audit-source file")
            problems.append("Docker CLI unavailable")
        else:
            try:
                proc = subprocess.run(
                    ["docker", "exec", args.audit_node, "test", "-r", AUDIT_PATH],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, timeout=args.timeout, check=False,
                )
                if proc.returncode:
                    report("FAIL", f"Audit path not readable in {args.audit_node} (docker exec exit {proc.returncode})")
                    problems.append("audit log not mounted or node not accessible")
                else:
                    report("OK", f"Audit log readable in Docker node: {args.audit_node} (B3)")
            except (OSError, subprocess.TimeoutExpired) as exc:
                report("FAIL", f"Cannot access audit node: {exc}")
                problems.append("audit Docker access")
    elif args.audit_source == "file":
        if args.audit_file and Path(args.audit_file).is_file() and os.access(args.audit_file, os.R_OK):
            report("OK", f"Audit file is readable: {args.audit_file} (B3)")
        else:
            report("FAIL", "--audit-source file requires a readable --audit-file")
            problems.append("audit file unavailable")
    else:
        report("FAIL", "--audit-source none disables B3 detection")
        problems.append("audit source not configured")
    report("NOTE", "Check confirms readability only; it does NOT prove pods/exec is captured by audit policy")
    if problems:
        report("RESULT", f"NOT READY: {len(problems)} problem(s) found")
        return 1
    report("RESULT", "PREREQUISITES LOOK READY; test real Pod creation + exec next")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check B1/B2/B3 LIVE prerequisites, read-only")
    parser.add_argument("--audit-source", choices=("docker", "file", "none"), default="docker")
    parser.add_argument("--audit-node", default="security-lab-control-plane")
    parser.add_argument("--audit-file")
    parser.add_argument("--no-k8s-events", action="store_true")
    parser.add_argument("--timeout", type=int, default=8)
    return check(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
