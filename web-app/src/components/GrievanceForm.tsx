"use client";

import { useRouter } from "next/navigation";
import React, { useState } from "react";
import { ApiError, createTask } from "@/lib/api";
import { UI_TOKENS } from "@/lib/theme";
import { ErrorBanner } from "./ErrorBanner";
import { FileDropzone } from "./FileDropzone";
import { LoadingSpinner } from "./LoadingSpinner";

const SAMPLE_COMPLAINTS = [
  "My StudioSound Pro wireless headphones bought for INR 4,999 three months ago stopped charging and the left earcup produces no audio. They are covered by a 1-year manufacturer warranty. Please locate the official warranty policy and submit a warranty claim.",
  "My PulseWear Active smartwatch purchased for INR 12,499 four months ago developed a flickering OLED display and the heart-rate sensor stopped reading. It carries a 1-year hardware warranty. Please locate the manufacturer portal and file a replacement claim.",
  "My BrewCraft Barista espresso machine bought for INR 24,990 five months ago leaks water from the steam wand pressure valve during brewing. Under the 2-year appliance warranty, please submit an official service claim.",
  "My VisionPeak 27-inch 4K USB-C monitor purchased for INR 31,500 two months ago now displays a permanent vertical pixel band on the left side. It has a 3-year panel warranty. Please file a warranty inspection claim.",
  "My KeyForge Pro wireless mechanical keyboard bought for INR 8,299 six months ago registers double keystrokes on multiple keys and drops Bluetooth connection. Covered by a 1-year warranty — please submit a repair or replacement claim.",
  "My CleanBot S5 robot vacuum purchased for INR 19,999 seven months ago fails with a LiDAR navigation motor error after 2 minutes of cleaning. It is under its 1-year warranty; please open a warranty claim on the official support portal.",
  "My PureBreeze HEPA air purifier bought for INR 11,200 four months ago developed a loud fan bearing rattle and its air-quality sensor stays stuck. Covered under a 1-year warranty — please submit a warranty service request.",
];

const MIN_GRIEVANCE_LENGTH = 20;

export function GrievanceForm() {
  const router = useRouter();
  const [grievance, setGrievance] = useState("");
  const [invoiceFile, setInvoiceFile] = useState<File | null>(null);
  const [clientError, setClientError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const trimmedLength = grievance.trim().length;

  const handleLoadSample = () => {
    const candidates = SAMPLE_COMPLAINTS.filter((item) => item !== grievance);
    const pool = candidates.length > 0 ? candidates : SAMPLE_COMPLAINTS;
    const picked = pool[Math.floor(Math.random() * pool.length)];
    setGrievance(picked);
    setClientError(null);
    setServerError(null);
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setClientError(null);
    setServerError(null);

    if (trimmedLength < MIN_GRIEVANCE_LENGTH) {
      setClientError(
        `Please enter at least ${MIN_GRIEVANCE_LENGTH} characters describing the product defect and warranty details.`
      );
      return;
    }

    setSubmitting(true);
    try {
      const task = await createTask(grievance.trim(), invoiceFile);
      router.push(`/tasks/${task.id}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setServerError(err.message);
      } else {
        setServerError("Failed to create task. Please try again.");
      }
      setSubmitting(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} noValidate className={`${UI_TOKENS.card} p-6 space-y-5`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            Submit Warranty Grievance
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Describe the defective product and optionally attach your purchase invoice.
          </p>
        </div>

        <button
          type="button"
          onClick={handleLoadSample}
          disabled={submitting}
          className={UI_TOKENS.buttonSecondary}
        >
          Load sample complaint
        </button>
      </div>

      {serverError ? (
        <ErrorBanner
          title="Submission rejected"
          message={serverError}
          onDismiss={() => setServerError(null)}
        />
      ) : null}

      <div>
        <div className="flex items-center justify-between">
          <label
            htmlFor="grievance-input"
            className="block text-sm font-medium text-slate-800"
          >
            Complaint Details <span className="text-red-600">*</span>
          </label>
          <span className="text-xs text-slate-500">
            {trimmedLength} / {MIN_GRIEVANCE_LENGTH} min chars
          </span>
        </div>

        <textarea
          id="grievance-input"
          name="grievance"
          rows={5}
          required
          disabled={submitting}
          value={grievance}
          onChange={(e) => {
            setGrievance(e.target.value);
            if (clientError && e.target.value.trim().length >= MIN_GRIEVANCE_LENGTH) {
              setClientError(null);
            }
          }}
          placeholder="Example: My wireless headphones bought for INR 4,999 three months ago stopped working and have a 1-year warranty..."
          className="mt-1.5 block w-full rounded-2xl border border-slate-200 bg-slate-50/60 px-4 py-3 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:border-slate-700 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-500 disabled:bg-slate-100"
        />

        {clientError ? (
          <p role="alert" className="mt-1.5 text-xs font-medium text-red-700">
            {clientError}
          </p>
        ) : null}
      </div>

      <FileDropzone
        file={invoiceFile}
        onFileChange={setInvoiceFile}
        disabled={submitting}
      />

      <div className="flex items-center justify-end gap-3 pt-2 border-t border-slate-200">
        <button
          type="submit"
          disabled={submitting}
          className={UI_TOKENS.buttonPrimary}
        >
          {submitting ? (
            <span className="inline-flex items-center gap-2">
              <LoadingSpinner size="sm" label="Creating task" />
              <span>Starting Agent...</span>
            </span>
          ) : (
            "Start Warranty Claim Task"
          )}
        </button>
      </div>
    </form>
  );
}
