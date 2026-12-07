import React from "react";
import { TASK_STATUS_STYLES } from "@/lib/theme";
import { TaskStatus } from "@/lib/types";

interface StatusBadgeProps {
  status: TaskStatus;
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const style = TASK_STATUS_STYLES[status] ?? {
    label: status,
    symbol: "•",
    classes: "bg-slate-100 text-slate-800 border-slate-300",
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${style.classes}`}
      aria-label={`Task status: ${style.label}`}
    >
      <span aria-hidden="true">{style.symbol}</span>
      <span>{style.label}</span>
    </span>
  );
}
