"""hello-api: a small HTTP service built to run well on Kubernetes.

- /healthz   liveness probe (process is up)
- /readyz    readiness probe (returns 503 while starting or draining)
- /api/hello greeting endpoint; message comes from a ConfigMap
- /metrics   Prometheus metrics, written by hand so there are no dependencies

Handles SIGTERM gracefully: it stops reporting ready first, so Kubernetes
removes the pod from the Service before the process exits.
"""

import json
import os
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

VERSION = os.environ.get("APP_VERSION", "dev")
GREETING = os.environ.get("GREETING", "Hello")
PORT = int(os.environ.get("PORT", "8080"))
DRAIN_SECONDS = float(os.environ.get("DRAIN_SECONDS", "5"))


class Metrics:
    def __init__(self):
        self.lock = threading.Lock()
        self.requests = {}  # (path, status) -> count
        self.latency_sum = 0.0
        self.latency_count = 0

    def observe(self, path: str, status: int, seconds: float) -> None:
        with self.lock:
            key = (path, str(status))
            self.requests[key] = self.requests.get(key, 0) + 1
            self.latency_sum += seconds
            self.latency_count += 1

    def render(self) -> str:
        with self.lock:
            lines = [
                "# HELP app_build_info Build information.",
                "# TYPE app_build_info gauge",
                f'app_build_info{{version="{VERSION}"}} 1',
                "# HELP http_requests_total HTTP requests by path and status.",
                "# TYPE http_requests_total counter",
            ]
            for (path, status), n in sorted(self.requests.items()):
                lines.append(f'http_requests_total{{path="{path}",status="{status}"}} {n}')
            lines += [
                "# HELP http_request_duration_seconds Request latency.",
                "# TYPE http_request_duration_seconds summary",
                f"http_request_duration_seconds_sum {self.latency_sum:.6f}",
                f"http_request_duration_seconds_count {self.latency_count}",
            ]
            return "\n".join(lines) + "\n"


class State:
    ready = False


METRICS = Metrics()
KNOWN_PATHS = {"/healthz", "/readyz", "/api/hello", "/metrics"}


class Handler(BaseHTTPRequestHandler):
    server_version = "hello-api"

    def log_message(self, fmt, *args):  # structured JSON access log
        print(json.dumps({"msg": "request", "line": fmt % args}), flush=True)

    def _send(self, status: int, body, content_type="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        start = time.perf_counter()
        url = urlparse(self.path)
        status = 200
        if url.path == "/healthz":
            self._send(200, {"status": "ok"})
        elif url.path == "/readyz":
            status = 200 if State.ready else 503
            self._send(status, {"ready": State.ready})
        elif url.path == "/api/hello":
            name = parse_qs(url.query).get("name", ["world"])[0][:50] or "world"
            self._send(200, {"message": f"{GREETING}, {name}!", "version": VERSION, "pod": os.environ.get("HOSTNAME", "local")})
        elif url.path == "/metrics":
            self._send(200, METRICS.render().encode(), "text/plain; version=0.0.4")
        else:
            status = 404
            self._send(404, {"error": "not found"})
        label = url.path if url.path in KNOWN_PATHS else "other"
        METRICS.observe(label, status, time.perf_counter() - start)


def make_server(port: int = PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


def main():
    server = make_server()

    def shutdown(signum, frame):
        print(json.dumps({"msg": "SIGTERM received, draining", "seconds": DRAIN_SECONDS}), flush=True)
        State.ready = False
        threading.Timer(DRAIN_SECONDS, server.shutdown).start()

    signal.signal(signal.SIGTERM, shutdown)
    State.ready = True
    print(json.dumps({"msg": "listening", "port": PORT, "version": VERSION}), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
