"use client";

import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { ApiError, getTaskDetail, sendControl, submitApproval } from "@/lib/api";
import {
  createInitialTaskViewState,
  taskEventsReducer,
  TaskViewState,
} from "@/lib/taskReducer";
import { ApprovalDecision, ConnectionStatus, ControlAction } from "@/lib/types";
import { TaskEventSocket } from "@/lib/ws";

export { createInitialTaskViewState, taskEventsReducer } from "@/lib/taskReducer";
export type {
  ActionLogEntry,
  BrowserFrameItem,
  ClaimResult,
  RecoveredErrorEntry,
  SecurityAlertEntry,
  TaskCounters,
  TaskViewState,
} from "@/lib/taskReducer";

export interface UseTaskEventsResult {
  state: TaskViewState;
  loading: boolean;
  error: string | null;
  notFound: boolean;
  actionError: string | null;
  clearActionError: () => void;
  connectionStatus: ConnectionStatus;
  retry: () => void;
  reconnectWs: () => void;
  handleApproval: (decision: ApprovalDecision) => Promise<void>;
  handleControl: (action: ControlAction) => Promise<void>;
}

export function useTaskEvents(taskId: string): UseTaskEventsResult {
  const [state, dispatch] = useReducer(
    taskEventsReducer,
    undefined,
    createInitialTaskViewState
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [connectionStatus, setConnectionStatus] =
    useState<ConnectionStatus>("offline");
  const [reloadNonce, setReloadNonce] = useState(0);

  const socketRef = useRef<TaskEventSocket | null>(null);

  const clearActionError = useCallback(() => {
    setActionError(null);
  }, []);

  const retry = useCallback(() => {
    setReloadNonce((n) => n + 1);
  }, []);

  const reconnectWs = useCallback(() => {
    socketRef.current?.forceReconnect();
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function loadAndSubscribe() {
      setLoading(true);
      setError(null);
      setNotFound(false);

      if (socketRef.current) {
        socketRef.current.close();
        socketRef.current = null;
      }

      try {
        const detail = await getTaskDetail(taskId);
        if (cancelled) {
          return;
        }
        dispatch({
          type: "SNAPSHOT_LOADED",
          task: detail.task,
          events: detail.events,
        });
        setLoading(false);

        const maxSeq = detail.events.reduce(
          (max, evt) => (evt.seq > max ? evt.seq : max),
          0
        );

        const socket = new TaskEventSocket({
          taskId,
          initialAfterSeq: maxSeq,
          onEvent: (evt) => {
            if (!cancelled) {
              dispatch({ type: "EVENT_RECEIVED", event: evt });
            }
          },
          onStatusChange: (status) => {
            if (!cancelled) {
              setConnectionStatus(status);
            }
          },
        });
        socketRef.current = socket;
        socket.connect();
      } catch (err) {
        if (cancelled) {
          return;
        }
        setLoading(false);
        setConnectionStatus("offline");
        if (err instanceof ApiError) {
          if (err.status === 404) {
            setNotFound(true);
            setError("Task not found.");
          } else {
            setError(err.message);
          }
        } else {
          setError("Unable to load task state.");
        }
      }
    }

    loadAndSubscribe();

    return () => {
      cancelled = true;
      if (socketRef.current) {
        socketRef.current.close();
        socketRef.current = null;
      }
    };
  }, [taskId, reloadNonce]);

  const handleApproval = useCallback(
    async (decision: ApprovalDecision) => {
      const pending = state.pendingApproval;
      if (!pending || state.pendingApprovalDecision !== null) {
        return;
      }
      setActionError(null);
      dispatch({ type: "SET_PENDING_APPROVAL_DECISION", decision });

      try {
        await submitApproval(taskId, {
          approval_id: pending.approval_id,
          decision,
        });
      } catch (err) {
        dispatch({ type: "SET_PENDING_APPROVAL_DECISION", decision: null });
        if (err instanceof ApiError) {
          setActionError(err.message);
        } else {
          setActionError("Failed to submit approval decision.");
        }
      }
    },
    [state.pendingApproval, state.pendingApprovalDecision, taskId]
  );

  const handleControl = useCallback(
    async (action: ControlAction) => {
      if (state.pendingControlAction !== null) {
        return;
      }
      setActionError(null);
      dispatch({ type: "SET_PENDING_CONTROL", action });

      try {
        await sendControl(taskId, { action });
      } catch (err) {
        dispatch({ type: "SET_PENDING_CONTROL", action: null });
        if (err instanceof ApiError) {
          setActionError(err.message);
        } else {
          setActionError(`Failed to send ${action} command.`);
        }
      }
    },
    [state.pendingControlAction, taskId]
  );

  return {
    state,
    loading,
    error,
    notFound,
    actionError,
    clearActionError,
    connectionStatus,
    retry,
    reconnectWs,
    handleApproval,
    handleControl,
  };
}
