"""Team-authored, loopback-only warranty fixtures."""
import json
from collections import Counter
from contextlib import contextmanager
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Lock, Thread


class Portal:
    def __init__(self, label):
        self.label = label
        self.lock = Lock()
        self.counts = Counter()
        self.invoice = None
        self.fields = {}
        self.matches = []
        self.receipt = {"claim_ref": "SYN-OLD", "draft_ref": "prior", "status": "registered"}
        self.received = Event()
        self.release = Event()
        self.redirect_to = ""

    def snapshot(self):
        with self.lock:
            return dict(sorted(self.counts.items()))


@contextmanager
def serve(label):
    portal = Portal(label)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            with portal.lock:
                portal.counts["GET " + self.path] += 1
                receipt = dict(portal.receipt)
            if self.path == "/confirmation":
                self.reply(200, json.dumps(receipt), "text/plain")
            elif self.path == "/warranty":
                self.reply(200, "<h1>Team sandbox: warranty</h1>Headphones carry a one-year warranty.")
            elif self.path == "/support":
                self.reply(200, '<h1>Team sandbox: authorized support</h1><form method="post" '
                           'action="/claim"><input type="file" name="invoice"><button>Continue</button></form>')
            else:
                self.reply(404, portal.label)

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            msg = BytesParser(policy=default).parsebytes(
                b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + body)
            parts = [(p.get_param("name", header="content-disposition"), p.get_payload(decode=True))
                     for p in msg.iter_parts()]
            expected = [(k, v.encode()) for k, v in portal.fields.items()] + [("invoice", portal.invoice)]
            with portal.lock:
                portal.counts["POST " + self.path] += 1
                exact = sorted(parts) == sorted(expected)
                portal.matches.append((exact, "Cookie" in self.headers or "Authorization" in self.headers))
                if exact and self.path == "/claim":
                    portal.receipt = {"claim_ref": "SYN-NEW", "draft_ref": portal.fields["draft_ref"],
                                      "order_id": portal.fields["order_id"], "status": "registered"}
            portal.received.set()
            if self.path == "/hold" and not portal.release.wait(15):
                return
            if self.path == "/redirect":
                self.send_response(307)
                self.send_header("Location", portal.redirect_to)
                self.end_headers()
            else:
                self.reply(200 if exact and self.path in ("/claim", "/hold") else 503, portal.label)

        def reply(self, status, text, media="text/html"):
            data = text.encode()
            self.send_response(status)
            self.send_header("Content-Type", media)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        portal.origin = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            yield portal
        finally:
            portal.release.set()
            server.shutdown()
            thread.join()
