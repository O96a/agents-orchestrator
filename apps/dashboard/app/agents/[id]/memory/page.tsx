"use client";

/**
 * app/agents/[id]/memory/page.tsx — Agent MEMORY.md viewer/editor with diff view.
 * Phase 9, Task 9.13
 *
 * Reads/writes memory content via GET/PUT /agents/{id}/memory.
 * Shows a Monaco editor with the current MEMORY.md content.
 * The diff panel shows what changed since the last save.
 */

import { useState, useEffect, useCallback } from "react";
import { useParams } from "next/navigation";
import dynamic from "next/dynamic";
import Link from "next/link";
import {
  ChevronLeft,
  Brain,
  Save,
  RefreshCw,
  GitCompare,
  Loader2,
  AlertTriangle,
} from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import type { AgentResponse, AgentMemoryResponse } from "@/lib/types";

const MonacoEditor = dynamic(() => import("@monaco-editor/react"), { ssr: false });

// ── Inline diff renderer ───────────────────────────────────────────────────────

type LineDiff = { type: "same" | "added" | "removed"; text: string };

function computeDiff(original: string, modified: string): LineDiff[] {
  const origLines = original.split("\n");
  const modLines = modified.split("\n");
  const diff: LineDiff[] = [];

  // Simple LCS-based diff (Myers algorithm simplified)
  const n = origLines.length;
  const m = modLines.length;
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));

  for (let i = 1; i <= n; i++) {
    for (let j = 1; j <= m; j++) {
      dp[i][j] = origLines[i - 1] === modLines[j - 1]
        ? dp[i - 1][j - 1] + 1
        : Math.max(dp[i - 1][j], dp[i][j - 1]);
    }
  }

  // Backtrack
  let i = n, j = m;
  const parts: LineDiff[] = [];
  while (i > 0 || j > 0) {
    if (i > 0 && j > 0 && origLines[i - 1] === modLines[j - 1]) {
      parts.push({ type: "same", text: origLines[i - 1] });
      i--; j--;
    } else if (j > 0 && (i === 0 || dp[i][j - 1] >= dp[i - 1][j])) {
      parts.push({ type: "added", text: modLines[j - 1] });
      j--;
    } else {
      parts.push({ type: "removed", text: origLines[i - 1] });
      i--;
    }
  }
  parts.reverse().forEach((p) => diff.push(p));
  return diff;
}

function DiffView({ original, modified }: { original: string; modified: string }) {
  const diff = computeDiff(original, modified);
  const hasChanges = diff.some((d) => d.type !== "same");

  if (!hasChanges) {
    return (
      <div className="flex items-center justify-center h-full text-gray-600 text-sm">
        No changes from saved version.
      </div>
    );
  }

  return (
    <div className="overflow-y-auto h-full font-mono text-xs leading-5">
      {diff.map((line, i) => {
        const bg =
          line.type === "added"   ? "bg-green-950 text-green-300" :
          line.type === "removed" ? "bg-red-950 text-red-300" :
          "text-gray-500";
        const prefix =
          line.type === "added"   ? "+" :
          line.type === "removed" ? "-" :
          " ";
        return (
          <div key={i} className={`px-4 py-0.5 whitespace-pre-wrap ${bg}`}>
            <span className="select-none opacity-60 mr-2">{prefix}</span>
            {line.text}
          </div>
        );
      })}
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function AgentMemoryPage() {
  const { id } = useParams<{ id: string }>();
  const [agent, setAgent] = useState<AgentResponse | null>(null);
  const [content, setContent] = useState("");
  const [savedContent, setSavedContent] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showDiff, setShowDiff] = useState(false);

  const loadMemory = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [agentData, memData] = await Promise.all([
        apiFetch<AgentResponse>(`/agents/${id}`),
        apiFetch<AgentMemoryResponse>(`/agents/${id}/memory`),
      ]);
      setAgent(agentData);
      setContent(memData.content);
      setSavedContent(memData.content);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load memory");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => { loadMemory(); }, [loadMemory]);

  const handleSave = useCallback(async () => {
    setSaving(true);
    try {
      await apiFetch(`/agents/${id}/memory`, {
        method: "PUT",
        body: JSON.stringify({ content }),
      });
      setSavedContent(content);
      toast.success("Memory saved");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }, [id, content]);

  const isDirty = content !== savedContent;

  if (loading) {
    return (
      <AppShell>
        <div className="flex items-center justify-center h-full">
          <Loader2 size={24} className="text-blue-400 animate-spin" />
        </div>
      </AppShell>
    );
  }

  if (error) {
    return (
      <AppShell>
        <div className="flex items-center justify-center h-full">
          <div className="text-center">
            <AlertTriangle size={32} className="text-red-400 mx-auto mb-3" />
            <p className="text-red-400">{error}</p>
            <button
              onClick={loadMemory}
              className="mt-4 text-xs text-blue-400 hover:underline"
            >
              Retry
            </button>
          </div>
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <div className="flex flex-col h-full bg-gray-950">
        {/* Header */}
        <div className="flex items-center gap-3 px-6 py-3 border-b border-gray-800 shrink-0">
          <Link href={`/agents/${id}`} className="text-gray-400 hover:text-white transition-colors">
            <ChevronLeft size={18} />
          </Link>
          <Brain size={18} className="text-purple-400" />
          <div className="flex-1 min-w-0">
            <h1 className="text-white font-semibold text-sm truncate">
              {agent?.name ?? id} — Memory
            </h1>
            <p className="text-xs text-gray-500">MEMORY.md</p>
          </div>

          {isDirty && (
            <span className="text-xs text-yellow-400 bg-yellow-950/40 border border-yellow-800 px-2 py-0.5 rounded">
              Unsaved changes
            </span>
          )}

          <button
            onClick={() => setShowDiff((v) => !v)}
            className={`flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg transition-colors ${
              showDiff ? "bg-blue-700 text-white" : "bg-gray-800 text-gray-200 hover:bg-gray-700"
            }`}
          >
            <GitCompare size={13} /> Diff
          </button>

          <button
            onClick={loadMemory}
            className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-gray-800 transition-colors"
            title="Reload"
          >
            <RefreshCw size={15} />
          </button>

          <button
            onClick={handleSave}
            disabled={saving || !isDirty}
            className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-blue-600 text-white hover:bg-blue-500 transition-colors disabled:opacity-40"
          >
            {saving ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />}
            Save
          </button>
        </div>

        {/* Editor + Diff */}
        <div className="flex flex-1 overflow-hidden">
          {/* Monaco editor */}
          <div className={`${showDiff ? "w-1/2" : "flex-1"} h-full`}>
            <MonacoEditor
              height="100%"
              language="markdown"
              theme="vs-dark"
              value={content}
              onChange={(val) => setContent(val ?? "")}
              options={{
                fontSize: 13,
                wordWrap: "on",
                minimap: { enabled: false },
                lineNumbers: "on",
                scrollBeyondLastLine: false,
                tabSize: 2,
              }}
            />
          </div>

          {/* Diff panel */}
          {showDiff && (
            <div className="w-1/2 border-l border-gray-800 bg-gray-900 flex flex-col">
              <div className="px-4 py-2 border-b border-gray-800 shrink-0">
                <p className="text-xs text-gray-500 font-semibold uppercase tracking-wide flex items-center gap-1">
                  <GitCompare size={11} /> Changes vs. saved
                </p>
              </div>
              <div className="flex-1 overflow-hidden">
                <DiffView original={savedContent} modified={content} />
              </div>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
