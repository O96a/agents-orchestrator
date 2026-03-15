"use client";

/**
 * app/agents/[id]/page.tsx — Agent detail page.
 * Header + live terminal + chat interface + resource timeline + container info +
 * memory viewer + task history + version history.
 * Phase 5, Tasks 5.5 – 5.9
 */

import { useEffect, useState, useRef, useCallback } from "react";
import { useParams } from "next/navigation";
import dynamic from "next/dynamic";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from "recharts";
import { toast } from "sonner";
import {
  Terminal,
  MessageSquare,
  Activity,
  FileText,
  History,
  Container,
  Send,
  Save,
  RefreshCw,
  ChevronLeft,
} from "lucide-react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import type { AgentResponse, AgentVersionResponse } from "@/lib/types";

// Lazy-load Monaco editor to avoid SSR issues
const MonacoEditor = dynamic(() => import("@monaco-editor/react"), { ssr: false });

// ── Types ──────────────────────────────────────────────────────────────────────

type RangeOption = "5min" | "1h" | "6h" | "24h";

interface MetricPoint {
  time: string;
  cpu: number;
  ram: number;
}

interface ChatMsg {
  role: "user" | "assistant";
  content: string;
  timestamp: string;
}

// ── Status badge ───────────────────────────────────────────────────────────────

const STATUS_COLORS: Record<string, string> = {
  running: "bg-green-900 text-green-300",
  stopped: "bg-gray-700 text-gray-400",
  paused: "bg-yellow-900 text-yellow-300",
  error: "bg-red-900 text-red-300",
  pending: "bg-blue-900 text-blue-300",
};

function StatusBadge({ status }: { status: string }) {
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full font-medium uppercase ${STATUS_COLORS[status] ?? "bg-gray-700 text-gray-400"}`}>
      {status}
    </span>
  );
}

// ── AgentTerminal component (Task 5.6) ─────────────────────────────────────────

function AgentTerminal({ agentId, status }: { agentId: string; status: string }) {
  const [lines, setLines] = useState<string[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const evtRef = useRef<EventSource | null>(null);

  const startStream = useCallback(() => {
    if (status !== "running") {
      setError("Agent is not running — no log stream available.");
      return;
    }
    setLines([]);
    setError(null);
    setStreaming(true);

    const token = typeof window !== "undefined" ? localStorage.getItem("access_token") : null;
    const base = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
    const src = new EventSource(`${base}/agents/${agentId}/logs?token=${token ?? ""}`);
    evtRef.current = src;

    src.onmessage = (evt) => {
      try {
        const data = JSON.parse(evt.data) as { line: string; done?: boolean };
        if (data.done) {
          setStreaming(false);
          src.close();
          return;
        }
        setLines((prev) => [...prev.slice(-500), data.line]);
      } catch { /* ignore parse errors */ }
    };

    src.onerror = () => {
      setStreaming(false);
      setError("Log stream disconnected.");
      src.close();
    };
  }, [agentId, status]);

  useEffect(() => {
    startStream();
    return () => { evtRef.current?.close(); };
  }, [startStream]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [lines]);

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between mb-2">
        <span className="flex items-center gap-1.5 text-xs text-gray-400">
          <Terminal size={12} />
          Live Logs
          {streaming && <span className="w-1.5 h-1.5 rounded-full bg-green-500 animate-pulse" />}
        </span>
        <button onClick={startStream} className="text-xs text-gray-500 hover:text-white px-2 py-0.5 rounded hover:bg-gray-700 transition-colors flex items-center gap-1">
          <RefreshCw size={10} /> Restart stream
        </button>
      </div>
      {error && <p className="text-xs text-red-400 mb-2">{error}</p>}
      <div className="flex-1 bg-black rounded-lg p-3 font-mono text-xs text-green-300 overflow-y-auto min-h-0">
        {lines.length === 0 ? (
          <span className="text-gray-600">{streaming ? "Waiting for logs…" : "No logs."}</span>
        ) : (
          lines.map((line, i) => (
            <div key={i} className="leading-5 whitespace-pre-wrap break-all">{line}</div>
          ))
        )}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}

// ── AgentChat component (Task 5.7) ─────────────────────────────────────────────

function AgentChat({ agentId }: { agentId: string }) {
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  const loadHistory = useCallback(async () => {
    try {
      const history = await apiFetch<ChatMsg[]>(`/agents/${agentId}/chat`);
      setMessages(history);
    } catch { /* ignore */ }
  }, [agentId]);

  useEffect(() => { loadHistory(); }, [loadHistory]);
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);

  const send = async () => {
    if (!input.trim() || sending) return;
    const msg = input.trim();
    setInput("");
    setSending(true);
    // Optimistic update
    setMessages((prev) => [...prev, { role: "user", content: msg, timestamp: new Date().toISOString() }]);
    try {
      const res = await apiFetch<{ response: string; timestamp: string }>(`/agents/${agentId}/chat`, {
        method: "POST",
        body: JSON.stringify({ message: msg }),
      });
      setMessages((prev) => [...prev, { role: "assistant", content: res.response, timestamp: res.timestamp }]);
    } catch (err) {
      toast.error("Chat failed", { description: err instanceof Error ? err.message : String(err) });
    } finally {
      setSending(false);
    }
  };

  const renderMarkdown = (text: string) =>
    text
      .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
      .replace(/`(.*?)`/g, '<code class="bg-gray-700 px-1 rounded text-xs">$1</code>')
      .replace(/^- (.+)$/gm, "• $1");

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between mb-2">
        <span className="flex items-center gap-1.5 text-xs text-gray-400">
          <MessageSquare size={12} />
          Chat
        </span>
        <button onClick={loadHistory} className="text-xs text-gray-500 hover:text-white px-2 py-0.5 rounded hover:bg-gray-700 transition-colors">
          <RefreshCw size={10} />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto space-y-2 min-h-0 pr-1">
        {messages.length === 0 && (
          <p className="text-xs text-gray-600 text-center pt-8">No messages yet. Send a message to the agent.</p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
            <div
              className={`max-w-[80%] px-3 py-2 rounded-xl text-sm ${
                m.role === "user"
                  ? "bg-blue-600 text-white rounded-br-sm"
                  : "bg-gray-800 text-gray-200 rounded-bl-sm"
              }`}
            >
              <div
                dangerouslySetInnerHTML={{ __html: renderMarkdown(m.content) }}
                className="whitespace-pre-wrap"
              />
              <p className="text-xs opacity-50 mt-1 text-right">
                {new Date(m.timestamp).toLocaleTimeString()}
              </p>
            </div>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      <div className="flex gap-2 mt-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
          placeholder="Send a message…"
          disabled={sending}
          className="flex-1 bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-blue-500 disabled:opacity-50"
        />
        <button
          onClick={send}
          disabled={sending || !input.trim()}
          className="px-3 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-lg disabled:opacity-50 transition-colors"
        >
          <Send size={14} />
        </button>
      </div>
    </div>
  );
}

// ── Resource timeline (Task 5.8) ───────────────────────────────────────────────

function ResourceTimeline({ agentId }: { agentId: string }) {
  const [data, setData] = useState<MetricPoint[]>([]);
  const [range, setRange] = useState<RangeOption>("5min");

  const loadMetrics = useCallback(async () => {
    const limitMap: Record<RangeOption, number> = { "5min": 60, "1h": 720, "6h": 4320, "24h": 17280 };
    try {
      const history = await apiFetch<Array<{ bucket_time: string; cpu_avg_pct: number; ram_used_gb: number }>>(
        `/metrics/history?limit=${limitMap[range]}`
      );
      setData(
        history.map((h) => ({
          time: new Date(h.bucket_time).toLocaleTimeString(),
          cpu: parseFloat(h.cpu_avg_pct.toFixed(1)),
          ram: parseFloat((h.ram_used_gb * 1024).toFixed(0)),
        }))
      );
    } catch { /* ignore */ }
  }, [range]);

  useEffect(() => { loadMetrics(); }, [loadMetrics]);

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 text-xs text-gray-400">
          <Activity size={12} />
          Resource Timeline
        </span>
        <div className="flex gap-1">
          {(["5min", "1h", "6h", "24h"] as RangeOption[]).map((r) => (
            <button
              key={r}
              onClick={() => setRange(r)}
              className={`text-xs px-2 py-0.5 rounded transition-colors ${
                range === r ? "bg-blue-600 text-white" : "text-gray-400 hover:text-white hover:bg-gray-700"
              }`}
            >
              {r}
            </button>
          ))}
        </div>
      </div>

      <div className="h-48">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 4, right: 8, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
            <XAxis dataKey="time" tick={{ fill: "#6b7280", fontSize: 10 }} tickLine={false} interval="preserveStartEnd" />
            <YAxis tick={{ fill: "#6b7280", fontSize: 10 }} tickLine={false} />
            <Tooltip
              contentStyle={{ backgroundColor: "#111827", border: "1px solid #374151", borderRadius: "8px", fontSize: "12px" }}
              labelStyle={{ color: "#9ca3af" }}
            />
            <Legend wrapperStyle={{ fontSize: "11px", color: "#9ca3af" }} />
            <Line type="monotone" dataKey="cpu" name="CPU %" stroke="#3b82f6" dot={false} strokeWidth={1.5} />
            <Line type="monotone" dataKey="ram" name="RAM MB" stroke="#a855f7" dot={false} strokeWidth={1.5} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      {data.length === 0 && (
        <p className="text-xs text-gray-600 text-center">No metric history available.</p>
      )}
    </div>
  );
}

// ── Memory viewer (Task 5.9) ───────────────────────────────────────────────────

function MemoryViewer({ agentId }: { agentId: string }) {
  const [content, setContent] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);

  const loadMemory = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiFetch<{ content: string }>(`/agents/${agentId}/memory`);
      setContent(res.content);
    } catch { setContent("# Memory\n\nFailed to load."); } finally {
      setLoading(false);
    }
  }, [agentId]);

  useEffect(() => { loadMemory(); }, [loadMemory]);

  const save = async () => {
    if (content === null) return;
    setSaving(true);
    try {
      await apiFetch(`/agents/${agentId}/memory`, {
        method: "PUT",
        body: JSON.stringify({ content }),
      });
      toast.success("Memory saved");
    } catch (err) {
      toast.error("Save failed", { description: err instanceof Error ? err.message : String(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col h-full space-y-2">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 text-xs text-gray-400">
          <FileText size={12} />
          MEMORY.md
        </span>
        <button
          onClick={save}
          disabled={saving || loading || content === null}
          className="flex items-center gap-1.5 text-xs px-3 py-1 bg-blue-600 hover:bg-blue-500 text-white rounded-lg disabled:opacity-50 transition-colors"
        >
          <Save size={12} />
          {saving ? "Saving…" : "Save"}
        </button>
      </div>
      {loading ? (
        <div className="flex-1 bg-gray-900 rounded-lg animate-pulse" />
      ) : (
        <div className="flex-1 min-h-0 border border-gray-800 rounded-lg overflow-hidden">
          <MonacoEditor
            height="100%"
            language="markdown"
            theme="vs-dark"
            value={content ?? ""}
            onChange={(v) => setContent(v ?? "")}
            options={{
              minimap: { enabled: false },
              fontSize: 13,
              lineNumbers: "on",
              wordWrap: "on",
              scrollBeyondLastLine: false,
              renderWhitespace: "none",
            }}
          />
        </div>
      )}
    </div>
  );
}

// ── Version history panel ──────────────────────────────────────────────────────

function VersionHistory({ agentId }: { agentId: string }) {
  const [history, setHistory] = useState<AgentVersionResponse[]>([]);

  useEffect(() => {
    apiFetch<AgentVersionResponse[]>(`/agents/${agentId}/history`).then(setHistory).catch(() => {});
  }, [agentId]);

  return (
    <div className="space-y-2">
      <span className="flex items-center gap-1.5 text-xs text-gray-400">
        <History size={12} />
        Version History
      </span>
      {history.length === 0 ? (
        <p className="text-xs text-gray-600">No version history recorded.</p>
      ) : (
        <div className="space-y-2">
          {history.map((v) => (
            <div key={v.id} className="bg-gray-800 rounded-lg p-3 text-xs">
              <div className="flex justify-between mb-1">
                <span className="text-white font-medium">v{v.version}</span>
                <span className="text-gray-500">{new Date(v.created_at).toLocaleString()}</span>
              </div>
              <p className="text-gray-400">{v.template_name} v{v.template_version}</p>
              {v.change_reason && <p className="text-gray-500 italic mt-1">{v.change_reason}</p>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ── Main page ──────────────────────────────────────────────────────────────────

type Tab = "terminal" | "chat" | "metrics" | "memory" | "history";

const TABS: { key: Tab; label: string; icon: React.ElementType }[] = [
  { key: "terminal", label: "Terminal", icon: Terminal },
  { key: "chat", label: "Chat", icon: MessageSquare },
  { key: "metrics", label: "Metrics", icon: Activity },
  { key: "memory", label: "Memory", icon: FileText },
  { key: "history", label: "History", icon: History },
];

export default function AgentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [agent, setAgent] = useState<AgentResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<Tab>("terminal");

  const loadAgent = useCallback(async () => {
    try {
      const a = await apiFetch<AgentResponse>(`/agents/${id}`);
      setAgent(a);
    } catch (err) {
      toast.error("Failed to load agent", { description: err instanceof Error ? err.message : String(err) });
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => { loadAgent(); }, [loadAgent]);

  const handleAction = async (action: string) => {
    try {
      const updated = await apiFetch<AgentResponse>(`/agents/${id}/${action}`, { method: "POST" });
      setAgent(updated);
      toast.success(`Agent ${action} successful`);
    } catch (err) {
      toast.error("Action failed", { description: err instanceof Error ? err.message : String(err) });
    }
  };

  return (
    <AppShell>
      <div className="flex flex-col h-full p-6 gap-4">
        {/* Header */}
        <div className="flex items-center gap-4">
          <Link href="/agents" className="text-gray-500 hover:text-white transition-colors">
            <ChevronLeft size={18} />
          </Link>
          {loading ? (
            <div className="h-7 w-48 bg-gray-800 rounded animate-pulse" />
          ) : agent ? (
            <>
              <div className="flex-1">
                <div className="flex items-center gap-3">
                  <h1 className="text-xl font-bold text-white">{agent.name}</h1>
                  <StatusBadge status={agent.status} />
                  <span className="text-xs text-gray-500">{agent.template_name} v{agent.template_version}</span>
                </div>
                <div className="flex items-center gap-4 text-xs text-gray-500 mt-1">
                  <span className="flex items-center gap-1"><Container size={10} /> {agent.container_id ? agent.container_id.slice(0, 12) : "no container"}</span>
                  <span>Mode: {agent.mode}</span>
                  <span>Tasks: {agent.task_count}</span>
                  <span>Version: {agent.version}</span>
                  {agent.last_heartbeat && <span>Heartbeat: {new Date(agent.last_heartbeat).toLocaleTimeString()}</span>}
                </div>
              </div>
              <div className="flex gap-2">
                {agent.status === "running" && (
                  <>
                    <button onClick={() => handleAction("pause")} className="text-sm px-3 py-1.5 bg-yellow-900 hover:bg-yellow-800 text-yellow-300 rounded-lg transition-colors">Pause</button>
                    <button onClick={() => handleAction("stop")} className="text-sm px-3 py-1.5 bg-red-900 hover:bg-red-800 text-red-300 rounded-lg transition-colors">Stop</button>
                  </>
                )}
                {agent.status === "paused" && (
                  <button onClick={() => handleAction("resume")} className="text-sm px-3 py-1.5 bg-green-900 hover:bg-green-800 text-green-300 rounded-lg transition-colors">Resume</button>
                )}
                <button onClick={loadAgent} className="text-sm px-2 py-1.5 text-gray-500 hover:text-white hover:bg-gray-800 rounded-lg transition-colors">
                  <RefreshCw size={14} />
                </button>
              </div>
            </>
          ) : (
            <p className="text-gray-400">Agent not found</p>
          )}
        </div>

        {/* Tabs */}
        <div className="flex gap-1 border-b border-gray-800 pb-0">
          {TABS.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              onClick={() => setActiveTab(key)}
              className={`flex items-center gap-1.5 text-sm px-4 py-2 border-b-2 transition-colors ${
                activeTab === key
                  ? "border-blue-500 text-blue-400"
                  : "border-transparent text-gray-500 hover:text-white"
              }`}
            >
              <Icon size={14} />
              {label}
            </button>
          ))}
        </div>

        {/* Tab content */}
        <div className="flex-1 min-h-0 overflow-hidden">
          {loading ? (
            <div className="h-full bg-gray-900 rounded-xl animate-pulse" />
          ) : agent ? (
            <div className="h-full bg-gray-900 rounded-xl border border-gray-800 p-4">
              {activeTab === "terminal" && <AgentTerminal agentId={agent.id} status={agent.status} />}
              {activeTab === "chat" && <AgentChat agentId={agent.id} />}
              {activeTab === "metrics" && <ResourceTimeline agentId={agent.id} />}
              {activeTab === "memory" && <MemoryViewer agentId={agent.id} />}
              {activeTab === "history" && <VersionHistory agentId={agent.id} />}
            </div>
          ) : null}
        </div>
      </div>
    </AppShell>
  );
}
