"use client";

import React, { useState } from "react";
import { ApiError, getTaskReportPdf } from "@/lib/api";
import { UI_TOKENS } from "@/lib/theme";

interface ExportButtonProps {
  taskId: string;
  disabled?: boolean;
}

export function ExportButton({ taskId, disabled = false }: ExportButtonProps) {
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleExport = async () => {
    setDownloading(true);
    setError(null);
    try {
      const pdfBlob = await getTaskReportPdf(taskId);
      const url = URL.createObjectURL(pdfBlob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `trident-report-${taskId.slice(0, 8)}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Failed to export PDF report.");
      }
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="inline-flex flex-col items-end gap-1">
      <button
        type="button"
        disabled={disabled || downloading}
        onClick={handleExport}
        className={UI_TOKENS.buttonSecondary}
      >
        {downloading ? "Generating PDF..." : "Export PDF report"}
      </button>
      {error ? (
        <span role="alert" className="text-xs text-red-700">
          {error}
        </span>
      ) : null}
    </div>
  );
}
