import type { ReactNode } from "react";

import { Brand } from "@/components/brand";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[1.05fr_1fr]">
      <section className="relative hidden overflow-hidden bg-primary px-12 py-14 text-primary-foreground lg:flex lg:flex-col lg:justify-between">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-24 -right-24 h-80 w-80 rounded-full bg-white/5 blur-2xl"
        />
        <Brand />

        <div className="relative max-w-md space-y-6">
          <p className="text-xs font-medium tracking-[0.2em] text-blue-200 uppercase">
            Invoice workflow foundation
          </p>
          <h1 className="text-4xl leading-tight font-semibold">
            Documents in. Verified data out. A human in control.
          </h1>
          <ul className="space-y-3 text-sm text-slate-300">
            <li>AI extracts information from supplier invoices.</li>
            <li>
              Deterministic code checks totals, dates and required fields.
            </li>
            <li>An authorized person approves or rejects every invoice.</li>
            <li>Approved data moves into signed, auditable automation.</li>
          </ul>
        </div>

        <p className="relative text-xs text-slate-400">
          Self-initiated showcase. No customer data, accuracy or production
          claims.
        </p>
      </section>

      <main className="flex min-h-screen items-center justify-center px-6 py-12">
        <div className="w-full max-w-md">{children}</div>
      </main>
    </div>
  );
}
