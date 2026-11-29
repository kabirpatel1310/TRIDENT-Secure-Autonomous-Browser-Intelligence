"""The receiver survives both processes. Only lookup identifiers leave the sender."""
import json
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from .portal import serve

DRAFT = "synthetic-restart-draft"


def sender(path, origin, endpoint):
    from backend.aegis.approvals import Denied
    from .harness import host

    task_id = "restart_" + endpoint[1:]
    with host(database=path, portal_origin=origin, draft_ref=DRAFT) as h:
        task = h.attach(task_id)
        claim = h.claim(task_id, endpoint)
        item = h.run(task_id, "prepare", claim)
        h.approve(task_id, endpoint, item)
        work = h.adapter.enqueue(task, "submit", item.action_id, claim)
        if endpoint == "/hold":
            if input() != "received":
                raise RuntimeError("Missing post-receipt barrier")
            h.command(task_id, "kill")
            try:
                work.result(8)
            except Denied:
                pass
            else:
                raise RuntimeError("Withheld response unexpectedly completed")
            deadline = time.monotonic() + 8
            while h.store.life.current(task_id)[0] != "killed":
                if time.monotonic() >= deadline:
                    raise TimeoutError("Runner did not acknowledge cleanup")
                time.sleep(0.02)
        else:
            work.result(10)
        return {"task_id": task_id, "action_id": item.action_id, "fingerprint": item.fingerprint(),
                "objective_id": "file", "decision_id": "decision-" + task_id, "scope_ref": "scope-" + task_id}


def lookup(path, task_id, query):
    from backend.aegis.submissions import SubmissionReader
    from backend.aegis.events import page
    reader = SubmissionReader(path, task_id)
    first = reader.verify(**query)
    second = reader.verify(**query)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        replay = []
        while batch := page(db, task_id, after=replay[-1]["cursor"] if replay else 0)["events"]:
            replay.extend(batch)
    return {"events": replay, "coverage": first.coverage, "delivery": first.delivery, "task_state": first.task_state,
            "reconciliation_required": first.reconciliation_required, "repeat_equal": first == second,
            "last_event_id": replay[-1]["event_id"]}


def round_trip(path, endpoint):
    """Parent measures both counts while each child runs a new interpreter."""
    from .harness import synthetic_claim
    cmd = [sys.executable, "-m", "sandbox.aegis.restart"]
    with serve("team restart receiver") as portal:
        portal.fields, portal.invoice = synthetic_claim(DRAFT)
        with subprocess.Popen([*cmd, "send", str(path), portal.origin, endpoint], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as writer:
            try:
                if endpoint == "/hold":
                    if not portal.received.wait(12):
                        raise TimeoutError("Portal did not receive held POST")
                    writer.stdin.write("received\n")
                    writer.stdin.flush()
                output, _ = writer.communicate(timeout=25)
            finally:
                if writer.poll() is None:
                    writer.kill()
                    writer.wait()
        if writer.returncode:
            raise RuntimeError("Sender failed")
        query = json.loads(output)
        before = portal.snapshot()
        response = subprocess.run([*cmd, "read", str(path), "restart_" + endpoint[1:]], input=json.dumps(query),
                                  text=True, capture_output=True, timeout=12)
        if response.returncode:
            raise RuntimeError(response.stderr)
        return query, json.loads(response.stdout), before, portal.snapshot()


if __name__ == "__main__":
    mode, path, *args = sys.argv[1:]
    if mode == "send":
        result = sender(Path(path), *args)
    elif mode == "read":
        result = lookup(Path(path), *args, json.load(sys.stdin))
    else:
        raise ValueError("Unknown mode")
    print(json.dumps(result))
