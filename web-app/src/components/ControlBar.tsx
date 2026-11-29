"use client";

import React, { useState } from "react";
import { UI_TOKENS } from "@/lib/theme";
import { ControlAction, TaskStatus } from "@/lib/types";
import { ConfirmDialog } from "./ConfirmDialog";

interface ControlBarProps {
  status: TaskStatus;
  pendingControlAction: ControlAction | null;
  killConfirmed: boolean;
  killConfirmedNote: string | null;
  onControl: (action: ControlAction) => void;
}

const TERMINAL_STATUSES = new Set<TaskStatus>([
  "KILLED",
  "COMPLETED",
  "FAILED",
  "UNCERTAIN",
]);

export function ControlBar({
  status,
  pendingControlAction,
  killConfirmed,
  killConfirmedNote,
  onControl,
}: ControlBarProps) {
  const [confirmKillOpen, setConfirmKillOpen] = useState(false);

  const isTerminal = TERMINAL_STATUSES.has(status);
  const isKilled = status === "KILLED" || killConfirmed;
  const isKilling = status === "KILLING" || pendingControlAction === "kill";
  const isPaused = status === "PAUSED";
  const anyPending = pendingControlAction !== null;

  const pauseDisabled = isTerminal || isKilling || isPaused || anyPending;
  const resumeDisabled = isTerminal || isKilling || !isPaused || anyPending;
  const killDisabled = isTerminal || isKilling || anyPending;

  return (
    <section
      aria-label="Task Controls"
      className={`${UI_TOKENS.card} px-6 py-4 flex flex-wrap items-center justify-between gap-4`}
    >
      <div className="text-xs text-slate-600">
        {isKilled ? (
          <p className="font-semibold text-red-900">
            Stop confirmed: {killConfirmedNote || "Completed external effects cannot be undone."}
          </p>
        ) : pendingControlAction ? (
          <p className="font-medium text-slate-800" aria-live="polite">
            Requesting {pendingControlAction} confirmation from AEGIS...
          </p>
        ) : (
          <p>
            Operator controls route through AEGIS and wait for backend confirmation.
          </p>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={pauseDisabled}
          onClick={() => onControl("pause")}
          className={UI_TOKENS.buttonSecondary}
        >
          {pendingControlAction === "pause" ? "Requesting..." : "Pause"}
        </button>

        <button
          type="button"
          disabled={resumeDisabled}
          onClick={() => onControl("resume")}
          className={UI_TOKENS.buttonSecondary}
        >
          {pendingControlAction === "resume" ? "Requesting..." : "Resume"}
        </button>

        <button
          type="button"
          disabled={killDisabled}
          onClick={() => setConfirmKillOpen(true)}
          className={UI_TOKENS.buttonDanger}
        >
          {isKilling ? "Requesting Kill..." : "Kill Task"}
        </button>
      </div>

      <ConfirmDialog
        open={confirmKillOpen}
        title="Confirm Kill Task"
        message="This stops the task. Actions already completed outside the system cannot be undone."
        confirmLabel="Confirm Kill"
        cancelLabel="Keep Running"
        destructive
        onCancel={() => setConfirmKillOpen(false)}
        onConfirm={() => {
          setConfirmKillOpen(false);
          onControl("kill");
        }}
      />
    </section>
  );
}
