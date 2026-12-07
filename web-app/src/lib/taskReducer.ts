import type {
  ActionLoggedData,
  ApprovalDecision,
  ApprovalRequestedData,
  ApprovalResolvedData,
  BrowserFrameData,
  ClaimVerifiedData,
  ControlAckData,
  ControlAction,
  ErrorRecoveredData,
  KillConfirmedData,
  Milestone,
  MilestoneUpdatedData,
  Outcome,
  PlanUpdatedData,
  ReportReadyData,
  SecurityAlertData,
  StatusChangedData,
  Task,
  TaskStatus,
  TridentEvent,
} from "./types";

export interface BrowserFrameItem {
  screenshotId: string;
  url: string;
  title: string | null;
  seq: number;
  timestamp: string;
}

export interface ActionLogEntry {
  eventId: string;
  seq: number;
  timestamp: string;
  source: TridentEvent["source"];
  actionId: string;
  actionType: ActionLoggedData["action_type"];
  target: string;
  summary: string;
  decision: ActionLoggedData["decision"];
  outcome: ActionLoggedData["outcome"];
  reason?: string;
}

export interface SecurityAlertEntry {
  eventId: string;
  seq: number;
  timestamp: string;
  alertId: string;
  severity: SecurityAlertData["severity"];
  title: string;
  reason: string;
  blockedActionId?: string;
}

export interface RecoveredErrorEntry {
  eventId: string;
  seq: number;
  timestamp: string;
  errorId: string;
  summary: string;
  recoverySummary: string;
}

export interface ClaimResult {
  claimReference: string | null;
  outcome: Outcome;
  evidenceScreenshotId: string | null;
  notes: string;
}

export interface TaskCounters {
  blockedActions: number;
  securityAlerts: number;
  recoveredErrors: number;
  milestonesCompleted: number;
  totalMilestones: number;
}

export interface TaskViewState {
  task: Task | null;
  status: TaskStatus;
  statusMessage: string | null;
  currentUrl: string | null;
  latestScreenshotId: string | null;
  latestPageTitle: string | null;
  recentFrames: BrowserFrameItem[];
  milestones: Milestone[];
  actionLog: ActionLogEntry[];
  alerts: SecurityAlertEntry[];
  recoveredErrors: RecoveredErrorEntry[];
  pendingApproval: ApprovalRequestedData | null;
  lastApprovalResolution: ApprovalResolvedData | null;
  pendingApprovalDecision: ApprovalDecision | null;
  pendingControlAction: ControlAction | null;
  controlAckNote: string | null;
  killConfirmed: boolean;
  killConfirmedNote: string | null;
  claimResult: ClaimResult | null;
  reportAvailable: boolean;
  counters: TaskCounters;
  lastAppliedSeq: number;
  appliedEventIds: Record<string, true>;
}

export type TaskReducerAction =
  | { type: "SNAPSHOT_LOADED"; task: Task; events: TridentEvent[] }
  | { type: "EVENT_RECEIVED"; event: TridentEvent }
  | { type: "SET_PENDING_APPROVAL_DECISION"; decision: ApprovalDecision | null }
  | { type: "SET_PENDING_CONTROL"; action: ControlAction | null };

export function createInitialTaskViewState(): TaskViewState {
  return {
    task: null,
    status: "CREATED",
    statusMessage: null,
    currentUrl: null,
    latestScreenshotId: null,
    latestPageTitle: null,
    recentFrames: [],
    milestones: [],
    actionLog: [],
    alerts: [],
    recoveredErrors: [],
    pendingApproval: null,
    lastApprovalResolution: null,
    pendingApprovalDecision: null,
    pendingControlAction: null,
    controlAckNote: null,
    killConfirmed: false,
    killConfirmedNote: null,
    claimResult: null,
    reportAvailable: false,
    counters: {
      blockedActions: 0,
      securityAlerts: 0,
      recoveredErrors: 0,
      milestonesCompleted: 0,
      totalMilestones: 0,
    },
    lastAppliedSeq: 0,
    appliedEventIds: {},
  };
}

function recomputeMilestoneCounters(milestones: Milestone[]): {
  milestonesCompleted: number;
  totalMilestones: number;
} {
  let completed = 0;
  for (const m of milestones) {
    if (m.state === "done") {
      completed += 1;
    }
  }
  return {
    milestonesCompleted: completed,
    totalMilestones: milestones.length,
  };
}

export function applyTridentEvent(
  state: TaskViewState,
  event: TridentEvent
): TaskViewState {
  // Ignore events with a seq or event_id already applied
  if (event.seq <= state.lastAppliedSeq || state.appliedEventIds[event.event_id]) {
    return state;
  }

  const nextAppliedIds: Record<string, true> = {
    ...state.appliedEventIds,
    [event.event_id]: true,
  };

  let next: TaskViewState = {
    ...state,
    lastAppliedSeq: event.seq,
    appliedEventIds: nextAppliedIds,
    task: state.task
      ? {
          ...state.task,
          updated_at: event.timestamp,
        }
      : null,
  };

  switch (event.type) {
    case "status_changed": {
      const data = event.data as unknown as StatusChangedData;
      const newStatus = data.status;
      next = {
        ...next,
        status: newStatus,
        statusMessage: data.message ?? next.statusMessage,
        task: next.task
          ? {
              ...next.task,
              status: newStatus,
              outcome: data.outcome ?? next.task.outcome,
            }
          : null,
      };
      if (newStatus === "KILLED") {
        next.pendingApproval = null;
        next.pendingApprovalDecision = null;
        next.pendingControlAction = null;
      }
      if (
        (newStatus === "FAILED" || newStatus === "UNCERTAIN") &&
        !next.claimResult
      ) {
        next.claimResult = {
          claimReference: next.task?.claim_reference ?? null,
          outcome: data.outcome ?? (newStatus === "FAILED" ? "FAILED" : "UNCERTAIN"),
          evidenceScreenshotId: next.latestScreenshotId,
          notes:
            data.message ??
            (newStatus === "FAILED"
              ? "Task ended without submitting a claim."
              : "Task ended with an uncertain outcome."),
        };
      }
      break;
    }

    case "plan_updated": {
      const data = event.data as unknown as PlanUpdatedData;
      const milestones = Array.isArray(data.milestones) ? data.milestones : [];
      const mCounts = recomputeMilestoneCounters(milestones);
      next = {
        ...next,
        milestones,
        counters: {
          ...next.counters,
          ...mCounts,
        },
      };
      break;
    }

    case "milestone_updated": {
      const data = event.data as unknown as MilestoneUpdatedData;
      const existingIndex = next.milestones.findIndex(
        (m) => m.milestone_id === data.milestone_id
      );
      const updatedMilestones =
        existingIndex >= 0
          ? next.milestones.map((m, idx) =>
              idx === existingIndex
                ? { milestone_id: data.milestone_id, title: data.title, state: data.state }
                : m
            )
          : [
              ...next.milestones,
              { milestone_id: data.milestone_id, title: data.title, state: data.state },
            ];
      const mCounts = recomputeMilestoneCounters(updatedMilestones);
      next = {
        ...next,
        milestones: updatedMilestones,
        counters: {
          ...next.counters,
          ...mCounts,
        },
      };
      break;
    }

    case "browser_frame": {
      const data = event.data as unknown as BrowserFrameData;
      const frame: BrowserFrameItem = {
        screenshotId: data.screenshot_id,
        url: data.url,
        title: data.title ?? null,
        seq: event.seq,
        timestamp: event.timestamp,
      };
      const frames = [...next.recentFrames, frame].slice(-8);
      next = {
        ...next,
        currentUrl: data.url,
        latestScreenshotId: data.screenshot_id,
        latestPageTitle: data.title ?? null,
        recentFrames: frames,
        task: next.task
          ? {
              ...next.task,
              current_url: data.url,
              latest_screenshot_id: data.screenshot_id,
            }
          : null,
      };
      break;
    }

    case "action_logged": {
      const data = event.data as unknown as ActionLoggedData;
      const entry: ActionLogEntry = {
        eventId: event.event_id,
        seq: event.seq,
        timestamp: event.timestamp,
        source: event.source,
        actionId: data.action_id,
        actionType: data.action_type,
        target: data.target,
        summary: data.summary,
        decision: data.decision,
        outcome: data.outcome,
        reason: data.reason,
      };
      const isBlocked = data.decision === "BLOCK" || data.outcome === "blocked";
      next = {
        ...next,
        actionLog: [...next.actionLog, entry],
        counters: {
          ...next.counters,
          blockedActions: next.counters.blockedActions + (isBlocked ? 1 : 0),
        },
      };
      break;
    }

    case "security_alert": {
      const data = event.data as unknown as SecurityAlertData;
      const alert: SecurityAlertEntry = {
        eventId: event.event_id,
        seq: event.seq,
        timestamp: event.timestamp,
        alertId: data.alert_id,
        severity: data.severity,
        title: data.title,
        reason: data.reason,
        blockedActionId: data.blocked_action_id,
      };
      next = {
        ...next,
        alerts: [...next.alerts, alert],
        counters: {
          ...next.counters,
          securityAlerts: next.counters.securityAlerts + 1,
        },
      };
      break;
    }

    case "approval_requested": {
      const data = event.data as unknown as ApprovalRequestedData;
      next = {
        ...next,
        pendingApproval: data,
        pendingApprovalDecision: null,
      };
      break;
    }

    case "approval_resolved": {
      const data = event.data as unknown as ApprovalResolvedData;
      const matchesPending =
        next.pendingApproval?.approval_id === data.approval_id;
      next = {
        ...next,
        pendingApproval: matchesPending ? null : next.pendingApproval,
        pendingApprovalDecision: matchesPending ? null : next.pendingApprovalDecision,
        lastApprovalResolution: data,
      };
      break;
    }

    case "error_recovered": {
      const data = event.data as unknown as ErrorRecoveredData;
      const err: RecoveredErrorEntry = {
        eventId: event.event_id,
        seq: event.seq,
        timestamp: event.timestamp,
        errorId: data.error_id,
        summary: data.summary,
        recoverySummary: data.recovery_summary,
      };
      next = {
        ...next,
        recoveredErrors: [...next.recoveredErrors, err],
        counters: {
          ...next.counters,
          recoveredErrors: next.counters.recoveredErrors + 1,
        },
      };
      break;
    }

    case "control_ack": {
      const data = event.data as unknown as ControlAckData;
      next = {
        ...next,
        pendingControlAction:
          next.pendingControlAction === data.action ? null : next.pendingControlAction,
        controlAckNote: data.note ?? `${data.action} confirmed`,
      };
      break;
    }

    case "kill_confirmed": {
      const data = event.data as unknown as KillConfirmedData;
      next = {
        ...next,
        killConfirmed: true,
        killConfirmedNote: data.note,
        pendingControlAction: null,
        pendingApproval: null,
        pendingApprovalDecision: null,
      };
      break;
    }

    case "claim_verified": {
      const data = event.data as unknown as ClaimVerifiedData;
      next = {
        ...next,
        claimResult: {
          claimReference: data.claim_reference ?? null,
          outcome: data.outcome,
          evidenceScreenshotId:
            data.evidence_screenshot_id ?? next.latestScreenshotId,
          notes: data.notes,
        },
        task: next.task
          ? {
              ...next.task,
              claim_reference: data.claim_reference ?? null,
              outcome: data.outcome,
            }
          : null,
      };
      break;
    }

    case "report_ready": {
      const data = event.data as unknown as ReportReadyData;
      next = {
        ...next,
        reportAvailable: Boolean(data.report_available),
      };
      break;
    }

    default:
      break;
  }

  return next;
}

export function taskEventsReducer(
  state: TaskViewState,
  action: TaskReducerAction
): TaskViewState {
  switch (action.type) {
    case "SNAPSHOT_LOADED": {
      const base: TaskViewState = {
        ...createInitialTaskViewState(),
        task: action.task,
        status: action.task.status,
        currentUrl: action.task.current_url,
        latestScreenshotId: action.task.latest_screenshot_id,
      };
      const sorted = [...action.events].sort((a, b) => a.seq - b.seq);
      let next = base;
      for (const evt of sorted) {
        next = applyTridentEvent(next, evt);
      }
      return next;
    }

    case "EVENT_RECEIVED":
      return applyTridentEvent(state, action.event);

    case "SET_PENDING_APPROVAL_DECISION":
      return {
        ...state,
        pendingApprovalDecision: action.decision,
      };

    case "SET_PENDING_CONTROL":
      return {
        ...state,
        pendingControlAction: action.action,
      };

    default:
      return state;
  }
}
