"use client";

import { createContext, useContext, type ReactNode } from "react";

/** Touch (POS, KDS, Host, Staff) or Desk (Manager, Kitchen Admin). Design System §1, §6. */
export type Density = "touch" | "desk";

const DensityContext = createContext<Density>("desk");

export function DensityProvider({ value, children }: { value: Density; children: ReactNode }) {
  return (
    <DensityContext.Provider value={value}>
      <div data-density={value} className="contents">
        {children}
      </div>
    </DensityContext.Provider>
  );
}

export function useDensity(): Density {
  return useContext(DensityContext);
}
