import Link from "next/link";
import React from "react";
import { sanitizeLogText } from "@/lib/redact";
import { OUTCOME_STYLES, UI_TOKENS } from "@/lib/theme";
import { Task } from "@/lib/types";
import { EmptyState } from "./EmptyState";
import { StatusBadge } from "./StatusBadge";

interface TaskHistoryTableProps {
  tasks: Task[];
}

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString();
}

export function TaskHistoryTable({ tasks }: TaskHistoryTableProps) {
  if (tasks.length === 0) {
    return (
      <EmptyState
        title="No tasks yet"
        description="Submit a warranty grievance to run the TRIDENT browser agent."
        action={
          <Link href="/" className={UI_TOKENS.buttonPrimary}>
            Create New Task
          </Link>
        }
      />
    );
  }

  return (
    <div className={`${UI_TOKENS.card} overflow-hidden`}>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-sm">
          <thead className="border-b border-slate-100 bg-slate-50/80 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-5 py-3.5">Date</th>
              <th className="px-5 py-3.5">Grievance</th>
              <th className="px-5 py-3.5">Status</th>
              <th className="px-5 py-3.5">Outcome</th>
              <th className="px-5 py-3.5">Claim Ref</th>
              <th className="px-5 py-3.5 text-right">View</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {tasks.map((task) => {
              const outcomeStyle = task.outcome
                ? OUTCOME_STYLES[task.outcome]
                : null;
              return (
                <tr key={task.id} className="transition-colors duration-150 hover:bg-slate-50/90">
                  <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">
                    {formatDate(task.created_at)}
                  </td>
                  <td className="max-w-md px-4 py-3 text-slate-900">
                    <Link
                      href={`/tasks/${task.id}`}
                      className="block truncate font-medium hover:underline focus:outline-none focus:ring-2 focus:ring-slate-500 rounded"
                    >
                      {sanitizeLogText(task.grievance, 100)}
                    </Link>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3">
                    <StatusBadge status={task.status} />
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs">
                    {outcomeStyle ? (
                      <span
                        className={`inline-block rounded-full border px-2 py-0.5 font-medium ${outcomeStyle.classes}`}
                      >
                        {outcomeStyle.label}
                      </span>
                    ) : (
                      <span className="text-slate-500">—</span>
                    )}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-slate-800">
                    {task.claim_reference || "—"}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-right">
                    <Link
                      href={`/tasks/${task.id}`}
                      className="text-xs font-semibold text-slate-800 underline hover:text-slate-950"
                    >
                      Open
                    </Link>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
