import type { ReactNode } from "react";

import { DensityProvider } from "@/lib/density";

export function AuthCard({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <DensityProvider value="desk">
      <main className="flex min-h-dvh items-center justify-center bg-bg p-4">
        <div className="w-full max-w-md rounded-lg border border-border bg-surface p-8 shadow-2">
          <p className="mb-6 text-h3 font-bold tracking-wide text-brand">ORION</p>
          <h1 className="text-h1 font-bold">{title}</h1>
          {description ? <p className="mt-1 mb-6 text-body text-muted">{description}</p> : <div className="mb-6" />}
          {children}
        </div>
      </main>
    </DensityProvider>
  );
}
