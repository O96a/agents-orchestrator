"use client";

/**
 * app/page.tsx — Dashboard Overview: server resource strip + capacity badge +
 * agent grid + quick actions + activity feed.
 * Phase 5, Tasks 5.1, 5.2, 5.3, 5.4 | Issue #9: Activity Feed
 */

import { useEffect, useRef, useState, useCallback } from "react";
import Link from "next/link";
import { toast } from "sonner";
import {
  Bot,
  Cpu,
  MemoryStick,
  Wifi,
  AlertTriangle,
  Square,
  PauseCircle,
  RefreshCw,
  Plus,
  ChevronRight,
  Activity,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useServerMetrics, useAgentMetrics, useMetricsConnected } from "@/hooks/useServerMetrics";
import { apiFetch } from "@/lib/api";
import type { AgentResponse, AgentStatus, AuditLogEntry, AuditLogPage, CapacityResponse } from "@/lib/types";

// ── Resource bar ───────────────────────────────────────────────────────────────

function ResourceBar({ label, pct, value, color }: { label: string; pct: number; value: string; color: string }) {
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-xs text-gray-400">
        <span>{label}</span>
        <span className="font-mono">{value}</span>
      </div>
      <div className="h-1.5 bg-gray-800 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-700 ${color}`}
          style={{ width: `${Math.min(pct, 100)}%` }}
        />
      </div>
    </div>
  );
}

// ── Server resource strip ──────────────────────────────────────────────────────

function ServerResourceStrip() {
  const server = useServerMetrics();
  const connected = useMetricsConnected();

  if (!server) {
    return (
      <div className="flex items-center gap-2 text-xs text-gray-500">
        <span className={`w-2 h-2 rounded-full ${connected ? "bg-yellow-500 animate-pulse" : "bg-gray-700"}`} />
        {connected ? "Waiting for first metrics frame…" : "Connecting to metrics stream…"}
      </div>
    );
  }

  const ramPct = server.memory.total_gb > 0 ? (server.memory.used_gb / server.memory.total_gb) * 100 : 0;
  const diskPct = server.disk.total_gb > 0 ? (server.disk.used_gb / server.disk.total_gb) * 100 : 0;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-gray-400 uppercase tracking-wider">Live Server Metrics</span>
        <span className="flex items-center gap-1.5 text-xs text-green-400">
          <span className="w-1.5 h-1.5 rounded-full bg-green-500 animate-pulse" />
          Live · {server.agents_running}/{server.agents_max} agents
        </span>
      </div>
      <div className="grid grid-cols-3 gap-4">
        <ResourceBar
          label="CPU"
          pct={server.cpu.total}
          value={`${server.cpu.total.toFixed(0)}%`}
          color={server.cpu.total > 80 ? "bg-red-500" : server.cpu.total > 60 ? "bg-yellow-500" : "bg-green-500"}
        />
        <ResourceBar
          label="RAM"
          pct={ramPct}
          value={`${server.memory.used_gb.toFixed(1)}/${server.memory.total_gb.toFixed(1)} GB`}
          color={ramPct > 85 ? "bg-red-500" : ramPct > 65 ? "bg-yellow-500" : "bg-blue-500"}
        />
        <ResourceBar
          label="Disk"
          pct={diskPct}
          value={`${server.disk.free_gb.toFixed(1)} GB free`}
          color={diskPct > 90 ? "bg-red-500" : diskPct > 70 ? "bg-yellow-500" : "bg-teal-500"}
        />
      </div>
      <div className="flex gap-6 text-xs text-gray-500 pt-1 border-t border-gray-800">
        <span className="flex items-center gap-1"><Wifi size={10} /> ↑ {server.network.sent_mbs.toFixed(2)} MB/s</span>
        <span className="flex items-center gap-1"><Wifi size={10} /> ↓ {server.network.recv_mbs.toFixed(2)} MB/s</span>
        <span>Swap {server.memory.swap_pct.toFixed(0)}%</span>
      </div>
    </div>
  );
}

// ── Capacity badge ─────────────────────────────────────────────────────────────

function CapacityBadge({ capacity }: { capacity: CapacityResponse | null }) {
  if (!capacity) return null;
  const allowed = capacity.running_agents < capacity.max_agents;
  const headroom_pct = capacity.max_agents > 0
    ? ((capacity.max_agents - capacity.running_agents) / capacity.max_agents) * 100
    : 0;
  const color = !allowed
    ? "text-red-400 border-red-800 bg-red-950"
    : headroom_pct < 20
    ? "text-yellow-400 border-yellow-800 bg-yellow-950"
    : "text-green-400 border-green-800 bg-green-950";
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full border font-medium ${color}`}>
      {!allowed ? "Spawn Blocked" : `${headroom_pct.toFixed(0)}% headroom`}
    </span>
  );
}

// ── AgentCard component (Task 5.2) ─────────────────────────────────────────────

const STATUS_COLORS: Record<AgentStatus, string> = {
  running: "bg-green-900 text-green-300",
  stopped: "bg-gray-700 text-gray-400",
  paused: "bg-yellow-900 text-yellow-300",
  error: "bg-red-900 text-red-300",
  pending: "bg-blue-900 text-blue-300",
};

function AgentCard({ agent, onAction }: { agent: AgentResponse; onAction: (action: string, id: string) => Promise<void> }) {
  const agentMetrics = useAgentMetrics();
  const metrics = agentMetrics.find((m) => m.id === agent.id);
  const cpuPct = metrics?.cpu_pct ?? 0;
  const ramMb = metrics?.mem_mb ?? 0;
  const isAlive = agent.last_heartbeat
    ? Date.now() - new Date(agent.last_heartbeat).getTime() < 60_000
    : agent.status !== "running";

  return (
    <div className="p-4 rounded-xl border border-gray-800 bg-gray-900 hover:border-gray-700 transition-colors space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Bot size={16} className="text-blue-400 shrink-0" />
          <span className="text-white font-medium text-sm truncate">{agent.name}</span>
        </div>
        <span className={`text-xs px-2 py-0.5 rounded-full font-medium uppercase ${STATUS_COLORS[agent.status as AgentStatus]}`}>
          {agent.status}
        </span>
      </div>

      <div className="flex items-center justify-between text-xs text-gray-500">
        <span>{agent.template_name}</span>
        <span
          className={`w-2 h-2 rounded-full ${agent.status === "running" && isAlive ? "bg-green-500 animate-pulse" : "bg-gray-600"}`}
          title={isAlive ? "Heartbeat OK" : "No heartbeat"}
        />
      </div>

      {agent.status === "running" && (
        <div className="space-y-1.5">
          <div className="flex items-center gap-2 text-xs">
            <Cpu size={10} className="text-gray-500 shrink-0" />
            <div className="flex-1 h-1 bg-gray-800 rounded-full overflow-hidden">
              <div className={`h-full rounded-full ${cpuPct > 80 ? "bg-red-500" : "bg-blue-500"}`} style={{ width: `${Math.min(cpuPct, 100)}%` }} />
            </div>
            <span className="text-gray-400 font-mono w-10 text-right">{cpuPct.toFixed(0)}%</span>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <MemoryStick size={10} className="text-gray-500 shrink-0" />
            <div className="flex-1 h-1 bg-gray-800 rounded-full overflow-hidden">
              <div className="h-full rounded-full bg-purple-500" style={{ width: `${Math.min((ramMb / 512) * 100, 100)}%` }} />
            </div>
            <span className="text-gray-400 font-mono w-10 text-right">{ramMb.toFixed(0)}M</span>
          </div>
        </div>
      )}

      <div className="flex items-center justify-between pt-1">
        <div className="flex gap-1">
          {agent.status === "running" && (
            <>
              <button onClick={() => onAction("pause", agent.id)} className="text-xs px-2 py-0.5 rounded bg-yellow-900 text-yellow-300 hover:bg-yellow-800">Pause</button>
              <button onClick={() => onAction("stop", agent.id)} className="text-xs px-2 py-0.5 rounded bg-red-900 text-red-300 hover:bg-red-800">Stop</button>
            </>
          )}
          {agent.status === "paused" && (
            <button onClick={() => onAction("resume", agent.id)} className="text-xs px-2 py-0.5 rounded bg-green-900 text-green-300 hover:bg-green-800">Resume</button>
          )}
        </div>
        <Link href={`/agents/${agent.id}`} className="text-xs text-blue-400 hover:text-blue-300 flex items-center gap-0.5">
          Detail <ChevronRight size={10} />
        </Link>
      </div>
    </div>
  );
}

// ── Activity Feed (Issue #9) ───────────────────────────────────────────────────

const ACTION_COLORS: Record<string, string> = {
  spawn:   "bg-green-900/60 text-green-300",
  stop:    "bg-gray-700 text-gray-400",
  pause:   "bg-yellow-900/60 text-yellow-300",
  resume:  "bg-blue-900/60 text-blue-300",
  delete:  "bg-red-900/60 text-red-300",
  create:  "bg-teal-900/60 text-teal-300",
  update:  "bg-purple-900/60 text-purple-300",
  login:   "bg-indigo-900/60 text-indigo-300",
  execute: "bg-orange-900/60 text-orange-300",
};

function ActivityFeed() {
  const [entries, setEntries] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch<AuditLogPage>("/audit/logs?limit=20")
      .then((p) => setEntries(p.items))
      .catch(() => setEntries([]))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="p-5 rounded-xl border border-gray-800 bg-gray-900">
      <div className="flex items-center gap-2 mb-4">
        <Activity size={14} className="text-gray-400" />
        <h2 className="text-sm font-medium text-gray-400 uppercase tracking-wider">Recent Activity</h2>
      </div>
      {loading ? (
        <div className="space-y-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="h-8 rounded bg-gray-800 animate-pulse" />
          ))}
        </div>
      ) : entries.length === 0 ? (
        <p className="text-gray-600 text-xs text-center py-4">No activity yet</p>
      ) : (
        <ul className="space-y-1.5 max-h-72 overflow-y-auto">
          {entries.map((e) => {
            const color = ACTION_COLORS[e.action] ?? "bg-gray-800 text-gray-400";
            const when = new Date(e.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
            return (
              <li key={e.id} className="flex items-center gap-2 text-xs">
                <span className={`px-1.5 py-0.5 rounded font-mono uppercase ${color}`}>{e.action}</span>
                {e.resource_type && (
                  <span className="text-gray-500">{e.resource_type}</span>
                )}
                <span className="ml-auto text-gray-600 tabular-nums">{when}</span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

// ── Main page ──────────────────────────────────────────────────────────────────

export default function DashboardPage() {
  const [agents, setAgents] = useState<AgentResponse[]>([]);
  const [capacity, setCapacity] = useState<CapacityResponse | null>(null);
  const [fetching, setFetching] = useState(true);
  // Ref instead of state: only used to dedupe the spawn-blocked toast,
  // not to drive any rendering, so it shouldn't be in the dependency array.
  const alertedBlockRef = useRef(false);

  const fetchAgents = useCallback(async () => {
    try {
      const data = await apiFetch<AgentResponse[]>("/agents");
      setAgents(data);
    } catch { /* silent */ } finally {
      setFetching(false);
    }
  }, []);

  const fetchCapacity = useCallback(async () => {
    try {
      const cap = await apiFetch<CapacityResponse>("/server/capacity");
      setCapacity(cap);
      const allowed = cap.running_agents < cap.max_agents;
      if (!allowed && !alertedBlockRef.current) {
        alertedBlockRef.current = true;
        toast.warning("Spawn blocked", { description: "Resource guard: max agent limit reached", duration: 8000 });
      } else if (allowed && alertedBlockRef.current) {
        alertedBlockRef.current = false;
      }
    } catch { /* server may not be ready */ }
  }, []); // stable — reads alertedBlockRef without depending on it

  useEffect(() => {
    fetchAgents();
    fetchCapacity();
    const agentInterval = setInterval(fetchAgents, 30000);
    const capInterval = setInterval(fetchCapacity, 60000);
    return () => { clearInterval(agentInterval); clearInterval(capInterval); };
  }, [fetchAgents, fetchCapacity]);

  const handleAction = async (action: string, agentId: string) => {
    try {
      await apiFetch(`/agents/${agentId}/${action}`, { method: "POST" });
      toast.success(`Agent ${action} successful`);
      await fetchAgents();
    } catch (err) {
      toast.error("Action failed", { description: err instanceof Error ? err.message : String(err) });
    }
  };

  const handleBulkAction = async (action: string) => {
    const running = agents.filter((a) => a.status === "running");
    const verb = action === "pause-all" ? "pause" : "stop";
    toast.promise(
      Promise.all(running.map((a) => apiFetch(`/agents/${a.id}/${verb}`, { method: "POST" }))).then(() => fetchAgents()),
      { loading: `${verb === "pause" ? "Pausing" : "Stopping"} ${running.length} agents…`, success: `${running.length} agents ${verb === "pause" ? "paused" : "stopped"}`, error: `Some agents failed to ${verb}` }
    );
  };

  const runningCount = agents.filter((a) => a.status === "running").length;
  const pausedCount = agents.filter((a) => a.status === "paused").length;
  const errorCount = agents.filter((a) => a.status === "error").length;
  const hasRunning = runningCount > 0;
  const spawnBlocked = capacity ? capacity.running_agents >= capacity.max_agents : false;

  return (
    <AppShell>
      <div className="p-8 max-w-7xl mx-auto space-y-6">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-white">Overview</h1>
            <p className="text-sm text-gray-400 mt-1">Agent Operations Platform</p>
          </div>
          <div className="flex items-center gap-3">
            <CapacityBadge capacity={capacity} />
            <button onClick={() => { fetchAgents(); fetchCapacity(); }} className="p-1.5 rounded-lg text-gray-500 hover:text-white hover:bg-gray-800 transition-colors">
              <RefreshCw size={15} />
            </button>
          </div>
        </div>

        {/* Summary stats */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[
            { label: "Total Agents", value: agents.length, color: "text-white" },
            { label: "Running", value: runningCount, color: "text-green-400" },
            { label: "Paused", value: pausedCount, color: "text-yellow-400" },
            { label: "Errors", value: errorCount, color: errorCount > 0 ? "text-red-400" : "text-gray-400" },
          ].map((s) => (
            <div key={s.label} className="p-4 rounded-xl border border-gray-800 bg-gray-900">
              <p className="text-xs text-gray-500 uppercase tracking-wider">{s.label}</p>
              <p className={`text-3xl font-bold mt-1 ${s.color}`}>{fetching ? "—" : s.value}</p>
            </div>
          ))}
        </div>

        {/* Server resources */}
        <div className="p-5 rounded-xl border border-gray-800 bg-gray-900">
          <ServerResourceStrip />
        </div>

        {/* Quick actions (Task 5.3) */}
        <div className="flex items-center justify-between flex-wrap gap-3">
          <h2 className="text-sm font-medium text-gray-400 uppercase tracking-wider">Agent Grid</h2>
          <div className="flex items-center gap-3 flex-wrap">
            <Link
              href="/templates"
              className={`flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg font-medium transition-colors ${
                spawnBlocked ? "bg-gray-700 text-gray-500 cursor-not-allowed pointer-events-none" : "bg-blue-600 hover:bg-blue-500 text-white"
              }`}
              title={spawnBlocked ? "Spawn blocked by resource guard" : "Spawn new agent"}
            >
              <Plus size={14} />
              Spawn Agent
              {spawnBlocked && <AlertTriangle size={12} className="text-red-400" />}
            </Link>
            {hasRunning && (
              <>
                <button onClick={() => handleBulkAction("pause-all")} className="flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg bg-yellow-900 hover:bg-yellow-800 text-yellow-300 transition-colors">
                  <PauseCircle size={14} /> Pause All
                </button>
                <button onClick={() => handleBulkAction("stop-all")} className="flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg bg-red-900 hover:bg-red-800 text-red-300 transition-colors">
                  <Square size={14} /> Bulk Stop
                </button>
              </>
            )}
          </div>
        </div>

        {/* Agent grid */}
        {fetching ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
            {Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="h-40 rounded-xl border border-gray-800 bg-gray-900 animate-pulse" />
            ))}
          </div>
        ) : agents.length === 0 ? (
          <div className="py-16 border border-dashed border-gray-700 rounded-xl text-center">
            <Bot size={40} className="mx-auto text-gray-700 mb-3" />
            <p className="text-gray-500 mb-4">No agents yet.</p>
            <Link href="/templates" className="text-sm px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-lg transition-colors">
              Browse templates to spawn your first agent
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
            {agents.map((agent) => (
              <AgentCard key={agent.id} agent={agent} onAction={handleAction} />
            ))}
          </div>
        )}

        {/* Links */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Link href="/orchestrator" className="p-4 rounded-xl border border-gray-800 bg-gray-900 hover:border-blue-700 transition-colors">
            <p className="text-sm text-gray-300 font-medium">AI Orchestrator →</p>
            <p className="text-xs text-gray-500 mt-1">AI-powered agent management and task decomposition</p>
          </Link>
          <Link href="/metrics" className="p-4 rounded-xl border border-gray-800 bg-gray-900 hover:border-teal-700 transition-colors">
            <p className="text-sm text-gray-300 font-medium">Full Metrics →</p>
            <p className="text-xs text-gray-500 mt-1">Live server telemetry, sparklines, capacity analysis</p>
          </Link>
        </div>

        {/* Activity feed (Issue #9) */}
        <ActivityFeed />
      </div>
    </AppShell>
  );
}
