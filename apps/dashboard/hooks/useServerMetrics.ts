/**
 * hooks/useServerMetrics.ts — Reactive server metrics derived from the Zustand store.
 * Phase 3, Task 3.15
 *
 * Provides typed accessors so components don't need to import the store directly.
 */

"use client";

import { useMetricsStore } from "@/hooks/useWebSocket";
import type { AgentMetricFrame, MetricFrame, ServerMetric } from "@/lib/types";

/**
 * useServerMetrics — returns the latest server-level metrics from the live
 * WebSocket feed. Null when no frame has been received yet.
 */
export function useServerMetrics(): ServerMetric | null {
  return useMetricsStore((s) => s.frame?.server ?? null);
}

// Stable empty array so Zustand's Object.is comparison doesn't see a change
// every call when frame is null, preventing a re-render storm.
const EMPTY_AGENTS: AgentMetricFrame[] = [];

/**
 * useAgentMetrics — returns the list of per-agent metrics from the latest frame.
 */
export function useAgentMetrics(): AgentMetricFrame[] {
  return useMetricsStore((s) => s.frame?.agents ?? EMPTY_AGENTS);
}

/**
 * useLatestFrame — returns the complete latest MetricFrame.
 */
export function useLatestFrame(): MetricFrame | null {
  return useMetricsStore((s) => s.frame);
}

/**
 * useMetricsConnected — true when the WebSocket is open and receiving frames.
 */
export function useMetricsConnected(): boolean {
  return useMetricsStore((s) => s.connected);
}
