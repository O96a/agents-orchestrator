"use client";

/**
 * app/plugins/page.tsx — Plugin management dashboard page.
 * Phase 11, Task 11.8
 *
 * Displays all registered plugins with version info, description,
 * config schema preview, and toggle switches to enable/disable each plugin.
 */

import { useEffect, useState, useCallback } from "react";
import { toast } from "sonner";
import { Puzzle, RefreshCw, ChevronDown, ChevronRight } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

// ── Types ──────────────────────────────────────────────────────────────────────

interface PluginInfo {
  name: string;
  description: string | null;
  version: string;
  author: string;
  entry_point: string;
  enabled: boolean;
  config: Record<string, unknown>;
  schema: Record<string, unknown>;
}

interface PluginListResponse {
  plugins: PluginInfo[];
  total: number;
}

// ── Toggle switch ──────────────────────────────────────────────────────────────

function Toggle({ checked, onChange, disabled }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full transition-colors focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2 focus:ring-offset-gray-900 ${
        checked ? "bg-blue-600" : "bg-gray-700"
      } ${disabled ? "opacity-50 cursor-not-allowed" : ""}`}
    >
      <span
        className={`inline-block h-4 w-4 rounded-full bg-white shadow transition-transform ${
          checked ? "translate-x-6" : "translate-x-1"
        }`}
      />
    </button>
  );
}

// ── Schema preview ─────────────────────────────────────────────────────────────

function SchemaPreview({ schema }: { schema: Record<string, unknown> }) {
  const [open, setOpen] = useState(false);
  const hasProps =
    schema &&
    typeof schema === "object" &&
    "properties" in schema &&
    Object.keys(schema.properties as object).length > 0;

  if (!hasProps) return null;

  return (
    <div className="mt-3">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-1 text-xs text-gray-400 hover:text-gray-200 transition-colors"
      >
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        {open ? "Hide schema" : "View schema"}
      </button>
      {open && (
        <pre className="mt-2 text-xs bg-gray-900 border border-gray-700 rounded-lg p-3 overflow-x-auto text-gray-300 max-h-48">
          {JSON.stringify(schema, null, 2)}
        </pre>
      )}
    </div>
  );
}

// ── Plugin card ────────────────────────────────────────────────────────────────

function PluginCard({
  plugin,
  onToggle,
}: {
  plugin: PluginInfo;
  onToggle: (name: string, enabled: boolean) => void;
}) {
  const [toggling, setToggling] = useState(false);

  const handleToggle = async (enabled: boolean) => {
    setToggling(true);
    try {
      await apiFetch(`/plugins/${plugin.name}/toggle`, {
        method: "POST",
        body: JSON.stringify({ enabled }),
      });
      onToggle(plugin.name, enabled);
      toast.success(`Plugin "${plugin.name}" ${enabled ? "enabled" : "disabled"}`);
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Toggle failed");
    } finally {
      setToggling(false);
    }
  };

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl p-5 hover:border-gray-700 transition-colors">
      <div className="flex items-start justify-between gap-4">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-mono text-sm font-semibold text-blue-400">{plugin.name}</span>
            <span className="text-xs bg-gray-800 text-gray-400 px-2 py-0.5 rounded-full">v{plugin.version}</span>
            {plugin.author && plugin.author !== "agents-orchestrator" && (
              <span className="text-xs text-gray-500">by {plugin.author}</span>
            )}
          </div>
          {plugin.description && (
            <p className="mt-1 text-sm text-gray-400">{plugin.description}</p>
          )}
          {plugin.entry_point && (
            <p className="mt-1 text-xs text-gray-600 font-mono truncate">{plugin.entry_point}</p>
          )}
          <SchemaPreview schema={plugin.schema} />
        </div>
        <div className="shrink-0 pt-0.5">
          <Toggle checked={plugin.enabled} onChange={handleToggle} disabled={toggling} />
        </div>
      </div>
    </div>
  );
}

// ── Main page ──────────────────────────────────────────────────────────────────

export default function PluginsPage() {
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [reloading, setReloading] = useState(false);

  const fetchPlugins = useCallback(async () => {
    try {
      const data = await apiFetch<PluginListResponse>("/plugins");
      setPlugins(data.plugins);
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Failed to load plugins");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchPlugins();
  }, [fetchPlugins]);

  const handleToggle = (name: string, enabled: boolean) => {
    setPlugins((prev) => prev.map((p) => (p.name === name ? { ...p, enabled } : p)));
  };

  const handleReload = async () => {
    setReloading(true);
    try {
      await apiFetch("/plugins/reload", { method: "POST" });
      toast.success("Plugins reloaded from disk");
      await fetchPlugins();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Reload failed");
    } finally {
      setReloading(false);
    }
  };

  const enabled = plugins.filter((p) => p.enabled).length;
  const disabled = plugins.filter((p) => !p.enabled).length;

  return (
    <AppShell>
      <div className="p-6 space-y-6 max-w-4xl">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-white flex items-center gap-2">
              <Puzzle className="text-blue-400" size={24} />
              Plugins
            </h1>
            <p className="text-sm text-gray-400 mt-1">
              Manage built-in and custom plugins that extend agent capabilities.
            </p>
          </div>
          <button
            type="button"
            onClick={handleReload}
            disabled={reloading}
            className="flex items-center gap-2 px-4 py-2 bg-gray-800 hover:bg-gray-700 border border-gray-700 rounded-lg text-sm text-white transition-colors disabled:opacity-50"
          >
            <RefreshCw size={14} className={reloading ? "animate-spin" : ""} />
            {reloading ? "Reloading…" : "Reload plugins"}
          </button>
        </div>

        {/* Stats */}
        {!loading && plugins.length > 0 && (
          <div className="flex gap-4 text-sm">
            <span className="text-gray-400">
              <span className="text-white font-semibold">{plugins.length}</span> total
            </span>
            <span className="text-gray-400">
              <span className="text-green-400 font-semibold">{enabled}</span> enabled
            </span>
            {disabled > 0 && (
              <span className="text-gray-400">
                <span className="text-gray-500 font-semibold">{disabled}</span> disabled
              </span>
            )}
          </div>
        )}

        {/* Plugin list */}
        {loading ? (
          <div className="space-y-4">
            {[...Array(5)].map((_, i) => (
              <div key={i} className="bg-gray-900 border border-gray-800 rounded-xl p-5 animate-pulse h-20" />
            ))}
          </div>
        ) : plugins.length === 0 ? (
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-12 text-center">
            <Puzzle className="mx-auto mb-3 text-gray-600" size={40} />
            <p className="text-gray-400">No plugins loaded.</p>
            <p className="text-sm text-gray-600 mt-1">
              Add plugin files to the <code className="text-gray-400">plugins/</code> directory and click Reload.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {plugins.map((plugin) => (
              <PluginCard key={plugin.name} plugin={plugin} onToggle={handleToggle} />
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
