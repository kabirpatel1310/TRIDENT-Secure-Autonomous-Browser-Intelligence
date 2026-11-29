"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import React from "react";

interface AppShellProps {
  children: React.ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const pathname = usePathname();

  return (
    <div className="min-h-screen flex flex-col text-slate-900">
      <header className="sticky top-0 z-30 border-b border-white/80 bg-white/80 backdrop-blur-md shadow-[0_8px_24px_-14px_rgba(15,23,42,0.12)]">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <Link
            href="/"
            className="group flex items-center gap-3 rounded-full pr-2 focus:outline-none focus:ring-2 focus:ring-neutral-900"
          >
            <span
              aria-hidden="true"
              className="flex h-9 w-9 items-center justify-center rounded-2xl bg-neutral-950 text-white shadow-sm transition-transform duration-200 group-hover:scale-105"
            >
              <svg
                viewBox="0 0 24 24"
                className="h-5 w-5 fill-none stroke-current"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M12 3l7 3v5c0 4.8-3 8.8-7 10-4-1.2-7-5.2-7-10V6l7-3z" />
                <path d="M9.5 12l1.8 1.8L15 10" />
              </svg>
            </span>
            <span className="flex flex-col">
              <span className="text-base font-bold tracking-tight text-slate-950 leading-none">
                TRIDENT
              </span>
              <span className="mt-1 text-[11px] font-medium text-slate-500 leading-none">
                Think. Act. Protect.
              </span>
            </span>
          </Link>

          <nav
            aria-label="Main navigation"
            className="flex items-center gap-1.5 rounded-full bg-slate-100/90 p-1 border border-slate-200/70"
          >
            <Link
              href="/"
              className={`rounded-full px-4 py-1.5 text-sm font-medium transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-neutral-900 ${
                pathname === "/"
                  ? "bg-neutral-950 text-white shadow-sm"
                  : "text-slate-600 hover:bg-white/80 hover:text-slate-900"
              }`}
            >
              New Task
            </Link>
            <Link
              href="/tasks"
              className={`rounded-full px-4 py-1.5 text-sm font-medium transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-neutral-900 ${
                pathname.startsWith("/tasks")
                  ? "bg-neutral-950 text-white shadow-sm"
                  : "text-slate-600 hover:bg-white/80 hover:text-slate-900"
              }`}
            >
              History
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-7 sm:px-6">
        {children}
      </main>
    </div>
  );
}
