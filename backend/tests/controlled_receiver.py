"""An ephemeral HTTP receiver for synthetic delivery tests only."""

from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from backend import worker

ROUTES = {
    "https://orders.example.org/payment": ("/orders", 204),
    "https://chat.example.org/payment": ("/team-chat", 200),
    "https://crm.example.org/payment": ("/crm", 200),
}


@contextmanager
def success_receiver(*, retry_after=None, drop_response_paths=()):
    applied = set()
    receipts = []
    codes = dict(ROUTES.values())
    drop_paths = set(drop_response_paths)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers.get("Content-Length", 0))
            if self.path not in codes or not 0 < size <= 262144:
                self.send_error(400)
                return
            self.connection.settimeout(3)
            body = self.rfile.read(size)
            receipt = {
                "path": self.path,
                "event_id": self.headers.get("X-PB-Event-ID"),
                "operation_key": self.headers.get("Idempotency-Key"),
                "attempt_id": self.headers.get("X-PB-Attempt-ID"),
                "content_type": self.headers.get("Content-Type"),
                "body_hash": sha256(body).hexdigest(),
            }
            receipts.append(receipt)
            if self.path in drop_paths:
                key = (self.path, receipt["operation_key"])
                receipt["applied"] = key not in applied
                if receipt["applied"]:
                    applied.add(key)
                receipt["response_dropped"] = True
                # Simulate saving the change, then dropping the HTTP response before headers.
                self.close_connection = True
                self.connection.close()
                return
            code = codes[self.path]
            if retry_after is not None:
                key = (self.path, receipt["operation_key"])
                limited = self.path == "/orders" and sum(r["path"] == self.path for r in receipts) == 1
                if limited:
                    code = 429
                receipt["applied"] = not limited and key not in applied
                if receipt["applied"]:
                    applied.add(key)
            self.send_response(code)
            if code == 429:
                self.send_header("Retry-After", str(retry_after))
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()

        def transport(url, raw, operation, event_id, hosts, attempt_id):
            # No caller-controlled network address. Use the worker's real request encoder.
            path, _ = ROUTES[url]
            conn = HTTPConnection(*server.server_address, timeout=4)
            try:
                return worker.post_delivery(conn, path, raw, operation, event_id, attempt_id)
            finally:
                conn.close()

        try:
            yield transport, receipts
        finally:
            server.shutdown()
            thread.join()
