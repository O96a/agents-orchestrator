"use client";

/**
 * app/metrics/page.tsx — Combined metrics hub: Live tab + History tab.
 * Phase 3 / Phase 9 — merged into one central view.
 */

import { useEffect, useState, useCallback } from "react";
import { useServerMetrics, useAgentMetrics, useMetricsConnected } from "@/hooks/useServerMetrics";
import { apiFetch } from "@/lib/api";
import { AppShell } from "@/components/AppShell";
import {
  AreaChart, Area, BarChart, Bar, XAxis, YAxis,
  CartesianGrid, Tooltip, ResponsiveContainer,
} from "recharts";
import { Activity, Download, RefreshCw, Loader2 } from "lucide-react";
import { toast } from "sonner";
import type { CapacityResponse, MetricAggregateResponse, AgentMetricFrame } from "@/lib/types";

type ActiveTab = "live" | "history";
type Range = "1h" | "6h" | "24h" | "7d";

const RANGES: { label: string; value: Range; hours: number; limit: number }[] = [
  { label: "1h",  value: "1h",  hours: 1,   limit: 60 },
  { label: "6h",  value: "6h",  hours: 6,   limit: 360 },
  { label: "24h", value: "24h", hours: 24,  limit: 1000 },
  { label: "7d",  value: "7d",  hours: 168, limit: 1000 },
];

function rangeParams(r: Range) {
  const cfg = RANGES.find((x) => x.value === r)!;
  const now = Math.floor(Date.now() / 1000);
  return { from_ts: now - cfg.hours * 3600, to_ts: now, limit: cfg.limit };
}

function exportCsv(rows: MetricAggregateResponse[], range: Range) {
  const headers = ["bucket_time","cpu_avg_pct","ram_used_gb","disk_free_gb","net_sent_mbs","net_recv_mbs","agents_running"];
  const lines = [headers.join(","), ...rows.map((r) => [r.bucket_time, r.cpu_avg_pct.toFixed(2), r.ram_used_gb.toFixed(3), r.disk_free_gb.toFixed(3), r.net_sent_mbs.toFixed(3), r.net_recv_mbs.toFixed(3), r.agents_running].join(","))];
  const blob = new Blob([lines.join("\n")], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = `metrics-${range}-${new Date().toISOString().split("T")[0]}.csv`; a.click();
  URL.revokeObjectURL(url);
}

function fmtTime(iso: string) {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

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

// ── History tab components ────────────────────────────────────────────────────

function CpuHeatmap({ rows }: { rows: MetricAggregateResponse[] }) {
  if (rows.length === 0) return null;
  const byHour: Record<string, number[]> = {};
  rows.forEach((r) => {
    const h = new Date(r.bucket_time).getHours();
    const key = String(h).padStart(2, "0") + ":00";
    if (!byHour[key]) byHour[key] = [];
    byHour[key].push(r.cpu_avg_pct);
  });
  const cells = Object.entries(byHour).sort(([a], [b]) => a.localeCompare(b)).map(([hour, values]) => ({
    hour, avg: values.reduce((s, v) => s + v, 0) / values.length,
  }));
  const cpuColor = (pct: number) => pct >= 80 ? "bg-red-600" : pct >= 60 ? "bg-orange-500" : pct >= 40 ? "bg-yellow-500" : pct >= 20 ? "bg-green-600" : "bg-green-900";
  return (
    <div>
      <h3 className="text-sm font-semibold text-gray-300 mb-3">CPU Heatmap (by hour)</h3>
      <div className="flex flex-wrap gap-1">
        {cells.map(({ hour, avg }) => (
          <div key={hour} className="flex flex-col items-center gap-0.5">
            <div className={`w-10 h-10 rounded flex items-center justify-center text-xs font-bold text-white/80 ${cpuColor(avg)}`} title={`${hour}: ${avg.toFixed(1)}%`}>{Math.round(avg)}%</div>
            <span className="text-[10px] text-gray-600">{hour}</span>
          </div>
        ))}
      </div>
      <div className="flex items-center gap-2 mt-2 text-xs text-gray-600">
        <span className="w-3 h-3 rounded bg-green-900 inline-block" /> &lt;20%
        <span className="w-3 h-3 rounded bg-yellow-500 inline-block ml-2" /> 40%
        <span className="w-3 h-3 rounded bg-orange-500 inline-block ml-2" /> 60%
        <span className="w-3 h-3 rounded bg-red-600 inline-block ml-2" /> 80%+
      </div>
    </div>
  );
}

function AgentBreakdownTable({ agents }: { agents: AgentMetricFrame[] }) {
  if (agents.length === 0) return <p className="text-xs text-gray-600">No running agents.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead>
          <tr className="border-b border-gray-800">
            {["Name", "Template", "CPU %", "RAM (MB)", "Tasks", "Uptime"].map((h) => (
              <th key={h} className="text-left text-gray-500 py-2 px-2 font-medium">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {agents.map((a) => (
            <tr key={a.id} className="border-b border-gray-800/50 hover:bg-gray-800/30">
              <td className="py-2 px-2 text-white font-mono">{a.name}</td>
              <td className="py-2 px-2 text-gray-400">{a.template}</td>
              <td className="py-2 px-2"><span className={`font-mono ${a.cpu_pct > 80 ? "text-red-400" : a.cpu_pct > 50 ? "text-yellow-400" : "text-green-400"}`}>{a.cpu_pct.toFixed(1)}%</span></td>
              <td className="py-2 px-2 text-gray-300 font-mono">{a.mem_mb.toFixed(0)} / {a.mem_limit_mb.toFixed(0)}</td>
              <td className="py-2 px-2 text-gray-400">{a.task_count}</td>
              <td className="py-2 px-2 text-gray-500">{a.uptime_seconds >= 3600 ? `${(a.uptime_seconds / 3600).toFixed(1)}h` : `${Math.round(a.uptime_seconds / 60)}m`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function HistoryTab() {
  const [range, setRange] = useState<Range>("1h");
  const [rows, setRows] = useState<MetricAggregateResponse[]>([]);
  const [loading, setLoading] = useState(false);
  const [agents, setAgents] = useState<AgentMetricFrame[]>([]);

  const fetchHistory = useCallback(async (r: Range) => {
    setLoading(true);
    try {
      const { from_ts, to_ts, limit } = rangeParams(r);
      const data = await apiFetch<MetricAggregateResponse[]>(`/metrics/history?from_ts=${from_ts}&to_ts=${to_ts}&limit=${limit}`);
      setRows([...data].reverse());
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load metrics");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchHistory(range); }, [range, fetchHistory]);
  useEffect(() => {
    apiFetch<{ agents?: AgentMetricFrame[] }>("/server/resources").then((d) => { if (d.agents) setAgents(d.agents); }).catch(() => {});
  }, []);

  const chartData = rows.map((r) => ({
    time: fmtTime(r.bucket_time),
    cpu: +r.cpu_avg_pct.toFixed(1),
    ram: +r.ram_used_gb.toFixed(2),
    agents: r.agents_running,
    net_sent: +r.net_sent_mbs.toFixed(2),
    net_recv: +r.net_recv_mbs.toFixed(2),
  }));

  return (
    <div className="space-y-6">
      {/* Toolbar */}
      <div className="flex items-center gap-3 flex-wrap">
        <div className="flex items-center gap-1 bg-gray-800 rounded-lg p-0.5">
          {RANGES.map(({ label, value }) => (
            <button key={value} onClick={() => setRange(value)} className={`px-3 py-1.5 rounded-md text-xs font-semibold transition-colors ${range === value ? "bg-blue-600 text-white" : "text-gray-400 hover:text-white"}`}>{label}</button>
          ))}
        </div>
        <button onClick={() => fetchHistory(range)} disabled={loading} className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-gray-800 transition-colors" title="Refresh">
          <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
        </button>
        <button onClick={() => { if (!rows.length) { toast.error("No data"); return; } exportCsv(rows, range); toast.success("CSV downloaded"); }} disabled={!rows.length} className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-gray-800 text-gray-200 hover:bg-gray-700 transition-colors disabled:opacity-40">
          <Download size={13} /> Export CSV
        </button>
      </div>

      {loading && !rows.length && <div className="flex items-center justify-center py-20"><Loader2 size={24} className="text-blue-400 animate-spin" /></div>}

      {rows.length > 0 && (
        <>
          {/* Summary stats */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {[
              { label: "Avg CPU", value: `${(rows.reduce((s, r) => s + r.cpu_avg_pct, 0) / rows.length).toFixed(1)}%`, color: "text-blue-400" },
              { label: "Peak CPU", value: `${Math.max(...rows.map((r) => r.cpu_avg_pct)).toFixed(1)}%`, color: "text-red-400" },
              { label: "Avg RAM", value: `${(rows.reduce((s, r) => s + r.ram_used_gb, 0) / rows.length).toFixed(2)} GB`, color: "text-purple-400" },
              { label: "Data points", value: rows.length.toLocaleString(), color: "text-gray-300" },
            ].map(({ label, value, color }) => (
              <div key={label} className="bg-gray-900 border border-gray-800 rounded-xl p-4">
                <p className="text-xs text-gray-500 mb-1">{label}</p>
                <p className={`text-xl font-bold font-mono ${color}`}>{value}</p>
              </div>
            ))}
          </div>

          {/* CPU chart */}
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
            <h3 className="text-sm font-semibold text-gray-300 mb-4">CPU Usage (%)</h3>
            <ResponsiveContainer width="100%" height={200}>
              <AreaChart data={chartData}>
                <defs><linearGradient id="cpuGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#3b82f6" stopOpacity={0.4} /><stop offset="95%" stopColor="#3b82f6" stopOpacity={0} /></linearGradient></defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#6b7280" }} interval="preserveStartEnd" />
                <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: "#6b7280" }} unit="%" />
                <Tooltip contentStyle={{ backgroundColor: "#111827", border: "1px solid #374151", borderRadius: 8 }} labelStyle={{ color: "#e5e7eb" }} />
                <Area type="monotone" dataKey="cpu" stroke="#3b82f6" fill="url(#cpuGrad)" strokeWidth={2} dot={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>

          {/* RAM + Agents */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
              <h3 className="text-sm font-semibold text-gray-300 mb-4">RAM Used (GB)</h3>
              <ResponsiveContainer width="100%" height={160}>
                <AreaChart data={chartData}>
                  <defs><linearGradient id="ramGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#a855f7" stopOpacity={0.4} /><stop offset="95%" stopColor="#a855f7" stopOpacity={0} /></linearGradient></defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                  <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#6b7280" }} interval="preserveStartEnd" />
                  <YAxis tick={{ fontSize: 10, fill: "#6b7280" }} unit=" GB" />
                  <Tooltip contentStyle={{ backgroundColor: "#111827", border: "1px solid #374151", borderRadius: 8 }} />
                  <Area type="monotone" dataKey="ram" stroke="#a855f7" fill="url(#ramGrad)" strokeWidth={2} dot={false} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
              <h3 className="text-sm font-semibold text-gray-300 mb-4">Running Agents</h3>
              <ResponsiveContainer width="100%" height={160}>
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                  <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#6b7280" }} interval="preserveStartEnd" />
                  <YAxis allowDecimals={false} tick={{ fontSize: 10, fill: "#6b7280" }} />
                  <Tooltip contentStyle={{ backgroundColor: "#111827", border: "1px solid #374151", borderRadius: 8 }} />
                  <Bar dataKey="agents" fill="#10b981" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Network */}
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
            <h3 className="text-sm font-semibold text-gray-300 mb-4">Network I/O (MB/s)</h3>
            <ResponsiveContainer width="100%" height={160}>
              <AreaChart data={chartData}>
                <defs>
                  <linearGradient id="sentGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#f59e0b" stopOpacity={0.3} /><stop offset="95%" stopColor="#f59e0b" stopOpacity={0} /></linearGradient>
                  <linearGradient id="recvGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#06b6d4" stopOpacity={0.3} /><stop offset="95%" stopColor="#06b6d4" stopOpacity={0} /></linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#6b7280" }} interval="preserveStartEnd" />
                <YAxis tick={{ fontSize: 10, fill: "#6b7280" }} unit=" MB/s" />
                <Tooltip contentStyle={{ backgroundColor: "#111827", border: "1px solid #374151", borderRadius: 8 }} />
                <Area type="monotone" dataKey="net_sent" name="Sent" stroke="#f59e0b" fill="url(#sentGrad)" strokeWidth={2} dot={false} />
                <Area type="monotone" dataKey="net_recv" name="Recv" stroke="#06b6d4" fill="url(#recvGrad)" strokeWidth={2} dot={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>

          {/* CPU Heatmap */}
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
            <CpuHeatmap rows={rows} />
          </div>

          {/* Agent breakdown */}
          {agents.length > 0 && (
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
              <h3 className="text-sm font-semibold text-gray-300 mb-3">Agent Breakdown</h3>
              <AgentBreakdownTable agents={agents} />
            </div>
          )}
        </>
      )}

      {!loading && rows.length === 0 && (
        <div className="text-center py-16 text-gray-500">
          <Activity size={32} className="mx-auto mb-3 opacity-40" />
          <p>No historical data for this range yet.</p>
        </div>
      )}
    </div>
  );
}

export default function MetricsPage() {
  const agentMetrics = useAgentMetrics();
  const [capacity, setCapacity] = useState<CapacityResponse | null>(null);
  const [history, setHistory] = useState<MetricAggregateResponse[]>([]);
  const [activeTab, setActiveTab] = useState<ActiveTab>("live");

  useEffect(() => {
    apiFetch<CapacityResponse>("/server/capacity").then(setCapacity).catch(() => {});
    apiFetch<MetricAggregateResponse[]>("/metrics/history?limit=60").then(setHistory).catch(() => {});
  }, []);

  return (
    <AppShell>
      <div className="h-full overflow-y-auto bg-gray-950">
        {/* Header with tabs */}
        <div className="sticky top-0 z-10 bg-gray-950 border-b border-gray-800">
          <div className="flex items-center gap-4 px-6 py-3">
            <Activity size={18} className="text-blue-400 shrink-0" />
            <h1 className="text-white font-semibold text-base flex-1">Metrics</h1>
            <div className="flex gap-1 border border-gray-700 rounded-lg p-0.5">
              {(["live", "history"] as ActiveTab[]).map((tab) => (
                <button
                  key={tab}
                  onClick={() => setActiveTab(tab)}
                  className={`px-4 py-1.5 rounded-md text-xs font-semibold capitalize transition-colors ${
                    activeTab === tab ? "bg-blue-600 text-white" : "text-gray-400 hover:text-white"
                  }`}
                >
                  {tab === "live" ? "⚡ Live" : "📊 History"}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="p-6">
          {/* Live tab */}
          {activeTab === "live" && (
            <div className="max-w-6xl mx-auto">
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                <div className="lg:col-span-2 space-y-6">
                  <ServerResourceStrip />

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
                              <tr key={a.id} className="border-t border-gray-800 hover:bg-gray-800/40 transition-colors">
                                <td className="py-2 px-4 text-white font-medium">{a.name}</td>
                                <td className="py-2 px-4 font-mono text-gray-300">{a.cpu_pct.toFixed(1)}%</td>
                                <td className="py-2 px-4 font-mono text-gray-300">{a.mem_mb.toFixed(0)}/{a.mem_limit_mb.toFixed(0)} MB</td>
                                <td className="py-2 px-4 text-gray-400">{Math.floor(a.uptime_seconds / 60)}m</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                  {history.length > 0 && (
                    <div className="rounded-xl border border-gray-800 bg-gray-900 overflow-hidden">
                      <div className="px-6 py-4 border-b border-gray-800">
                        <h2 className="text-sm font-semibold text-white">Recent History (last 15 min)</h2>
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
                              <tr key={row.id} className="border-t border-gray-800 hover:bg-gray-800/30 transition-colors">
                                <td className="py-1.5 px-4 text-gray-400 font-mono">{new Date(row.bucket_time).toLocaleTimeString()}</td>
                                <td className="py-1.5 px-4 text-gray-300 font-mono">{row.cpu_avg_pct.toFixed(1)}%</td>
                                <td className="py-1.5 px-4 text-gray-300 font-mono">{row.ram_used_gb.toFixed(1)} GB</td>
                                <td className="py-1.5 px-4 text-gray-300 font-mono">{row.disk_free_gb.toFixed(1)} GB</td>
                                <td className="py-1.5 px-4 text-gray-300">{row.agents_running}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>

                <div className="space-y-4">
                  <div className="p-5 rounded-xl border border-gray-800 bg-gray-900">
                    <h2 className="text-sm font-semibold text-white mb-4">Spawn Headroom</h2>
                    {capacity ? (
                      <div className="space-y-2">
                        {Object.entries(capacity.recommendations).map(([name, cap]) => (
                          <CapacityBadge key={name} name={name} recommended={cap.recommended} maxSpawnable={cap.max_spawnable} />
                        ))}
                      </div>
                    ) : <p className="text-gray-500 text-xs">Loading capacity…</p>}
                  </div>
                  {capacity && (
                    <div className="p-5 rounded-xl border border-gray-800 bg-gray-900 text-xs space-y-2">
                      <h3 className="font-semibold text-white mb-2">Server Summary</h3>
                      {Object.entries(capacity.server).map(([k, v]) => (
                        <div key={k} className="flex justify-between text-gray-400">
                          <span className="capitalize">{k.replace(/_/g, " ")}</span>
                          <span className="font-mono text-gray-200">{typeof v === "number" ? (v.toFixed ? v.toFixed(1) : v) : v}</span>
                        </div>
                      ))}
                      <div className="flex justify-between text-gray-400 pt-1 border-t border-gray-800">
                        <span>Running agents</span>
                        <span className="font-mono text-gray-200">{capacity.running_agents}/{capacity.max_agents}</span>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* History tab */}
          {activeTab === "history" && (
            <div className="max-w-6xl mx-auto">
              <HistoryTab />
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
