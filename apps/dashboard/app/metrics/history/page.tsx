"use client";
// Metrics history is now part of the unified /metrics page (History tab).
import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function MetricsHistoryRedirect() {
  const router = useRouter();
  useEffect(() => { router.replace("/metrics"); }, [router]);
  return null;
}
