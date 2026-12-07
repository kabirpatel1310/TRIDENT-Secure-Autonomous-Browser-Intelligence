"use client";

import React, { useState } from "react";
import { ActionLogEntry } from "@/hooks/useTaskEvents";
import { sanitizeLogText } from "@/lib/redact";
import { ACTION_OUTCOME_STYLES, DECISION_STYLES } from "@/lib/theme";

interface ActionRowProps {
  entry: ActionLogEntry;
}

function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function ActionRow({ entry }: ActionRowProps) {
  const [expanded, setExpanded] = useState(false);

  const decisionStyle = DECISION_STYLES[entry.decision];
  const outcomeStyle = ACTION_OUTCOME_STYLES[entry.outcome];

  return (
    <>
      <tr
        onClick={() => setExpanded((prev) => !prev)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            setExpanded((prev) => !prev);
          }
        }}
        tabIndex={0}
        aria-expanded={expanded}
        className="cursor-pointer border-b border-slate-100 text-xs transition-colors duration-150 hover:bg-slate-50/90 focus:bg-slate-100 focus:outline-none"
      >
        <td className="whitespace-nowrap py-2.5 pl-5 pr-2 font-mono text-[11px] text-slate-600">
          {formatTime(entry.timestamp)}
        </td>
        <td className="whitespace-nowrap px-2 py-2.5 font-medium text-slate-800">
          {entry.source}
        </td>
        <td className="whitespace-nowrap px-2 py-2.5 font-mono text-[11px] text-slate-700">
          {entry.actionType}
        </td>
        <td className="max-w-[125px] truncate px-2 py-2.5 text-slate-800">
          {sanitizeLogText(entry.target, 80)}
        </td>
        <td className="whitespace-nowrap px-2 py-2.5">
          <span
            className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold ${decisionStyle.classes}`}
          >
            {entry.decision === "APPROVAL_REQUIRED" ? "APPROVAL" : decisionStyle.label}
          </span>
        </td>
        <td className={`whitespace-nowrap py-2.5 pl-2 pr-5 ${outcomeStyle.classes}`}>
          {outcomeStyle.label}
        </td>
      </tr>

      {expanded ? (
        <tr className="border-b border-slate-100 bg-slate-50/80 text-xs">
          <td colSpan={6} className="px-6 py-3.5 space-y-1.5">
            <div className="flex flex-wrap gap-x-6 gap-y-1 text-slate-600">
              <span>
                <strong className="text-slate-800">Action ID:</strong>{" "}
                <span className="font-mono">{entry.actionId}</span>
              </span>
              <span>
                <strong className="text-slate-800">Seq:</strong> #{entry.seq}
              </span>
            </div>
            <p className="text-slate-800">
              <strong>Summary:</strong> {sanitizeLogText(entry.summary, 400)}
            </p>
            <p className="text-slate-700 break-all">
              <strong>Target:</strong> {sanitizeLogText(entry.target, 300)}
            </p>
            {entry.reason ? (
              <p className="text-slate-700">
                <strong>Policy / Status Reason:</strong>{" "}
                {sanitizeLogText(entry.reason, 400)}
              </p>
            ) : null}
          </td>
        </tr>
      ) : null}
    </>
  );
}
