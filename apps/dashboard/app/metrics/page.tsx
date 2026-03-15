"use client";

/**
 * app/metrics/page.tsx — Server resource strip: CpuGauge, MemoryBar, DiskIndicator,
 * NetworkSparkline, and CapacityBadge per template.
 * Phase 3, Tasks 3.12, 3.13
 */

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/hooks/useAuth";
import { useWebSocket } from "@/hooks/useWebSocket";
import { useServerMetrics, useAgentMetrics, useMetricsConnected } from "@/hooks/useServerMetrics";
import { apiFetch } from "@/lib/api";
import type { CapacityResponse, MetricAggregateResponse } from "@/lib/types";

// ── CpuGauge ─────────────────────────────────────────────────────────────────

function CpuGauge({ pct }: { pct: number }) {
  const color =
    pct > 80 ? "bg-red-500" : pct > 60 ? "bg-yellow-500" : "bg-green-500";
  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between text-xs text-gray-400">
        <span>CPU</span>
        <span className="font-mono text-white">{pct.toFixed(1)}%</span>
      </div>
      <div className="w-full h-3 bg-gray-800 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-500 ${color}`}
          style={{ width: `${Math.min(pct, 100)}%` }}
        />
      </div>
    </div>
  );
}

// ── MemoryBar ─────────────────────────────────────────────────────────────────

function MemoryBar({
  usedGb,
  totalGb,
}: {
  usedGb: number;
  totalGb: number;
}) {
  const pct = totalGb > 0 ? (usedGb / totalGb) * 100 : 0;
  const color =
    pct > 85 ? "bg-red-500" : pct > 65 ? "bg-yellow-500" : "bg-blue-500";
  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between text-xs text-gray-400">
        <span>RAM</span>
        <span className="font-mono text-white">
          {usedGb.toFixed(1)} / {totalGb.toFixed(1)} GB
        </span>
      </div>
      <div className="w-full h-3 bg-gray-800 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-500 ${color}`}
          style={{ width: `${Math.min(pct, 100)}%` }}
        />
      </div>
    </div>
  );
}

// ── DiskIndicator ─────────────────────────────────────────────────────────────

function DiskIndicator({
  usedGb,
  totalGb,
  freeGb,
}: {
  usedGb: number;
  totalGb: number;
  freeGb: number;
}) {
  const pct = totalGb > 0 ? (usedGb / totalGb) * 100 : 0;
  const color =
    pct > 90 ? "bg-red-500" : pct > 70 ? "bg-yellow-500" : "bg-teal-500";
  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between text-xs text-gray-400">
        <span>Disk</span>
        <span className="font-mono text-white">{freeGb.toFixed(1)} GB free</span>
      </div>
      <div className="w-full h-3 bg-gray-800 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-500 ${color}`}
          style={{ width: `${Math.min(pct, 100)}%` }}
        />
      </div>
    </div>
  );
}

// ── NetworkSparkline ──────────────────────────────────────────────────────────

function NetworkSparkline({
  history,
  label,
  color,
}: {
  history: number[];
  label: string;
  color: string;
}) {
  const max = Math.max(...history, 0.01);
  const current = history[history.length - 1] ?? 0;
  const BAR_COUNT = 20;
  const bars = history.slice(-BAR_COUNT);
  while (bars.length < BAR_COUNT) bars.unshift(0);

  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between text-xs text-gray-400">
        <span>{label}</span>
        <span className="font-mono text-white">{current.toFixed(2)} MB/s</span>
      </div>
      <div className="flex items-end gap-0.5 h-8">
        {bars.map((v, i) => (
          <div
            key={i}
            className={`flex-1 rounded-sm ${color} opacity-80 transition-all duration-300`}
            style={{ height: `${Math.max((v / max) * 100, 4)}%` }}
          />
        ))}
      </div>
    </div>
  );
}

// ── CapacityBadge ─────────────────────────────────────────────────────────────

function CapacityBadge({
  name,
  recommended,
  maxSpawnable,
}: {
  name: string;
  recommended: number;
  maxSpawnable: number;
}) {
  const color =
    recommended === 0 ? "border-red-700 text-red-400" : "border-gray-700 text-gray-300";
  return (
    <div className={`border rounded-lg px-3 py-2 text-xs ${color}`}>
      <p className="font-medium truncate">{name}</p>
      <p className="text-gray-500 mt-0.5">
        Recommended:{" "}
        <span className={recommended === 0 ? "text-red-400" : "text-green-400"}>
          {recommended}
        </span>{" "}
        / max {maxSpawnable}
      </p>
    </div>
  );
}

// ── ServerResourceStrip ───────────────────────────────────────────────────────

function ServerResourceStrip() {
  const server = useServerMetrics();
  const connected = useMetricsConnected();

  // Network history for sparklines
  const [sentHistory, setSentHistory] = useState<number[]>([]);
  const [recvHistory, setRecvHistory] = useState<number[]>([]);

  useEffect(() => {
    if (!server) return;
    setSentHistory((h) => [...h.slice(-59), server.network.sent_mbs]);
    setRecvHistory((h) => [...h.slice(-59), server.network.recv_mbs]);
  }, [server]);

  if (!server) {
    return (
      <div className="p-6 rounded-xl border border-gray-800 bg-gray-900 text-center">
        <p className="text-gray-500 text-sm">
          {connected ? "Waiting for first metric frame…" : "Connecting to metrics stream…"}
        </p>
      </div>
    );
  }

  return (
    <div className="p-6 rounded-xl border border-gray-800 bg-gray-900 space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold text-white">Server Resources</h2>
        <div className="flex items-center gap-2">
          <span className={`w-2 h-2 rounded-full ${connected ? "bg-green-500 animate-pulse" : "bg-gray-500"}`} />
          <span className="text-xs text-gray-400">{connected ? "Live" : "Disconnected"}</span>
          <span className="text-xs text-gray-600 ml-2">
            Agents: {server.agents_running}/{server.agents_max}
          </span>
        </div>
      </div>

      {/* Gauges */}
      <CpuGauge pct={server.cpu.total} />
      <MemoryBar usedGb={server.memory.used_gb} totalGb={server.memory.total_gb} />
      <DiskIndicator
        usedGb={server.disk.used_gb}
        totalGb={server.disk.total_gb}
        freeGb={server.disk.free_gb}
      />

      {/* Network sparklines */}
      <div className="grid grid-cols-2 gap-4">
        <NetworkSparkline history={sentHistory} label="↑ Sent" color="bg-violet-500" />
        <NetworkSparkline history={recvHistory} label="↓ Recv" color="bg-sky-500" />
      </div>

      {/* Per-core bars */}
      {server.cpu.cores.length > 1 && (
        <div>
          <p className="text-xs text-gray-500 mb-1">Per-core CPU</p>
          <div className="flex items-end gap-0.5 h-6">
            {server.cpu.cores.map((c, i) => {
              const color =
                c > 80 ? "bg-red-500" : c > 60 ? "bg-yellow-500" : "bg-green-500";
              return (
                <div
                  key={i}
                  title={`Core ${i}: ${c.toFixed(1)}%`}
                  className={`flex-1 rounded-sm ${color} transition-all duration-500`}
                  style={{ height: `${Math.max(c, 4)}%` }}
                />
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function MetricsPage() {
  const { user, loading } = useAuth();
  const router = useRouter();
  const { connected } = useWebSocket();
  const agentMetrics = useAgentMetrics();

  const [capacity, setCapacity] = useState<CapacityResponse | null>(null);
  const [history, setHistory] = useState<MetricAggregateResponse[]>([]);

  useEffect(() => {
    if (!loading && !user) router.push("/login");
  }, [loading, user, router]);

  useEffect(() => {
    if (!user) return;
    apiFetch<CapacityResponse>("/server/capacity").then(setCapacity).catch(() => {});
    apiFetch<MetricAggregateResponse[]>("/metrics/history?limit=60")
      .then(setHistory)
      .catch(() => {});
  }, [user]);

  if (loading || !user) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-950">
        <p className="text-gray-400">Loading…</p>
      </div>
    );
  }

  return (
    <main className="min-h-screen bg-gray-950 p-8">
      <div className="max-w-6xl mx-auto">
        <header className="mb-8 flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-white">Server Metrics</h1>
            <p className="text-sm text-gray-400 mt-1">Real-time host and container telemetry</p>
          </div>
          <a href="/" className="text-sm text-gray-400 hover:text-white transition-colors">
            ← Dashboard
          </a>
        </header>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Left: resource strip */}
          <div className="lg:col-span-2 space-y-6">
            <ServerResourceStrip />

            {/* Agent container table */}
            {agentMetrics.length > 0 && (
              <div className="rounded-xl border border-gray-800 bg-gray-900 overflow-hidden">
                <div className="px-6 py-4 border-b border-gray-800">
                  <h2 className="text-sm font-semibold text-white">Agent Containers</h2>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-gray-500 text-xs">
                        <th className="text-left py-2 px-4">Name</th>
                        <th className="text-left py-2 px-4">CPU</th>
                        <th className="text-left py-2 px-4">RAM</th>
                        <th className="text-left py-2 px-4">Uptime</th>
                      </tr>
                    </thead>
                    <tbody>
                      {agentMetrics.map((a) => (
                        <tr
                          key={a.id}
                          className="border-t border-gray-800 hover:bg-gray-800/40 transition-colors"
                        >
                          <td className="py-2 px-4 text-white font-medium">{a.name}</td>
                          <td className="py-2 px-4 font-mono text-gray-300">
                            {a.cpu_pct.toFixed(1)}%
                          </td>
                          <td className="py-2 px-4 font-mono text-gray-300">
                            {a.mem_mb.toFixed(0)}/{a.mem_limit_mb.toFixed(0)} MB
                          </td>
                          <td className="py-2 px-4 text-gray-400">
                            {Math.floor(a.uptime_seconds / 60)}m
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Metrics history table */}
            {history.length > 0 && (
              <div className="rounded-xl border border-gray-800 bg-gray-900 overflow-hidden">
                <div className="px-6 py-4 border-b border-gray-800">
                  <h2 className="text-sm font-semibold text-white">1-Minute History</h2>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="text-gray-500">
                        <th className="text-left py-2 px-4">Time</th>
                        <th className="text-left py-2 px-4">CPU avg</th>
                        <th className="text-left py-2 px-4">RAM used</th>
                        <th className="text-left py-2 px-4">Disk free</th>
                        <th className="text-left py-2 px-4">Agents</th>
                      </tr>
                    </thead>
                    <tbody>
                      {history.slice(0, 15).map((row) => (
                        <tr
                          key={row.id}
                          className="border-t border-gray-800 hover:bg-gray-800/30 transition-colors"
                        >
                          <td className="py-1.5 px-4 text-gray-400 font-mono">
                            {new Date(row.bucket_time).toLocaleTimeString()}
                          </td>
                          <td className="py-1.5 px-4 text-gray-300 font-mono">
                            {row.cpu_avg_pct.toFixed(1)}%
                          </td>
                          <td className="py-1.5 px-4 text-gray-300 font-mono">
                            {row.ram_used_gb.toFixed(1)} GB
                          </td>
                          <td className="py-1.5 px-4 text-gray-300 font-mono">
                            {row.disk_free_gb.toFixed(1)} GB
                          </td>
                          <td className="py-1.5 px-4 text-gray-300">{row.agents_running}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>

          {/* Right: capacity badges */}
          <div className="space-y-4">
            <div className="p-5 rounded-xl border border-gray-800 bg-gray-900">
              <h2 className="text-sm font-semibold text-white mb-4">Spawn Headroom</h2>
              {capacity ? (
                <div className="space-y-2">
                  {Object.entries(capacity.recommendations).map(([name, cap]) => (
                    <CapacityBadge
                      key={name}
                      name={name}
                      recommended={cap.recommended}
                      maxSpawnable={cap.max_spawnable}
                    />
                  ))}
                </div>
              ) : (
                <p className="text-gray-500 text-xs">Loading capacity…</p>
              )}
            </div>

            {capacity && (
              <div className="p-5 rounded-xl border border-gray-800 bg-gray-900 text-xs space-y-2">
                <h3 className="font-semibold text-white mb-2">Server Summary</h3>
                {Object.entries(capacity.server).map(([k, v]) => (
                  <div key={k} className="flex justify-between text-gray-400">
                    <span className="capitalize">{k.replace(/_/g, " ")}</span>
                    <span className="font-mono text-gray-200">{typeof v === "number" ? v.toFixed ? v.toFixed(1) : v : v}</span>
                  </div>
                ))}
                <div className="flex justify-between text-gray-400 pt-1 border-t border-gray-800">
                  <span>Running agents</span>
                  <span className="font-mono text-gray-200">
                    {capacity.running_agents}/{capacity.max_agents}
                  </span>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </main>
  );
}
