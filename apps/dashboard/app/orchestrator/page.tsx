"use client";

/**
 * app/orchestrator/page.tsx — Orchestrator AI chat panel.
 *
 * Features:
 *  - Full-height chat with markdown-style rendering
 *  - Session sidebar (create, switch, delete)
 *  - Typing indicator while streaming
 *  - "New Session" button
 *  - Model badge (shows fallback warning when triggered)
 *
 * Phase 4, Tasks 4.12, 4.13, 4.14
 */

import { useEffect, useRef, useState, FormEvent } from "react";
import { useOrchestrator } from "@/hooks/useOrchestrator";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import type { OrchestratorMessage } from "@/hooks/useOrchestrator";
import type { OrchestratorSessionSummary } from "@/lib/types";

// ── Simple markdown renderer (bold, code, bullets) ───────────────────────────

function renderMarkdown(text: string): string {
  return text
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code class=\"bg-gray-800 px-1 rounded text-green-300 font-mono text-xs\">$1</code>")
    .replace(/^- (.+)$/gm, "<li class=\"ml-4 list-disc\">$1</li>")
    .replace(/\n/g, "<br>");
}

// ── Typing indicator ──────────────────────────────────────────────────────────

function TypingIndicator() {
  return (
    <div className="flex items-center gap-1 px-3 py-2">
      <span className="text-xs text-gray-500">Orchestrator is thinking</span>
      <span className="flex gap-0.5">
        {[0, 1, 2].map((i) => (
          <span
            key={i}
            className="w-1 h-1 rounded-full bg-gray-500 animate-bounce"
            style={{ animationDelay: `${i * 150}ms` }}
          />
        ))}
      </span>
    </div>
  );
}

// ── Message bubble ────────────────────────────────────────────────────────────

function MessageBubble({ msg }: { msg: OrchestratorMessage }) {
  const isUser = msg.role === "user";
  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"} mb-3`}>
      <div
        className={`max-w-[80%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
          isUser
            ? "bg-blue-600 text-white rounded-br-sm"
            : "bg-gray-800 text-gray-100 rounded-bl-sm"
        } ${msg.streaming ? "border border-blue-500/40" : ""}`}
      >
        {isUser ? (
          <span>{msg.content}</span>
        ) : (
          <span
            dangerouslySetInnerHTML={{ __html: renderMarkdown(msg.content) }}
          />
        )}
        {msg.streaming && (
          <span className="inline-block w-0.5 h-3.5 bg-blue-400 animate-pulse ml-0.5 align-text-bottom" />
        )}
      </div>
    </div>
  );
}

// ── Session list item ─────────────────────────────────────────────────────────

function SessionItem({
  session,
  active,
  onSelect,
  onDelete,
}: {
  session: OrchestratorSessionSummary;
  active: boolean;
  onSelect: () => void;
  onDelete: () => void;
}) {
  const date = new Date(session.updated_at).toLocaleDateString();
  return (
    <div
      className={`group flex items-center gap-2 px-3 py-2 rounded-lg cursor-pointer transition-colors ${
        active ? "bg-blue-700/30 border border-blue-600/40" : "hover:bg-gray-800"
      }`}
      onClick={onSelect}
    >
      <div className="flex-1 min-w-0">
        <p className="text-xs text-gray-200 truncate">{session.title ?? "Untitled session"}</p>
        <p className="text-[10px] text-gray-500">{date} · {session.message_count} msgs</p>
      </div>
      <button
        className="opacity-0 group-hover:opacity-100 text-gray-500 hover:text-red-400 transition-opacity text-xs"
        onClick={(e) => { e.stopPropagation(); onDelete(); }}
        title="Delete session"
      >
        ✕
      </button>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function OrchestratorPage() {
  const {
    messages,
    sessions,
    loading,
    wsConnected,
    modelUsed,
    usedFallback,
    sessionId,
    modelOverride,
    setModelOverride,
    sendMessageStreaming,
    refreshSessions,
    newSession,
    switchSession,
    deleteSession,
  } = useOrchestrator();

  const [input, setInput] = useState("");
  const [availableModels, setAvailableModels] = useState<string[]>([]);

  // Fetch available models on mount
  useEffect(() => {
    apiFetch<string[]>("/agents/models/available")
      .then(setAvailableModels)
      .catch(() => {});
  }, []);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Load sessions on mount
  useEffect(() => {
    refreshSessions();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Auto-scroll to bottom
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const msg = input.trim();
    if (!msg || loading) return;
    setInput("");
    sendMessageStreaming(msg);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e as unknown as FormEvent);
    }
  };

  return (
    <AppShell>
    <div className="flex h-full bg-gray-950 text-gray-100 overflow-hidden">
      {/* ── Sidebar ── */}
      <aside className="w-60 shrink-0 border-r border-gray-800 flex flex-col bg-gray-900">
        {/* Header */}
        <div className="px-4 py-4 border-b border-gray-800">
          <h1 className="text-sm font-semibold text-white">Orchestrator</h1>
          <p className="text-[10px] text-gray-500 mt-0.5">AI command center</p>
        </div>

        {/* New session button */}
        <div className="px-3 pt-3">
          <button
            onClick={() => { newSession(); inputRef.current?.focus(); }}
            className="w-full text-xs bg-blue-600 hover:bg-blue-700 text-white rounded-lg px-3 py-2 transition-colors"
          >
            + New Session
          </button>
        </div>

        {/* WS indicator */}
        <div className="px-4 pt-3 flex items-center gap-1.5">
          <span
            className={`w-1.5 h-1.5 rounded-full ${wsConnected ? "bg-green-500 animate-pulse" : "bg-gray-600"}`}
          />
          <span className="text-[10px] text-gray-500">
            {wsConnected ? "Streaming ready" : "REST mode"}
          </span>
        </div>

        {/* Session list */}
        <div className="flex-1 overflow-y-auto px-2 py-2 space-y-1">
          {sessions.length === 0 ? (
            <p className="text-[10px] text-gray-600 px-2 pt-2">No sessions yet</p>
          ) : (
            sessions.map((s) => (
              <SessionItem
                key={s.id}
                session={s}
                active={s.id === sessionId}
                onSelect={() => switchSession(s.id)}
                onDelete={() => deleteSession(s.id)}
              />
            ))
          )}
        </div>

        {/* Back link removed — sidebar handles navigation */}
      </aside>

      {/* ── Chat area ── */}
      <main className="flex-1 flex flex-col min-w-0">
        {/* Top bar */}
        <div className="h-12 border-b border-gray-800 flex items-center justify-between px-6 shrink-0">
          <div className="flex items-center gap-2">
            <span className="text-sm font-medium text-gray-300">
              {sessionId ? "Conversation" : "New Conversation"}
            </span>
            {modelUsed && (
              <span
                className={`text-[10px] px-2 py-0.5 rounded-full font-mono ${
                  usedFallback
                    ? "bg-yellow-900 text-yellow-300"
                    : "bg-gray-800 text-gray-400"
                }`}
              >
                {usedFallback ? `⚠ fallback: ${modelUsed}` : modelUsed}
              </span>
            )}
          </div>
          {/* Model selector */}
          <div className="flex items-center gap-2">
            <label className="text-[10px] text-gray-500">Model:</label>
            <select
              value={modelOverride ?? ""}
              onChange={(e) => setModelOverride(e.target.value || null)}
              className="text-xs bg-gray-900 border border-gray-700 rounded-lg px-2 py-1 text-gray-300 focus:outline-none focus:border-blue-500 transition-colors"
            >
              <option value="">Server default</option>
              {availableModels.map((m) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
          </div>
          {sessionId && (
            <button
              onClick={newSession}
              className="text-xs text-gray-500 hover:text-gray-300 transition-colors"
            >
              New Session
            </button>
          )}
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-6 py-4">
          {messages.length === 0 && (
            <div className="h-full flex flex-col items-center justify-center text-center">
              <div className="w-12 h-12 rounded-2xl bg-blue-600/20 border border-blue-600/30 flex items-center justify-center mb-4">
                <span className="text-2xl">🤖</span>
              </div>
              <h2 className="text-base font-semibold text-gray-300 mb-1">
                Agents Orchestrator Orchestrator
              </h2>
              <p className="text-sm text-gray-600 max-w-xs">
                Ask me to deploy agents, decompose tasks, or query system status.
              </p>
              <div className="mt-4 space-y-2">
                {[
                  "Deploy 2 researcher agents in collaborative mode",
                  "Decompose: Write a market analysis report on AI trends",
                  "What agents are currently running?",
                ].map((suggestion) => (
                  <button
                    key={suggestion}
                    onClick={() => { setInput(suggestion); inputRef.current?.focus(); }}
                    className="block w-full text-left text-xs bg-gray-900 hover:bg-gray-800 border border-gray-800 rounded-lg px-3 py-2 text-gray-400 transition-colors"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((msg, i) => (
            <MessageBubble key={i} msg={msg} />
          ))}

          {loading && messages[messages.length - 1]?.role !== "assistant" && (
            <TypingIndicator />
          )}

          <div ref={bottomRef} />
        </div>

        {/* Input */}
        <form
          onSubmit={handleSubmit}
          className="border-t border-gray-800 px-6 py-4 shrink-0"
        >
          <div className="flex items-end gap-3">
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Message the orchestrator… (Enter to send, Shift+Enter for newline)"
              rows={1}
              className="flex-1 resize-none bg-gray-900 border border-gray-700 focus:border-blue-500 rounded-xl px-4 py-2.5 text-sm text-gray-100 placeholder-gray-600 outline-none transition-colors min-h-[42px] max-h-36"
              style={{ height: "auto" }}
              onInput={(e) => {
                const el = e.currentTarget;
                el.style.height = "auto";
                el.style.height = `${Math.min(el.scrollHeight, 144)}px`;
              }}
              disabled={loading}
            />
            <button
              type="submit"
              disabled={!input.trim() || loading}
              className="shrink-0 bg-blue-600 hover:bg-blue-700 disabled:bg-gray-800 disabled:text-gray-600 text-white rounded-xl px-4 py-2.5 text-sm font-medium transition-colors"
            >
              {loading ? "…" : "Send"}
            </button>
          </div>
          <p className="text-[10px] text-gray-600 mt-1.5">
            Shift+Enter for newline · responses stream token-by-token
          </p>
        </form>
      </main>
    </div>
    </AppShell>
  );
}
