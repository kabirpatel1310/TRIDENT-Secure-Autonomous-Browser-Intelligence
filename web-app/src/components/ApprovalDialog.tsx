"use client";

import React from "react";
import { sanitizeLogText, truncateText } from "@/lib/redact";
import { UI_TOKENS } from "@/lib/theme";
import { ApprovalDecision, ApprovalRequestedData } from "@/lib/types";
import { ErrorBanner } from "./ErrorBanner";
import { LoadingSpinner } from "./LoadingSpinner";

interface ApprovalDialogProps {
  taskId: string;
  approval: ApprovalRequestedData;
  pendingDecision: ApprovalDecision | null;
  error: string | null;
  disabled?: boolean;
  onDecision: (decision: ApprovalDecision) => void;
  onClearError?: () => void;
}

function splitDestinationHost(destination: string): {
  protocol: string;
  host: string;
  rest: string;
} {
  try {
    const parsed = new URL(destination);
    return {
      protocol: `${parsed.protocol}//`,
      host: parsed.host,
      rest: `${parsed.pathname}${parsed.search}${parsed.hash}`,
    };
  } catch {
    return { protocol: "", host: destination, rest: "" };
  }
}

export function ApprovalDialog({
  taskId,
  approval,
  pendingDecision,
  error,
  disabled = false,
  onDecision,
  onClearError,
}: ApprovalDialogProps) {
  const { protocol, host, rest } = splitDestinationHost(approval.destination);
  const isWaiting = pendingDecision !== null;
  const buttonsDisabled = disabled || isWaiting;

  return (
    <section
      role="region"
      aria-labelledby="approval-card-title"
      className="rounded-3xl border-2 border-amber-300 bg-amber-50/90 backdrop-blur-sm p-6 shadow-[0_14px_34px_-14px_rgba(217,119,6,0.22)] animate-fade-slide-up"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <span className="inline-block rounded-full bg-amber-200 px-3 py-0.5 text-xs font-bold uppercase tracking-wide text-amber-950">
            Human Approval Required
          </span>
          <h2
            id="approval-card-title"
            className="mt-2 text-base font-semibold text-slate-900"
          >
            {truncateText(approval.title, 160)}
          </h2>
        </div>
        <div className="text-right font-mono text-[11px] text-slate-600">
          <div>Task: {taskId.slice(0, 8)}</div>
          <div>Approval: {approval.approval_id}</div>
        </div>
      </div>

      {error ? (
        <div className="mt-3">
          <ErrorBanner
            title="Approval error"
            message={error}
            onDismiss={onClearError}
          />
        </div>
      ) : null}

      <div className="mt-4 space-y-3 rounded-md border border-amber-200 bg-white p-4 text-sm">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Target Destination
          </p>
          <p className="mt-1 break-all font-mono text-xs text-slate-700">
            <span>{protocol}</span>
            <mark className="rounded bg-amber-100 px-1 py-0.5 font-bold text-slate-950">
              {truncateText(host, 120)}
            </mark>
            <span>{truncateText(rest, 120)}</span>
          </p>
        </div>

        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Attached Files
          </p>
          {approval.files.length === 0 ? (
            <p className="mt-1 text-xs text-slate-600">No files attached</p>
          ) : (
            <ul className="mt-1 flex flex-wrap gap-2">
              {approval.files.map((fileId) => (
                <li
                  key={fileId}
                  className="rounded border border-slate-300 bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-800"
                >
                  {truncateText(fileId, 80)}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Redacted Payload Summary
          </p>
          <dl className="mt-1.5 divide-y divide-slate-100 rounded border border-slate-200">
            {approval.fields_summary.map((field) => (
              <div
                key={field.name}
                className="grid grid-cols-1 gap-1 px-3 py-1.5 text-xs sm:grid-cols-3"
              >
                <dt className="font-medium text-slate-700">
                  {truncateText(field.name, 60)}
                </dt>
                <dd className="sm:col-span-2 text-slate-900 break-words">
                  {sanitizeLogText(field.value_redacted, 240)}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs text-slate-700" aria-live="polite">
          {isWaiting ? (
            <span className="inline-flex items-center gap-2 font-medium text-amber-950">
              <LoadingSpinner size="sm" label="Waiting for confirmation" />
              <span>Waiting for confirmation...</span>
            </span>
          ) : (
            <span>
              Review destination domain and redacted fields before approving.
            </span>
          )}
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            disabled={buttonsDisabled}
            onClick={() => onDecision("reject")}
            className="inline-flex items-center justify-center rounded-full border border-red-300 bg-white px-5 py-2 text-sm font-medium text-red-700 transition-all duration-150 hover:bg-red-50 active:scale-[0.98] focus:outline-none focus:ring-2 focus:ring-red-500 focus:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {pendingDecision === "reject" ? "Requesting..." : "Reject"}
          </button>
          <button
            type="button"
            disabled={buttonsDisabled}
            onClick={() => onDecision("approve")}
            className="inline-flex items-center justify-center rounded-full bg-emerald-700 px-5 py-2 text-sm font-medium text-white shadow-sm transition-all duration-150 hover:bg-emerald-800 hover:-translate-y-0.5 active:scale-[0.98] focus:outline-none focus:ring-2 focus:ring-emerald-600 focus:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:translate-y-0"
          >
            {pendingDecision === "approve" ? "Requesting..." : "Approve"}
          </button>
        </div>
      </div>
    </section>
  );
}
