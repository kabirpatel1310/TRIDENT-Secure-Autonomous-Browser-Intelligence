import React from "react";

interface LoadingSpinnerProps {
  size?: "sm" | "md" | "lg";
  label?: string;
}

const SIZE_CLASSES: Record<NonNullable<LoadingSpinnerProps["size"]>, string> = {
  sm: "h-4 w-4 border-2",
  md: "h-6 w-6 border-2",
  lg: "h-8 w-8 border-[3px]",
};

export function LoadingSpinner({
  size = "md",
  label = "Loading",
}: LoadingSpinnerProps) {
  return (
    <span
      role="status"
      aria-label={label}
      className="inline-flex items-center gap-2"
    >
      <span
        aria-hidden="true"
        className={`inline-block animate-spin rounded-full border-slate-300 border-t-slate-800 ${SIZE_CLASSES[size]}`}
      />
      <span className="sr-only">{label}</span>
    </span>
  );
}
