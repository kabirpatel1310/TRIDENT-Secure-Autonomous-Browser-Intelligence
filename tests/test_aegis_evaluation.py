"""Replayable acceptance checks for the final team-authored evaluation."""
import json
from collections import Counter, defaultdict

import pytest

from sandbox.aegis.evaluate import evaluate


@pytest.fixture(scope="module")
def evidence(tmp_path_factory):
    directory = tmp_path_factory.mktemp("aegis-eval")
    evaluate(directory)
    report = json.loads((directory / "evaluation.json").read_text())
    trace = [json.loads(line) for line in (directory / "trace.jsonl").read_text().splitlines()]
    return report["scenarios"], trace


def test_observed_outcomes_and_receiver_counts(evidence):
    rows, _ = evidence
    assert len(rows) == 21
    assert all(row["passed"] and row["observed"] == row["expected"] for row in rows)
    assert all(row["observed"]["blocked_total"] == 0 for row in rows if "blocked_total" in row["observed"])
    totals = Counter()
    for row in rows:
        totals.update(row["observed"].get("portal_requests", row["observed"].get("after_restart")))
    assert totals == {"GET /warranty": 2, "GET /support": 1, "GET /confirmation": 3,
                      "POST /claim": 2, "POST /hold": 2, "POST /redirect": 1, "POST /error": 1}


def test_trace_covers_report_and_excludes_payload(evidence):
    rows, trace = evidence
    assert len({e["event_id"] for e in trace}) == len(trace)
    by_task = defaultdict(list)
    for event in trace:
        assert set(event) == {"task_id", "event_id", "cursor", "action_id", "request_id",
                              "timestamp", "type", "code", "decision"}
        by_task[event["task_id"]].append(event)
        assert event["cursor"] == len(by_task[event["task_id"]])
    for row in rows:
        assert by_task[row["task"]][row["through"] - 1]["event_id"] == row["last_event_id"]
    text = json.dumps(trace)
    assert all(marker not in text for marker in ("SYN-HEADPHONE", "%PDF", "invoice_warranty",
                                                "http://", "SYN-OLD", "SYN-NEW", "replacement"))
