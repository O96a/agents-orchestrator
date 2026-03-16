"use client";

/**
 * app/settings/page.tsx — Settings page: spawn defaults, resource thresholds,
 * Ollama config with auto-discovery, channel toggles, theme, backup controls.
 * Phase 5, Task 5.10
 */

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Save, RotateCcw, Settings, Search, Loader2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

// ── Types ──────────────────────────────────────────────────────────────────────

interface SpawnDefaults {
  default_mode: string;
  default_persistence: string;
  default_memory: string;
  default_cpu: string;
}

interface ResourceThresholds {
  max_agents: number;
  min_free_ram_mb: number;
  max_cpu_load_pct: number;
  min_free_disk_gb: number;
}

interface OllamaConfig {
  host: string;
  orchestrator_model: string;
  agent_model: string;
  fallback_model: string;
  timeout: number;
}

interface ChannelToggles {
  whatsapp_enabled: boolean;
  telegram_enabled: boolean;
  webhook_enabled: boolean;
}

interface DashboardPreferences {
  default_theme: string;
  metrics_refresh_interval_s: number;
  alert_heartbeat_timeout_s: number;
}

interface SystemSettings {
  spawn_defaults: SpawnDefaults;
  resource_thresholds: ResourceThresholds;
  ollama: OllamaConfig;
  channels: ChannelToggles;
  dashboard: DashboardPreferences;
}

// ── Field helpers ──────────────────────────────────────────────────────────────

function SectionTitle({ title }: { title: string }) {
  return (
    <h2 className="text-sm font-semibold text-gray-300 uppercase tracking-wider border-b border-gray-800 pb-2 mb-4">
      {title}
    </h2>
  );
}

function Field({ label, description, children }: { label: string; description?: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="flex-1">
        <p className="text-sm text-gray-300">{label}</p>
        {description && <p className="text-xs text-gray-500 mt-0.5">{description}</p>}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

function TextInput({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder?: string }) {
  return (
    <input
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      className="w-48 bg-gray-800 border border-gray-700 rounded-lg px-3 py-1.5 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-blue-500"
    />
  );
}

function NumberInput({ value, onChange, min, max }: { value: number; onChange: (v: number) => void; min?: number; max?: number }) {
  return (
    <input
      type="number"
      value={value}
      min={min}
      max={max}
      onChange={(e) => onChange(Number(e.target.value))}
      className="w-24 bg-gray-800 border border-gray-700 rounded-lg px-3 py-1.5 text-sm text-white focus:outline-none focus:border-blue-500"
    />
  );
}

function Toggle({ checked, onChange }: { checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <button
      onClick={() => onChange(!checked)}
      className={`relative w-10 h-5 rounded-full transition-colors ${checked ? "bg-blue-600" : "bg-gray-700"}`}
    >
      <span
        className={`absolute top-0.5 left-0.5 w-4 h-4 rounded-full bg-white transition-transform ${checked ? "translate-x-5" : "translate-x-0"}`}
      />
    </button>
  );
}

function SelectInput({ value, onChange, options }: { value: string; onChange: (v: string) => void; options: string[] }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-1.5 text-sm text-white focus:outline-none focus:border-blue-500"
    >
      {options.map((o) => <option key={o} value={o}>{o}</option>)}
    </select>
  );
}

// Model combo: dropdown from discovered models + manual text fallback
function ModelSelect({
  value,
  onChange,
  models,
  placeholder,
}: {
  value: string;
  onChange: (v: string) => void;
  models: string[];
  placeholder?: string;
}) {
  const [manual, setManual] = useState(false);
  
  useEffect(() => {
    // If value isn't in the list switch to manual mode
    if (models.length > 0 && !models.includes(value)) setManual(true);
  }, [models, value]);

  if (models.length === 0 || manual) {
    return (
      <div className="flex items-center gap-1">
        <input
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className="w-44 bg-gray-800 border border-gray-700 rounded-lg px-3 py-1.5 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-blue-500"
        />
        {models.length > 0 && (
          <button
            onClick={() => setManual(false)}
            className="text-xs text-blue-400 hover:text-blue-300"
            title="Pick from discovered"
          >
            ↩
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="flex items-center gap-1">
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-44 bg-gray-800 border border-gray-700 rounded-lg px-3 py-1.5 text-sm text-white focus:outline-none focus:border-blue-500"
      >
        {!models.includes(value) && <option value={value}>{value}</option>}
        {models.map((m) => <option key={m} value={m}>{m}</option>)}
      </select>
      <button
        onClick={() => setManual(true)}
        className="text-xs text-gray-500 hover:text-gray-300"
        title="Enter model name manually"
      >
        ✎
      </button>
    </div>
  );
}

// ── Main page ──────────────────────────────────────────────────────────────────

export default function SettingsPage() {
  const [settings, setSettings] = useState<SystemSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [discoveredModels, setDiscoveredModels] = useState<string[]>([]);
  const [discovering, setDiscovering] = useState(false);

  const patch = <K extends keyof SystemSettings>(section: K, value: SystemSettings[K]) => {
    setSettings((prev) => prev ? { ...prev, [section]: value } : prev);
  };

  const discoverModels = async () => {
    setDiscovering(true);
    try {
      const models = await apiFetch<string[]>("/agents/models/available");
      if (models.length === 0) {
        toast.warning("No models found. Is the Ollama host reachable?");
      } else {
        setDiscoveredModels(models);
        toast.success(`Discovered ${models.length} model${models.length !== 1 ? "s" : ""}`);
      }
    } catch {
      toast.error("Failed to discover models — check Ollama host URL");
    } finally {
      setDiscovering(false);
    }
  };

  useEffect(() => {
    apiFetch<SystemSettings>("/settings")
      .then(setSettings)
      .catch(() => toast.error("Failed to load settings"))
      .finally(() => setLoading(false));
  }, []);

  const save = async () => {
    if (!settings) return;
    setSaving(true);
    try {
      const updated = await apiFetch<SystemSettings>("/settings", {
        method: "PUT",
        body: JSON.stringify(settings),
      });
      setSettings(updated);
      toast.success("Settings saved");
    } catch (err) {
      toast.error("Save failed", { description: err instanceof Error ? err.message : String(err) });
    } finally {
      setSaving(false);
    }
  };

  const reset = async () => {
    setSaving(true);
    try {
      const defaults = await apiFetch<SystemSettings>("/settings/reset", { method: "POST" });
      setSettings(defaults);
      toast.success("Settings reset to defaults");
    } catch (err) {
      toast.error("Reset failed", { description: err instanceof Error ? err.message : String(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppShell>
      <div className="p-8 max-w-3xl mx-auto">
        {/* Header */}
        <div className="flex items-center justify-between mb-8">
          <div className="flex items-center gap-3">
            <Settings size={20} className="text-gray-400" />
            <h1 className="text-2xl font-bold text-white">Settings</h1>
          </div>
          <div className="flex gap-2">
            <button
              onClick={reset}
              disabled={saving}
              className="flex items-center gap-1.5 text-sm px-3 py-1.5 bg-gray-700 hover:bg-gray-600 text-gray-300 rounded-lg transition-colors disabled:opacity-50"
            >
              <RotateCcw size={14} />
              Reset Defaults
            </button>
            <button
              onClick={save}
              disabled={saving || loading || !settings}
              className="flex items-center gap-1.5 text-sm px-3 py-1.5 bg-blue-600 hover:bg-blue-500 text-white rounded-lg transition-colors disabled:opacity-50"
            >
              <Save size={14} />
              {saving ? "Saving…" : "Save Changes"}
            </button>
          </div>
        </div>

        {loading ? (
          <div className="space-y-4">
            {[1, 2, 3].map((i) => <div key={i} className="h-32 bg-gray-900 rounded-xl animate-pulse" />)}
          </div>
        ) : settings ? (
          <div className="space-y-8">
            {/* Spawn Defaults */}
            <section className="bg-gray-900 rounded-xl border border-gray-800 p-6 space-y-4">
              <SectionTitle title="Spawn Defaults" />
              <Field label="Default mode" description="Container isolation mode for new agents">
                <SelectInput
                  value={settings.spawn_defaults.default_mode}
                  onChange={(v) => patch("spawn_defaults", { ...settings.spawn_defaults, default_mode: v })}
                  options={["isolated", "collaborative"]}
                />
              </Field>
              <Field label="Default persistence">
                <SelectInput
                  value={settings.spawn_defaults.default_persistence}
                  onChange={(v) => patch("spawn_defaults", { ...settings.spawn_defaults, default_persistence: v })}
                  options={["stateful", "ephemeral"]}
                />
              </Field>
              <Field label="Default memory limit">
                <TextInput
                  value={settings.spawn_defaults.default_memory}
                  onChange={(v) => patch("spawn_defaults", { ...settings.spawn_defaults, default_memory: v })}
                  placeholder="512m"
                />
              </Field>
              <Field label="Default CPU cores">
                <TextInput
                  value={settings.spawn_defaults.default_cpu}
                  onChange={(v) => patch("spawn_defaults", { ...settings.spawn_defaults, default_cpu: v })}
                  placeholder="0.5"
                />
              </Field>
            </section>

            {/* Resource Thresholds */}
            <section className="bg-gray-900 rounded-xl border border-gray-800 p-6 space-y-4">
              <SectionTitle title="Resource Guard Thresholds" />
              <Field label="Max concurrent agents">
                <NumberInput
                  value={settings.resource_thresholds.max_agents}
                  onChange={(v) => patch("resource_thresholds", { ...settings.resource_thresholds, max_agents: v })}
                  min={1} max={100}
                />
              </Field>
              <Field label="Min free RAM (MB)" description="Block spawn below this threshold">
                <NumberInput
                  value={settings.resource_thresholds.min_free_ram_mb}
                  onChange={(v) => patch("resource_thresholds", { ...settings.resource_thresholds, min_free_ram_mb: v })}
                  min={128}
                />
              </Field>
              <Field label="Max CPU load (%)" description="Block spawn above this CPU usage">
                <NumberInput
                  value={settings.resource_thresholds.max_cpu_load_pct}
                  onChange={(v) => patch("resource_thresholds", { ...settings.resource_thresholds, max_cpu_load_pct: v })}
                  min={10} max={100}
                />
              </Field>
              <Field label="Min free disk (GB)">
                <NumberInput
                  value={settings.resource_thresholds.min_free_disk_gb}
                  onChange={(v) => patch("resource_thresholds", { ...settings.resource_thresholds, min_free_disk_gb: v })}
                  min={1}
                />
              </Field>
            </section>

            {/* Ollama */}
            <section className="bg-gray-900 rounded-xl border border-gray-800 p-6 space-y-4">
              <SectionTitle title="Ollama / LLM Configuration" />
              <Field
                label="Ollama host URL"
                description="Base URL for your Ollama or compatible API endpoint"
              >
                <div className="flex items-center gap-2">
                  <TextInput
                    value={settings.ollama.host}
                    onChange={(v) => patch("ollama", { ...settings.ollama, host: v })}
                    placeholder="https://api.ollama.com"
                  />
                  <button
                    onClick={discoverModels}
                    disabled={discovering}
                    title="Auto-discover available models from the configured host"
                    className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-blue-700 hover:bg-blue-600 text-white transition-colors disabled:opacity-50 whitespace-nowrap"
                  >
                    {discovering ? (
                      <Loader2 size={12} className="animate-spin" />
                    ) : (
                      <Search size={12} />
                    )}
                    {discovering ? "Discovering…" : "Discover Models"}
                  </button>
                </div>
              </Field>
              {discoveredModels.length > 0 && (
                <div className="text-xs text-gray-500 bg-gray-800/50 rounded-lg px-3 py-2">
                  Found {discoveredModels.length} model{discoveredModels.length !== 1 ? "s" : ""}:&nbsp;
                  <span className="text-gray-300">{discoveredModels.join(", ")}</span>
                </div>
              )}
              <Field label="Orchestrator model" description="Model used by the orchestrator chat">
                <ModelSelect
                  value={settings.ollama.orchestrator_model}
                  onChange={(v) => patch("ollama", { ...settings.ollama, orchestrator_model: v })}
                  models={discoveredModels}
                  placeholder="llama3.2"
                />
              </Field>
              <Field label="Agent model" description="Model used by agent workers for tasks">
                <ModelSelect
                  value={settings.ollama.agent_model}
                  onChange={(v) => patch("ollama", { ...settings.ollama, agent_model: v })}
                  models={discoveredModels}
                  placeholder="llama3.2"
                />
              </Field>
              <Field label="Fallback model" description="Secondary model when primary fails">
                <ModelSelect
                  value={settings.ollama.fallback_model}
                  onChange={(v) => patch("ollama", { ...settings.ollama, fallback_model: v })}
                  models={discoveredModels}
                  placeholder="mistral"
                />
              </Field>
              <Field label="Request timeout (s)">
                <NumberInput
                  value={settings.ollama.timeout}
                  onChange={(v) => patch("ollama", { ...settings.ollama, timeout: v })}
                  min={5} max={300}
                />
              </Field>
            </section>

            {/* Channel toggles */}
            <section className="bg-gray-900 rounded-xl border border-gray-800 p-6 space-y-4">
              <SectionTitle title="Channel Integrations" />
              <Field label="WhatsApp" description="Enable WhatsApp sidecar integration">
                <Toggle
                  checked={settings.channels.whatsapp_enabled}
                  onChange={(v) => patch("channels", { ...settings.channels, whatsapp_enabled: v })}
                />
              </Field>
              <Field label="Telegram" description="Enable Telegram bot integration">
                <Toggle
                  checked={settings.channels.telegram_enabled}
                  onChange={(v) => patch("channels", { ...settings.channels, telegram_enabled: v })}
                />
              </Field>
              <Field label="Webhooks" description="Enable inbound webhook endpoint">
                <Toggle
                  checked={settings.channels.webhook_enabled}
                  onChange={(v) => patch("channels", { ...settings.channels, webhook_enabled: v })}
                />
              </Field>
            </section>

            {/* Dashboard preferences */}
            <section className="bg-gray-900 rounded-xl border border-gray-800 p-6 space-y-4">
              <SectionTitle title="Dashboard Preferences" />
              <Field label="Default theme">
                <SelectInput
                  value={settings.dashboard.default_theme}
                  onChange={(v) => patch("dashboard", { ...settings.dashboard, default_theme: v })}
                  options={["dark", "light"]}
                />
              </Field>
              <Field label="Heartbeat alert timeout (s)" description="Alert when agent heartbeat is older than this">
                <NumberInput
                  value={settings.dashboard.alert_heartbeat_timeout_s}
                  onChange={(v) => patch("dashboard", { ...settings.dashboard, alert_heartbeat_timeout_s: v })}
                  min={10}
                />
              </Field>
            </section>
          </div>
        ) : (
          <p className="text-gray-400 text-sm">Failed to load settings.</p>
        )}
      </div>
    </AppShell>
  );
}
