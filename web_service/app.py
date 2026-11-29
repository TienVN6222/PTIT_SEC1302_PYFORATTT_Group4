import json
import os
import subprocess
from datetime import datetime, timezone
from ipaddress import IPv4Address
from threading import Lock
from uuid import uuid4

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

    try:
        target = IPv4Address(values[0])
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


@app.post("/api/lab/simulate")
def simulate_event():
    if os.environ.get("PING_LAB_SIMULATE") != "1":
        return jsonify(error="simulation is disabled"), 404

    simulation = {
        "event_type": "command_injection_simulation",
        "simulated": True,
        "event_id": uuid4().hex,
    }
    write_request_log(200, **simulation)
    return jsonify(simulation), 200


def write_request_log(status_code, raw_input=None, **details):
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source_ip": request.remote_addr,
        "endpoint": request.path,
        "input": raw_input[:160] if raw_input is not None else None,
        "status_code": status_code,
        **details,
    }
    # Keep lines intact when several requests finish at the same time.
    with LOG_LOCK:
        print(json.dumps(event), flush=True)


@app.after_request
def log_ping_request(response):
    if request.path == "/api/ping":
        write_request_log(response.status_code, request.args.get("ip"))
    return response
