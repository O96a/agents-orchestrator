"use client";

/**
 * app/agents/page.tsx — Agent management: table with status badges + action controls.
 * Task 2.14
 */

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/hooks/useAuth";
import { apiFetch } from "@/lib/api";
import type { AgentResponse, AgentStatus } from "@/lib/types";

const STATUS_COLORS: Record<AgentStatus, string> = {
  running: "bg-green-900 text-green-300",
  stopped: "bg-gray-700 text-gray-400",
  paused: "bg-yellow-900 text-yellow-300",
  error: "bg-red-900 text-red-300",
  pending: "bg-blue-900 text-blue-300",
};

function StatusBadge({ status }: { status: AgentStatus }) {
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full font-medium uppercase ${STATUS_COLORS[status]}`}>
      {status}
    </span>
  );
}

function truncate(s: string, n: number) {
  return s.length > n ? s.slice(0, n) + "…" : s;
}

function AgentRow({
  agent,
  onAction,
}: {
  agent: AgentResponse;
  onAction: (action: string, agent: AgentResponse) => void;
}) {
  const createdAt = new Date(agent.created_at).toLocaleString();

  return (
    <tr className="border-b border-gray-800 hover:bg-gray-800/40 transition-colors">
      <td className="py-3 px-4">
        <p className="text-white font-medium text-sm">{agent.name}</p>
        <p className="text-xs text-gray-500 font-mono">{truncate(agent.id, 12)}</p>
      </td>
      <td className="py-3 px-4 text-sm text-gray-300">{agent.template_name}</td>
      <td className="py-3 px-4">
        <StatusBadge status={agent.status} />
      </td>
      <td className="py-3 px-4 text-sm text-gray-400">{agent.mode}</td>
      <td className="py-3 px-4 text-sm text-gray-400">{createdAt}</td>
      <td className="py-3 px-4">
        <div className="flex gap-1 flex-wrap">
          {agent.status === "running" && (
            <>
              <ActionBtn label="Pause" onClick={() => onAction("pause", agent)} color="yellow" />
              <ActionBtn label="Stop" onClick={() => onAction("stop", agent)} color="red" />
            </>
          )}
          {agent.status === "paused" && (
            <ActionBtn label="Resume" onClick={() => onAction("resume", agent)} color="green" />
          )}
          {agent.status === "stopped" && (
            <ActionBtn label="Delete" onClick={() => onAction("delete", agent)} color="red" />
          )}
          {agent.status === "error" && (
            <ActionBtn label="Delete" onClick={() => onAction("delete", agent)} color="red" />
          )}
          <ActionBtn label="History" onClick={() => onAction("history", agent)} color="gray" />
        </div>
      </td>
    </tr>
  );
}

function ActionBtn({
  label,
  onClick,
  color,
}: {
  label: string;
  onClick: () => void;
  color: "green" | "yellow" | "red" | "gray" | "blue";
}) {
  const colorMap = {
    green: "bg-green-900 hover:bg-green-800 text-green-300",
    yellow: "bg-yellow-900 hover:bg-yellow-800 text-yellow-300",
    red: "bg-red-900 hover:bg-red-800 text-red-300",
    gray: "bg-gray-800 hover:bg-gray-700 text-gray-400",
    blue: "bg-blue-900 hover:bg-blue-800 text-blue-300",
  };
  return (
    <button
      onClick={onClick}
      className={`text-xs px-2 py-0.5 rounded font-medium transition-colors ${colorMap[color]}`}
    >
      {label}
    </button>
  );
}

function HistoryModal({
  agent,
  onClose,
}: {
  agent: AgentResponse;
  onClose: () => void;
}) {
  const [history, setHistory] = useState<
    Array<{
      id: string;
      version: number;
      template_name: string;
      template_version: string;
      change_reason: string | null;
      created_at: string;
    }>
  >([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch<typeof history>(`/agents/${agent.id}/history`)
      .then(setHistory)
      .finally(() => setLoading(false));
  }, [agent.id]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70">
      <div className="bg-gray-900 border border-gray-700 rounded-xl w-full max-w-lg mx-4 p-6 max-h-[80vh] overflow-y-auto">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-bold text-white">Version history — {agent.name}</h2>
          <button onClick={onClose} className="text-gray-500 hover:text-white text-xl">✕</button>
        </div>
        {loading ? (
          <p className="text-gray-400 text-sm">Loading…</p>
        ) : history.length === 0 ? (
          <p className="text-gray-500 text-sm">No version history recorded yet.</p>
        ) : (
          <div className="space-y-3">
            {history.map((v) => (
              <div key={v.id} className="bg-gray-800 rounded-lg p-3 text-sm">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-white font-medium">Version {v.version}</span>
                  <span className="text-xs text-gray-500">
                    {new Date(v.created_at).toLocaleString()}
                  </span>
                </div>
                <p className="text-gray-400">
                  Template: {v.template_name} v{v.template_version}
                </p>
                {v.change_reason && (
                  <p className="text-gray-500 text-xs mt-1 italic">{v.change_reason}</p>
                )}
              </div>
            ))}
          </div>
        )}
        <button
          onClick={onClose}
          className="mt-4 w-full px-4 py-2 bg-gray-700 hover:bg-gray-600 text-white rounded-lg text-sm"
        >
          Close
        </button>
      </div>
    </div>
  );
}

export default function AgentsPage() {
  const { user, loading } = useAuth();
  const router = useRouter();

  const [agents, setAgents] = useState<AgentResponse[]>([]);
  const [fetching, setFetching] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [historyAgent, setHistoryAgent] = useState<AgentResponse | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (!loading && !user) router.push("/login");
  }, [loading, user, router]);

  const fetchAgents = useCallback(async () => {
    if (!user) return;
    setFetching(true);
    try {
      const data = await apiFetch<AgentResponse[]>("/agents");
      setAgents(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load agents");
    } finally {
      setFetching(false);
    }
  }, [user]);

  useEffect(() => {
    fetchAgents();
  }, [fetchAgents]);

  const handleAction = async (action: string, agent: AgentResponse) => {
    setActionError(null);
    if (action === "history") {
      setHistoryAgent(agent);
      return;
    }
    try {
      if (action === "delete") {
        await apiFetch(`/agents/${agent.id}`, { method: "DELETE" });
      } else {
        await apiFetch(`/agents/${agent.id}/${action}`, { method: "POST" });
      }
      await fetchAgents();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : `Action '${action}' failed`);
    }
  };

  const runningCount = agents.filter((a) => a.status === "running").length;
  const pausedCount = agents.filter((a) => a.status === "paused").length;
  const errorCount = agents.filter((a) => a.status === "error").length;

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-950">
        <p className="text-gray-400">Loading…</p>
      </div>
    );
  }

  if (!user) return null;

  return (
    <main className="min-h-screen bg-gray-950 p-8">
      <div className="max-w-7xl mx-auto">
        <header className="mb-6 flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-white">Agent Management</h1>
            <p className="text-sm text-gray-400 mt-1">
              {agents.length} total · {runningCount} running · {pausedCount} paused
              {errorCount > 0 && ` · ${errorCount} error`}
            </p>
          </div>
          <div className="flex gap-3">
            <button
              onClick={fetchAgents}
              className="text-sm px-3 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-300 rounded-lg transition-colors"
            >
              Refresh
            </button>
            <a
              href="/templates"
              className="text-sm px-3 py-1.5 bg-blue-600 hover:bg-blue-500 text-white rounded-lg transition-colors"
            >
              + Spawn Agent
            </a>
            <a href="/" className="text-sm text-gray-400 hover:text-white self-center">
              ← Dashboard
            </a>
          </div>
        </header>

        {actionError && (
          <div className="mb-4 px-4 py-3 bg-red-950 border border-red-800 text-red-300 rounded-lg text-sm">
            {actionError}
          </div>
        )}

        {error && (
          <div className="mb-4 px-4 py-3 bg-red-950 border border-red-800 text-red-300 rounded-lg text-sm">
            {error}
          </div>
        )}

        {fetching ? (
          <div className="text-center py-16 text-gray-500">Loading agents…</div>
        ) : agents.length === 0 ? (
          <div className="text-center py-16 border border-dashed border-gray-700 rounded-xl">
            <p className="text-gray-500 mb-4">No agents yet.</p>
            <a
              href="/templates"
              className="text-sm px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-lg transition-colors"
            >
              Browse templates and spawn your first agent
            </a>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-gray-800">
            <table className="w-full text-left">
              <thead>
                <tr className="bg-gray-900 border-b border-gray-800">
                  <th className="py-3 px-4 text-xs text-gray-500 uppercase font-medium">Name</th>
                  <th className="py-3 px-4 text-xs text-gray-500 uppercase font-medium">Template</th>
                  <th className="py-3 px-4 text-xs text-gray-500 uppercase font-medium">Status</th>
                  <th className="py-3 px-4 text-xs text-gray-500 uppercase font-medium">Mode</th>
                  <th className="py-3 px-4 text-xs text-gray-500 uppercase font-medium">Created</th>
                  <th className="py-3 px-4 text-xs text-gray-500 uppercase font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {agents.map((agent) => (
                  <AgentRow key={agent.id} agent={agent} onAction={handleAction} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {historyAgent && (
        <HistoryModal agent={historyAgent} onClose={() => setHistoryAgent(null)} />
      )}
    </main>
  );
}
