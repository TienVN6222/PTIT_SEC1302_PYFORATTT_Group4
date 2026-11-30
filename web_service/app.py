import json
import subprocess
from datetime import datetime, timezone
from threading import Lock

from flask import Flask, jsonify, request

app = Flask(__name__)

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
    # Lab-only: the input is run as a shell command (command injection demo).
    try:
        result = subprocess.run(
            f"ping -n -c 1 -W 2 {raw_ip}",
            shell=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except subprocess.TimeoutExpired:
        return jsonify(error="command timed out"), 504
    except OSError:
        return jsonify(error="command is unavailable"), 503
    return jsonify(input=raw_ip, output=result.stdout, error=result.stderr), 200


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
