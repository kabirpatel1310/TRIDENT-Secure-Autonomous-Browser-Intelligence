"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { LoadingSpinner } from "@/components/LoadingSpinner";
import { TaskHistoryTable } from "@/components/TaskHistoryTable";
import { ApiError, listTasks } from "@/lib/api";
import { UI_TOKENS } from "@/lib/theme";
import { Task } from "@/lib/types";

export default function TasksHistoryPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listTasks();
      setTasks(data);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Failed to load task history.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Task History</h1>
          <p className="text-sm text-slate-600">
            Past and active warranty grievance runs
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadHistory}
            disabled={loading}
            className={UI_TOKENS.buttonSecondary}
          >
            Refresh
          </button>
          <Link href="/" className={UI_TOKENS.buttonPrimary}>
            New Task
          </Link>
        </div>
      </div>

      {error ? (
        <ErrorBanner
          title="Could not load tasks"
          message={error}
          onRetry={loadHistory}
        />
      ) : null}

      {loading ? (
        <div className={`${UI_TOKENS.card} flex items-center justify-center gap-3 p-10`}>
          <LoadingSpinner size="md" label="Loading task history" />
          <span className="text-sm text-slate-600">Loading tasks...</span>
        </div>
      ) : (
        <TaskHistoryTable tasks={tasks} />
      )}
    </div>
  );
}
