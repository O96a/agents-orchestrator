"use client";

/**
 * app/page.tsx — Dashboard overview / command center shell.
 */

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/hooks/useAuth";

export default function DashboardPage() {
  const { user, loading } = useAuth();
  const router = useRouter();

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

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {[
            { label: "Agents", value: "—", href: "/agents" },
            { label: "Pipelines", value: "—", href: "/pipelines" },
            { label: "Server Health", value: "—", href: "/metrics" },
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

        <div className="mt-8 p-6 rounded-xl border border-gray-800 bg-gray-900">
          <p className="text-gray-400 text-sm">
            Phase 1 Foundation complete. Orchestrator, Agents, Pipelines and more coming in later phases.
          </p>
        </div>
      </div>
    </main>
  );
}
