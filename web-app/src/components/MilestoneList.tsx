import React from "react";
import { MILESTONE_STATE_STYLES, UI_TOKENS } from "@/lib/theme";
import { truncateText } from "@/lib/redact";
import { Milestone } from "@/lib/types";
import { LoadingSpinner } from "./LoadingSpinner";

interface MilestoneListProps {
  milestones: Milestone[];
}

export function MilestoneList({ milestones }: MilestoneListProps) {
  return (
    <section aria-label="Execution Milestones" className={UI_TOKENS.card}>
      <div className={UI_TOKENS.cardHeader}>
        <h2 className="text-sm font-semibold text-slate-900">
          Plan Milestones (RESOLVE)
        </h2>
        <span className="text-xs text-slate-600">
          {milestones.filter((m) => m.state === "done").length}/{milestones.length} done
        </span>
      </div>

      <div className={UI_TOKENS.cardBody}>
        {milestones.length === 0 ? (
          <p className="text-sm text-slate-500">
            Waiting for RESOLVE to publish execution milestones...
          </p>
        ) : (
          <ol className="space-y-2">
            {milestones.map((m, idx) => {
              const style = MILESTONE_STATE_STYLES[m.state];
              return (
                <li
                  key={m.milestone_id}
                  className="flex items-center justify-between gap-3 rounded-2xl border border-slate-100 bg-slate-50/60 px-3.5 py-2.5 text-sm transition-colors duration-150 hover:bg-slate-50"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-white border border-slate-200 text-xs font-semibold text-slate-700 shadow-xs">
                      {idx + 1}
                    </span>
                    <span className="truncate font-medium text-slate-900">
                      {truncateText(m.title, 120)}
                    </span>
                  </div>

                  <span
                    className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors duration-200 ${style.classes}`}
                  >
                    {m.state === "active" ? (
                      <LoadingSpinner size="sm" label="In progress" />
                    ) : null}
                    <span>{style.label}</span>
                  </span>
                </li>
              );
            })}
          </ol>
        )}
      </div>
    </section>
  );
}
