"use client";

/**
 * app/metrics/history/page.tsx — Advanced metrics history with range selectors,
 * per-agent breakdown, CPU heatmap, and CSV export.
 * Phase 9, Tasks 9.10 – 9.11
 */

import { useState, useCallback, useEffect } from "react";
import {
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from "recharts";
import {
  Download,
  Activity,
  RefreshCw,
  Loader2,
  Calendar,
} from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import type { MetricAggregateResponse, AgentMetricFrame } from "@/lib/types";

// ── Range options ──────────────────────────────────────────────────────────────

type Range = "1h" | "6h" | "24h" | "7d";

const RANGES: { label: string; value: Range; hours: number; limit: number }[] = [
  { label: "1h",  value: "1h",  hours: 1,   limit: 60 },
  { label: "6h",  value: "6h",  hours: 6,   limit: 360 },
  { label: "24h", value: "24h", hours: 24,  limit: 1000 },
  { label: "7d",  value: "7d",  hours: 168, limit: 1000 },
];

function rangeParams(r: Range): { from_ts: number; to_ts: number; limit: number } {
  const cfg = RANGES.find((x) => x.value === r)!;
  const now = Math.floor(Date.now() / 1000);
  return {
    from_ts: now - cfg.hours * 3600,
    to_ts:   now,
    limit:   cfg.limit,
  };
}

// ── CSV export helper ──────────────────────────────────────────────────────────

function exportCsv(rows: MetricAggregateResponse[], range: Range) {
  const headers = [
    "bucket_time",
    "cpu_avg_pct",
    "ram_used_gb",
    "disk_free_gb",
    "net_sent_mbs",
    "net_recv_mbs",
    "agents_running",
  ];
  const lines = [
    headers.join(","),
    ...rows.map((r) =>
      [
        r.bucket_time,
        r.cpu_avg_pct.toFixed(2),
        r.ram_used_gb.toFixed(3),
        r.disk_free_gb.toFixed(3),
        r.net_sent_mbs.toFixed(3),
        r.net_recv_mbs.toFixed(3),
        r.agents_running,
      ].join(",")
    ),
  ];
  const csv = lines.join("\n");
  const blob = new Blob([csv], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `metrics-${range}-${new Date().toISOString().split("T")[0]}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

// ── Tooltip formatter ──────────────────────────────────────────────────────────

function fmtTime(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

// ── CPU heatmap (hour × bucket grid) ─────────────────────────────────────────

function CpuHeatmap({ rows }: { rows: MetricAggregateResponse[] }) {
  if (rows.length === 0) return null;

  // Bucket by hour
  const byHour: Record<string, number[]> = {};
  rows.forEach((r) => {
    const h = new Date(r.bucket_time).getHours();
    const key = String(h).padStart(2, "0") + ":00";
    if (!byHour[key]) byHour[key] = [];
    byHour[key].push(r.cpu_avg_pct);
  });

  const cells = Object.entries(byHour)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([hour, values]) => {
      const avg = values.reduce((s, v) => s + v, 0) / values.length;
      return { hour, avg };
    });

  function cpuColor(pct: number): string {
    if (pct >= 80) return "bg-red-600";
    if (pct >= 60) return "bg-orange-500";
    if (pct >= 40) return "bg-yellow-500";
    if (pct >= 20) return "bg-green-600";
    return "bg-green-900";
  }

  return (
    <div>
      <h3 className="text-sm font-semibold text-gray-300 mb-3">CPU Heatmap (by hour)</h3>
      <div className="flex flex-wrap gap-1">
        {cells.map(({ hour, avg }) => (
          <div key={hour} className="flex flex-col items-center gap-0.5">
            <div
              className={`w-10 h-10 rounded flex items-center justify-center text-xs font-bold text-white/80 ${cpuColor(avg)}`}
              title={`${hour}: ${avg.toFixed(1)}%`}
            >
              {Math.round(avg)}%
            </div>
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

// ── Agent breakdown table (live from WS) ──────────────────────────────────────

function AgentTable({ agents }: { agents: AgentMetricFrame[] }) {
  if (agents.length === 0) {
    return <p className="text-xs text-gray-600">No running agents.</p>;
  }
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
              <td className="py-2 px-2">
                <span className={`font-mono ${a.cpu_pct > 80 ? "text-red-400" : a.cpu_pct > 50 ? "text-yellow-400" : "text-green-400"}`}>
                  {a.cpu_pct.toFixed(1)}%
                </span>
              </td>
              <td className="py-2 px-2 text-gray-300 font-mono">
                {a.mem_mb.toFixed(0)} / {a.mem_limit_mb.toFixed(0)}
              </td>
              <td className="py-2 px-2 text-gray-400">{a.task_count}</td>
              <td className="py-2 px-2 text-gray-500">
                {a.uptime_seconds >= 3600
                  ? `${(a.uptime_seconds / 3600).toFixed(1)}h`
                  : `${Math.round(a.uptime_seconds / 60)}m`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function MetricsHistoryPage() {
  const [range, setRange] = useState<Range>("1h");
  const [rows, setRows] = useState<MetricAggregateResponse[]>([]);
  const [loading, setLoading] = useState(false);
  const [agents, setAgents] = useState<AgentMetricFrame[]>([]);

  const fetchHistory = useCallback(async (r: Range) => {
    setLoading(true);
    try {
      const { from_ts, to_ts, limit } = rangeParams(r);
      const data = await apiFetch<MetricAggregateResponse[]>(
        `/metrics/history?from_ts=${from_ts}&to_ts=${to_ts}&limit=${limit}`
      );
      // API returns newest-first; reverse for charts
      setRows([...data].reverse());
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load metrics");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchHistory(range); }, [range, fetchHistory]);

  // Live agent data from metrics WS (re-use existing server metrics hook)
  useEffect(() => {
    // Passive — agents state comes from the global WS (connected in AppShell → useWebSocket)
    // We just need the last snapshot so we import from zustand store if available.
    // For now we fetch once from the REST snapshot.
    apiFetch<{ agents?: AgentMetricFrame[] }>("/server/resources")
      .then((d) => { if (d.agents) setAgents(d.agents); })
      .catch(() => {});
  }, []);

  // Chart data
  const chartData = rows.map((r) => ({
    time: fmtTime(r.bucket_time),
    cpu: +r.cpu_avg_pct.toFixed(1),
    ram: +r.ram_used_gb.toFixed(2),
    agents: r.agents_running,
    net_sent: +r.net_sent_mbs.toFixed(2),
    net_recv: +r.net_recv_mbs.toFixed(2),
  }));

  return (
    <AppShell>
      <div className="h-full overflow-y-auto bg-gray-950">
        {/* Header */}
        <div className="sticky top-0 z-10 flex items-center gap-3 px-6 py-3 border-b border-gray-800 bg-gray-950">
          <Activity size={18} className="text-blue-400" />
          <h1 className="text-white font-semibold text-base flex-1">Metrics History</h1>

          {/* Range selector */}
          <div className="flex items-center gap-1 bg-gray-800 rounded-lg p-0.5">
            {RANGES.map(({ label, value }) => (
              <button
                key={value}
                onClick={() => setRange(value)}
                className={`px-3 py-1.5 rounded-md text-xs font-semibold transition-colors ${
                  range === value
                    ? "bg-blue-600 text-white"
                    : "text-gray-400 hover:text-white"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <button
            onClick={() => fetchHistory(range)}
            disabled={loading}
            className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-gray-800 transition-colors"
            title="Refresh"
          >
            <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
          </button>

          <button
            onClick={() => {
              if (rows.length === 0) { toast.error("No data to export"); return; }
              exportCsv(rows, range);
              toast.success("CSV downloaded");
            }}
            disabled={rows.length === 0}
            className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-gray-800 text-gray-200 hover:bg-gray-700 transition-colors disabled:opacity-40"
          >
            <Download size={13} /> Export CSV
          </button>
        </div>

        <div className="p-6 space-y-6">
          {loading && rows.length === 0 && (
            <div className="flex items-center justify-center py-20">
              <Loader2 size={24} className="text-blue-400 animate-spin" />
            </div>
          )}

          {rows.length > 0 && (
            <>
              {/* Summary stats */}
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                {[
                  {
                    label: "Avg CPU",
                    value: `${(rows.reduce((s, r) => s + r.cpu_avg_pct, 0) / rows.length).toFixed(1)}%`,
                    color: "text-blue-400",
                  },
                  {
                    label: "Peak CPU",
                    value: `${Math.max(...rows.map((r) => r.cpu_avg_pct)).toFixed(1)}%`,
                    color: "text-red-400",
                  },
                  {
                    label: "Avg RAM",
                    value: `${(rows.reduce((s, r) => s + r.ram_used_gb, 0) / rows.length).toFixed(2)} GB`,
                    color: "text-purple-400",
                  },
                  {
                    label: "Data points",
                    value: rows.length.toLocaleString(),
                    color: "text-gray-300",
                  },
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
                    <defs>
                      <linearGradient id="cpuGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.4} />
                        <stop offset="95%" stopColor="#3b82f6" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                    <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#6b7280" }} interval="preserveStartEnd" />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: "#6b7280" }} unit="%" />
                    <Tooltip
                      contentStyle={{ backgroundColor: "#111827", border: "1px solid #374151", borderRadius: 8 }}
                      labelStyle={{ color: "#e5e7eb" }}
                    />
                    <Area type="monotone" dataKey="cpu" stroke="#3b82f6" fill="url(#cpuGrad)" strokeWidth={2} dot={false} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>

              {/* RAM + Agents charts */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
                  <h3 className="text-sm font-semibold text-gray-300 mb-4">RAM Used (GB)</h3>
                  <ResponsiveContainer width="100%" height={160}>
                    <AreaChart data={chartData}>
                      <defs>
                        <linearGradient id="ramGrad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#a855f7" stopOpacity={0.4} />
                          <stop offset="95%" stopColor="#a855f7" stopOpacity={0} />
                        </linearGradient>
                      </defs>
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

              {/* Network chart */}
              <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
                <h3 className="text-sm font-semibold text-gray-300 mb-4">Network I/O (MB/s)</h3>
                <ResponsiveContainer width="100%" height={160}>
                  <AreaChart data={chartData}>
                    <defs>
                      <linearGradient id="sentGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#f59e0b" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="#f59e0b" stopOpacity={0} />
                      </linearGradient>
                      <linearGradient id="recvGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#06b6d4" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="#06b6d4" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                    <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#6b7280" }} interval="preserveStartEnd" />
                    <YAxis tick={{ fontSize: 10, fill: "#6b7280" }} unit=" MB/s" />
                    <Tooltip contentStyle={{ backgroundColor: "#111827", border: "1px solid #374151", borderRadius: 8 }} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Area type="monotone" dataKey="net_sent" name="Sent" stroke="#f59e0b" fill="url(#sentGrad)" strokeWidth={1.5} dot={false} />
                    <Area type="monotone" dataKey="net_recv" name="Recv" stroke="#06b6d4" fill="url(#recvGrad)" strokeWidth={1.5} dot={false} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>

              {/* CPU Heatmap */}
              <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
                <CpuHeatmap rows={rows} />
              </div>

              {/* Per-agent breakdown */}
              <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
                <h3 className="text-sm font-semibold text-gray-300 mb-4">Per-Agent Breakdown (live)</h3>
                <AgentTable agents={agents} />
              </div>
            </>
          )}

          {!loading && rows.length === 0 && (
            <div className="flex flex-col items-center justify-center py-20">
              <Calendar size={40} className="text-gray-700 mb-4" />
              <p className="text-gray-600 text-sm">No metrics recorded in this range.</p>
              <p className="text-gray-700 text-xs mt-1">The metrics worker captures data every 60 seconds.</p>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
