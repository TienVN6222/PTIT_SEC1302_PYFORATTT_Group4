"""Extend the team's read-only dashboard with C3 action history.

Run from the repository root with `python -m ui.d3_server --help`.
The original watcher dashboard remains in its own directory.
"""
import argparse
import importlib.util
import json
import logging
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .incident_history import load_incidents


LOGGER = logging.getLogger("duc-tri-d3")
ASSETS = Path(__file__).resolve().parent / "static"


def load_team_dashboard(watcher_root):
    """Load the Python dashboard supplied by Hai/Vu Anh, without copying it."""
    root = Path(watcher_root).expanduser().resolve()
    source = root / "ui" / "server.py"
    page = root / "ui" / "static" / "index.html"
    if not source.is_file() or not page.is_file():
        raise ValueError("watcher-root must contain ui/server.py and ui/static/index.html")
    spec = importlib.util.spec_from_file_location("team_dashboard_base", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "build_dashboard_data", None)):
        raise ValueError("The team dashboard is missing build_dashboard_data")
    if not hasattr(module, "DashboardHandler"):
        raise ValueError("The team dashboard is missing DashboardHandler")
    return module


def extend_page(page, fragment):
    """Insert D3 beside the existing sections; keep the team's HTML intact."""
    marker = '<footer class="foot">'
    if page.count(marker) != 1 or page.count("</body>") != 1:
        raise ValueError("Unsupported dashboard HTML; expected one footer and body")
    page = page.replace(marker, fragment + "\n" + marker, 1)
    return page.replace("</body>", '<script src="/d3/history.js" defer></script>\n</body>', 1)


class D3Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, output_dir, incidents_path):
        self.output_dir = Path(output_dir).expanduser().resolve()
        self.incidents_path = Path(incidents_path).expanduser().resolve()
        super().__init__(address, handler)


def create_server(watcher_root, output_dir, incidents_path, *, host="127.0.0.1", port=8082):
    """Create a local server; no watcher process or Kubernetes command is run."""
    team = load_team_dashboard(watcher_root)
    page = (team.STATIC_DIR / "index.html").read_text(encoding="utf-8")
    fragment = (ASSETS / "d3_history.html").read_text(encoding="utf-8")
    page_bytes = extend_page(page, fragment).encode("utf-8")
    script_bytes = (ASSETS / "d3_history.js").read_bytes()

    class Handler(team.DashboardHandler):
        def do_GET(self):
            route = urlparse(self.path).path
            if route in ("/", "/index.html"):
                self._send(200, "text/html; charset=utf-8", page_bytes)
            elif route == "/d3/history.js":
                self._send(200, "text/javascript; charset=utf-8", script_bytes)
            elif route == "/api/incidents":
                try:
                    data = load_incidents(self.server.incidents_path)
                except (OSError, UnicodeError) as exc:
                    LOGGER.warning("Cannot read C3 history: %s", exc)
                    body = json.dumps({"error": "Cannot read the history file"}).encode("utf-8")
                    self._send(500, "application/json; charset=utf-8", body)
                    return
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self._send(200, "application/json; charset=utf-8", body)
            else:
                # /api/data, /api/health, POST rejection and headers stay upstream.
                super().do_GET()

    return D3Server((host, port), Handler, output_dir, incidents_path)


def main():
    parser = argparse.ArgumentParser(description="Team dashboard plus D3 C3 history")
    parser.add_argument("--watcher-root", required=True, help="Team preview directory")
    parser.add_argument("--output-dir", required=True, help="Watcher events/alerts directory")
    parser.add_argument("--incidents", default="runtime/duc-tri/incidents.jsonl")
    parser.add_argument("--host", choices=("127.0.0.1", "localhost"), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8082)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        server = create_server(
            args.watcher_root, args.output_dir, args.incidents,
            host=args.host, port=args.port,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print("D3 dashboard: http://{}:{}".format(args.host, args.port), flush=True)
    print("Watcher output: {}".format(server.output_dir), flush=True)
    print("C3 history: {}".format(server.incidents_path), flush=True)
    print("Read-only; history modes are shown separately. Ctrl+C stops the server.", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nStopping D3 dashboard")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
