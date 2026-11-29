"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import React, { useEffect, useState } from "react";
import { ActionLog } from "@/components/ActionLog";
import { ApprovalDialog } from "@/components/ApprovalDialog";
import { BrowserView } from "@/components/BrowserView";
import { ConnectionIndicator } from "@/components/ConnectionIndicator";
import { ControlBar } from "@/components/ControlBar";
import { EmptyState } from "@/components/EmptyState";
import { ErrorBanner } from "@/components/ErrorBanner";
import { ExportButton } from "@/components/ExportButton";
import { LoadingSpinner } from "@/components/LoadingSpinner";
import { MilestoneList } from "@/components/MilestoneList";
import { ResultCard } from "@/components/ResultCard";
import { SecurityAlerts } from "@/components/SecurityAlerts";
import { StatCounters } from "@/components/StatCounters";
import { StatusBadge } from "@/components/StatusBadge";
import {
  ActionLogFilter,
  TaskAnalyticsCharts,
} from "@/components/TaskAnalyticsCharts";
import { useTaskEvents } from "@/hooks/useTaskEvents";
import { sanitizeLogText } from "@/lib/redact";
import { UI_TOKENS } from "@/lib/theme";
import { TaskStatus } from "@/lib/types";

const TERMINAL_STATUSES = new Set<TaskStatus>([
  "KILLED",
  "COMPLETED",
  "FAILED",
  "UNCERTAIN",
]);

function formatElapsed(createdAtIso: string, updatedAtIso: string, isTerminal: boolean, nowMs: number): string {
  const start = Date.parse(createdAtIso);
  if (Number.isNaN(start)) return "00:00";
  const end = isTerminal ? Date.parse(updatedAtIso) || nowMs : nowMs;
  const totalSec = Math.max(0, Math.floor((end - start) / 1000));
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export default function TaskExecutionPage() {
  const params = useParams<{ id: string }>();
  const taskId = typeof params?.id === "string" ? params.id : "";

  const {
    state,
    loading,
    error,
    notFound,
    actionError,
    clearActionError,
    connectionStatus,
    retry,
    reconnectWs,
    handleApproval,
    handleControl,
  } = useTaskEvents(taskId);

  const [nowMs, setNowMs] = useState(() => Date.now());
  const [actionFilter, setActionFilter] = useState<ActionLogFilter | null>(null);
  const isTerminal = TERMINAL_STATUSES.has(state.status);

  useEffect(() => {
    if (isTerminal) return;
    const timer = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [isTerminal]);

  if (loading) {
    return (
      <div className={`${UI_TOKENS.card} flex items-center justify-center gap-3 p-12`}>
        <LoadingSpinner size="lg" label="Loading task" />
        <span className="text-sm text-slate-700">Loading task state and event log...</span>
      </div>
    );
  }

  if (notFound) {
    return (
      <EmptyState
        title="Task not found (404)"
        description={`No task exists with ID "${taskId}".`}
        action={
          <div className="flex items-center justify-center gap-3">
            <Link href="/tasks" className={UI_TOKENS.buttonSecondary}>
              View History
            </Link>
            <Link href="/" className={UI_TOKENS.buttonPrimary}>
              Submit New Task
            </Link>
          </div>
        }
      />
    );
  }

  if (error && !state.task) {
    return (
      <ErrorBanner
        title="Unable to connect to TRIDENT API"
        message={error}
        onRetry={retry}
      />
    );
  }

  const task = state.task;
  const shortId = taskId.slice(0, 8);
  const elapsed = task
    ? formatElapsed(task.created_at, task.updated_at, isTerminal, nowMs)
    : "00:00";

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className={`${UI_TOKENS.card} px-6 py-5`}>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-lg font-semibold text-slate-900">
                Task <span className="font-mono text-slate-700">#{shortId}</span>
              </h1>
              <StatusBadge status={state.status} />
              <ConnectionIndicator
                status={connectionStatus}
                onReconnect={reconnectWs}
              />
            </div>
            {task ? (
              <p className="text-xs text-slate-600 break-words">
                <strong className="text-slate-800">Grievance:</strong>{" "}
                {sanitizeLogText(task.grievance, 220)}
                {task.invoice_file_id ? (
                  <span className="ml-2 inline-block rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700">
                    File: {task.invoice_file_id}
                  </span>
                ) : null}
              </p>
            ) : null}
          </div>

          <div className="flex items-center gap-3">
            <div className="text-right">
              <p className="text-[11px] uppercase tracking-wide text-slate-500">
                Elapsed
              </p>
              <p className="font-mono text-sm font-semibold text-slate-900">
                {elapsed}
              </p>
            </div>
            <ExportButton taskId={taskId} />
          </div>
        </div>

        {state.statusMessage ? (
          <p className="mt-3 rounded-2xl border border-slate-200/80 bg-slate-50 px-4 py-2 text-xs text-slate-700">
            {sanitizeLogText(state.statusMessage, 300)}
          </p>
        ) : null}
      </div>

      {actionError ? (
        <ErrorBanner
          title="Command could not be completed"
          message={actionError}
          onDismiss={clearActionError}
        />
      ) : null}

      {/* Safety Control Bar */}
      <ControlBar
        status={state.status}
        pendingControlAction={state.pendingControlAction}
        killConfirmed={state.killConfirmed}
        killConfirmedNote={state.killConfirmedNote}
        onControl={handleControl}
      />

      {/* Pending Human Approval */}
      {state.pendingApproval && state.status !== "KILLED" ? (
        <ApprovalDialog
          taskId={taskId}
          approval={state.pendingApproval}
          pendingDecision={state.pendingApprovalDecision}
          error={actionError}
          disabled={state.status === "KILLING"}
          onDecision={handleApproval}
          onClearError={clearActionError}
        />
      ) : null}

      {/* Final Result Card */}
      <ResultCard
        taskId={taskId}
        status={state.status}
        claimResult={state.claimResult}
        counters={state.counters}
        killConfirmedNote={state.killConfirmedNote}
      />

      {/* Summary Counters */}
      <StatCounters counters={state.counters} />

      {/* Live Execution Visualizations */}
      <TaskAnalyticsCharts
        milestones={state.milestones}
        actionLog={state.actionLog}
        alerts={state.alerts}
        recoveredErrors={state.recoveredErrors}
        activeFilter={actionFilter}
        onSelectFilter={setActionFilter}
      />

      {/* Two-Column Execution Workspace */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-6">
          <BrowserView
            currentUrl={state.currentUrl}
            latestScreenshotId={state.latestScreenshotId}
            latestPageTitle={state.latestPageTitle}
            recentFrames={state.recentFrames}
          />
          <SecurityAlerts
            alerts={state.alerts}
            blockedCount={state.counters.blockedActions}
          />
        </div>

        <div className="space-y-5 lg:col-span-6">
          <MilestoneList milestones={state.milestones} />
          <ActionLog
            entries={state.actionLog}
            recoveredErrors={state.recoveredErrors}
            filter={actionFilter}
            onClearFilter={() => setActionFilter(null)}
          />
        </div>
      </div>
    </div>
  );
}
