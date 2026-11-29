import React from "react";
import { ClaimResult, TaskCounters } from "@/hooks/useTaskEvents";
import { getScreenshotUrl } from "@/lib/api";
import { sanitizeLogText, truncateText } from "@/lib/redact";
import { OUTCOME_STYLES, UI_TOKENS } from "@/lib/theme";
import { TaskStatus } from "@/lib/types";
import { ExportButton } from "./ExportButton";

interface ResultCardProps {
  taskId: string;
  status: TaskStatus;
  claimResult: ClaimResult | null;
  counters: TaskCounters;
  killConfirmedNote: string | null;
}

export function ResultCard({
  taskId,
  status,
  claimResult,
  counters,
  killConfirmedNote,
}: ResultCardProps) {
  const isEnded =
    claimResult !== null ||
    status === "COMPLETED" ||
    status === "FAILED" ||
    status === "UNCERTAIN" ||
    status === "KILLED";

  if (!isEnded) return null;

  const outcome = claimResult?.outcome ?? null;
  const outcomeStyle = outcome ? OUTCOME_STYLES[outcome] : null;

  return (
    <section aria-label="Task Result" className={UI_TOKENS.card}>
      <div className={UI_TOKENS.cardHeader}>
        <div className="flex flex-wrap items-center gap-2.5">
          <h2 className="text-base font-semibold text-slate-900">
            Execution Result
          </h2>
          {outcomeStyle ? (
            <span
              className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${outcomeStyle.classes}`}
            >
              {outcomeStyle.label}
            </span>
          ) : status === "KILLED" ? (
            <span className="rounded-full border border-red-300 bg-red-50 px-2.5 py-0.5 text-xs font-semibold text-red-900">
              Stopped by Operator
            </span>
          ) : null}
        </div>
        <ExportButton taskId={taskId} />
      </div>

      <div className={`${UI_TOKENS.cardBody} space-y-4`}>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <div className="md:col-span-2 space-y-3 text-sm">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div className="rounded-md border border-slate-200 bg-slate-50 p-3">
                <p className="text-xs font-medium text-slate-600">
                  Claim Reference
                </p>
                <p className="mt-1 font-mono text-sm font-semibold text-slate-900">
                  {claimResult?.claimReference
                    ? truncateText(claimResult.claimReference, 64)
                    : "None (not submitted)"}
                </p>
              </div>
              <div className="rounded-md border border-slate-200 bg-slate-50 p-3">
                <p className="text-xs font-medium text-slate-600">
                  Safety Summary
                </p>
                <p className="mt-1 text-xs text-slate-800">
                  {counters.blockedActions} blocked · {counters.securityAlerts} alerts ·{" "}
                  {counters.recoveredErrors} recovered ·{" "}
                  {counters.milestonesCompleted}/{counters.totalMilestones} milestones
                </p>
              </div>
            </div>

            <div className="rounded-md border border-slate-200 p-3">
              <p className="text-xs font-medium text-slate-600">Notes</p>
              <p className="mt-1 text-sm text-slate-800">
                {status === "KILLED"
                  ? killConfirmedNote ||
                    "Task was stopped by the operator. Completed external effects cannot be undone."
                  : sanitizeLogText(
                      claimResult?.notes ||
                        "Task completed execution.",
                      400
                    )}
              </p>
            </div>

            <p className="rounded-md border border-slate-200 bg-slate-100 px-3 py-2 text-xs font-medium text-slate-800">
              A submitted claim is not the same as an approved refund.
            </p>
          </div>

          <div>
            <p className="mb-1.5 text-xs font-medium text-slate-600">
              Evidence Screenshot
            </p>
            {claimResult?.evidenceScreenshotId ? (
              <div className="overflow-hidden rounded-md border border-slate-200 bg-slate-100">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={getScreenshotUrl(claimResult.evidenceScreenshotId)}
                  alt="Claim verification evidence screenshot"
                  className="w-full h-auto object-contain"
                />
              </div>
            ) : (
              <div className="flex h-32 items-center justify-center rounded-md border border-dashed border-slate-300 bg-slate-50 p-3 text-center text-xs text-slate-500">
                No confirmation screenshot captured.
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
