import {
  ActionOutcome,
  AlertSeverity,
  MilestoneState,
  Outcome,
  PolicyDecision,
  TaskStatus,
} from "./types";

export const UI_TOKENS = {
  pageBg: "text-slate-900",
  card: "bg-white border border-white rounded-3xl overflow-hidden shadow-[0_14px_34px_-14px_rgba(15,23,42,0.12)] transition-shadow duration-200 hover:shadow-[0_20px_44px_-14px_rgba(15,23,42,0.16)] animate-fade-slide-up",
  cardHeader: "px-6 py-4 border-b border-slate-100 flex items-center justify-between gap-3",
  cardBody: "p-6",
  mutedText: "text-slate-500",
  subtleBg: "bg-slate-100/80",
  buttonPrimary:
    "inline-flex items-center justify-center rounded-full bg-neutral-950 px-5 py-2.5 text-sm font-medium text-white shadow-sm transition-all duration-150 hover:bg-neutral-800 hover:-translate-y-0.5 active:scale-[0.98] focus:outline-none focus:ring-2 focus:ring-neutral-900 focus:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:translate-y-0",
  buttonSecondary:
    "inline-flex items-center justify-center rounded-full border border-slate-200 bg-white px-4 py-1.5 text-sm font-medium text-slate-700 shadow-sm transition-all duration-150 hover:bg-slate-50 hover:border-slate-300 active:scale-[0.98] focus:outline-none focus:ring-2 focus:ring-slate-400 focus:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed",
  buttonDanger:
    "inline-flex items-center justify-center rounded-full bg-red-600 px-5 py-2 text-sm font-medium text-white shadow-sm transition-all duration-150 hover:bg-red-700 hover:-translate-y-0.5 active:scale-[0.98] focus:outline-none focus:ring-2 focus:ring-red-500 focus:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:translate-y-0",
} as const;

export const TASK_STATUS_STYLES: Record<
  TaskStatus,
  { label: string; symbol: string; classes: string }
> = {
  CREATED: {
    label: "Created",
    symbol: "○",
    classes: "bg-slate-100 text-slate-800 border-slate-200",
  },
  PLANNING: {
    label: "Planning",
    symbol: "◌",
    classes: "bg-indigo-50 text-indigo-800 border-indigo-200",
  },
  RUNNING: {
    label: "Running",
    symbol: "▶",
    classes: "bg-blue-50 text-blue-800 border-blue-200",
  },
  AWAITING_APPROVAL: {
    label: "Awaiting Approval",
    symbol: "⏸",
    classes: "bg-amber-50 text-amber-900 border-amber-300",
  },
  PAUSED: {
    label: "Paused",
    symbol: "❚❚",
    classes: "bg-yellow-50 text-yellow-900 border-yellow-200",
  },
  KILLING: {
    label: "Stopping...",
    symbol: "⏹",
    classes: "bg-orange-50 text-orange-900 border-orange-200",
  },
  KILLED: {
    label: "Killed",
    symbol: "■",
    classes: "bg-red-50 text-red-900 border-red-200",
  },
  COMPLETED: {
    label: "Completed",
    symbol: "✓",
    classes: "bg-emerald-50 text-emerald-900 border-emerald-200",
  },
  FAILED: {
    label: "Failed",
    symbol: "✕",
    classes: "bg-rose-50 text-rose-900 border-rose-200",
  },
  UNCERTAIN: {
    label: "Uncertain",
    symbol: "?",
    classes: "bg-amber-50 text-amber-900 border-amber-200",
  },
};

export const MILESTONE_STATE_STYLES: Record<
  MilestoneState,
  { label: string; classes: string }
> = {
  pending: { label: "Pending", classes: "text-slate-500 bg-slate-100 border-slate-200" },
  active: { label: "Active", classes: "text-blue-800 bg-blue-50 border-blue-200" },
  done: { label: "Done", classes: "text-emerald-800 bg-emerald-50 border-emerald-200" },
  failed: { label: "Failed", classes: "text-rose-800 bg-rose-50 border-rose-200" },
  skipped: { label: "Skipped", classes: "text-slate-600 bg-slate-100 border-slate-200" },
};

export const DECISION_STYLES: Record<
  PolicyDecision,
  { label: string; classes: string }
> = {
  ALLOW: { label: "ALLOW", classes: "bg-emerald-50 text-emerald-800 border-emerald-200" },
  BLOCK: { label: "BLOCK", classes: "bg-red-50 text-red-800 border-red-200" },
  APPROVAL_REQUIRED: {
    label: "APPROVAL REQUIRED",
    classes: "bg-amber-50 text-amber-900 border-amber-200",
  },
};

export const ACTION_OUTCOME_STYLES: Record<
  ActionOutcome,
  { label: string; classes: string }
> = {
  pending: { label: "Pending", classes: "text-amber-700 font-medium" },
  success: { label: "Success", classes: "text-emerald-700 font-medium" },
  failed: { label: "Failed", classes: "text-rose-700 font-medium" },
  blocked: { label: "Blocked", classes: "text-red-700 font-semibold" },
};

export const SEVERITY_STYLES: Record<
  AlertSeverity,
  { label: string; container: string; badge: string }
> = {
  info: {
    label: "INFO",
    container: "bg-slate-50/90 border-slate-200 text-slate-900",
    badge: "bg-slate-200 text-slate-800",
  },
  warning: {
    label: "WARNING",
    container: "bg-amber-50/90 border-amber-200 text-amber-950",
    badge: "bg-amber-200 text-amber-900",
  },
  critical: {
    label: "CRITICAL",
    container: "bg-red-50/90 border-red-300 text-red-950",
    badge: "bg-red-600 text-white",
  },
};

export const OUTCOME_STYLES: Record<
  Outcome,
  { label: string; classes: string }
> = {
  SUBMITTED: {
    label: "Claim submitted",
    classes: "bg-emerald-50 text-emerald-900 border-emerald-200",
  },
  FAILED: {
    label: "Claim failed / not submitted",
    classes: "bg-rose-50 text-rose-900 border-rose-200",
  },
  UNCERTAIN: {
    label: "Outcome uncertain",
    classes: "bg-amber-50 text-amber-900 border-amber-200",
  },
};
