export type TaskStatus =
  | "CREATED"
  | "PLANNING"
  | "RUNNING"
  | "AWAITING_APPROVAL"
  | "PAUSED"
  | "KILLING"
  | "KILLED"
  | "COMPLETED"
  | "FAILED"
  | "UNCERTAIN";

export type Outcome = "SUBMITTED" | "FAILED" | "UNCERTAIN";

export type EventSource = "RESOLVE" | "SENTINEL" | "AEGIS" | "WEB";

export type MilestoneState =
  | "pending"
  | "active"
  | "done"
  | "failed"
  | "skipped";

export interface Milestone {
  milestone_id: string;
  title: string;
  state: MilestoneState;
}

export type ActionType = "navigate" | "click" | "fill" | "read" | "attach";
export type PolicyDecision = "ALLOW" | "BLOCK" | "APPROVAL_REQUIRED";
export type ActionOutcome = "pending" | "success" | "failed" | "blocked";
export type AlertSeverity = "info" | "warning" | "critical";
export type ControlAction = "pause" | "resume" | "kill";
export type ApprovalDecision = "approve" | "reject";

export interface Task {
  id: string;
  grievance: string;
  invoice_file_id: string | null;
  status: TaskStatus;
  created_at: string;
  updated_at: string;
  current_url: string | null;
  latest_screenshot_id: string | null;
  claim_reference: string | null;
  outcome: Outcome | null;
}

export interface StatusChangedData {
  status: TaskStatus;
  message?: string;
  outcome?: Outcome;
}

export interface MilestoneUpdatedData {
  milestone_id: string;
  title: string;
  state: MilestoneState;
}

export interface PlanUpdatedData {
  milestones: Milestone[];
}

export interface BrowserFrameData {
  screenshot_id: string;
  url: string;
  title?: string;
}

export interface ActionLoggedData {
  action_id: string;
  action_type: ActionType;
  target: string;
  summary: string;
  decision: PolicyDecision;
  outcome: ActionOutcome;
  reason?: string;
}

export interface SecurityAlertData {
  alert_id: string;
  severity: AlertSeverity;
  title: string;
  reason: string;
  blocked_action_id?: string;
}

export interface ApprovalFieldSummary {
  name: string;
  value_redacted: string;
}

export interface ApprovalRequestedData {
  approval_id: string;
  action_id: string;
  title: string;
  destination: string;
  files: string[];
  fields_summary: ApprovalFieldSummary[];
  expires_at?: string;
}

export interface ApprovalResolvedData {
  approval_id: string;
  decision: ApprovalDecision | "expired";
}

export interface ErrorRecoveredData {
  error_id: string;
  summary: string;
  recovery_summary: string;
}

export interface ControlAckData {
  action: ControlAction;
  confirmed: boolean;
  note?: string;
}

export interface KillConfirmedData {
  note: string;
}

export interface ClaimVerifiedData {
  claim_reference: string | null;
  outcome: Outcome;
  evidence_screenshot_id?: string;
  notes: string;
}

export interface ReportReadyData {
  report_available: boolean;
}

export type EventType =
  | "status_changed"
  | "milestone_updated"
  | "plan_updated"
  | "browser_frame"
  | "action_logged"
  | "security_alert"
  | "approval_requested"
  | "approval_resolved"
  | "error_recovered"
  | "control_ack"
  | "kill_confirmed"
  | "claim_verified"
  | "report_ready";

export interface TridentEvent {
  event_id: string;
  task_id: string;
  seq: number;
  timestamp: string;
  source: EventSource;
  type: EventType;
  data: Record<string, unknown>;
}

export interface TaskDetailResponse {
  task: Task;
  events: TridentEvent[];
}

export interface ApprovalRequest {
  approval_id: string;
  decision: ApprovalDecision;
}

export interface ApprovalResponse {
  task_id: string;
  approval_id: string;
  decision: ApprovalDecision;
  accepted: boolean;
}

export interface ControlRequest {
  action: ControlAction;
}

export interface ControlResponse {
  task_id: string;
  action: ControlAction;
  accepted: boolean;
}

export interface RedactedReport {
  generated_at: string;
  task: Task;
  milestones: Milestone[];
  blocked_actions: Array<Record<string, unknown>>;
  security_alerts: Array<Record<string, unknown>>;
  recovered_errors: Array<Record<string, unknown>>;
  claim_reference: string | null;
  outcome: Outcome | null;
  notice: string;
  timeline: Array<Record<string, unknown>>;
}

export type ConnectionStatus = "live" | "reconnecting" | "offline";
