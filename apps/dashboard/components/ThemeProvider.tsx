"use client";

/**
 * components/ThemeProvider.tsx — next-themes provider for dark/light mode.
 * Phase 5, Task 5.14
 */

import { ThemeProvider as NextThemesProvider } from "next-themes";
import { type ReactNode } from "react";

export function ThemeProvider({ children }: { children: ReactNode }) {
  return (
    <NextThemesProvider
      attribute="class"
      defaultTheme="dark"
      enableSystem={false}
      storageKey="agentic-lab-theme"
    >
      {children}
    </NextThemesProvider>
  );
}
