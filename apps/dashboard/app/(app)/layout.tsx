/**
 * app/(app)/layout.tsx — Route group layout (passthrough).
 * Auth guard and sidebar are handled by AppShell component in each page.
 */
export default function AppGroupLayout({ children }: { children: React.ReactNode }) {
  return <>{children}</>;
}
