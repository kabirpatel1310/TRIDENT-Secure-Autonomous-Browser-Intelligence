"use client";

import React, { useMemo, useState } from "react";
import {
  ActionLogEntry,
  RecoveredErrorEntry,
  SecurityAlertEntry,
} from "@/hooks/useTaskEvents";
import { sanitizeLogText, truncateText } from "@/lib/redact";
import { UI_TOKENS } from "@/lib/theme";
import {
  ActionOutcome,
  ActionType,
  EventSource,
  Milestone,
  MilestoneState,
  PolicyDecision,
} from "@/lib/types";

export interface ActionLogFilter {
  kind: "decision" | "actionType" | "outcome" | "source";
  value: PolicyDecision | ActionType | ActionOutcome | EventSource;
  label: string;
}

interface TaskAnalyticsChartsProps {
  milestones: Milestone[];
  actionLog: ActionLogEntry[];
  alerts: SecurityAlertEntry[];
  recoveredErrors: RecoveredErrorEntry[];
  activeFilter?: ActionLogFilter | null;
  onSelectFilter?: (filter: ActionLogFilter | null) => void;
}

interface DonutSegment {
  state: MilestoneState;
  label: string;
  count: number;
  pct: number;
  color: string;
  dotClass: string;
}

interface HorizontalBarItem {
  key: string;
  label: string;
  count: number;
  pct: number;
  colorClass: string;
  filter: ActionLogFilter;
}

type BreakdownTab = "all" | "decisions" | "types" | "outcomes";
type TimelineCategory = "all" | "action" | "alert" | "recovery";

interface TimelinePoint {
  key: string;
  seq: number;
  category: Exclude<TimelineCategory, "all">;
  source: string;
  timestamp: string;
  badge: string;
  summary: string;
  heightPct: number;
  fill: string;
}

interface CoordPoint {
  x: number;
  y: number;
  point: TimelinePoint;
}

function buildTopRoundedBarPath(
  x: number,
  y: number,
  width: number,
  bottomY: number,
  radius: number
): string {
  const height = Math.max(0, bottomY - y);
  const r = Math.min(radius, width / 2, height);
  return [
    `M ${x} ${bottomY}`,
    `L ${x} ${y + r}`,
    `Q ${x} ${y} ${x + r} ${y}`,
    `L ${x + width - r} ${y}`,
    `Q ${x + width} ${y} ${x + width} ${y + r}`,
    `L ${x + width} ${bottomY}`,
    "Z",
  ].join(" ");
}

function buildSmoothPaths(
  coords: CoordPoint[],
  baselineY: number
): { linePath: string; areaPath: string } {
  if (coords.length === 0) {
    return { linePath: "", areaPath: "" };
  }
  if (coords.length === 1) {
    const p = coords[0];
    const linePath = `M ${p.x} ${p.y}`;
    const areaPath = `M ${p.x} ${baselineY} L ${p.x} ${p.y} L ${p.x} ${baselineY} Z`;
    return { linePath, areaPath };
  }

  let linePath = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`;
  for (let i = 0; i < coords.length - 1; i += 1) {
    const curr = coords[i];
    const next = coords[i + 1];
    const cx = ((curr.x + next.x) / 2).toFixed(1);
    linePath += ` C ${cx} ${curr.y.toFixed(1)}, ${cx} ${next.y.toFixed(
      1
    )}, ${next.x.toFixed(1)} ${next.y.toFixed(1)}`;
  }

  const first = coords[0];
  const last = coords[coords.length - 1];
  const areaPath = `${linePath} L ${last.x.toFixed(1)} ${baselineY} L ${first.x.toFixed(
    1
  )} ${baselineY} Z`;

  return { linePath, areaPath };
}

function formatShortTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function TaskAnalyticsCharts({
  milestones,
  actionLog,
  alerts,
  recoveredErrors,
  activeFilter = null,
  onSelectFilter,
}: TaskAnalyticsChartsProps) {
  // Chart 1 interactive state
  const [hoveredState, setHoveredState] = useState<MilestoneState | null>(null);
  const [selectedState, setSelectedState] = useState<MilestoneState | null>(null);

  // Chart 2 interactive state
  const [breakdownTab, setBreakdownTab] = useState<BreakdownTab>("all");
  const [hoveredBarKey, setHoveredBarKey] = useState<string | null>(null);

  // Chart 3 interactive state
  const [timelineCategory, setTimelineCategory] =
    useState<TimelineCategory>("all");
  const [showAllTimeline, setShowAllTimeline] = useState(false);
  const [hoveredPointKey, setHoveredPointKey] = useState<string | null>(null);
  const [pinnedPointKey, setPinnedPointKey] = useState<string | null>(null);

  const milestoneData = useMemo(() => {
    const counts: Record<MilestoneState, number> = {
      done: 0,
      active: 0,
      pending: 0,
      failed: 0,
      skipped: 0,
    };
    for (const m of milestones) {
      counts[m.state] += 1;
    }
    const total = milestones.length;
    const pct = total > 0 ? Math.round((counts.done / total) * 100) : 0;
    const pctOf = (c: number) => (total > 0 ? Math.round((c / total) * 100) : 0);

    const segments: DonutSegment[] = [
      {
        state: "done",
        label: "Done",
        count: counts.done,
        pct: pctOf(counts.done),
        color: "#059669",
        dotClass: "bg-emerald-600",
      },
      {
        state: "active",
        label: "Active",
        count: counts.active,
        pct: pctOf(counts.active),
        color: "#2563eb",
        dotClass: "bg-blue-600",
      },
      {
        state: "pending",
        label: "Pending",
        count: counts.pending,
        pct: pctOf(counts.pending),
        color: "#cbd5e1",
        dotClass: "bg-slate-300",
      },
      {
        state: "failed",
        label: "Failed",
        count: counts.failed,
        pct: pctOf(counts.failed),
        color: "#e11d48",
        dotClass: "bg-rose-600",
      },
      {
        state: "skipped",
        label: "Skipped",
        count: counts.skipped,
        pct: pctOf(counts.skipped),
        color: "#94a3b8",
        dotClass: "bg-slate-400",
      },
    ];
    return { total, pct, segments };
  }, [milestones]);

  const activeMilestoneState = hoveredState ?? selectedState;
  const activeDonutSegment = activeMilestoneState
    ? milestoneData.segments.find((s) => s.state === activeMilestoneState) ?? null
    : null;
  const filteredMilestones = selectedState
    ? milestones.filter((m) => m.state === selectedState)
    : [];

  const breakdownData = useMemo(() => {
    const total = actionLog.length;
    const pctOf = (c: number) => (total > 0 ? Math.round((c / total) * 100) : 0);

    const decisions: Record<PolicyDecision, number> = {
      ALLOW: 0,
      BLOCK: 0,
      APPROVAL_REQUIRED: 0,
    };
    const outcomes: Record<ActionOutcome, number> = {
      success: 0,
      pending: 0,
      failed: 0,
      blocked: 0,
    };
    const types: Record<ActionType, number> = {
      navigate: 0,
      read: 0,
      fill: 0,
      attach: 0,
      click: 0,
    };

    for (const entry of actionLog) {
      decisions[entry.decision] += 1;
      outcomes[entry.outcome] += 1;
      types[entry.actionType] += 1;
    }

    const decisionItems: HorizontalBarItem[] = [
      {
        key: "decision:ALLOW",
        label: "Allow",
        count: decisions.ALLOW,
        pct: pctOf(decisions.ALLOW),
        colorClass: "bg-gradient-to-r from-emerald-400 to-emerald-600 shadow-sm shadow-emerald-600/25",
        filter: { kind: "decision", value: "ALLOW", label: "Decision: ALLOW" },
      },
      {
        key: "decision:APPROVAL_REQUIRED",
        label: "Approval Req.",
        count: decisions.APPROVAL_REQUIRED,
        pct: pctOf(decisions.APPROVAL_REQUIRED),
        colorClass: "bg-gradient-to-r from-amber-400 to-amber-500 shadow-sm shadow-amber-500/25",
        filter: {
          kind: "decision",
          value: "APPROVAL_REQUIRED",
          label: "Decision: APPROVAL REQUIRED",
        },
      },
      {
        key: "decision:BLOCK",
        label: "Blocked",
        count: decisions.BLOCK,
        pct: pctOf(decisions.BLOCK),
        colorClass: "bg-gradient-to-r from-rose-500 to-red-600 shadow-sm shadow-red-600/25",
        filter: { kind: "decision", value: "BLOCK", label: "Decision: BLOCK" },
      },
    ];

    const typeItems: HorizontalBarItem[] = [
      {
        key: "type:navigate",
        label: "Navigate",
        count: types.navigate,
        pct: pctOf(types.navigate),
        colorClass: "bg-gradient-to-r from-slate-600 to-slate-900 shadow-sm shadow-slate-900/20",
        filter: { kind: "actionType", value: "navigate", label: "Type: navigate" },
      },
      {
        key: "type:read",
        label: "Read",
        count: types.read,
        pct: pctOf(types.read),
        colorClass: "bg-gradient-to-r from-slate-400 to-slate-600 shadow-sm shadow-slate-600/20",
        filter: { kind: "actionType", value: "read", label: "Type: read" },
      },
      {
        key: "type:fill",
        label: "Fill",
        count: types.fill,
        pct: pctOf(types.fill),
        colorClass: "bg-gradient-to-r from-indigo-400 to-indigo-600 shadow-sm shadow-indigo-600/25",
        filter: { kind: "actionType", value: "fill", label: "Type: fill" },
      },
      {
        key: "type:attach",
        label: "Attach",
        count: types.attach,
        pct: pctOf(types.attach),
        colorClass: "bg-gradient-to-r from-teal-400 to-teal-600 shadow-sm shadow-teal-600/25",
        filter: { kind: "actionType", value: "attach", label: "Type: attach" },
      },
      {
        key: "type:click",
        label: "Click",
        count: types.click,
        pct: pctOf(types.click),
        colorClass: "bg-gradient-to-r from-amber-400 to-orange-500 shadow-sm shadow-orange-500/25",
        filter: { kind: "actionType", value: "click", label: "Type: click" },
      },
    ];

    const outcomeItems: HorizontalBarItem[] = [
      {
        key: "outcome:success",
        label: "Success",
        count: outcomes.success,
        pct: pctOf(outcomes.success),
        colorClass: "bg-gradient-to-r from-blue-500 to-blue-700 shadow-sm shadow-blue-600/25",
        filter: { kind: "outcome", value: "success", label: "Outcome: success" },
      },
      {
        key: "outcome:pending",
        label: "Pending",
        count: outcomes.pending,
        pct: pctOf(outcomes.pending),
        colorClass: "bg-gradient-to-r from-amber-400 to-amber-500 shadow-sm shadow-amber-500/25",
        filter: { kind: "outcome", value: "pending", label: "Outcome: pending" },
      },
      {
        key: "outcome:failed",
        label: "Failed",
        count: outcomes.failed,
        pct: pctOf(outcomes.failed),
        colorClass: "bg-gradient-to-r from-rose-500 to-rose-600 shadow-sm shadow-rose-600/25",
        filter: { kind: "outcome", value: "failed", label: "Outcome: failed" },
      },
      {
        key: "outcome:blocked",
        label: "Blocked",
        count: outcomes.blocked,
        pct: pctOf(outcomes.blocked),
        colorClass: "bg-gradient-to-r from-red-500 to-red-700 shadow-sm shadow-red-700/25",
        filter: { kind: "outcome", value: "blocked", label: "Outcome: blocked" },
      },
    ];

    return {
      decisionItems,
      typeItems,
      outcomeItems,
      maxDecision: Math.max(1, ...decisionItems.map((i) => i.count)),
      maxType: Math.max(1, ...typeItems.map((i) => i.count)),
      maxOutcome: Math.max(1, ...outcomeItems.map((i) => i.count)),
    };
  }, [actionLog]);

  const allTimelinePoints = useMemo(() => {
    const raw: TimelinePoint[] = [];

    for (const a of actionLog) {
      let fill = "#2563eb";
      const baseByType: Record<ActionType, number> = {
        read: 36,
        navigate: 52,
        fill: 66,
        attach: 74,
        click: 82,
      };
      let heightPct = baseByType[a.actionType] ?? 55;
      if (a.decision === "BLOCK" || a.outcome === "blocked") {
        fill = "#dc2626";
        heightPct = 98;
      } else if (a.decision === "APPROVAL_REQUIRED") {
        fill = "#d97706";
        heightPct = 90;
      } else if (a.outcome === "failed") {
        fill = "#e11d48";
        heightPct = 78;
      } else if (a.outcome === "success") {
        fill = "#059669";
      }

      raw.push({
        key: `act-${a.eventId}`,
        seq: a.seq,
        category: "action",
        source: a.source,
        timestamp: a.timestamp,
        badge: `${a.actionType.toUpperCase()} · ${a.decision}`,
        summary: sanitizeLogText(a.summary, 180),
        heightPct,
        fill,
      });
    }

    for (const al of alerts) {
      raw.push({
        key: `al-${al.eventId}`,
        seq: al.seq,
        category: "alert",
        source: "AEGIS",
        timestamp: al.timestamp,
        badge: `ALERT · ${al.severity.toUpperCase()}`,
        summary: sanitizeLogText(`${al.title}: ${al.reason}`, 180),
        heightPct:
          al.severity === "critical" ? 100 : al.severity === "warning" ? 72 : 42,
        fill:
          al.severity === "critical"
            ? "#b91c1c"
            : al.severity === "warning"
            ? "#d97706"
            : "#64748b",
      });
    }

    for (const err of recoveredErrors) {
      raw.push({
        key: `err-${err.eventId}`,
        seq: err.seq,
        category: "recovery",
        source: "RESOLVE",
        timestamp: err.timestamp,
        badge: "ERROR RECOVERED",
        summary: sanitizeLogText(
          `${err.summary} → ${err.recoverySummary}`,
          180
        ),
        heightPct: 78,
        fill: "#ea580c",
      });
    }

    raw.sort((x, y) => x.seq - y.seq);
    return raw;
  }, [actionLog, alerts, recoveredErrors]);

  const filteredTimeline = useMemo(() => {
    const byCat =
      timelineCategory === "all"
        ? allTimelinePoints
        : allTimelinePoints.filter((p) => p.category === timelineCategory);
    if (showAllTimeline || byCat.length <= 24) {
      return byCat;
    }
    return byCat.slice(-24);
  }, [allTimelinePoints, timelineCategory, showAllTimeline]);

  const activePointKey = hoveredPointKey ?? pinnedPointKey;
  const inspectedPoint =
    (activePointKey
      ? allTimelinePoints.find((p) => p.key === activePointKey)
      : null) ??
    filteredTimeline[filteredTimeline.length - 1] ??
    null;

  const [hoveredVerticalBar, setHoveredVerticalBar] = useState<string | null>(
    null
  );

  // Chart 3 (vertical bar chart: top-curved, flat-bottom) data
  const verticalBarsData = useMemo(() => {
    const allowed = actionLog.filter((a) => a.decision === "ALLOW").length;
    const approvalReq = actionLog.filter(
      (a) => a.decision === "APPROVAL_REQUIRED"
    ).length;
    const blocked = actionLog.filter(
      (a) => a.decision === "BLOCK" || a.outcome === "blocked"
    ).length;
    const alertsCount = alerts.length;
    const recoveredCount = recoveredErrors.length;
    const milestonesDone = milestones.filter((m) => m.state === "done").length;

    const bars = [
      {
        key: "Allow",
        label: "Allow",
        count: allowed,
        gradId: "vBarEmerald",
        filter: { kind: "decision", value: "ALLOW", label: "Decision: ALLOW" } as ActionLogFilter,
      },
      {
        key: "Approval",
        label: "Appr.",
        count: approvalReq,
        gradId: "vBarAmber",
        filter: {
          kind: "decision",
          value: "APPROVAL_REQUIRED",
          label: "Decision: APPROVAL REQUIRED",
        } as ActionLogFilter,
      },
      {
        key: "Blocked",
        label: "Block",
        count: blocked,
        gradId: "vBarRed",
        filter: { kind: "decision", value: "BLOCK", label: "Decision: BLOCK" } as ActionLogFilter,
      },
      {
        key: "Alerts",
        label: "Alerts",
        count: alertsCount,
        gradId: "vBarSlate",
        filter: null,
      },
      {
        key: "Recovered",
        label: "Recov.",
        count: recoveredCount,
        gradId: "vBarOrange",
        filter: null,
      },
      {
        key: "Done",
        label: "Done",
        count: milestonesDone,
        gradId: "vBarBlue",
        filter: null,
      },
    ];
    const maxVal = Math.max(1, ...bars.map((b) => b.count));
    return { bars, maxVal };
  }, [actionLog, alerts, recoveredErrors, milestones]);

  const moduleSummary = useMemo(() => {
    const sentinelCount = actionLog.filter((a) => a.source === "SENTINEL").length;
    const aegisActions = actionLog.filter((a) => a.source === "AEGIS").length;
    const aegisCount = aegisActions + alerts.length;
    const resolveMilestones = milestones.filter(
      (m) => m.state === "done" || m.state === "active"
    ).length;
    const resolveCount = resolveMilestones + recoveredErrors.length;
    const totalActivity = Math.max(1, sentinelCount + aegisCount + resolveCount);

    const allowCount = actionLog.filter((a) => a.decision === "ALLOW").length;
    const blockedCount = actionLog.filter(
      (a) => a.decision === "BLOCK" || a.outcome === "blocked"
    ).length;
    const approvalCount = actionLog.filter(
      (a) => a.decision === "APPROVAL_REQUIRED"
    ).length;
    const checkedTotal = actionLog.length;
    const enforcementRate =
      checkedTotal > 0
        ? Math.round(((allowCount + blockedCount + approvalCount) / checkedTotal) * 100)
        : 100;

    const modules = [
      {
        id: "SENTINEL" as EventSource,
        name: "SENTINEL",
        role: "Browser Execution",
        count: sentinelCount,
        pct: Math.round((sentinelCount / totalActivity) * 100),
        barClass: "bg-gradient-to-r from-blue-500 to-blue-700",
        pillClass: "bg-blue-50 text-blue-800 border-blue-200",
        dotClass: "bg-blue-600",
        filter: {
          kind: "source",
          value: "SENTINEL",
          label: "Source: SENTINEL",
        } as ActionLogFilter,
      },
      {
        id: "AEGIS" as EventSource,
        name: "AEGIS",
        role: "Security & Policy",
        count: aegisCount,
        pct: Math.round((aegisCount / totalActivity) * 100),
        barClass: "bg-gradient-to-r from-rose-500 to-red-600",
        pillClass: "bg-red-50 text-red-800 border-red-200",
        dotClass: "bg-red-600",
        filter: {
          kind: "source",
          value: "AEGIS",
          label: "Source: AEGIS",
        } as ActionLogFilter,
      },
      {
        id: "RESOLVE" as EventSource,
        name: "RESOLVE",
        role: "Plan & Recovery",
        count: resolveCount,
        pct: Math.round((resolveCount / totalActivity) * 100),
        barClass: "bg-gradient-to-r from-emerald-500 to-emerald-600",
        pillClass: "bg-emerald-50 text-emerald-800 border-emerald-200",
        dotClass: "bg-emerald-600",
        filter: null,
      },
    ];

    return {
      modules,
      totalActivity: sentinelCount + aegisCount + resolveCount,
      allowCount,
      blockedCount,
      approvalCount,
      enforcementRate,
    };
  }, [actionLog, alerts, milestones, recoveredErrors]);

  const lineChartCoords = useMemo<CoordPoint[]>(() => {
    const count = filteredTimeline.length;
    if (count === 0) return [];
    const padX = 18;
    const width = 700 - padX * 2;
    const baselineY = 140;
    const topY = 18;
    return filteredTimeline.map((pt, idx) => {
      const x = count === 1 ? 350 : padX + (idx / (count - 1)) * width;
      const y = baselineY - (pt.heightPct / 100) * (baselineY - topY);
      return { x, y, point: pt };
    });
  }, [filteredTimeline]);

  const activeCoord = activePointKey
    ? lineChartCoords.find((c) => c.point.key === activePointKey) ?? null
    : null;

  const { linePath, areaPath } = useMemo(
    () => buildSmoothPaths(lineChartCoords, 140),
    [lineChartCoords]
  );

  // SVG Donut math
  const radius = 40;
  const circumference = 2 * Math.PI * radius;
  let runningOffset = 0;

  const handleBarClick = (item: HorizontalBarItem) => {
    if (!onSelectFilter) return;
    if (
      activeFilter &&
      activeFilter.kind === item.filter.kind &&
      activeFilter.value === item.filter.value
    ) {
      onSelectFilter(null);
    } else {
      onSelectFilter(item.filter);
    }
  };

  const renderBarGroup = (
    title: string,
    items: HorizontalBarItem[],
    maxCount: number
  ) => (
    <div>
      <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
        {title}
      </p>
      <div className="space-y-1">
        {items.map((item) => {
          const isSelected =
            activeFilter?.kind === item.filter.kind &&
            activeFilter?.value === item.filter.value;
          const isHovered = hoveredBarKey === item.key;
          const widthPct =
            actionLog.length > 0
              ? Math.max(
                  item.count > 0 ? 8 : 0,
                  Math.round((item.count / maxCount) * 100)
                )
              : 0;

          return (
            <button
              key={item.key}
              type="button"
              onClick={() => handleBarClick(item)}
              onMouseEnter={() => setHoveredBarKey(item.key)}
              onMouseLeave={() => setHoveredBarKey(null)}
              onFocus={() => setHoveredBarKey(item.key)}
              onBlur={() => setHoveredBarKey(null)}
              aria-pressed={isSelected}
              title={`Click to filter Action Log by ${item.label}`}
              className={`grid w-full grid-cols-12 items-center gap-2 rounded px-1.5 py-1 text-left text-xs transition-colors focus:outline-none focus:ring-2 focus:ring-slate-500 ${
                isSelected
                  ? "bg-slate-900/5 ring-1 ring-slate-700"
                  : isHovered
                  ? "bg-slate-100"
                  : "hover:bg-slate-50"
              }`}
            >
              <span className="col-span-4 truncate font-medium text-slate-700">
                {item.label}
              </span>
              <div className="col-span-5 h-3 overflow-hidden rounded-full bg-slate-100/90 shadow-inner">
                <div
                  className={`h-full rounded-full transition-all duration-500 ease-out ${item.colorClass}`}
                  style={{ width: `${widthPct}%` }}
                />
              </div>
              <span className="col-span-3 text-right font-mono text-[11px] font-semibold text-slate-900">
                {item.count}
                {isHovered || isSelected ? ` (${item.pct}%)` : ""}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );

  return (
    <section
      aria-label="Interactive Execution Visualizations"
      className="space-y-5"
    >
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
      {/* Chart 1: Interactive Milestone Donut */}
      <div className={`${UI_TOKENS.card} flex flex-col`}>
        <div className={UI_TOKENS.cardHeader}>
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Milestone Progress
            </h2>
            <p className="text-xs text-slate-600">
              Hover or click a slice to inspect
            </p>
          </div>
          {selectedState ? (
            <button
              type="button"
              onClick={() => setSelectedState(null)}
              className="rounded-full border border-slate-200 px-2.5 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
            >
              Clear
            </button>
          ) : (
            <span className="font-mono text-xs font-semibold text-slate-700">
              {milestoneData.pct}%
            </span>
          )}
        </div>

        <div className={`${UI_TOKENS.cardBody} flex flex-1 flex-col justify-between gap-4`}>
          <div className="flex items-center gap-4">
            <div className="relative h-28 w-28 shrink-0">
              <svg
                viewBox="0 0 100 100"
                className="h-full w-full -rotate-90 drop-shadow-sm"
                role="img"
                aria-label={`Milestone completion ${milestoneData.pct}% (${milestoneData.segments[0].count} of ${milestoneData.total} done)`}
              >
                <defs>
                  <linearGradient id="donut-done" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stopColor="#34d399" />
                    <stop offset="100%" stopColor="#059669" />
                  </linearGradient>
                  <linearGradient id="donut-active" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stopColor="#60a5fa" />
                    <stop offset="100%" stopColor="#2563eb" />
                  </linearGradient>
                  <linearGradient id="donut-failed" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stopColor="#fb7185" />
                    <stop offset="100%" stopColor="#e11d48" />
                  </linearGradient>
                  <filter id="donutGlow" x="-20%" y="-20%" width="140%" height="140%">
                    <feDropShadow dx="0" dy="2" stdDeviation="2" floodColor="#0f172a" floodOpacity="0.14" />
                  </filter>
                </defs>
                <circle
                  cx="50"
                  cy="50"
                  r={radius}
                  fill="transparent"
                  stroke="#eef2f6"
                  strokeWidth="12"
                />
                {milestoneData.total > 0
                  ? milestoneData.segments.map((seg) => {
                      if (seg.count === 0) return null;
                      const dash =
                        (seg.count / milestoneData.total) * circumference;
                      const dashOffset = -runningOffset;
                      runningOffset += dash;
                      const isActive = activeMilestoneState === seg.state;
                      const dimmed =
                        activeMilestoneState !== null && !isActive;
                      const strokePaint =
                        seg.state === "done"
                          ? "url(#donut-done)"
                          : seg.state === "active"
                          ? "url(#donut-active)"
                          : seg.state === "failed"
                          ? "url(#donut-failed)"
                          : seg.color;

                      return (
                        <circle
                          key={seg.state}
                          cx="50"
                          cy="50"
                          r={radius}
                          fill="transparent"
                          stroke={strokePaint}
                          strokeWidth={isActive ? "15" : "12"}
                          strokeDasharray={`${dash} ${circumference - dash}`}
                          strokeDashoffset={dashOffset}
                          opacity={dimmed ? 0.35 : 1}
                          filter={isActive ? "url(#donutGlow)" : undefined}
                          className="cursor-pointer transition-all duration-200"
                          onMouseEnter={() => setHoveredState(seg.state)}
                          onMouseLeave={() => setHoveredState(null)}
                          onClick={() =>
                            setSelectedState((prev) =>
                              prev === seg.state ? null : seg.state
                            )
                          }
                        >
                          <title>{`${seg.label}: ${seg.count} (${seg.pct}%)`}</title>
                        </circle>
                      );
                    })
                  : null}
              </svg>
              <div className="pointer-events-none absolute inset-[18px] flex flex-col items-center justify-center rounded-full bg-gradient-to-b from-white to-slate-50 text-center shadow-[inset_0_2px_6px_rgba(15,23,42,0.08)]">
                <span className="text-lg font-bold tabular-nums text-slate-950 leading-none">
                  {activeDonutSegment
                    ? activeDonutSegment.count
                    : `${milestoneData.pct}%`}
                </span>
                <span className="mt-1 text-[9px] font-semibold uppercase tracking-wider text-slate-500">
                  {activeDonutSegment ? activeDonutSegment.label : "Done"}
                </span>
              </div>
            </div>

            <ul className="flex-1 space-y-1 text-xs">
              {milestoneData.segments.map((seg) => {
                const isSelected = selectedState === seg.state;
                const isHovered = hoveredState === seg.state;
                return (
                  <li key={seg.state}>
                    <button
                      type="button"
                      onMouseEnter={() => setHoveredState(seg.state)}
                      onMouseLeave={() => setHoveredState(null)}
                      onFocus={() => setHoveredState(seg.state)}
                      onBlur={() => setHoveredState(null)}
                      onClick={() =>
                        setSelectedState((prev) =>
                          prev === seg.state ? null : seg.state
                        )
                      }
                      aria-pressed={isSelected}
                      className={`flex w-full items-center justify-between gap-2 rounded px-1.5 py-0.5 transition-colors focus:outline-none focus:ring-2 focus:ring-slate-500 ${
                        isSelected
                          ? "bg-slate-900/5 ring-1 ring-slate-700"
                          : isHovered
                          ? "bg-slate-100"
                          : "hover:bg-slate-50"
                      }`}
                    >
                      <span className="inline-flex items-center gap-1.5 text-slate-700">
                        <span
                          aria-hidden="true"
                          className={`h-2.5 w-2.5 rounded-sm ${seg.dotClass}`}
                        />
                        <span>{seg.label}</span>
                      </span>
                      <span className="font-mono font-semibold text-slate-900">
                        {seg.count}{" "}
                        <span className="text-[10px] font-normal text-slate-500">
                          ({seg.pct}%)
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>

          {selectedState ? (
            <div className="rounded-2xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs">
              <p className="font-semibold text-slate-800">
                {selectedState.toUpperCase()} milestones ({filteredMilestones.length})
              </p>
              {filteredMilestones.length === 0 ? (
                <p className="mt-0.5 text-slate-500">
                  No milestones in this state.
                </p>
              ) : (
                <ul className="mt-1 space-y-0.5 text-slate-700">
                  {filteredMilestones.map((m) => (
                    <li key={m.milestone_id} className="truncate">
                      • {truncateText(m.title, 70)}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-3 gap-2 rounded-2xl border border-slate-100 bg-slate-50/80 px-3 py-2.5 text-center text-xs">
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                  Actions
                </p>
                <p className="mt-0.5 font-mono font-bold text-slate-900">
                  {actionLog.length}
                </p>
              </div>
              <div className="border-x border-slate-200/70">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                  Alerts
                </p>
                <p className="mt-0.5 font-mono font-bold text-slate-900">
                  {alerts.length}
                </p>
              </div>
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                  Recovered
                </p>
                <p className="mt-0.5 font-mono font-bold text-slate-900">
                  {recoveredErrors.length}
                </p>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Chart 2: Interactive Policy, Action Types & Outcomes */}
      <div className={`${UI_TOKENS.card} flex flex-col`}>
        <div className={UI_TOKENS.cardHeader}>
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Policy & Action Breakdown
            </h2>
            <p className="text-xs text-slate-600">
              Click any bar to filter Action Log
            </p>
          </div>
          {activeFilter ? (
            <button
              type="button"
              onClick={() => onSelectFilter?.(null)}
              className="rounded border border-slate-300 bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-800 hover:bg-slate-200"
            >
              Clear filter
            </button>
          ) : (
            <span className="font-mono text-xs font-semibold text-slate-700">
              {actionLog.length} total
            </span>
          )}
        </div>

        <div className={`${UI_TOKENS.cardBody} flex flex-1 flex-col gap-3`}>
          <div
            role="tablist"
            aria-label="Breakdown dimension"
            className="inline-flex flex-wrap gap-1 rounded-full bg-slate-100/90 p-1"
          >
            {(
              [
                { id: "all", label: "All" },
                { id: "decisions", label: "Decisions" },
                { id: "types", label: "Types" },
                { id: "outcomes", label: "Outcomes" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={breakdownTab === tab.id}
                onClick={() => setBreakdownTab(tab.id)}
                className={`rounded-full px-3 py-1 text-[11px] font-medium transition-all duration-150 focus:outline-none focus:ring-2 focus:ring-neutral-900 ${
                  breakdownTab === tab.id
                    ? "bg-neutral-950 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-950"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="space-y-3">
            {breakdownTab === "all" || breakdownTab === "decisions"
              ? renderBarGroup(
                  "AEGIS Policy Decisions",
                  breakdownData.decisionItems,
                  breakdownData.maxDecision
                )
              : null}

            {breakdownTab === "all" || breakdownTab === "types"
              ? renderBarGroup(
                  "Actions by Type",
                  breakdownData.typeItems,
                  breakdownData.maxType
                )
              : null}

            {breakdownTab === "outcomes"
              ? renderBarGroup(
                  "Action Outcomes",
                  breakdownData.outcomeItems,
                  breakdownData.maxOutcome
                )
              : null}
          </div>
        </div>
      </div>

      {/* Chart 3: Safety & Outcome Bar Chart (Top-Curved, Flat-Bottom) */}
      <div className={`${UI_TOKENS.card} flex flex-col`}>
        <div className={UI_TOKENS.cardHeader}>
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Safety & Outcome Bars
            </h2>
            <p className="text-xs text-slate-600">
              Hover to inspect · Click decision to filter
            </p>
          </div>
          <span className="font-mono text-xs font-semibold text-slate-700">
            {verticalBarsData.bars.reduce((s, b) => s + b.count, 0)} total
          </span>
        </div>

        <div className={`${UI_TOKENS.cardBody} flex flex-1 flex-col justify-between gap-3`}>
          <div className="rounded-2xl border border-slate-200/70 bg-gradient-to-b from-slate-50/90 via-white to-slate-100/70 p-3 shadow-[inset_0_2px_8px_rgba(15,23,42,0.05)]">
            <svg
              viewBox="0 0 240 120"
              className="h-44 w-full overflow-visible"
              role="img"
              aria-label="Safety and outcome vertical bar chart"
            >
              <defs>
                <linearGradient id="vBarEmerald" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#34d399" />
                  <stop offset="100%" stopColor="#059669" />
                </linearGradient>
                <linearGradient id="vBarAmber" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#fbbf24" />
                  <stop offset="100%" stopColor="#d97706" />
                </linearGradient>
                <linearGradient id="vBarRed" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#fb7185" />
                  <stop offset="100%" stopColor="#dc2626" />
                </linearGradient>
                <linearGradient id="vBarSlate" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#475569" />
                  <stop offset="100%" stopColor="#0f172a" />
                </linearGradient>
                <linearGradient id="vBarOrange" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#fb923c" />
                  <stop offset="100%" stopColor="#ea580c" />
                </linearGradient>
                <linearGradient id="vBarBlue" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#60a5fa" />
                  <stop offset="100%" stopColor="#2563eb" />
                </linearGradient>
                <filter id="vBarShadow" x="-25%" y="-15%" width="150%" height="145%">
                  <feDropShadow dx="0" dy="2" stdDeviation="1.8" floodColor="#0f172a" floodOpacity="0.14" />
                </filter>
              </defs>

              <line x1="8" y1="26" x2="232" y2="26" stroke="#e2e8f0" strokeDasharray="2 3" />
              <line x1="8" y1="60" x2="232" y2="60" stroke="#e2e8f0" strokeDasharray="2 3" />
              <line x1="8" y1="94" x2="232" y2="94" stroke="#cbd5e1" />

              {verticalBarsData.bars.map((bar, idx) => {
                const slotW = 224 / verticalBarsData.bars.length;
                const barW = 20;
                const x = 8 + idx * slotW + (slotW - barW) / 2;
                const maxH = 72;
                const barH = bar.count > 0 ? Math.max(10, Math.round((bar.count / verticalBarsData.maxVal) * maxH)) : 4;
                const y = 94 - barH;
                const isHovered = hoveredVerticalBar === bar.key;
                const isSelected =
                  bar.filter !== null &&
                  activeFilter?.kind === bar.filter.kind &&
                  activeFilter?.value === bar.filter.value;
                const pathD = buildTopRoundedBarPath(x, y, barW, 94, 6);

                return (
                  <g
                    key={bar.key}
                    tabIndex={0}
                    role={bar.filter ? "button" : "img"}
                    aria-label={`${bar.key}: ${bar.count}`}
                    className={`${bar.filter ? "cursor-pointer" : "cursor-default"} focus:outline-none`}
                    onMouseEnter={() => setHoveredVerticalBar(bar.key)}
                    onMouseLeave={() => setHoveredVerticalBar(null)}
                    onFocus={() => setHoveredVerticalBar(bar.key)}
                    onBlur={() => setHoveredVerticalBar(null)}
                    onClick={() => {
                      if (!bar.filter || !onSelectFilter) return;
                      if (isSelected) {
                        onSelectFilter(null);
                      } else {
                        onSelectFilter(bar.filter);
                      }
                    }}
                    onKeyDown={(e) => {
                      if ((e.key === "Enter" || e.key === " ") && bar.filter && onSelectFilter) {
                        e.preventDefault();
                        if (isSelected) {
                          onSelectFilter(null);
                        } else {
                          onSelectFilter(bar.filter);
                        }
                      }
                    }}
                  >
                    <path
                      d={pathD}
                      fill={bar.count > 0 ? `url(#${bar.gradId})` : "#e2e8f0"}
                      filter={bar.count > 0 ? "url(#vBarShadow)" : undefined}
                      opacity={hoveredVerticalBar && !isHovered ? 0.5 : 1}
                      stroke={isSelected ? "#0f172a" : "none"}
                      strokeWidth={isSelected ? "1.5" : "0"}
                      className="transition-all duration-200"
                    >
                      <title>{`${bar.key}: ${bar.count}`}</title>
                    </path>
                    <text
                      x={x + barW / 2}
                      y={y - 5}
                      textAnchor="middle"
                      fontSize="9"
                      fontWeight="700"
                      fill="#0f172a"
                    >
                      {bar.count}
                    </text>
                    <text
                      x={x + barW / 2}
                      y="109"
                      textAnchor="middle"
                      fontSize="8.5"
                      fontWeight="500"
                      fill="#64748b"
                    >
                      {bar.label}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          <div className="flex items-center justify-between rounded-2xl border border-slate-100 bg-slate-50/80 px-3.5 py-2 text-xs">
            <span className="font-medium text-slate-600">
              {hoveredVerticalBar
                ? `${hoveredVerticalBar}: ${
                    verticalBarsData.bars.find((b) => b.key === hoveredVerticalBar)?.count ?? 0
                  }`
                : "Top-curved metric distribution"}
            </span>
            {activeFilter ? (
              <button
                type="button"
                onClick={() => onSelectFilter?.(null)}
                className="font-semibold text-slate-800 underline hover:text-slate-950"
              >
                Clear
              </button>
            ) : (
              <span className="font-mono text-[11px] text-slate-500">Live</span>
            )}
          </div>
        </div>
      </div>
      </div>

      {/* Row 2: 2-Column Line Graph (Left) + 1-Column Agent Module Card (Right) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className={`${UI_TOKENS.card} lg:col-span-2 flex flex-col`}>
          <div className={UI_TOKENS.cardHeader}>
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Activity & Risk Timeline (Line Graph)
              </h2>
              <p className="text-xs text-slate-600">
                Hover or click any node to inspect event details
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex flex-wrap gap-1 rounded-full bg-slate-100/90 p-1">
                {(
                  [
                    { id: "all", label: "All" },
                    { id: "action", label: "Actions" },
                    { id: "alert", label: "Alerts" },
                    { id: "recovery", label: "Recovered" },
                  ] as const
                ).map((cat) => (
                  <button
                    key={cat.id}
                    type="button"
                    onClick={() => {
                      setTimelineCategory(cat.id);
                      setPinnedPointKey(null);
                    }}
                    aria-pressed={timelineCategory === cat.id}
                    className={`rounded-full px-3 py-1 text-[11px] font-medium transition-all duration-150 focus:outline-none focus:ring-2 focus:ring-neutral-900 ${
                      timelineCategory === cat.id
                        ? "bg-neutral-950 text-white shadow-sm"
                        : "text-slate-600 hover:text-slate-950"
                    }`}
                  >
                    {cat.label}
                  </button>
                ))}
              </div>
              {allTimelinePoints.length > 24 ? (
                <button
                  type="button"
                  onClick={() => setShowAllTimeline((prev) => !prev)}
                  className="rounded-full border border-slate-200 px-3 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                >
                  {showAllTimeline
                    ? "Latest 24"
                    : `All (${allTimelinePoints.length})`}
                </button>
              ) : (
                <span className="font-mono text-xs font-semibold text-slate-700">
                  {filteredTimeline.length} pts
                </span>
              )}
            </div>
          </div>

          <div className={`${UI_TOKENS.cardBody} flex flex-1 flex-col justify-between gap-4`}>
            {filteredTimeline.length === 0 ? (
              <div className="flex h-44 items-center justify-center rounded-2xl border border-dashed border-slate-200 bg-slate-50 text-xs text-slate-500">
                No matching timeline events yet.
              </div>
            ) : (
              <div className="relative rounded-2xl border border-slate-200/70 bg-gradient-to-b from-slate-50/90 via-white to-slate-100/70 px-3 py-3 shadow-[inset_0_2px_8px_rgba(15,23,42,0.05)]">
                {activeCoord ? (
                  <div
                    role="status"
                    aria-live="polite"
                    style={{
                      left: `${Math.min(82, Math.max(18, (activeCoord.x / 700) * 100))}%`,
                      top: activeCoord.y < 64 ? `${(activeCoord.y / 170) * 100 + 12}%` : undefined,
                      bottom: activeCoord.y >= 64 ? `${100 - (activeCoord.y / 170) * 100 + 10}%` : undefined,
                    }}
                    className="pointer-events-none absolute z-20 w-64 -translate-x-1/2 rounded-2xl border border-neutral-800 bg-neutral-950/95 px-3.5 py-2.5 text-left text-xs text-white shadow-xl transition-all duration-150"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[10px] font-bold tracking-wide text-emerald-300">
                        #{activeCoord.point.seq} · {activeCoord.point.source}
                      </span>
                      <span className="font-mono text-[10px] text-slate-400">
                        {formatShortTime(activeCoord.point.timestamp)}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11px] font-semibold text-white">
                      {activeCoord.point.badge}
                    </p>
                    <p className="mt-1 text-[11px] leading-snug text-slate-200 line-clamp-3">
                      {activeCoord.point.summary}
                    </p>
                  </div>
                ) : null}

                <svg
                  viewBox="0 0 700 170"
                  className="h-auto w-full overflow-visible"
                  role="img"
                  aria-label="Interactive activity and security risk line graph"
                >
                  <defs>
                    <linearGradient id="areaShade" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#0f172a" stopOpacity="0.22" />
                      <stop offset="65%" stopColor="#334155" stopOpacity="0.08" />
                      <stop offset="100%" stopColor="#0f172a" stopOpacity="0.0" />
                    </linearGradient>
                    <linearGradient id="lineStroke" x1="0" y1="0" x2="1" y2="0">
                      <stop offset="0%" stopColor="#334155" />
                      <stop offset="50%" stopColor="#0f172a" />
                      <stop offset="100%" stopColor="#059669" />
                    </linearGradient>
                    <filter id="lineShadow" x="-10%" y="-20%" width="120%" height="160%">
                      <feDropShadow dx="0" dy="2" stdDeviation="2" floodColor="#0f172a" floodOpacity="0.18" />
                    </filter>
                  </defs>

                  <line x1="8" y1="30" x2="692" y2="30" stroke="#e2e8f0" strokeDasharray="3 4" />
                  <line x1="8" y1="84" x2="692" y2="84" stroke="#e2e8f0" strokeDasharray="3 4" />
                  <line x1="8" y1="140" x2="692" y2="140" stroke="#cbd5e1" />

                  {areaPath ? <path d={areaPath} fill="url(#areaShade)" /> : null}

                  {linePath ? (
                    <path
                      d={linePath}
                      fill="none"
                      stroke="url(#lineStroke)"
                      strokeWidth="2.8"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      filter="url(#lineShadow)"
                    />
                  ) : null}

                  {lineChartCoords.map(({ x, y, point: pt }) => {
                    const isActive = inspectedPoint?.key === pt.key;
                    const isPinned = pinnedPointKey === pt.key;

                    return (
                      <g
                        key={pt.key}
                        tabIndex={0}
                        role="button"
                        aria-label={`Seq ${pt.seq} ${pt.badge}: ${pt.summary}`}
                        className="cursor-pointer focus:outline-none"
                        onMouseEnter={() => setHoveredPointKey(pt.key)}
                        onMouseLeave={() => setHoveredPointKey(null)}
                        onFocus={() => setHoveredPointKey(pt.key)}
                        onBlur={() => setHoveredPointKey(null)}
                        onClick={() =>
                          setPinnedPointKey((prev) =>
                            prev === pt.key ? null : pt.key
                          )
                        }
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setPinnedPointKey((prev) =>
                              prev === pt.key ? null : pt.key
                            );
                          }
                        }}
                      >
                        {isActive ? (
                          <line
                            x1={x}
                            y1={14}
                            x2={x}
                            y2={140}
                            stroke="#94a3b8"
                            strokeWidth="1.2"
                            strokeDasharray="2 3"
                          />
                        ) : null}
                        <circle cx={x} cy={y} r="14" fill="transparent" />
                        {isActive ? (
                          <circle cx={x} cy={y} r="9" fill={pt.fill} opacity="0.22" />
                        ) : null}
                        <circle
                          cx={x}
                          cy={y}
                          r={isPinned ? 6.2 : isActive ? 5.6 : 4.4}
                          fill={pt.fill}
                          stroke="#ffffff"
                          strokeWidth="2"
                          className="transition-all duration-150"
                        />
                        <text
                          x={x}
                          y="159"
                          textAnchor="middle"
                          fontSize="10.5"
                          fontWeight={isActive ? "700" : "500"}
                          fill={isActive ? "#0f172a" : "#64748b"}
                        >
                          #{pt.seq}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              </div>
            )}

            {inspectedPoint ? (
              <div className="rounded-2xl border border-slate-200/80 bg-slate-50/90 px-4 py-3 text-xs transition-all duration-200">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center rounded-full bg-neutral-950 px-3 py-0.5 font-mono text-[11px] font-semibold text-white">
                    #{inspectedPoint.seq} · {inspectedPoint.source} ·{" "}
                    {inspectedPoint.badge}
                  </span>
                  <div className="flex items-center gap-3">
                    <span className="font-mono text-[11px] text-slate-500">
                      {formatShortTime(inspectedPoint.timestamp)}
                    </span>
                    {pinnedPointKey ? (
                      <button
                        type="button"
                        onClick={() => setPinnedPointKey(null)}
                        className="text-[11px] font-semibold text-slate-700 underline hover:text-slate-950"
                      >
                        Unpin
                      </button>
                    ) : null}
                  </div>
                </div>
                <p className="mt-1.5 text-slate-700 leading-relaxed">
                  {inspectedPoint.summary}
                </p>
              </div>
            ) : null}
          </div>
        </div>

        {/* Right 1-Column Card: Agent Activity by Module */}
        <div className={`${UI_TOKENS.card} flex flex-col`}>
          <div className={UI_TOKENS.cardHeader}>
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Agent Activity by Module
              </h2>
              <p className="text-xs text-slate-600">
                RESOLVE · SENTINEL · AEGIS workload
              </p>
            </div>
            <span className="font-mono text-xs font-semibold text-slate-700">
              {moduleSummary.totalActivity} ops
            </span>
          </div>

          <div className={`${UI_TOKENS.cardBody} flex flex-1 flex-col justify-between gap-4`}>
            <div className="space-y-3">
              {moduleSummary.modules.map((mod) => {
                const isSelected =
                  mod.filter !== null &&
                  activeFilter?.kind === "source" &&
                  activeFilter?.value === mod.id;

                return (
                  <button
                    key={mod.id}
                    type="button"
                    disabled={!mod.filter}
                    onClick={() => {
                      if (!mod.filter || !onSelectFilter) return;
                      if (isSelected) {
                        onSelectFilter(null);
                      } else {
                        onSelectFilter(mod.filter);
                      }
                    }}
                    title={
                      mod.filter
                        ? `Click to filter Action Log by ${mod.name}`
                        : `${mod.name}: ${mod.role}`
                    }
                    className={`w-full rounded-2xl border p-3 text-left transition-all duration-150 focus:outline-none focus:ring-2 focus:ring-slate-500 ${
                      isSelected
                        ? "border-slate-900 bg-slate-50 ring-1 ring-slate-900"
                        : "border-slate-100 bg-slate-50/70 hover:bg-slate-50"
                    } ${mod.filter ? "cursor-pointer" : "cursor-default"}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span
                          aria-hidden="true"
                          className={`h-2.5 w-2.5 rounded-full ${mod.dotClass}`}
                        />
                        <span className="text-xs font-bold tracking-tight text-slate-900">
                          {mod.name}
                        </span>
                        <span className="text-[11px] text-slate-500">
                          {mod.role}
                        </span>
                      </div>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[11px] font-semibold ${mod.pillClass}`}
                      >
                        {mod.count} ({mod.pct}%)
                      </span>
                    </div>

                    <div className="mt-2.5 h-2.5 w-full overflow-hidden rounded-full bg-slate-200/70 shadow-inner">
                      <div
                        className={`h-full rounded-full transition-all duration-500 ease-out ${mod.barClass}`}
                        style={{
                          width: `${mod.count > 0 ? Math.max(8, mod.pct) : 0}%`,
                        }}
                      />
                    </div>
                  </button>
                );
              })}
            </div>

            <div className="rounded-2xl border border-slate-200/70 bg-gradient-to-b from-white to-slate-50 px-4 py-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-800">
                  AEGIS Policy Coverage
                </span>
                <span className="rounded-full bg-neutral-950 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-white">
                  {moduleSummary.enforcementRate}%
                </span>
              </div>
              <p className="mt-1.5 text-[11px] text-slate-600">
                {moduleSummary.allowCount} allowed · {moduleSummary.approvalCount} gated ·{" "}
                {moduleSummary.blockedCount} intercepted
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
