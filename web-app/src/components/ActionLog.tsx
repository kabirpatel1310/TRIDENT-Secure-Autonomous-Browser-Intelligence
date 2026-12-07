"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { ActionLogEntry, RecoveredErrorEntry } from "@/hooks/useTaskEvents";
import { sanitizeLogText } from "@/lib/redact";
import { UI_TOKENS } from "@/lib/theme";
import { ActionRow } from "./ActionRow";
import { ActionLogFilter } from "./TaskAnalyticsCharts";

interface ActionLogProps {
  entries: ActionLogEntry[];
  recoveredErrors: RecoveredErrorEntry[];
  filter?: ActionLogFilter | null;
  onClearFilter?: () => void;
}

const PAGE_SIZE = 50;

export function ActionLog({
  entries,
  recoveredErrors,
  filter = null,
  onClearFilter,
}: ActionLogProps) {
  const [autoScroll, setAutoScroll] = useState(true);
  const [visibleLimit, setVisibleLimit] = useState(PAGE_SIZE);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const filteredEntries = useMemo(() => {
    if (!filter) return entries;
    return entries.filter((entry) => {
      if (filter.kind === "decision") return entry.decision === filter.value;
      if (filter.kind === "actionType") return entry.actionType === filter.value;
      if (filter.kind === "source") return entry.source === filter.value;
      return entry.outcome === filter.value;
    });
  }, [entries, filter]);

  const totalCount = filteredEntries.length;
  const hiddenCount = Math.max(0, totalCount - visibleLimit);
  const visibleEntries =
    hiddenCount > 0
      ? filteredEntries.slice(totalCount - visibleLimit)
      : filteredEntries;

  useEffect(() => {
    if (autoScroll && containerRef.current) {
      containerRef.current.scrollTop = containerRef.current.scrollHeight;
    }
  }, [filteredEntries.length, autoScroll]);

  return (
    <section aria-label="Action Log" className={UI_TOKENS.card}>
      <div className={UI_TOKENS.cardHeader}>
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold text-slate-900">
              Action Log ({totalCount}
              {filter ? ` of ${entries.length}` : ""})
            </h2>
            {filter ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-300 bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-800">
                <span>{filter.label}</span>
                {onClearFilter ? (
                  <button
                    type="button"
                    onClick={onClearFilter}
                    className="font-semibold text-slate-700 underline hover:text-slate-950"
                    aria-label="Clear action log filter"
                  >
                    Clear
                  </button>
                ) : null}
              </span>
            ) : null}
          </div>
          <p className="text-xs text-slate-600">
            Click any row to inspect redacted details
          </p>
        </div>

        <button
          type="button"
          onClick={() => setAutoScroll((prev) => !prev)}
          aria-pressed={!autoScroll}
          className={UI_TOKENS.buttonSecondary}
        >
          {autoScroll ? "Pause auto-scroll" : "Resume auto-scroll"}
        </button>
      </div>

      {recoveredErrors.length > 0 ? (
        <div className="border-b border-slate-100 bg-amber-50/80 px-6 py-2.5 text-xs text-amber-950 space-y-1">
          {recoveredErrors.map((err) => (
            <div key={err.eventId}>
              <span className="font-semibold">Recovered Error:</span>{" "}
              {sanitizeLogText(err.summary, 200)} →{" "}
              <span className="font-medium">
                {sanitizeLogText(err.recoverySummary, 200)}
              </span>
            </div>
          ))}
        </div>
      ) : null}

      {hiddenCount > 0 ? (
        <div className="border-b border-slate-100 bg-slate-50 px-6 py-2 text-center">
          <button
            type="button"
            onClick={() => setVisibleLimit((prev) => prev + PAGE_SIZE)}
            className="text-xs font-medium text-slate-700 underline hover:text-slate-900 focus:outline-none focus:ring-2 focus:ring-slate-500 rounded"
          >
            Load more ({hiddenCount} older actions hidden)
          </button>
        </div>
      ) : null}

      <div ref={containerRef} className="max-h-80 overflow-y-auto overflow-x-auto">
        {visibleEntries.length === 0 ? (
          <p className="p-6 text-sm text-slate-500">
            {filter
              ? "No logged actions match the selected chart filter."
              : "No agent actions logged yet."}
          </p>
        ) : (
          <table className="w-full border-collapse text-left">
            <thead className="sticky top-0 bg-slate-100/95 text-[11px] font-semibold uppercase tracking-wide text-slate-500 border-b border-slate-200/80">
              <tr>
                <th className="py-2.5 pl-5 pr-2">Time</th>
                <th className="px-2 py-2.5">Source</th>
                <th className="px-2 py-2.5">Action</th>
                <th className="px-2 py-2.5">Target</th>
                <th className="px-2 py-2.5">Decision</th>
                <th className="py-2.5 pl-2 pr-5">Outcome</th>
              </tr>
            </thead>
            <tbody>
              {visibleEntries.map((entry) => (
                <ActionRow key={entry.eventId} entry={entry} />
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
