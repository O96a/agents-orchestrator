/**
 * hooks/useWebSocket.ts — WebSocket connection to /ws/metrics with Zustand store.
 * Phase 3, Task 3.14
 *
 * Connects to the backend WebSocket endpoint, parses incoming MetricFrame JSON,
 * and writes it to a Zustand store that the rest of the dashboard consumes.
 */

"use client";

import { useEffect, useRef } from "react";
import { create } from "zustand";
import type { MetricFrame, ServerMetric } from "@/lib/types";

// ── Zustand store ──────────────────────────────────────────────────────────────

interface MetricsStore {
  frame: MetricFrame | null;
  connected: boolean;
  setFrame: (frame: MetricFrame) => void;
  setConnected: (v: boolean) => void;
}

export const useMetricsStore = create<MetricsStore>((set) => ({
  frame: null,
  connected: false,
  setFrame: (frame) => set({ frame }),
  setConnected: (connected) => set({ connected }),
}));

// ── WS URL builder ────────────────────────────────────────────────────────────

function buildWsUrl(token: string): string {
  const apiBase = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  const wsBase = apiBase.replace(/^http/, "ws");
  return `${wsBase}/ws/metrics?token=${encodeURIComponent(token)}`;
}

// ── Hook ──────────────────────────────────────────────────────────────────────

/**
 * useWebSocket — opens a WS connection to /ws/metrics and populates the Zustand
 * store. Call once from a high-level layout component.
 */
export function useWebSocket(): { connected: boolean } {
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Use individual selectors so this hook only re-renders when `connected` changes,
  // not on every metric frame. Actions are stable Zustand references.
  const setFrame = useMetricsStore((s) => s.setFrame);
  const setConnected = useMetricsStore((s) => s.setConnected);

  useEffect(() => {
    const token =
      typeof window !== "undefined" ? localStorage.getItem("access_token") : null;

    if (!token) return;

    let destroyed = false;

    function connect() {
      if (destroyed) return;
      const ws = new WebSocket(buildWsUrl(token!));
      wsRef.current = ws;

      ws.onopen = () => {
        if (!destroyed) setConnected(true);
      };

      ws.onmessage = (evt) => {
        try {
          const data = JSON.parse(evt.data as string) as MetricFrame;
          if (data.type === "metric_frame") {
            setFrame(data);
          }
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = () => {
        setConnected(false);
        if (!destroyed) {
          // Reconnect after 3 seconds
          reconnectRef.current = setTimeout(connect, 3000);
        }
      };

      ws.onerror = () => {
        ws.close();
      };
    }

    connect();

    return () => {
      destroyed = true;
      if (reconnectRef.current) clearTimeout(reconnectRef.current);
      if (wsRef.current) {
        wsRef.current.onclose = null; // prevent reconnect on intentional close
        wsRef.current.close();
      }
      setConnected(false);
    };
  }, [setFrame, setConnected]);

  return { connected: useMetricsStore((s) => s.connected) };
}
