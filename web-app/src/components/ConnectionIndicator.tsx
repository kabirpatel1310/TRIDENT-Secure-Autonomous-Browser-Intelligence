import React from "react";
import { ConnectionStatus } from "@/lib/types";

interface ConnectionIndicatorProps {
  status: ConnectionStatus;
  onReconnect?: () => void;
}

const CONNECTION_STYLES: Record<
  ConnectionStatus,
  { label: string; dotClass: string; badgeClass: string }
> = {
  live: {
    label: "Live",
    dotClass: "bg-emerald-600",
    badgeClass: "border-emerald-300 bg-emerald-50 text-emerald-900",
  },
  reconnecting: {
    label: "Reconnecting",
    dotClass: "bg-amber-500 animate-pulse",
    badgeClass: "border-amber-300 bg-amber-50 text-amber-900",
  },
  offline: {
    label: "Offline",
    dotClass: "bg-slate-500",
    badgeClass: "border-slate-300 bg-slate-100 text-slate-800",
  },
};

export function ConnectionIndicator({
  status,
  onReconnect,
}: ConnectionIndicatorProps) {
  const cfg = CONNECTION_STYLES[status];

  return (
    <div className="inline-flex items-center gap-2">
      <span
        className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${cfg.badgeClass}`}
        aria-live="polite"
      >
        <span
          aria-hidden="true"
          className={`h-2 w-2 rounded-full ${cfg.dotClass}`}
        />
        <span>{cfg.label}</span>
      </span>
      {status !== "live" && onReconnect ? (
        <button
          type="button"
          onClick={onReconnect}
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs font-medium text-slate-700 hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-slate-500"
        >
          Reconnect
        </button>
      ) : null}
    </div>
  );
}
