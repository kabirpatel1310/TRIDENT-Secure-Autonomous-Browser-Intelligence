import assert from "node:assert/strict";
import test from "node:test";
import { createInitialTaskViewState, taskEventsReducer } from "../taskReducer.ts";
import type { Task, TridentEvent } from "../types.ts";

const baseTask: Task = {
  id: "task-123",
  grievance: "Defective headphones purchased 3 months ago for INR 4999.",
  invoice_file_id: "inv_abc123.pdf",
  status: "CREATED",
  created_at: "2026-11-28T10:00:00Z",
  updated_at: "2026-11-28T10:00:00Z",
  current_url: null,
  latest_screenshot_id: null,
  claim_reference: null,
  outcome: null,
};

function makeEvent(
  seq: number,
  type: TridentEvent["type"],
  data: Record<string, unknown>,
  source: TridentEvent["source"] = "RESOLVE"
): TridentEvent {
  return {
    event_id: `evt_${seq}`,
    task_id: baseTask.id,
    seq,
    timestamp: `2026-11-28T10:00:0${seq}Z`,
    source,
    type,
    data,
  };
}

test("taskEventsReducer orders snapshot events and ignores duplicate or stale seq", () => {
  const outOfOrderEvents: TridentEvent[] = [
    makeEvent(3, "milestone_updated", {
      milestone_id: "m1",
      title: "Extract purchase details",
      state: "done",
    }),
    makeEvent(1, "plan_updated", {
      milestones: [
        { milestone_id: "m1", title: "Extract purchase details", state: "pending" },
        { milestone_id: "m2", title: "Discover warranty policy", state: "pending" },
      ],
    }),
    makeEvent(2, "status_changed", { status: "RUNNING", message: "Running" }),
  ];

  let state = taskEventsReducer(createInitialTaskViewState(), {
    type: "SNAPSHOT_LOADED",
    task: baseTask,
    events: outOfOrderEvents,
  });

  assert.equal(state.lastAppliedSeq, 3);
  assert.equal(state.status, "RUNNING");
  assert.equal(state.counters.milestonesCompleted, 1);
  assert.equal(state.milestones[0]?.state, "done");

  // Duplicate seq 3 must be ignored
  state = taskEventsReducer(state, {
    type: "EVENT_RECEIVED",
    event: makeEvent(3, "status_changed", { status: "FAILED" }),
  });
  assert.equal(state.status, "RUNNING");

  // Stale seq 2 must be ignored
  state = taskEventsReducer(state, {
    type: "EVENT_RECEIVED",
    event: makeEvent(2, "status_changed", { status: "KILLED" }),
  });
  assert.equal(state.status, "RUNNING");
});

test("taskEventsReducer tracks blocked actions, alerts, approval resolution, and claim result", () => {
  let state = taskEventsReducer(createInitialTaskViewState(), {
    type: "SNAPSHOT_LOADED",
    task: baseTask,
    events: [],
  });

  state = taskEventsReducer(state, {
    type: "EVENT_RECEIVED",
    event: makeEvent(
      1,
      "action_logged",
      {
        action_id: "act_1",
        action_type: "attach",
        target: "https://evil.example/upload",
        summary: "Blocked exfiltration",
        decision: "BLOCK",
        outcome: "blocked",
      },
      "AEGIS"
    ),
  });
  state = taskEventsReducer(state, {
    type: "EVENT_RECEIVED",
    event: makeEvent(
      2,
      "security_alert",
      {
        alert_id: "al_1",
        severity: "critical",
        title: "Blocked upload",
        reason: "Untrusted domain",
      },
      "AEGIS"
    ),
  });
  state = taskEventsReducer(state, {
    type: "EVENT_RECEIVED",
    event: makeEvent(
      3,
      "approval_requested",
      {
        approval_id: "apr_1",
        action_id: "act_2",
        title: "Submit claim",
        destination: "https://portal.example/submit",
        files: ["inv_abc123.pdf"],
        fields_summary: [{ name: "Product", value_redacted: "Headphones" }],
      },
      "AEGIS"
    ),
  });

  assert.equal(state.counters.blockedActions, 1);
  assert.equal(state.counters.securityAlerts, 1);
  assert.equal(state.pendingApproval?.approval_id, "apr_1");

  state = taskEventsReducer(state, {
    type: "EVENT_RECEIVED",
    event: makeEvent(
      4,
      "approval_resolved",
      { approval_id: "apr_1", decision: "approve" },
      "AEGIS"
    ),
  });
  assert.equal(state.pendingApproval, null);

  state = taskEventsReducer(state, {
    type: "EVENT_RECEIVED",
    event: makeEvent(5, "claim_verified", {
      claim_reference: "WR-2026-10482",
      outcome: "SUBMITTED",
      notes: "Submitted.",
    }),
  });
  assert.equal(state.claimResult?.claimReference, "WR-2026-10482");
  assert.equal(state.claimResult?.outcome, "SUBMITTED");
});
