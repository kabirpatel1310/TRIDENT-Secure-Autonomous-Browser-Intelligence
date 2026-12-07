"""Task-isolated Chromium execution. The runner owns this object and all browser handles."""
import base64
import hashlib
import http.client
import io
import json
import socket
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

from playwright.sync_api import Browser, Error, Route
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from . import events
from .approvals import Approvals, Denied, Pending
from .submissions import SubmissionContext
from .controls import PageControls
from .gateway import ActionGateway, DispatchResult, RunnerContext, _state_denial
from .policy import PageAction, Policy, Ref, parse_action


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always")
    target: StrictStr
    fields: dict[Ref, StrictStr] = Field(default_factory=dict)
    file_id: Ref | None = None
    control_id: Ref | None = None


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _encode(fields, file_id, invoice):
    if file_id is None:
        # Match the HTML percent-encode set. Preserve field values byte for byte.
        body = urlencode(fields).replace("~", "%7E").replace("%2A", "*").encode()
        return "application/x-www-form-urlencoded", body
    boundary = "aegis-" + _sha(json.dumps(fields).encode() + invoice)
    parts = []
    for key, value in fields:
        parts.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode() + value.encode())
    parts.append(f'Content-Disposition: form-data; name="invoice"; filename="{file_id}.pdf"\r\n'
                 'Content-Type: application/pdf\r\n\r\n'.encode() + invoice)
    delimiter = b"--" + boundary.encode()
    if any(delimiter in part for part in parts):
        raise Denied("INVALID_MULTIPART")
    return ("multipart/form-data; boundary=" + boundary,
            b"".join(delimiter + b"\r\n" + part + b"\r\n" for part in parts) + delimiter + b"--\r\n")


@dataclass
class _Request:
    page: object
    action: PageAction
    method: str
    kind: str
    body: bytes = b""
    media: str = ""
    item: Pending | None = None
    used: bool = False
    outcome: str = "REQUEST_NOT_OBSERVED"
    audit_id: str = field(default_factory=events.correlation_id)


class _Forwarder:
    """Socket shutdown can be requested outside the Playwright thread."""
    def __init__(self):
        self.lock = Lock()
        self.stopped = False
        self.socket = None

    def interrupt(self):
        with self.lock:
            self.stopped = True
            if self.socket is not None:
                try:
                    self.socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass  # Already closed by the owner.

    @contextmanager
    def connected(self, conn):
        conn.connect()
        with self.lock:
            if self.stopped:
                raise Denied("TASK_KILLED")
            self.socket = conn.sock
        try:
            yield
        finally:
            with self.lock:
                self.socket = None



class _InterruptibleReader(io.RawIOBase):
    """Poll receive operations even when cross-thread shutdown does not wake a read."""
    def __init__(self, sock, forwarder):
        super().__init__()
        self._sock = sock
        self._forwarder = forwarder
        self._timeout = sock.gettimeout()
        # Keep the socket alive if HTTPConnection closes its own reference after
        # reading headers. The ordinary HTTPResponse file would do the same.
        self._reference = None
        self._reference = sock.makefile("rb", buffering=0)
        try:
            sock.settimeout(0.2)
        except BaseException:
            self._reference.close()
            raise

    def readable(self):
        return True

    def _check_stopped(self):
        with self._forwarder.lock:
            if self._forwarder.stopped:
                raise Denied("TASK_KILLED")

    def readinto(self, buffer):
        self._check_stopped()
        if not buffer:
            return 0
        deadline = monotonic() + self._timeout
        while True:
            self._check_stopped()
            try:
                count = self._sock.recv_into(buffer)
            except TimeoutError:
                self._check_stopped()
                if monotonic() >= deadline:
                    raise
                continue  # Poll the same read; never resend the HTTP request.
            self._check_stopped()
            return count

    def close(self):
        if not self.closed:
            try:
                if self._reference is not None:
                    self._reference.close()
            finally:
                super().close()


class _ResponseSocket:
    """Supply an interruptible binary stream to the standard HTTP parser."""
    def __init__(self, sock, forwarder):
        self.sock = sock
        self.forwarder = forwarder

    def makefile(self, mode):
        if mode != "rb":
            raise ValueError("Expected HTTP response stream")
        return io.BufferedReader(_InterruptibleReader(self.sock, self.forwarder))


def _one_hop(request, forwarder, check_active):
    """Explicit method, path, headers and bytes. No redirect handler, cookies or retries."""
    url = urlsplit(request.action.target)
    connection = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    with closing(connection(url.hostname, url.port, timeout=8)) as conn, forwarder.connected(conn):
        path = url.path or "/"
        if url.query:
            path += "?" + url.query
        headers = {"Content-Type": request.media} if request.media else {}
        check_active()  # Connecting or negotiating TLS may have taken time.
        conn.request(request.method, path, request.body if request.item else None, headers)
        conn.response_class = lambda sock, *args, **kwargs: http.client.HTTPResponse(
            _ResponseSocket(sock, forwarder), *args, **kwargs)
        with conn.getresponse() as response:
            if 300 <= response.status < 400:
                raise Denied("REDIRECT_STOPPED")
            expected = response.length
            data = response.read(4 * 1024 * 1024 + 1)
            with forwarder.lock:
                if forwarder.stopped or (expected is not None and expected != len(data)):
                    raise Denied("PORTAL_RESPONSE_UNCONFIRMED")
            if len(data) > 4 * 1024 * 1024 or not 200 <= response.status < 300:
                raise Denied("PORTAL_RESPONSE_UNCONFIRMED")
            return response.status, response.headers.get_content_type(), data


class BrowserTask:
    def __init__(self, browser: Browser, policy: Policy, approvals: Approvals, *,
                 task_id: str, state, read_urls=(), load_invoice=None, load_field=None, adapter=None,
                 submission_context: SubmissionContext | None = None):
        if adapter is not None and Path(adapter.life.store.path).resolve() != Path(approvals.path).resolve():
            raise ValueError("Runner and browser task must share a lifecycle database")
        self._submission_context = (SubmissionContext.model_validate(submission_context)
                                    if submission_context is not None else None)
        if self._submission_context and self._submission_context.task_id != task_id:
            raise Denied("SUBMISSION_CONTEXT_INVALID")
        self._adapter = adapter
        self._closed = False
        self._forwarder = _Forwarder()
        self._policy = policy
        self._store = approvals
        self._read_urls = frozenset(read_urls)
        self._load_field = load_field
        self._load_invoice = load_invoice
        self._gateway = ActionGateway(policy)
        self._ticket = None
        self._local_document = None
        # An unlistened loopback socket reserves a non-forwarding proxy port. Chromium
        # cannot use its own HTTP transport if a request misses Playwright routing.
        self.lease = approvals.life.reserve(task_id, managed=adapter is not None)
        self._proxy = None
        try:
            self._proxy = socket.socket()
            self._proxy.bind(("127.0.0.1", 0))
            proxy = f"http://127.0.0.1:{self._proxy.getsockname()[1]}"
        except BaseException:
            if self._proxy is not None:
                self._proxy.close()
            approvals.life.release(self.lease)
            raise
        try:
            self._context = browser.new_context(
                service_workers="block", java_script_enabled=False, accept_downloads=False,
                proxy={"server": proxy, "bypass": "<-loopback>"},
            )
        except BaseException:
            # A lost protocol reply can leave a remote context whose closure is unknown.
            self._proxy.close()
            approvals.life.failed(self.lease)
            raise
        try:
            self._context.route("**/*", self._route)
            self._context.route_web_socket("**/*", lambda socket: socket.close())
            self._page = self._context.new_page()
            self.controls = PageControls(self._page)
            def effective_state():
                phase, _ = approvals.life.current(task_id)
                if phase in ("stopping", "killed"):
                    return "killed"
                return state() if phase == "active" else phase

            self.runner = RunnerContext(task_id, effective_state, self.controls, self._execute)
            if adapter is not None:
                adapter.register(self)
        except BaseException:
            self.close()
            raise

    def interrupt_forwarding(self):
        self._forwarder.interrupt()

    def close(self):
        if self._closed:
            return
        self.interrupt_forwarding()
        try:
            self._context.close()
        except Exception:
            self._store.life.failed(self.lease)
            raise
        self._proxy.close()
        if self._adapter is not None:
            self._adapter.unregister(self)
        self._store.life.release(self.lease)
        self._closed = True

    def dispatch(self, proposal):
        action = parse_action(proposal)
        if isinstance(action, PageAction) and action.action == "navigate" and action.target not in self._read_urls:
            with events.action_scope() as action_id:
                return self._gateway.record_dispatch(self.runner, DispatchResult.blocked("READ_ROUTE_NOT_GRANTED"), action_id)
        return self._gateway.dispatch(self.runner, proposal)

    def _active(self):
        denial = _state_denial(self.runner)
        if denial:
            raise Denied(denial)

    def _execute(self, action):
        if action.action == "read":
            return self._page.locator("body").inner_text(timeout=5000)
        if action.action == "fill":
            if self._load_field is None:
                raise Denied("FIELD_UNAVAILABLE")
            value = self._load_field(self.runner.task_id, action.field_id)
            self._page.locator(f'[name="{action.field_id}"]').fill(value, timeout=5000)
            return None
        if action.action == "attach":
            invoice = self._invoice(action.file_id)
            self._page.locator('input[type=file][name="invoice"]').set_input_files(
                {"name": action.file_id + ".pdf", "mimeType": "application/pdf", "buffer": invoice},
                timeout=5000)
            return None
        if action.action != "navigate" or action.target not in self._read_urls:
            raise Denied("READ_ROUTE_NOT_GRANTED")
        ticket = _Request(self._page, action, "GET", "document")
        self._run(ticket, lambda: self._page.goto(action.target, wait_until="commit", timeout=12000))
        return self._page.url

    def _run(self, ticket, initiate):
        if self._ticket is not None:
            raise Denied("RUNNER_BUSY")
        self._ticket = ticket
        try:
            try:
                initiate()
            except Error:
                if ticket.outcome == "DELIVERED" and not ticket.item:
                    raise
            if ticket.outcome != "DELIVERED":
                raise Denied(ticket.outcome)
        finally:
            self._ticket = None

    def _check_grants(self, item):
        for name, _ in item.fields:
            self._require({"action": "fill", "target": item.target, "field_id": name})
        if item.file_id is not None:
            self._require({"action": "attach", "target": item.target, "file_id": item.file_id})

    def _require(self, action):
        verdict = self._policy.evaluate(self.runner.task_id, action)
        if verdict.decision != "ALLOW":
            raise Denied(verdict.reason)

    def _route(self, route: Route):
        # Playwright may invoke this callback in a distinct execution context.
        with events.action_scope(self._ticket.audit_id if self._ticket else uuid4().hex):
            self._route_checked(route)

    def _route_checked(self, route: Route):
        req, ticket = route.request, self._ticket
        if self._local_document is not None:
            page, url = self._local_document
            if (req.url == url and req.method == "GET" and req.is_navigation_request()
                    and req.frame == page.main_frame):
                self._local_document = None
                route.fulfill(content_type="text/html", body="<!doctype html><title>AEGIS sender</title>")
                return
        if ticket is None or ticket.used:
            self._policy.record(self.runner.task_id, "dispatch", "UNSOLICITED_REQUEST", "BLOCK")
            route.abort()
            return
        try:
            if (req.url != ticket.action.target or req.method != ticket.method
                    or req.resource_type != ticket.kind or req.frame != ticket.page.main_frame
                    or req.redirected_from is not None):
                self._policy.record(self.runner.task_id, "dispatch", "REQUEST_MISMATCH", "BLOCK")
                route.abort()
                return
            ticket.used = True
            if ((req.post_data_buffer or b"") != ticket.body
                    or req.headers.get("content-type", "") != ticket.media):
                raise Denied("REQUEST_PAYLOAD_CHANGED")
            self._active()
            if ticket.item:
                verdict = self._policy.evaluate(self.runner.task_id, ticket.action)
                if verdict.decision != "APPROVAL_REQUIRED":
                    raise Denied(verdict.reason)
                self._check_grants(ticket.item)
                self._store.consume(ticket.item, self._active)
            else:
                self._require(ticket.action)
            status, media, data = _one_hop(ticket, self._forwarder, self._active)
            if ticket.item:
                self._store.delivered(ticket.item)
            ticket.outcome = "DELIVERED"
            route.fulfill(status=status, body=data, headers={
                "content-type": media if media in ("text/html", "text/plain") else "text/plain",
                "content-security-policy": "default-src 'none'; form-action 'none'; base-uri 'self'",
                "x-dns-prefetch-control": "off", "x-content-type-options": "nosniff",
            })
        except Exception as error:
            if ticket.outcome != "DELIVERED":
                ticket.outcome = str(error) if isinstance(error, Denied) else "REQUEST_FAILED"
            try:
                route.abort()
            except Error:
                pass  # A closed page can no longer issue this request.

    def _invoice(self, file_id):
        if self._load_invoice is None:
            raise Denied("INVOICE_UNAVAILABLE")
        invoice = self._load_invoice(self.runner.task_id, file_id)
        if not isinstance(invoice, bytes):
            raise Denied("INVOICE_UNAVAILABLE")
        return invoice

    def _snapshot(self, claim, action_id):
        self._active()
        claim = Claim.model_validate(claim)
        action = {"action": "submit_claim", "target": claim.target}
        if claim.control_id:
            if self.controls.resolve_form(claim.control_id) != (claim.target, "POST"):
                raise Denied("FORM_CHANGED")
            action = {"action": "click", "control_id": claim.control_id}
        verdict = self.dispatch(action)
        if verdict.decision != "APPROVAL_REQUIRED":
            raise Denied(verdict.reason)
        fields = tuple(sorted(claim.fields.items()))
        if claim.file_id and "invoice" in claim.fields:
            raise Denied("DUPLICATE_INVOICE_FIELD")
        if self._submission_context is None:
            raise Denied("SUBMISSION_CONTEXT_INVALID")
        item = Pending(action_id, self.runner.task_id, claim.target, "POST", fields,
                       claim.file_id, None, "", claim.control_id, self._submission_context)
        self._check_grants(item)
        invoice = self._invoice(claim.file_id) if claim.file_id else None
        media, body = _encode(fields, claim.file_id, invoice)
        item = replace(item, body_sha256=_sha(body), invoice_sha256=_sha(invoice) if invoice is not None else None)
        return item, media, body

    def prepare(self, claim: Claim) -> Pending:
        with events.action_scope(uuid4().hex) as identifier:
            try:
                item, _, _ = self._snapshot(claim, identifier)
                return self._store._insert_pending(item)
            except Exception as exc:
                self._record_failure(exc)
                raise

    def submit(self, action_id: str, claim: Claim):
        # Correlate only action IDs issued for this task. Unknown proposal data stays outside history.
        with closing(self._store.connect()) as db:
            known = db.execute("SELECT action_id FROM aegis_approvals WHERE task_id=? AND action_id=?",
                               (self.runner.task_id, action_id)).fetchone()
        with events.action_scope(known[0] if known else uuid4().hex):
            try:
                self._submit(action_id, claim)
            except Exception as exc:
                self._record_failure(exc)
                raise

    def _record_failure(self, exc):
        reason = events.dispatch_code(str(exc)) if isinstance(exc, Denied) else "EXECUTOR_FAILED"
        self._policy.record(self.runner.task_id, "dispatch", reason)

    def _submit(self, action_id: str, claim: Claim):
        item, media, body = self._snapshot(claim, action_id)
        # A blank runner-owned document prevents portal scripts or ambient form fields
        # from contributing to the packet. The page never receives an approval token.
        sender = self._context.new_page()
        try:
            # Native text controls normalize newlines. Use exact encoded bytes for
            # these values as well as for binary multipart invoices.
            use_fetch = bool(item.file_id) or any("\r" in v or "\n" in v for _, v in item.fields)
            if use_fetch:
                # Give fetch a same-origin, script-free document without contacting the portal.
                origin = urlsplit(item.target)
                local_url = f"{origin.scheme}://{origin.netloc}/.aegis-sender/{uuid4().hex}"
                self._local_document = (sender, local_url)
                sender.goto(local_url)
            ticket = _Request(sender, PageAction(action="submit_claim", target=item.target),
                              "POST", "fetch" if use_fetch else "document", body, media, item)
            def initiate():
                if use_fetch:
                    sender.evaluate("""async ([url, media, body]) => {
                        await fetch(url, {method:'POST', mode:'no-cors', credentials:'omit',
                            redirect:'error', headers:{'Content-Type':media},
                            body:Uint8Array.from(atob(body), c => c.charCodeAt(0))});
                    }""", [item.target, media, base64.b64encode(body).decode()])
                else:
                    with sender.expect_navigation(wait_until="commit", timeout=12000):
                        sender.evaluate("""([url, fields]) => {
                            const form = document.createElement('form');
                            form.method = 'POST'; form.action = url;
                            for (const [key, value] of fields) {
                                const input = document.createElement('textarea');
                                input.name = key; input.value = value; Node.prototype.appendChild.call(form, input);
                            }
                            document.body.append(form); HTMLFormElement.prototype.submit.call(form);
                        }""", [item.target, item.fields])
            self._run(ticket, initiate)
        finally:
            self._local_document = None
            sender.close()
