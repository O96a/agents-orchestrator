/**
 * hooks/useWebSocket.ts — WebSocket connection to /ws/metrics with Zustand store.
 * Phase 3, Task 3.14 | Issue #19: Graceful WebSocket Reconnection
 *
 * Connects to the backend WebSocket endpoint, parses incoming MetricFrame JSON,
 * and writes it to a Zustand store that the rest of the dashboard consumes.
 *
 * Reconnection strategy (Issue #19):
 *   - Exponential back-off: 1 s → 2 s → 4 s → 8 s (max 30 s)
 *   - Connection states: "connected" | "reconnecting" | "disconnected"
 *   - After MAX_RETRIES consecutive failures the state becomes "disconnected"
 *     so the UI can surface a permanent error message.
 */

"use client";

import { useEffect, useRef } from "react";
import { create } from "zustand";
import type { MetricFrame, ServerMetric } from "@/lib/types";

// ── Reconnection constants ─────────────────────────────────────────────────────

const INITIAL_DELAY_MS = 1_000;
const MAX_DELAY_MS = 30_000;
const MAX_RETRIES = 10;

// ── Zustand store ──────────────────────────────────────────────────────────────

type ConnectionStatus = "connected" | "reconnecting" | "disconnected";

interface MetricsStore {
  frame: MetricFrame | null;
  connected: boolean;
  connectionStatus: ConnectionStatus;
  retryCount: number;
  setFrame: (frame: MetricFrame) => void;
  setConnected: (v: boolean) => void;
  setConnectionStatus: (s: ConnectionStatus) => void;
  setRetryCount: (n: number) => void;
}

export const useMetricsStore = create<MetricsStore>((set) => ({
  frame: null,
  connected: false,
  connectionStatus: "disconnected",
  retryCount: 0,
  setFrame: (frame) => set({ frame }),
  setConnected: (connected) => set({ connected }),
  setConnectionStatus: (connectionStatus) => set({ connectionStatus }),
  setRetryCount: (retryCount) => set({ retryCount }),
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
 *
 * Returns the connection status so parent components can render a status indicator.
 */
export function useWebSocket(): { connected: boolean; connectionStatus: ConnectionStatus; retryCount: number } {
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const retryCountRef = useRef<number>(0);
  const setFrame = useMetricsStore((s) => s.setFrame);
  const setConnected = useMetricsStore((s) => s.setConnected);
  const setConnectionStatus = useMetricsStore((s) => s.setConnectionStatus);
  const setRetryCount = useMetricsStore((s) => s.setRetryCount);

  useEffect(() => {
    const token =
      typeof window !== "undefined" ? localStorage.getItem("access_token") : null;

    if (!token) return;

    let destroyed = false;

    function scheduleReconnect() {
      if (destroyed) return;

      const attempt = retryCountRef.current;
      if (attempt >= MAX_RETRIES) {
        setConnectionStatus("disconnected");
        return;
      }

      const delay = Math.min(INITIAL_DELAY_MS * Math.pow(2, attempt), MAX_DELAY_MS);
      retryCountRef.current = attempt + 1;
      setRetryCount(retryCountRef.current);
      setConnectionStatus("reconnecting");

      reconnectTimerRef.current = setTimeout(() => {
        if (!destroyed) connect();
      }, delay);
    }

    function connect() {
      if (destroyed) return;
      const ws = new WebSocket(buildWsUrl(token!));
      wsRef.current = ws;

      ws.onopen = () => {
        if (destroyed) {
          ws.close();
          return;
        }
        retryCountRef.current = 0;
        setRetryCount(0);
        setConnected(true);
        setConnectionStatus("connected");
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
        scheduleReconnect();
      };

      ws.onerror = () => {
        // onerror is always followed by onclose; let onclose handle scheduling
        ws.close();
      };
    }

    connect();

    return () => {
      destroyed = true;
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
      if (wsRef.current) {
        wsRef.current.onclose = null; // prevent reconnect on intentional close
        wsRef.current.close();
      }
      setConnected(false);
      setConnectionStatus("disconnected");
    };
  }, [setFrame, setConnected, setConnectionStatus, setRetryCount]);

  return {
    connected: useMetricsStore((s) => s.connected),
    connectionStatus: useMetricsStore((s) => s.connectionStatus),
    retryCount: useMetricsStore((s) => s.retryCount),
  };
}
