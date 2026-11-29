"use client";

import React, { useState } from "react";
import { BrowserFrameItem } from "@/hooks/useTaskEvents";
import { getScreenshotUrl } from "@/lib/api";
import { truncateText } from "@/lib/redact";
import { UI_TOKENS } from "@/lib/theme";

interface BrowserViewProps {
  currentUrl: string | null;
  latestScreenshotId: string | null;
  latestPageTitle: string | null;
  recentFrames: BrowserFrameItem[];
}

export function BrowserView({
  currentUrl,
  latestScreenshotId,
  latestPageTitle,
  recentFrames,
}: BrowserViewProps) {
  const [selectedFrame, setSelectedFrame] = useState<BrowserFrameItem | null>(null);

  const activeScreenshotId =
    selectedFrame?.screenshotId ?? latestScreenshotId;
  const activeUrl = selectedFrame?.url ?? currentUrl;
  const activeTitle = selectedFrame?.title ?? latestPageTitle;

  return (
    <section aria-label="Live Browser View" className={UI_TOKENS.card}>
      <div className={UI_TOKENS.cardHeader}>
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Live Browser</h2>
          <p className="text-xs text-slate-600">
            Sanitized frames from SENTINEL (no live iframe)
          </p>
        </div>
        {selectedFrame ? (
          <button
            type="button"
            onClick={() => setSelectedFrame(null)}
            className={UI_TOKENS.buttonSecondary}
          >
            Back to latest
          </button>
        ) : null}
      </div>

      <div className={UI_TOKENS.cardBody}>
        <div className="mb-3 rounded-2xl border border-slate-200/80 bg-slate-100/80 px-3.5 py-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-slate-800">
              {activeTitle ? truncateText(activeTitle, 100) : "Awaiting page"}
            </span>
            {selectedFrame ? (
              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-900">
                Viewing frame #{selectedFrame.seq}
              </span>
            ) : null}
          </div>
          <p className="mt-1 truncate font-mono text-[11px] text-slate-600">
            {activeUrl ? truncateText(activeUrl, 160) : "about:blank"}
          </p>
        </div>

        <div className="overflow-hidden rounded-2xl border border-slate-200/80 bg-slate-100 aspect-video flex items-center justify-center">
          {activeScreenshotId ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={getScreenshotUrl(activeScreenshotId)}
              alt={
                activeTitle
                  ? `Sanitized browser frame: ${truncateText(activeTitle, 80)}`
                  : "Sanitized browser frame"
              }
              className="h-full w-full object-contain"
            />
          ) : (
            <div className="px-6 text-center text-sm text-slate-500">
              No browser frame captured yet. SENTINEL frames will appear here once navigation begins.
            </div>
          )}
        </div>

        {recentFrames.length > 0 ? (
          <div className="mt-3">
            <p className="mb-1.5 text-xs font-medium text-slate-600">
              Recent frames ({recentFrames.length})
            </p>
            <div className="flex gap-2 overflow-x-auto pb-1">
              {recentFrames.map((frame) => {
                const isSelected =
                  (selectedFrame?.screenshotId ?? latestScreenshotId) ===
                  frame.screenshotId;
                return (
                  <button
                    key={`${frame.seq}-${frame.screenshotId}`}
                    type="button"
                    onClick={() =>
                      setSelectedFrame(
                        frame.screenshotId === latestScreenshotId ? null : frame
                      )
                    }
                    className={`shrink-0 overflow-hidden rounded border text-left focus:outline-none focus:ring-2 focus:ring-slate-500 ${
                      isSelected
                        ? "border-slate-900 ring-1 ring-slate-900"
                        : "border-slate-200 hover:border-slate-400"
                    }`}
                    aria-label={`View frame ${frame.seq}: ${frame.title ?? frame.url}`}
                  >
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={getScreenshotUrl(frame.screenshotId)}
                      alt={frame.title ?? `Frame ${frame.seq}`}
                      className="h-14 w-24 object-cover bg-slate-100"
                    />
                  </button>
                );
              })}
            </div>
          </div>
        ) : null}
      </div>
    </section>
  );
}
