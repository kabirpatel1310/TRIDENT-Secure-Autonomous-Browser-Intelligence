import React from "react";
import { TaskCounters } from "@/hooks/useTaskEvents";
import { UI_TOKENS } from "@/lib/theme";

interface StatCountersProps {
  counters: TaskCounters;
}

export function StatCounters({ counters }: StatCountersProps) {
  const items = [
    {
      label: "Blocked Actions",
      value: counters.blockedActions,
      tone: counters.blockedActions > 0 ? "text-red-700" : "text-slate-950",
      glowClass:
        counters.blockedActions > 0
          ? "bg-gradient-to-br from-rose-300/60 via-red-200/40 to-slate-300/40"
          : "bg-gradient-to-br from-slate-300/60 via-slate-200/40 to-slate-300/50",
      badgeClass:
        counters.blockedActions > 0
          ? "bg-gradient-to-b from-rose-500 to-red-600 text-white shadow-md shadow-red-600/25"
          : "bg-gradient-to-b from-slate-100 to-slate-200 text-slate-700 shadow-sm",
      icon: (
        <svg
          viewBox="0 0 24 24"
          className="h-6 w-6"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path
            d="M12 2.75l7 3v5.5c0 4.8-3 8.85-7 10-4-1.15-7-5.2-7-10v-5.5l7-3z"
            fill="currentColor"
            fillOpacity="0.16"
          />
          <path d="M9.5 9.5l5 5" />
          <path d="M14.5 9.5l-5 5" />
        </svg>
      ),
    },
    {
      label: "Security Alerts",
      value: counters.securityAlerts,
      tone: counters.securityAlerts > 0 ? "text-amber-800" : "text-slate-950",
      glowClass:
        counters.securityAlerts > 0
          ? "bg-gradient-to-br from-amber-300/60 via-orange-200/40 to-slate-200/40"
          : "bg-gradient-to-br from-slate-300/60 via-slate-200/40 to-slate-300/50",
      badgeClass:
        counters.securityAlerts > 0
          ? "bg-gradient-to-b from-amber-400 to-amber-500 text-white shadow-md shadow-amber-500/25"
          : "bg-gradient-to-b from-slate-100 to-slate-200 text-slate-700 shadow-sm",
      icon: (
        <svg
          viewBox="0 0 24 24"
          className="h-6 w-6"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path
            d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"
            fill="currentColor"
            fillOpacity="0.18"
          />
          <path d="M12 9v4" />
          <circle cx="12" cy="16.75" r="0.85" fill="currentColor" stroke="none" />
        </svg>
      ),
    },
    {
      label: "Recovered Errors",
      value: counters.recoveredErrors,
      tone: counters.recoveredErrors > 0 ? "text-blue-800" : "text-slate-950",
      glowClass:
        counters.recoveredErrors > 0
          ? "bg-gradient-to-br from-sky-300/60 via-blue-200/40 to-slate-200/40"
          : "bg-gradient-to-br from-slate-300/60 via-slate-200/40 to-slate-300/50",
      badgeClass:
        counters.recoveredErrors > 0
          ? "bg-gradient-to-b from-sky-500 to-blue-600 text-white shadow-md shadow-blue-600/25"
          : "bg-gradient-to-b from-slate-100 to-slate-200 text-slate-700 shadow-sm",
      icon: (
        <svg
          viewBox="0 0 24 24"
          className="h-6 w-6"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M21 12a9 9 0 00-15.36-6.36L3 8" />
          <path d="M3 3v5h5" />
          <path d="M3 12a9 9 0 0015.36 6.36L21 16" />
          <path d="M16 16h5v5" />
          <path d="M9.5 12.25l1.75 1.75 3.5-3.75" />
        </svg>
      ),
    },
    {
      label: "Milestones Done",
      value: `${counters.milestonesCompleted}/${counters.totalMilestones}`,
      tone: "text-emerald-800",
      glowClass:
        "bg-gradient-to-br from-emerald-300/60 via-teal-200/40 to-slate-200/40",
      badgeClass:
        "bg-gradient-to-b from-emerald-500 to-emerald-600 text-white shadow-md shadow-emerald-600/25",
      icon: (
        <svg
          viewBox="0 0 24 24"
          className="h-6 w-6"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <circle
            cx="12"
            cy="12"
            r="9"
            fill="currentColor"
            fillOpacity="0.16"
          />
          <path d="M8.75 12.25l2.25 2.25 4.5-4.75" />
        </svg>
      ),
    },
  ];

  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
      {items.map((item) => (
        <div key={item.label} className="group relative">
          <div
            aria-hidden="true"
            className={`pointer-events-none absolute -inset-1 rounded-[28px] opacity-0 blur-lg transition-all duration-300 ease-out group-hover:opacity-100 ${item.glowClass}`}
          />
          <div
            className={`${UI_TOKENS.card} relative z-10 flex flex-col items-center justify-center px-5 py-6 text-center transition-all duration-300 ease-out group-hover:-translate-y-1.5 group-hover:shadow-[0_22px_45px_-12px_rgba(15,23,42,0.22)]`}
          >
            <span
              aria-hidden="true"
              className={`flex h-12 w-12 items-center justify-center rounded-full transition-transform duration-300 ease-out group-hover:scale-110 ${item.badgeClass}`}
            >
              {item.icon}
            </span>
            <p
              className={`mt-3.5 text-2xl font-bold tabular-nums tracking-tight ${item.tone}`}
            >
              {item.value}
            </p>
            <p className="mt-1 text-xs font-medium text-slate-500">
              {item.label}
            </p>
          </div>
        </div>
      ))}
    </div>
  );
}
