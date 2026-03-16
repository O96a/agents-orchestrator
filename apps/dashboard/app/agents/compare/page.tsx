"use client";

/**
 * app/agents/compare/page.tsx — Side-by-side model comparison.
 * Phase 9, Task 9.9
 *
 * Lets the admin submit a prompt and run it against multiple Ollama models
 * simultaneously, displaying results side-by-side.
 */

import { useState, useCallback } from "react";
import { toast } from "sonner";
import { Play, Plus, X, Zap, Timer, AlertTriangle, Loader2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import type { ModelCompareResult } from "@/lib/types";

// ── Known Ollama models (user can also type custom model names) ───────────────

const PRESET_MODELS = [
  "llama3.2",
  "llama3.1",
  "mistral",
  "mixtral",
  "codellama",
  "deepseek-coder",
  "phi3",
  "gemma2",
  "qwen2.5",
];

// ── Result card ───────────────────────────────────────────────────────────────

function ResultCard({ result }: { result: ModelCompareResult }) {
  const hasError = !!result.error;
  return (
    <div className={`flex flex-col border rounded-xl overflow-hidden ${hasError ? "border-red-800" : "border-gray-700"}`}>
      <div className={`flex items-center justify-between px-4 py-2.5 shrink-0 ${hasError ? "bg-red-950/40" : "bg-gray-800"}`}>
        <div className="flex items-center gap-2">
          <Zap size={13} className={hasError ? "text-red-400" : "text-blue-400"} />
          <span className="text-sm font-semibold text-white font-mono">{result.model}</span>
        </div>
        <div className="flex items-center gap-3 text-xs text-gray-500">
          <span className="flex items-center gap-1">
            <Timer size={11} />
            {(result.duration_ms / 1000).toFixed(2)}s
          </span>
        </div>
      </div>
      <div className="flex-1 overflow-y-auto p-4 bg-gray-950 text-sm text-gray-200 leading-relaxed min-h-[200px] max-h-[500px]">
        {hasError ? (
          <div className="flex items-start gap-2 text-red-400">
            <AlertTriangle size={14} className="shrink-0 mt-0.5" />
            <span>{result.error}</span>
          </div>
        ) : (
          <p className="whitespace-pre-wrap">{result.output}</p>
        )}
      </div>
    </div>
  );
}

// ── Loading card placeholder ──────────────────────────────────────────────────

function LoadingCard({ model }: { model: string }) {
  return (
    <div className="flex flex-col border border-gray-700 rounded-xl overflow-hidden">
      <div className="flex items-center gap-2 px-4 py-2.5 bg-gray-800">
        <Loader2 size={13} className="text-yellow-400 animate-spin" />
        <span className="text-sm font-semibold text-white font-mono">{model}</span>
      </div>
      <div className="flex-1 flex items-center justify-center p-8 bg-gray-950 min-h-[200px] text-gray-600 text-sm">
        Running…
      </div>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function ModelComparePage() {
  const [prompt, setPrompt] = useState("");
  const [selectedModels, setSelectedModels] = useState<string[]>(["llama3.2", "mistral"]);
  const [customModel, setCustomModel] = useState("");
  const [results, setResults] = useState<ModelCompareResult[]>([]);
  const [loadingModels, setLoadingModels] = useState<Set<string>>(new Set());
  const [hasRun, setHasRun] = useState(false);

  const addModel = (m: string) => {
    if (!m.trim()) return;
    if (!selectedModels.includes(m.trim())) {
      setSelectedModels((prev) => [...prev, m.trim()]);
    }
    setCustomModel("");
  };

  const removeModel = (m: string) => {
    setSelectedModels((prev) => prev.filter((x) => x !== m));
  };

  const handleCompare = useCallback(async () => {
    if (!prompt.trim()) { toast.error("Enter a prompt"); return; }
    if (selectedModels.length === 0) { toast.error("Select at least one model"); return; }

    setResults([]);
    setHasRun(true);
    setLoadingModels(new Set(selectedModels));

    // Run all models in parallel
    const runs = selectedModels.map(async (model): Promise<ModelCompareResult> => {
      const start = Date.now();
      try {
        // Use the orchestrator endpoint with a model override.
        // We send a chat request and capture the raw model output.
        const res = await apiFetch<{
          message: { content: string };
          model_used: string;
        }>("/orchestrator/chat", {
          method: "POST",
          body: JSON.stringify({
            message: prompt.trim(),
            session_id: `compare-${model}-${Date.now()}`,
            model_override: model,
          }),
        });
        return {
          model,
          output: res.message.content,
          duration_ms: Date.now() - start,
        };
      } catch (err) {
        return {
          model,
          output: "",
          duration_ms: Date.now() - start,
          error: err instanceof Error ? err.message : "Request failed",
        };
      } finally {
        setLoadingModels((prev) => {
          const next = new Set(prev);
          next.delete(model);
          return next;
        });
      }
    });

    // Stream results as each model completes
    for (const run of runs) {
      run.then((result) => {
        setResults((prev) => [...prev, result]);
      });
    }
    await Promise.allSettled(runs);
  }, [prompt, selectedModels]);

  const allDone = loadingModels.size === 0 && hasRun;

  return (
    <AppShell>
      <div className="flex flex-col h-full bg-gray-950">
        {/* Header */}
        <div className="px-6 py-4 border-b border-gray-800 shrink-0">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Zap size={18} className="text-blue-400" />
              <h1 className="text-white font-semibold text-base">Model Comparison</h1>
            </div>
            <button
              onClick={handleCompare}
              disabled={loadingModels.size > 0 || !prompt.trim() || selectedModels.length === 0}
              className="flex items-center gap-1.5 text-sm px-4 py-2 rounded-lg bg-blue-600 text-white hover:bg-blue-500 transition-colors disabled:opacity-40"
            >
              {loadingModels.size > 0 ? (
                <><Loader2 size={14} className="animate-spin" /> Running…</>
              ) : (
                <><Play size={14} /> Compare</>
              )}
            </button>
          </div>

          {/* Prompt */}
          <textarea
            className="w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-3 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-blue-500 resize-none mb-3"
            rows={3}
            placeholder="Enter a prompt to send to all selected models…"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
          />

          {/* Model selector */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-gray-500 font-semibold uppercase tracking-wider">Models:</span>
            {selectedModels.map((m) => (
              <span
                key={m}
                className="flex items-center gap-1.5 text-xs bg-gray-800 text-gray-200 border border-gray-700 px-2.5 py-1 rounded-full font-mono"
              >
                {m}
                <button
                  onClick={() => removeModel(m)}
                  className="text-gray-500 hover:text-red-400 transition-colors"
                >
                  <X size={10} />
                </button>
              </span>
            ))}
            {/* Preset quick-add */}
            <select
              className="text-xs bg-gray-800 border border-gray-700 rounded-lg px-2 py-1 text-gray-400 focus:outline-none focus:border-blue-500"
              value=""
              onChange={(e) => { if (e.target.value) addModel(e.target.value); }}
            >
              <option value="">+ preset…</option>
              {PRESET_MODELS.filter((m) => !selectedModels.includes(m)).map((m) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
            {/* Custom model input */}
            <div className="flex items-center gap-1">
              <input
                type="text"
                className="text-xs bg-gray-800 border border-gray-700 rounded-lg px-2 py-1 text-white placeholder-gray-500 w-32 focus:outline-none focus:border-blue-500"
                placeholder="custom:tag…"
                value={customModel}
                onChange={(e) => setCustomModel(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") addModel(customModel); }}
              />
              <button
                onClick={() => addModel(customModel)}
                disabled={!customModel.trim()}
                className="p-1 rounded text-gray-400 hover:text-white disabled:opacity-40 transition-colors"
              >
                <Plus size={14} />
              </button>
            </div>
          </div>
        </div>

        {/* Results grid */}
        <div className="flex-1 overflow-y-auto p-6">
          {!hasRun && (
            <div className="flex flex-col items-center justify-center h-full text-center">
              <Zap size={40} className="text-gray-700 mb-4" />
              <p className="text-gray-500 text-sm">Select models and enter a prompt to compare outputs side-by-side.</p>
            </div>
          )}

          {hasRun && (
            <div
              className="grid gap-4"
              style={{
                gridTemplateColumns: `repeat(${Math.min(selectedModels.length, 3)}, minmax(0, 1fr))`,
              }}
            >
              {/* Loading placeholders */}
              {Array.from(loadingModels).map((m) => (
                <LoadingCard key={m} model={m} />
              ))}
              {/* Completed results */}
              {results.map((r) => (
                <ResultCard key={r.model} result={r} />
              ))}
            </div>
          )}

          {allDone && results.length > 0 && (
            <div className="mt-4 text-xs text-gray-600 text-center">
              {results.length} model{results.length !== 1 ? "s" : ""} compared ·{" "}
              {results.filter((r) => !r.error).length} successful
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
