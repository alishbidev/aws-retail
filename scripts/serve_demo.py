"""Serve the local dashboard and read-only return-rate API."""

import argparse
import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from uuid import uuid4

from retail_demo import REPO_ROOT, ReportError, run_report


ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
ERROR_MESSAGES = {
    "seed_load": "The fixture did not load. The report query was skipped.",
    "reference_query": "The fixture loaded, but the report query failed.",
}


class DemoHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        target = urlsplit(self.path)
        if target.path == "/api/return-rates":
            self.serve_report(target.query)
            return

        asset = ASSETS.get(target.path)
        if asset is None:
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        filename, content_type = asset
        self.send_content(HTTPStatus.OK, content_type, (REPO_ROOT / "web" / filename).read_bytes())

    def serve_report(self, query: str) -> None:
        if query not in ("", "scenario=failed-load"):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Unknown report scenario."})
            return

        run_id = uuid4().hex
        try:
            rows = run_report(simulate_failed_load=bool(query), run_id=run_id)
        except ReportError as error:
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {
                "run_id": run_id,
                "stage": error.stage,
                "error": ERROR_MESSAGES[error.stage],
            })
            return

        self.send_json(HTTPStatus.OK, {"run_id": run_id, "rows": rows})

    def send_json(self, status: HTTPStatus, payload: dict) -> None:
        self.send_content(status, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8"))

    def send_content(self, status: HTTPStatus, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with ThreadingHTTPServer(("127.0.0.1", args.port), DemoHandler) as server:
        print(f"Dashboard: http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
