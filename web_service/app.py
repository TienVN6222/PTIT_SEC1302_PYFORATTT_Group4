import json
import os
import subprocess
from datetime import datetime, timezone
from ipaddress import IPv4Address
from threading import Lock

from flask import Flask, jsonify, request

app = Flask(__name__)

LAB_IP = IPv4Address("127.0.0.1")
LOG_LOCK = Lock()


@app.get("/health")
def health():
    return jsonify(service="ping-lab", status="ok"), 200


@app.get("/api/ping")
def ping():
    values = request.args.getlist("ip")
    if len(values) != 1:
        return jsonify(error="provide exactly one ip parameter"), 400

    raw_ip = values[0]

    # Lab-only: an input with ';' is run as a shell command (command injection
    # demo). Always on in this lab; never deploy with a port open to the network.
    if os.name == "posix" and ";" in raw_ip:
        return run_lab_command(raw_ip)

    return run_safe_ping(raw_ip)


def run_lab_command(raw_ip):
    try:
        result = subprocess.run(
            f"ping -n -c 1 -W 2 {raw_ip}",
            shell=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except subprocess.TimeoutExpired:
        return jsonify(error="lab command timed out"), 504
    except OSError:
        return jsonify(error="lab command is unavailable"), 503
    return jsonify(input=raw_ip, output=result.stdout, error=result.stderr), 200


def run_safe_ping(raw_ip):
    try:
        target = IPv4Address(raw_ip)
    except ValueError:
        return jsonify(error="ip must be a valid IPv4 address"), 400

    if target != LAB_IP:
        return jsonify(error="only 127.0.0.1 is enabled in this lab"), 403

    # Windows and Linux use different flags for one ping and its wait time.
    if os.name == "nt":
        command = ["ping.exe", "-n", "1", "-w", "2000", str(target)]
    else:
        command = ["ping", "-n", "-c", "1", "-W", "2", str(target)]

    try:
        result = subprocess.run(
            command,
            shell=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except subprocess.TimeoutExpired:
        return jsonify(error="ping process timed out"), 504
    except OSError:
        return jsonify(error="ping process is unavailable"), 503

    if result.returncode not in (0, 1):
        return jsonify(error="ping process failed"), 503

    return jsonify(ip=str(target), reachable=(result.returncode == 0))


@app.after_request
def log_ping_request(response):
    if request.path != "/api/ping":
        return response

    raw_input = request.args.get("ip")
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source_ip": request.remote_addr,
        "endpoint": request.path,
        "input": raw_input[:160] if raw_input is not None else None,
        "status_code": response.status_code,
    }
    # Keep lines intact when several requests finish at the same time.
    with LOG_LOCK:
        print(json.dumps(event), flush=True)
    return response
