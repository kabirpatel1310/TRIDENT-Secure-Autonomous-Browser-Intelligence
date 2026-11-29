import React from "react";
import { SecurityAlertEntry } from "@/hooks/useTaskEvents";
import { sanitizeLogText } from "@/lib/redact";
import { SEVERITY_STYLES, UI_TOKENS } from "@/lib/theme";

interface SecurityAlertsProps {
  alerts: SecurityAlertEntry[];
  blockedCount: number;
}

export function SecurityAlerts({ alerts, blockedCount }: SecurityAlertsProps) {
  return (
    <section aria-label="Security Alerts" className={UI_TOKENS.card}>
      <div className={UI_TOKENS.cardHeader}>
        <h2 className="text-sm font-semibold text-slate-900">
          Security Alerts (AEGIS)
        </h2>
        <span
          className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${
            blockedCount > 0
              ? "bg-red-100 text-red-900 border border-red-300"
              : "bg-slate-100 text-slate-700 border border-slate-200"
          }`}
        >
          {blockedCount} blocked
        </span>
      </div>

      <div className={UI_TOKENS.cardBody}>
        {alerts.length === 0 ? (
          <p className="text-sm text-slate-500">
            No security alerts recorded for this task.
          </p>
        ) : (
          <ul className="space-y-3">
            {alerts.map((alert) => {
              const style = SEVERITY_STYLES[alert.severity];
              return (
                <li
                  key={alert.eventId}
                  className={`rounded-2xl border p-4 text-sm ${style.container}`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={`shrink-0 rounded-full px-2.5 py-0.5 text-[10px] font-bold tracking-wide ${style.badge}`}
                      >
                        {style.label}
                      </span>
                      <span className="font-semibold break-words">
                        {sanitizeLogText(alert.title, 120)}
                      </span>
                    </div>
                    {alert.blockedActionId ? (
                      <span className="font-mono text-[11px] opacity-80">
                        {alert.blockedActionId}
                      </span>
                    ) : null}
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed">
                    {sanitizeLogText(alert.reason, 400)}
                  </p>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
