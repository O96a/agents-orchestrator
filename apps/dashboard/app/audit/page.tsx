"use client";

/**
 * app/audit/page.tsx — Audit Log viewer with filters and export.
 * Issue #9: Audit Log & Activity Timeline
 */

import { useCallback, useEffect, useState } from "react";
import { Download, Filter, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import type { AuditLogEntry, AuditLogPage } from "@/lib/types";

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

const ACTOR_COLORS: Record<string, string> = {
  user:     "text-blue-400",
  system:   "text-gray-500",
  agent:    "text-green-400",
  pipeline: "text-purple-400",
};

export default function AuditPage() {
  const [entries, setEntries] = useState<AuditLogEntry[]>([]);
  const [total, setTotal]     = useState(0);
  const [fetching, setFetching] = useState(true);
  const [error, setError]     = useState<string | null>(null);

  // Filters
  const [actionFilter, setActionFilter]       = useState("");
  const [resourceFilter, setResourceFilter]   = useState("");
  const [offset, setOffset]                   = useState(0);
  const limit = 50;

  const fetchLogs = useCallback(async () => {
    setFetching(true);
    setError(null);
    try {
      const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
      if (actionFilter) params.set("action", actionFilter);
      if (resourceFilter) params.set("resource_type", resourceFilter);
      const page = await apiFetch<AuditLogPage>(`/audit/logs?${params}`);
      setEntries(page.items);
      setTotal(page.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit logs");
    } finally {
      setFetching(false);
    }
  }, [actionFilter, resourceFilter, offset]);

  useEffect(() => { fetchLogs(); }, [fetchLogs]);

  const handleExport = async (fmt: "json" | "csv") => {
    const params = new URLSearchParams({ fmt, limit: "10000" });
    if (actionFilter) params.set("action", actionFilter);
    if (resourceFilter) params.set("resource_type", resourceFilter);
    const url = `${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}/audit/export?${params}`;
    const token = localStorage.getItem("access_token");
    const res = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `audit_logs.${fmt}`;
    a.click();
  };

  return (
    <AppShell>
      <div className="p-8 max-w-7xl mx-auto space-y-6">
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div>
            <h1 className="text-2xl font-bold text-white">Audit Log</h1>
            <p className="text-sm text-gray-400 mt-1">
              {total.toLocaleString()} records
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => handleExport("json")}
              className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300 transition-colors"
            >
              <Download size={12} /> JSON
            </button>
            <button
              onClick={() => handleExport("csv")}
              className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300 transition-colors"
            >
              <Download size={12} /> CSV
            </button>
            <button
              onClick={fetchLogs}
              className="p-1.5 rounded-lg text-gray-500 hover:text-white hover:bg-gray-800 transition-colors"
            >
              <RefreshCw size={15} />
            </button>
          </div>
        </div>

        {/* Filters */}
        <div className="flex gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            <Filter size={13} className="text-gray-500" />
            <input
              type="text"
              placeholder="Filter by action…"
              value={actionFilter}
              onChange={(e) => { setActionFilter(e.target.value); setOffset(0); }}
              className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-1.5 text-sm text-gray-200 placeholder-gray-600 focus:outline-none focus:border-blue-500 w-44"
            />
          </div>
          <input
            type="text"
            placeholder="Filter by resource type…"
            value={resourceFilter}
            onChange={(e) => { setResourceFilter(e.target.value); setOffset(0); }}
            className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-1.5 text-sm text-gray-200 placeholder-gray-600 focus:outline-none focus:border-blue-500 w-52"
          />
        </div>

        {/* Table */}
        {error ? (
          <p className="text-red-400 text-sm">{error}</p>
        ) : (
          <div className="rounded-xl border border-gray-800 overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-800 bg-gray-900/80">
                  <th className="py-2.5 px-4 text-left text-xs text-gray-500 uppercase">Time</th>
                  <th className="py-2.5 px-4 text-left text-xs text-gray-500 uppercase">Actor</th>
                  <th className="py-2.5 px-4 text-left text-xs text-gray-500 uppercase">Action</th>
                  <th className="py-2.5 px-4 text-left text-xs text-gray-500 uppercase">Resource</th>
                  <th className="py-2.5 px-4 text-left text-xs text-gray-500 uppercase">IP</th>
                </tr>
              </thead>
              <tbody>
                {fetching ? (
                  Array.from({ length: 10 }).map((_, i) => (
                    <tr key={i} className="border-b border-gray-800">
                      <td colSpan={5} className="py-3 px-4">
                        <div className="h-4 bg-gray-800 rounded animate-pulse w-full" />
                      </td>
                    </tr>
                  ))
                ) : entries.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-10 text-center text-gray-600 text-sm">
                      No audit records found
                    </td>
                  </tr>
                ) : (
                  entries.map((e) => {
                    const color = ACTION_COLORS[e.action] ?? "bg-gray-800 text-gray-400";
                    const actorColor = ACTOR_COLORS[e.actor_type] ?? "text-gray-400";
                    return (
                      <tr key={e.id} className="border-b border-gray-800 hover:bg-gray-800/40 transition-colors">
                        <td className="py-2.5 px-4 text-gray-500 tabular-nums text-xs whitespace-nowrap">
                          {new Date(e.timestamp).toLocaleString()}
                        </td>
                        <td className={`py-2.5 px-4 text-xs font-medium ${actorColor}`}>
                          {e.actor_type}
                          {e.user_id && (
                            <span className="ml-1 text-gray-600 font-mono text-[10px]">
                              {e.user_id.slice(0, 8)}
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 px-4">
                          <span className={`px-2 py-0.5 rounded text-xs font-mono uppercase ${color}`}>
                            {e.action}
                          </span>
                        </td>
                        <td className="py-2.5 px-4 text-xs text-gray-400">
                          {e.resource_type && (
                            <span>
                              {e.resource_type}
                              {e.resource_id && (
                                <span className="ml-1 font-mono text-gray-600 text-[10px]">
                                  {e.resource_id.slice(0, 8)}
                                </span>
                              )}
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 px-4 text-xs text-gray-600 font-mono">
                          {e.ip_address ?? "—"}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        {!fetching && total > limit && (
          <div className="flex items-center justify-between text-xs text-gray-500">
            <span>
              Showing {offset + 1}–{Math.min(offset + limit, total)} of {total.toLocaleString()}
            </span>
            <div className="flex gap-2">
              <button
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - limit))}
                className="px-3 py-1 rounded bg-gray-800 hover:bg-gray-700 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                ← Prev
              </button>
              <button
                disabled={offset + limit >= total}
                onClick={() => setOffset(offset + limit)}
                className="px-3 py-1 rounded bg-gray-800 hover:bg-gray-700 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                Next →
              </button>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
