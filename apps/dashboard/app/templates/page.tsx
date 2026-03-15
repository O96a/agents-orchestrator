"use client";

/**
 * app/templates/page.tsx — Template browser: card grid with category filter.
 * Task 2.13
 */

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/hooks/useAuth";
import { apiFetch } from "@/lib/api";
import type { TemplateDetailResponse, TemplateResponse } from "@/lib/types";

const CATEGORY_COLORS: Record<string, string> = {
  development: "bg-blue-900 text-blue-300",
  research: "bg-purple-900 text-purple-300",
  marketplace: "bg-yellow-900 text-yellow-300",
  utility: "bg-gray-700 text-gray-300",
  general: "bg-gray-700 text-gray-300",
};

const NETWORK_MODE_COLORS: Record<string, string> = {
  isolated: "bg-red-900 text-red-300",
  collaborative: "bg-green-900 text-green-300",
};

function Badge({ label, colorClass }: { label: string; colorClass: string }) {
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full font-medium uppercase ${colorClass}`}>
      {label}
    </span>
  );
}

function TemplateDetailModal({
  template,
  onClose,
  onSpawn,
}: {
  template: TemplateDetailResponse;
  onClose: () => void;
  onSpawn: (t: TemplateResponse) => void;
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70">
      <div className="bg-gray-900 border border-gray-700 rounded-xl w-full max-w-2xl mx-4 p-6 overflow-y-auto max-h-[90vh]">
        <div className="flex items-start justify-between mb-4">
          <div>
            <h2 className="text-xl font-bold text-white">{template.displayName}</h2>
            <p className="text-sm text-gray-400 mt-1">{template.description}</p>
          </div>
          <button onClick={onClose} className="text-gray-500 hover:text-white ml-4 text-xl">✕</button>
        </div>

        <div className="flex flex-wrap gap-2 mb-4">
          <Badge
            label={template.category}
            colorClass={CATEGORY_COLORS[template.category] ?? "bg-gray-700 text-gray-300"}
          />
          <Badge
            label={template.network_mode}
            colorClass={NETWORK_MODE_COLORS[template.network_mode] ?? "bg-gray-700 text-gray-300"}
          />
          <Badge label={`v${template.version}`} colorClass="bg-gray-800 text-gray-400" />
        </div>

        <div className="grid grid-cols-2 gap-3 mb-4 text-sm">
          <div className="bg-gray-800 rounded-lg p-3">
            <p className="text-gray-500 text-xs uppercase mb-1">Memory</p>
            <p className="text-white font-mono">{template.memory}</p>
          </div>
          <div className="bg-gray-800 rounded-lg p-3">
            <p className="text-gray-500 text-xs uppercase mb-1">CPU</p>
            <p className="text-white font-mono">{template.cpu} core(s)</p>
          </div>
        </div>

        {template.tags.length > 0 && (
          <div className="flex flex-wrap gap-1 mb-4">
            {template.tags.map((tag) => (
              <span key={tag} className="text-xs px-2 py-0.5 bg-gray-800 text-gray-400 rounded">
                #{tag}
              </span>
            ))}
          </div>
        )}

        <details className="mb-4">
          <summary className="text-sm text-gray-400 cursor-pointer hover:text-gray-200">
            View raw YAML spec
          </summary>
          <pre className="mt-2 text-xs bg-gray-800 text-green-300 p-4 rounded-lg overflow-x-auto">
            {JSON.stringify(template.raw, null, 2)}
          </pre>
        </details>

        <div className="flex gap-3">
          <button
            onClick={() => onSpawn(template)}
            className="flex-1 px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-lg font-medium transition-colors"
          >
            Spawn Agent
          </button>
          <button
            onClick={onClose}
            className="px-4 py-2 bg-gray-700 hover:bg-gray-600 text-white rounded-lg transition-colors"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}

function SpawnDialog({
  template,
  onClose,
  onSuccess,
}: {
  template: TemplateResponse;
  onClose: () => void;
  onSuccess: () => void;
}) {
  const [name, setName] = useState(`${template.name}-1`);
  const [mode, setMode] = useState<"isolated" | "collaborative">(
    template.network_mode as "isolated" | "collaborative"
  );
  const [count, setCount] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSpawn = async () => {
    setLoading(true);
    setError(null);
    try {
      for (let i = 0; i < count; i++) {
        await apiFetch("/agents", {
          method: "POST",
          body: JSON.stringify({
            name: count > 1 ? `${name}-${i + 1}` : name,
            template_name: template.name,
            mode,
            count: 1,
            config_override: {},
          }),
        });
      }
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Spawn failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70">
      <div className="bg-gray-900 border border-gray-700 rounded-xl w-full max-w-md mx-4 p-6">
        <h2 className="text-xl font-bold text-white mb-1">Spawn Agent</h2>
        <p className="text-sm text-gray-400 mb-5">
          Template: <span className="text-blue-400">{template.displayName}</span>
        </p>

        <div className="space-y-4">
          <div>
            <label className="block text-sm text-gray-400 mb-1">Agent name</label>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full bg-gray-800 border border-gray-700 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-blue-500"
              placeholder="my-agent"
            />
          </div>

          <div>
            <label className="block text-sm text-gray-400 mb-1">Network mode</label>
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as "isolated" | "collaborative")}
              className="w-full bg-gray-800 border border-gray-700 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-blue-500"
            >
              <option value="isolated">Isolated (no network)</option>
              <option value="collaborative">Collaborative (shared bridge)</option>
            </select>
          </div>

          <div>
            <label className="block text-sm text-gray-400 mb-1">Count (1–10)</label>
            <input
              type="number"
              min={1}
              max={10}
              value={count}
              onChange={(e) => setCount(Number(e.target.value))}
              className="w-full bg-gray-800 border border-gray-700 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-blue-500"
            />
          </div>

          {error && (
            <p className="text-sm text-red-400 bg-red-950 border border-red-800 rounded-lg px-3 py-2">
              {error}
            </p>
          )}
        </div>

        <div className="flex gap-3 mt-6">
          <button
            onClick={handleSpawn}
            disabled={loading || !name.trim()}
            className="flex-1 px-4 py-2 bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white rounded-lg font-medium transition-colors"
          >
            {loading ? "Spawning…" : `Spawn ${count > 1 ? count + " agents" : "agent"}`}
          </button>
          <button
            onClick={onClose}
            className="px-4 py-2 bg-gray-700 hover:bg-gray-600 text-white rounded-lg transition-colors"
          >
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}

export default function TemplatesPage() {
  const { user, loading } = useAuth();
  const router = useRouter();

  const [templates, setTemplates] = useState<TemplateResponse[]>([]);
  const [fetching, setFetching] = useState(true);
  const [category, setCategory] = useState<string>("all");
  const [detail, setDetail] = useState<TemplateDetailResponse | null>(null);
  const [spawnTarget, setSpawnTarget] = useState<TemplateResponse | null>(null);
  const [spawnSuccess, setSpawnSuccess] = useState(false);

  useEffect(() => {
    if (!loading && !user) router.push("/login");
  }, [loading, user, router]);

  useEffect(() => {
    if (!user) return;
    apiFetch<TemplateResponse[]>("/templates")
      .then(setTemplates)
      .finally(() => setFetching(false));
  }, [user]);

  const categories = ["all", ...Array.from(new Set(templates.map((t) => t.category)))];

  const displayed =
    category === "all" ? templates : templates.filter((t) => t.category === category);

  const openDetail = async (name: string) => {
    try {
      const d = await apiFetch<TemplateDetailResponse>(`/templates/${name}`);
      setDetail(d);
    } catch {
      // ignore
    }
  };

  if (loading || fetching) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-950">
        <p className="text-gray-400">Loading templates…</p>
      </div>
    );
  }

  if (!user) return null;

  return (
    <main className="min-h-screen bg-gray-950 p-8">
      <div className="max-w-6xl mx-auto">
        <header className="mb-6 flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-white">Template Browser</h1>
            <p className="text-sm text-gray-400 mt-1">
              {templates.length} built-in agent template{templates.length !== 1 ? "s" : ""}
            </p>
          </div>
          <a href="/" className="text-sm text-gray-400 hover:text-white">← Dashboard</a>
        </header>

        {spawnSuccess && (
          <div className="mb-4 px-4 py-3 bg-green-900 border border-green-700 text-green-300 rounded-lg text-sm">
            Agent spawned successfully!{" "}
            <a href="/agents" className="underline">View agents →</a>
          </div>
        )}

        {/* Category filter */}
        <div className="flex flex-wrap gap-2 mb-6">
          {categories.map((cat) => (
            <button
              key={cat}
              onClick={() => setCategory(cat)}
              className={`px-3 py-1 rounded-full text-sm font-medium capitalize transition-colors ${
                category === cat
                  ? "bg-blue-600 text-white"
                  : "bg-gray-800 text-gray-400 hover:bg-gray-700"
              }`}
            >
              {cat}
            </button>
          ))}
        </div>

        {/* Card grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {displayed.map((t) => (
            <div
              key={t.name}
              className="bg-gray-900 border border-gray-800 rounded-xl p-5 hover:border-gray-600 transition-colors flex flex-col"
            >
              <div className="flex items-center gap-3 mb-3">
                <span className="text-2xl">🤖</span>
                <div>
                  <p className="font-semibold text-white text-sm leading-tight">{t.displayName}</p>
                  <span
                    className={`text-xs px-1.5 py-0.5 rounded font-medium ${
                      CATEGORY_COLORS[t.category] ?? "bg-gray-700 text-gray-300"
                    }`}
                  >
                    {t.category}
                  </span>
                </div>
              </div>

              <p className="text-xs text-gray-400 flex-1 mb-3 leading-relaxed">
                {t.description}
              </p>

              <div className="flex flex-wrap gap-1 mb-3">
                <span
                  className={`text-xs px-1.5 py-0.5 rounded ${
                    NETWORK_MODE_COLORS[t.network_mode] ?? "bg-gray-700 text-gray-300"
                  }`}
                >
                  {t.network_mode}
                </span>
                <span className="text-xs px-1.5 py-0.5 rounded bg-gray-800 text-gray-400">
                  {t.memory}
                </span>
                <span className="text-xs px-1.5 py-0.5 rounded bg-gray-800 text-gray-400">
                  {t.cpu} CPU
                </span>
              </div>

              <div className="flex gap-2 mt-auto">
                <button
                  onClick={() => openDetail(t.name)}
                  className="flex-1 text-xs px-3 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-300 rounded-lg transition-colors"
                >
                  View YAML
                </button>
                <button
                  onClick={() => setSpawnTarget(t)}
                  className="flex-1 text-xs px-3 py-1.5 bg-blue-700 hover:bg-blue-600 text-white rounded-lg transition-colors"
                >
                  Spawn
                </button>
              </div>
            </div>
          ))}
        </div>

        {displayed.length === 0 && (
          <div className="text-center py-16 text-gray-500">
            No templates in category &ldquo;{category}&rdquo;.
          </div>
        )}
      </div>

      {detail && (
        <TemplateDetailModal
          template={detail}
          onClose={() => setDetail(null)}
          onSpawn={(t) => {
            setDetail(null);
            setSpawnTarget(t);
          }}
        />
      )}

      {spawnTarget && (
        <SpawnDialog
          template={spawnTarget}
          onClose={() => setSpawnTarget(null)}
          onSuccess={() => {
            setSpawnTarget(null);
            setSpawnSuccess(true);
            setTimeout(() => setSpawnSuccess(false), 5000);
          }}
        />
      )}
    </main>
  );
}
