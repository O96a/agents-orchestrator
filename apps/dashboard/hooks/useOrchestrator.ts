/**
 * hooks/useOrchestrator.ts — Zustand store + hook for orchestrator chat state.
 *
 * Supports:
 *  - REST-based chat (POST /orchestrator/chat)
 *  - WebSocket streaming (/ws/orchestrator) with token-by-token typing effect
 *  - Session creation, switching, and deletion
 *
 * Phase 4, Tasks 4.13 and 4.14
 */

"use client";

import { useEffect, useRef, useCallback } from "react";
import { create } from "zustand";
import { apiFetch } from "@/lib/api";
import type {
  ChatMessage,
  OrchestratorChatResponse,
  OrchestratorSessionSummary,
  WsOrchestratorEvent,
} from "@/lib/types";

// ── Store ─────────────────────────────────────────────────────────────────────

export interface OrchestratorMessage {
  role: "user" | "assistant";
  content: string;
  /** True while the assistant is streaming this token sequence. */
  streaming?: boolean;
}

interface OrchestratorStore {
  /** Active session UUID (null = no session yet). */
  sessionId: string | null;
  /** All messages in the active session. */
  messages: OrchestratorMessage[];
  /** Sessions list for the session selector. */
  sessions: OrchestratorSessionSummary[];
  /** True when a response is in-flight or streaming. */
  loading: boolean;
  /** Is the streaming WebSocket connected? */
  wsConnected: boolean;
  /** Last model used for the response. */
  modelUsed: string | null;
  /** Was the fallback model triggered? */
  usedFallback: boolean;
  /** Panel open/closed state. */
  panelOpen: boolean;
  /** Currently selected model override (null = use server default). */
  modelOverride: string | null;

  // Setters
  setSessionId: (id: string | null) => void;
  setMessages: (msgs: OrchestratorMessage[]) => void;
  appendMessage: (msg: OrchestratorMessage) => void;
  updateLastMessage: (content: string, done?: boolean) => void;
  setSessions: (s: OrchestratorSessionSummary[]) => void;
  setLoading: (v: boolean) => void;
  setWsConnected: (v: boolean) => void;
  setModelUsed: (m: string | null, fallback: boolean) => void;
  setPanelOpen: (v: boolean) => void;
  setModelOverride: (m: string | null) => void;
}

export const useOrchestratorStore = create<OrchestratorStore>((set) => ({
  sessionId: null,
  messages: [],
  sessions: [],
  loading: false,
  wsConnected: false,
  modelUsed: null,
  usedFallback: false,
  panelOpen: false,
  modelOverride: null,

  setSessionId: (id) => set({ sessionId: id }),
  setMessages: (messages) => set({ messages }),
  appendMessage: (msg) => set((s) => ({ messages: [...s.messages, msg] })),
  updateLastMessage: (content, done = false) =>
    set((s) => {
      const msgs = [...s.messages];
      const last = msgs[msgs.length - 1];
      if (last && last.role === "assistant") {
        msgs[msgs.length - 1] = { ...last, content, streaming: !done };
      }
      return { messages: msgs };
    }),
  setSessions: (sessions) => set({ sessions }),
  setLoading: (loading) => set({ loading }),
  setWsConnected: (wsConnected) => set({ wsConnected }),
  setModelUsed: (modelUsed, usedFallback) => set({ modelUsed, usedFallback }),
  setPanelOpen: (panelOpen) => set({ panelOpen }),
  setModelOverride: (modelOverride) => set({ modelOverride }),
}));

// ── WS URL builder ────────────────────────────────────────────────────────────

function buildWsUrl(token: string): string {
  const apiBase = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  const wsBase = apiBase.replace(/^http/, "ws");
  return `${wsBase}/ws/orchestrator?token=${encodeURIComponent(token)}`;
}

// ── Hook ──────────────────────────────────────────────────────────────────────

/**
 * useOrchestrator — manages chat, streaming WS, and session lifecycle.
 *
 * Call once from the OrchestratorPanel component.
 */
export function useOrchestrator() {
  const store = useOrchestratorStore();
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // ── WebSocket setup ─────────────────────────────────────────────────────────
  useEffect(() => {
    const token =
      typeof window !== "undefined" ? localStorage.getItem("access_token") : null;
    if (!token) return;

    let destroyed = false;

    function connect() {
      if (destroyed) return;
      const ws = new WebSocket(buildWsUrl(token!));
      wsRef.current = ws;

      ws.onopen = () => { if (!destroyed) store.setWsConnected(true); };

      ws.onmessage = (evt) => {
        try {
          const event = JSON.parse(evt.data as string) as WsOrchestratorEvent;
          const { updateLastMessage, appendMessage, setLoading, setModelUsed, setSessionId } =
            useOrchestratorStore.getState();

          if (event.type === "token") {
            const cur = useOrchestratorStore.getState();
            const last = cur.messages[cur.messages.length - 1];
            if (last?.role === "assistant" && last.streaming) {
              updateLastMessage(last.content + event.token, false);
            } else {
              appendMessage({ role: "assistant", content: event.token, streaming: true });
            }
          } else if (event.type === "done") {
            const cur = useOrchestratorStore.getState();
            const last = cur.messages[cur.messages.length - 1];
            if (last?.role === "assistant") {
              updateLastMessage(last.content, true);
            }
            setSessionId(event.session_id);
            setModelUsed(event.model, event.fallback);
            setLoading(false);
          } else if (event.type === "error") {
            setLoading(false);
          }
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = () => {
        store.setWsConnected(false);
        if (!destroyed) {
          reconnectRef.current = setTimeout(connect, 3000);
        }
      };

      ws.onerror = () => ws.close();
    }

    connect();

    return () => {
      destroyed = true;
      if (reconnectRef.current) clearTimeout(reconnectRef.current);
      if (wsRef.current) {
        wsRef.current.onclose = null;
        wsRef.current.close();
      }
      store.setWsConnected(false);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ── Send message (REST path) ────────────────────────────────────────────────
  const sendMessage = useCallback(
    async (message: string) => {
      const { sessionId, appendMessage, setLoading, setSessionId, setModelUsed } =
        useOrchestratorStore.getState();

      appendMessage({ role: "user", content: message });
      setLoading(true);

      try {
        const { modelOverride } = useOrchestratorStore.getState();
        const resp = await apiFetch<OrchestratorChatResponse>("/orchestrator/chat", {
          method: "POST",
          body: JSON.stringify({ session_id: sessionId, message, model_override: modelOverride || undefined }),
        });
        setSessionId(resp.session_id);
        appendMessage({ role: "assistant", content: resp.message.content });
        setModelUsed(resp.model_used, resp.used_fallback);
        // Refresh session list
        await refreshSessions();
      } finally {
        setLoading(false);
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    []
  );

  // ── Send message via WebSocket (streaming path) ──────────────────────────────
  const sendMessageStreaming = useCallback((message: string) => {
    const { sessionId, appendMessage, setLoading } = useOrchestratorStore.getState();
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      // Fallback to REST if WS not available
      sendMessage(message);
      return;
    }
    const { modelOverride } = useOrchestratorStore.getState();
    appendMessage({ role: "user", content: message });
    setLoading(true);
    wsRef.current.send(
      JSON.stringify({ session_id: sessionId, message, model_override: modelOverride || null })
    );
  }, [sendMessage]);

  // ── Session management ──────────────────────────────────────────────────────
  const refreshSessions = useCallback(async () => {
    try {
      const sessions = await apiFetch<OrchestratorSessionSummary[]>("/orchestrator/sessions");
      useOrchestratorStore.getState().setSessions(sessions);
    } catch {
      // ignore
    }
  }, []);

  const newSession = useCallback(() => {
    const { setSessionId, setMessages } = useOrchestratorStore.getState();
    setSessionId(null);
    setMessages([]);
  }, []);

  const switchSession = useCallback(async (sessionId: string) => {
    const { setSessionId, setMessages } = useOrchestratorStore.getState();
    try {
      const detail = await apiFetch<{ messages: Array<{ role: string; content: string }> }>(
        `/orchestrator/sessions/${sessionId}`
      );
      setSessionId(sessionId);
      setMessages(
        detail.messages
          .filter((m) => m.role === "user" || m.role === "assistant")
          .map((m) => ({ role: m.role as "user" | "assistant", content: m.content }))
      );
    } catch {
      // ignore
    }
  }, []);

  const deleteSession = useCallback(async (sessionId: string) => {
    try {
      await apiFetch(`/orchestrator/sessions/${sessionId}`, { method: "DELETE" });
      const { sessionId: current, setSessionId, setMessages } = useOrchestratorStore.getState();
      if (current === sessionId) {
        setSessionId(null);
        setMessages([]);
      }
      await refreshSessions();
    } catch {
      // ignore
    }
  }, [refreshSessions]);

  return {
    ...store,
    sendMessage,
    sendMessageStreaming,
    refreshSessions,
    newSession,
    switchSession,
    deleteSession,
  };
}
