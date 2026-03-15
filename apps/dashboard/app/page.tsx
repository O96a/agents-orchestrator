"use client";

/**
 * app/page.tsx — Dashboard overview / command center shell.
 */

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/hooks/useAuth";
import { useWebSocket } from "@/hooks/useWebSocket";
import { useServerMetrics, useMetricsConnected } from "@/hooks/useServerMetrics";

function MiniResourceBar({ label, pct, color }: { label: string; pct: number; color: string }) {
  return (
    <div className="flex items-center gap-2 text-xs">
      <span className="text-gray-500 w-10 shrink-0">{label}</span>
      <div className="flex-1 h-1.5 bg-gray-800 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full ${color} transition-all duration-500`}
          style={{ width: `${Math.min(pct, 100)}%` }}
        />
      </div>
      <span className="text-gray-400 font-mono w-10 text-right">{pct.toFixed(0)}%</span>
    </div>
  );
}

function ServerResourceStrip() {
  const server = useServerMetrics();
  const connected = useMetricsConnected();

  if (!server) {
    return (
      <div className="flex items-center gap-2 text-xs text-gray-600">
        <span className={`w-1.5 h-1.5 rounded-full ${connected ? "bg-yellow-500 animate-pulse" : "bg-gray-700"}`} />
        {connected ? "Waiting for metrics…" : "Connecting…"}
      </div>
    );
  }

  const ramPct = server.memory.total_gb > 0
    ? (server.memory.used_gb / server.memory.total_gb) * 100
    : 0;
  const diskPct = server.disk.total_gb > 0
    ? (server.disk.used_gb / server.disk.total_gb) * 100
    : 0;

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between mb-1">
        <span className="text-xs text-gray-500">Live server metrics</span>
        <span className="flex items-center gap-1 text-xs text-green-400">
          <span className="w-1.5 h-1.5 rounded-full bg-green-500 animate-pulse" />
          Live
        </span>
      </div>
      <MiniResourceBar
        label="CPU"
        pct={server.cpu.total}
        color={server.cpu.total > 80 ? "bg-red-500" : server.cpu.total > 60 ? "bg-yellow-500" : "bg-green-500"}
      />
      <MiniResourceBar
        label="RAM"
        pct={ramPct}
        color={ramPct > 85 ? "bg-red-500" : ramPct > 65 ? "bg-yellow-500" : "bg-blue-500"}
      />
      <MiniResourceBar
        label="Disk"
        pct={diskPct}
        color={diskPct > 90 ? "bg-red-500" : diskPct > 70 ? "bg-yellow-500" : "bg-teal-500"}
      />
    </div>
  );
}

export default function DashboardPage() {
  const { user, loading } = useAuth();
  const router = useRouter();
  useWebSocket(); // start WS connection

  useEffect(() => {
    if (!loading && !user) {
      router.push("/login");
    }
  }, [loading, user, router]);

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
      <div className="max-w-4xl mx-auto">
        <header className="mb-8 flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-white">Agentic Lab</h1>
            <p className="text-sm text-gray-400 mt-1">Agent Operations Platform</p>
          </div>
          <div className="text-right">
            <p className="text-sm text-gray-300">{user.display_name}</p>
            <span className="text-xs px-2 py-0.5 rounded-full bg-blue-900 text-blue-300 font-medium uppercase">
              {user.role}
            </span>
          </div>
        </header>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          {[
            { label: "Agents", value: "—", href: "/agents" },
            { label: "Pipelines", value: "—", href: "/pipelines" },
            { label: "Server Health", value: "—", href: "/metrics" },
            { label: "Orchestrator", value: "AI", href: "/orchestrator" },
          ].map((card) => (
            <a
              key={card.label}
              href={card.href}
              className="block p-6 rounded-xl border border-gray-800 bg-gray-900 hover:border-gray-600 transition-colors"
            >
              <p className="text-sm text-gray-400">{card.label}</p>
              <p className="text-3xl font-bold text-white mt-2">{card.value}</p>
            </a>
          ))}
        </div>

        {/* Live server resource strip */}
        <div className="mt-6 p-5 rounded-xl border border-gray-800 bg-gray-900">
          <ServerResourceStrip />
        </div>

        <div className="mt-4 p-6 rounded-xl border border-gray-800 bg-gray-900">
          <p className="text-gray-400 text-sm">
            Phase 4 Intelligent Orchestrator active — AI-powered agent management and task decomposition.{" "}
            <a href="/orchestrator" className="text-blue-400 hover:underline">Open Orchestrator →</a>
          </p>
        </div>

        <div className="mt-4 p-6 rounded-xl border border-gray-800 bg-gray-900">
          <p className="text-gray-400 text-sm">
            Phase 3 Resource Intelligence active — live metrics streaming every second.{" "}
            <a href="/metrics" className="text-blue-400 hover:underline">View full metrics →</a>
          </p>
        </div>
      </div>
    </main>
  );
}
