import React from "react";
import { GrievanceForm } from "@/components/GrievanceForm";

export default function HomePage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <GrievanceForm />

      <section
        aria-label="How TRIDENT works"
        className="rounded-3xl border border-white/90 bg-white/95 backdrop-blur-sm p-6 text-sm text-slate-700 shadow-[0_12px_32px_-14px_rgba(15,23,42,0.10)] animate-fade-slide-up"
      >
        <h2 className="text-sm font-semibold text-slate-900">
          What happens next
        </h2>
        <ol className="mt-2 list-decimal space-y-1 pl-5 text-xs leading-relaxed text-slate-600">
          <li>
            <strong>RESOLVE</strong> breaks your warranty grievance into verifiable milestones.
          </li>
          <li>
            <strong>SENTINEL</strong> navigates to the retailer and official manufacturer warranty portal while streaming sanitized browser frames.
          </li>
          <li>
            <strong>AEGIS</strong> inspects every action, blocks malicious instructions, and pauses for your explicit approval before submitting any claim.
          </li>
        </ol>
      </section>
    </div>
  );
}
