"use client";

import React, { useRef, useState } from "react";

const MAX_BYTES = 5 * 1024 * 1024;
const ALLOWED_EXTS = [".pdf", ".png", ".jpg", ".jpeg"];
const ALLOWED_TYPES = new Set([
  "application/pdf",
  "image/png",
  "image/jpeg",
  "image/jpg",
]);

export interface FileDropzoneProps {
  file: File | null;
  onFileChange: (file: File | null) => void;
  disabled?: boolean;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function validateFile(file: File): string | null {
  const lower = file.name.toLowerCase();
  const hasValidExt = ALLOWED_EXTS.some((ext) => lower.endsWith(ext));
  if (!hasValidExt) {
    return "Unsupported file type. Please choose a PDF, PNG, or JPG file.";
  }
  if (file.type && !ALLOWED_TYPES.has(file.type.toLowerCase())) {
    return "Unsupported file format. Please choose a PDF, PNG, or JPG file.";
  }
  if (file.size === 0) {
    return "The selected file is empty.";
  }
  if (file.size > MAX_BYTES) {
    return "File exceeds the 5 MB maximum size limit.";
  }
  return null;
}

export function FileDropzone({
  file,
  onFileChange,
  disabled = false,
}: FileDropzoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  const handleCandidate = (candidate: File | null) => {
    if (!candidate) return;
    const err = validateFile(candidate);
    if (err) {
      setValidationError(err);
      onFileChange(null);
      return;
    }
    setValidationError(null);
    onFileChange(candidate);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (disabled) return;
    const dropped = e.dataTransfer.files?.[0] ?? null;
    handleCandidate(dropped);
  };

  return (
    <div>
      <label
        htmlFor="invoice-upload"
        className="block text-sm font-medium text-slate-800"
      >
        Purchase Invoice (optional)
      </label>
      <p className="mt-0.5 text-xs text-slate-600">
        Accepted formats: PDF, PNG, or JPG up to 5 MB.
      </p>

      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={handleDrop}
        className={`mt-2 rounded-lg border-2 border-dashed p-4 text-center transition-colors ${
          dragActive
            ? "border-slate-700 bg-slate-100"
            : "border-slate-300 bg-slate-50"
        } ${disabled ? "opacity-60" : ""}`}
      >
        <input
          ref={inputRef}
          id="invoice-upload"
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
          disabled={disabled}
          className="sr-only"
          onChange={(e) => {
            const picked = e.target.files?.[0] ?? null;
            handleCandidate(picked);
            e.target.value = "";
          }}
        />
        <p className="text-sm text-slate-700">
          Drag and drop your invoice here, or{" "}
          <button
            type="button"
            disabled={disabled}
            onClick={() => inputRef.current?.click()}
            className="font-semibold text-slate-900 underline hover:text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-500 rounded"
          >
            browse files
          </button>
        </p>
      </div>

      {validationError ? (
        <p role="alert" className="mt-2 text-xs font-medium text-red-700">
          {validationError}
        </p>
      ) : null}

      {file ? (
        <div className="mt-3 flex items-center justify-between gap-3 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm">
          <div className="min-w-0">
            <p className="truncate font-medium text-slate-900">{file.name}</p>
            <p className="text-xs text-slate-600">{formatBytes(file.size)}</p>
          </div>
          <button
            type="button"
            disabled={disabled}
            onClick={() => {
              setValidationError(null);
              onFileChange(null);
            }}
            className="rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-slate-500"
            aria-label={`Remove file ${file.name}`}
          >
            Remove
          </button>
        </div>
      ) : null}
    </div>
  );
}
