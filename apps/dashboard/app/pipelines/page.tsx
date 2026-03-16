"use client";

/**
 * app/pipelines/page.tsx — Pipeline list with status tabs, progress bars, and actions.
 * Phase 6, Task 6.13
 */

import { useEffect, useState, useCallback } from "react";
import Link from "next/link";
import { toast } from "sonner";
import {
  GitBranch,
  Plus,
  RefreshCw,
  XCircle,
  CheckCircle,
  Clock,
  AlertTriangle,
  Loader2,
  ChevronRight,
  RotateCcw,
  Pencil,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import type { PipelineSummary, PipelineStatus } from "@/lib/types";

// ── Status config ──────────────────────────────────────────────────────────────

const STATUS_TABS: { label: string; value: PipelineStatus | "all" }[] = [
  { label: "All", value: "all" },
  { label: "Running", value: "running" },
  { label: "Pending", value: "pending" },
  { label: "Completed", value: "completed" },
  { label: "Failed", value: "failed" },
  { label: "Cancelled", value: "cancelled" },
];

const STATUS_ICON: Record<PipelineStatus, React.ReactNode> = {
  pending: <Clock size={14} className="text-blue-400" />,
  running: <Loader2 size={14} className="text-yellow-400 animate-spin" />,
  completed: <CheckCircle size={14} className="text-green-400" />,
  failed: <AlertTriangle size={14} className="text-red-400" />,
  cancelled: <XCircle size={14} className="text-gray-400" />,
};

const STATUS_COLOR: Record<PipelineStatus, string> = {
  pending: "bg-blue-900 text-blue-300",
  running: "bg-yellow-900 text-yellow-300",
  completed: "bg-green-900 text-green-300",
  failed: "bg-red-900 text-red-300",
  cancelled: "bg-gray-700 text-gray-400",
};

// ── Create pipeline modal ─────────────────────────────────────────────────────

function CreatePipelineModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: () => void;
}) {
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim()) return;
    setLoading(true);
    try {
      await apiFetch("/pipelines", {
        method: "POST",
        body: JSON.stringify({ user_input: input.trim(), channel: "api" }),
      });
      toast.success("Pipeline created and queued");
      onCreated();
      onClose();
    } catch {
      toast.error("Failed to create pipeline");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="bg-gray-900 border border-gray-700 rounded-xl p-6 w-full max-w-lg shadow-2xl">
        <h2 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
          <GitBranch size={18} className="text-blue-400" /> New Pipeline
        </h2>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs text-gray-400 mb-1">Task description</label>
            <textarea
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white
                         placeholder-gray-500 focus:outline-none focus:border-blue-500 resize-none"
              rows={4}
              placeholder="e.g. Research quantum computing and write an article with code examples"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              autoFocus
            />
          </div>
          <p className="text-xs text-gray-500">
            The orchestrator will automatically decompose this into a multi-agent DAG pipeline.
          </p>
          <div className="flex gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 px-4 py-2 rounded-lg border border-gray-700 text-sm text-gray-300 hover:bg-gray-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading || !input.trim()}
              className="flex-1 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-sm text-white
                         font-medium disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {loading ? <Loader2 size={14} className="animate-spin" /> : null}
              {loading ? "Decomposing…" : "Create Pipeline"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Edit pipeline modal ───────────────────────────────────────────────────────

function EditPipelineModal({
  pipeline,
  onClose,
  onSaved,
}: {
  pipeline: PipelineSummary;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState(pipeline.name || "");
  const [userInput, setUserInput] = useState(pipeline.user_input || "");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await apiFetch(`/pipelines/${pipeline.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: name.trim() || undefined,
          user_input: userInput.trim() || undefined,
        }),
      });
      toast.success("Pipeline updated");
      onSaved();
      onClose();
    } catch {
      toast.error("Failed to update pipeline");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="bg-gray-900 border border-gray-700 rounded-xl p-6 w-full max-w-lg shadow-2xl">
        <h2 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
          <Pencil size={18} className="text-blue-400" /> Edit Pipeline
        </h2>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs text-gray-400 mb-1">Name (optional)</label>
            <input
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white
                         placeholder-gray-500 focus:outline-none focus:border-blue-500"
              placeholder="Pipeline name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div>
            <label className="block text-xs text-gray-400 mb-1">Task description</label>
            <textarea
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white
                         placeholder-gray-500 focus:outline-none focus:border-blue-500 resize-none"
              rows={4}
              placeholder="Describe the task…"
              value={userInput}
              onChange={(e) => setUserInput(e.target.value)}
              autoFocus
            />
          </div>
          <div className="flex gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 px-4 py-2 rounded-lg border border-gray-700 text-sm text-gray-300 hover:bg-gray-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="flex-1 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-sm text-white
                         font-medium disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {loading ? <Loader2 size={14} className="animate-spin" /> : null}
              {loading ? "Saving…" : "Save Changes"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Pipeline row ──────────────────────────────────────────────────────────────

function PipelineRow({
  pipeline,
  onRerun,
  onCancel,
  onEdit,
}: {
  pipeline: PipelineSummary;
  onRerun: (id: string) => void;
  onCancel: (id: string) => void;
  onEdit: (pipeline: PipelineSummary) => void;
}) {
  const createdAt = new Date(pipeline.created_at).toLocaleString();
  const duration =
    pipeline.started_at && pipeline.completed_at
      ? Math.round(
          (new Date(pipeline.completed_at).getTime() - new Date(pipeline.started_at).getTime()) / 1000
        )
      : null;

  return (
    <tr className="border-b border-gray-800 hover:bg-gray-800/40 transition-colors">
      <td className="py-3 px-4">
        <Link href={`/pipelines/${pipeline.id}`} className="group flex items-center gap-2">
          <div>
            <p className="text-white text-sm font-medium group-hover:text-blue-400 transition-colors line-clamp-1">
              {pipeline.name || pipeline.user_input.slice(0, 60) + "…"}
            </p>
            <p className="text-xs text-gray-500 font-mono">{pipeline.id.slice(0, 12)}</p>
          </div>
          <ChevronRight size={14} className="text-gray-600 group-hover:text-blue-400 shrink-0" />
        </Link>
      </td>
      <td className="py-3 px-4">
        <span
          className={`inline-flex items-center gap-1.5 text-xs px-2 py-0.5 rounded-full font-medium ${STATUS_COLOR[pipeline.status as PipelineStatus]}`}
        >
          {STATUS_ICON[pipeline.status as PipelineStatus]}
          {pipeline.status}
        </span>
      </td>
      <td className="py-3 px-4 text-sm text-gray-400 text-center">{pipeline.task_count}</td>
      <td className="py-3 px-4 text-sm text-gray-400">
        {duration !== null ? `${duration}s` : "—"}
      </td>
      <td className="py-3 px-4 text-xs text-gray-500">{createdAt}</td>
      <td className="py-3 px-4">
        <div className="flex gap-1">
          {pipeline.status === "running" || pipeline.status === "pending" ? (
            <button
              onClick={() => onCancel(pipeline.id)}
              className="px-2 py-1 text-xs rounded bg-red-900/40 text-red-300 hover:bg-red-900 border border-red-800"
            >
              Cancel
            </button>
          ) : null}
          {["completed", "failed", "cancelled"].includes(pipeline.status) ? (
            <>
              <button
                onClick={() => onRerun(pipeline.id)}
                className="px-2 py-1 text-xs rounded bg-blue-900/40 text-blue-300 hover:bg-blue-900 border border-blue-800
                           flex items-center gap-1"
              >
                <RotateCcw size={10} /> Rerun
              </button>
              <button
                onClick={() => onEdit(pipeline)}
                className="px-2 py-1 text-xs rounded bg-gray-800 text-gray-300 hover:bg-gray-700 border border-gray-700
                           flex items-center gap-1"
              >
                <Pencil size={10} /> Edit
              </button>
            </>
          ) : null}
          <Link
            href={`/pipelines/${pipeline.id}`}
            className="px-2 py-1 text-xs rounded bg-gray-800 text-gray-300 hover:bg-gray-700 border border-gray-700"
          >
            View
          </Link>
        </div>
      </td>
    </tr>
  );
}

// ── Main page ──────────────────────────────────────────────────────────────────

export default function PipelinesPage() {
  const [pipelines, setPipelines] = useState<PipelineSummary[]>([]);
  const [activeTab, setActiveTab] = useState<PipelineStatus | "all">("all");
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [editingPipeline, setEditingPipeline] = useState<PipelineSummary | null>(null);

  const fetchPipelines = useCallback(async () => {
    try {
      const params = activeTab !== "all" ? `?status_filter=${activeTab}` : "";
      const data = await apiFetch<PipelineSummary[]>(`/pipelines${params}`);
      setPipelines(data);
    } catch {
      toast.error("Failed to load pipelines");
    } finally {
      setLoading(false);
    }
  }, [activeTab]);

  useEffect(() => {
    setLoading(true);
    fetchPipelines();
    const interval = setInterval(fetchPipelines, 30000);
    return () => clearInterval(interval);
  }, [fetchPipelines]);

  const handleRerun = async (id: string) => {
    try {
      await apiFetch(`/pipelines/${id}/rerun`, {
        method: "POST",
        body: JSON.stringify({ reset_tasks: true }),
      });
      toast.success("Pipeline requeued");
      fetchPipelines();
    } catch {
      toast.error("Failed to rerun pipeline");
    }
  };

  const handleCancel = async (id: string) => {
    try {
      await apiFetch(`/pipelines/${id}`, { method: "DELETE" });
      toast.success("Pipeline cancelled");
      fetchPipelines();
    } catch {
      toast.error("Failed to cancel pipeline");
    }
  };

  const stats = {
    running: pipelines.filter((p) => p.status === "running").length,
    completed: pipelines.filter((p) => p.status === "completed").length,
    failed: pipelines.filter((p) => p.status === "failed").length,
  };

  return (
    <AppShell>
      <div className="p-6 max-w-7xl mx-auto space-y-6">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-white flex items-center gap-2">
              <GitBranch size={24} className="text-blue-400" /> Pipelines
            </h1>
            <p className="text-sm text-gray-400 mt-1">
              Multi-agent workflow execution with DAG dependencies
            </p>
          </div>
          <div className="flex gap-2">
            <button
              onClick={fetchPipelines}
              className="p-2 rounded-lg border border-gray-700 text-gray-400 hover:text-white hover:bg-gray-800"
              title="Refresh"
            >
              <RefreshCw size={16} />
            </button>
            <button
              onClick={() => setShowCreate(true)}
              className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white text-sm
                         font-medium rounded-lg transition-colors"
            >
              <Plus size={16} /> New Pipeline
            </button>
          </div>
        </div>

        {/* Stats strip */}
        <div className="grid grid-cols-3 gap-4">
          {[
            { label: "Running", count: stats.running, color: "text-yellow-400" },
            { label: "Completed", count: stats.completed, color: "text-green-400" },
            { label: "Failed", count: stats.failed, color: "text-red-400" },
          ].map(({ label, count, color }) => (
            <div key={label} className="bg-gray-900 border border-gray-800 rounded-xl p-4">
              <p className="text-xs text-gray-500 uppercase tracking-wider">{label}</p>
              <p className={`text-2xl font-bold mt-1 ${color}`}>{count}</p>
            </div>
          ))}
        </div>

        {/* Status tabs */}
        <div className="flex gap-1 border-b border-gray-800 pb-0">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab.value}
              onClick={() => setActiveTab(tab.value)}
              className={`px-4 py-2 text-sm font-medium rounded-t-lg transition-colors -mb-px border-b-2 ${
                activeTab === tab.value
                  ? "text-blue-400 border-blue-500 bg-gray-900"
                  : "text-gray-400 border-transparent hover:text-white hover:bg-gray-800"
              }`}
            >
              {tab.label}
              {tab.value !== "all" && (
                <span className="ml-1.5 text-xs opacity-60">
                  ({pipelines.filter((p) => p.status === tab.value).length})
                </span>
              )}
            </button>
          ))}
        </div>

        {/* Table */}
        <div className="bg-gray-900 border border-gray-800 rounded-xl overflow-hidden">
          {loading ? (
            <div className="flex items-center justify-center py-16 text-gray-500">
              <Loader2 size={20} className="animate-spin mr-2" /> Loading pipelines…
            </div>
          ) : pipelines.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-16 text-gray-500">
              <GitBranch size={36} className="mb-3 opacity-40" />
              <p className="font-medium">No pipelines found</p>
              <p className="text-sm mt-1">Create your first pipeline to get started</p>
              <button
                onClick={() => setShowCreate(true)}
                className="mt-4 px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white text-sm rounded-lg"
              >
                <Plus size={14} className="inline mr-1" /> New Pipeline
              </button>
            </div>
          ) : (
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-gray-800 text-xs text-gray-500 uppercase tracking-wider">
                  <th className="py-3 px-4">Pipeline</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4 text-center">Tasks</th>
                  <th className="py-3 px-4">Duration</th>
                  <th className="py-3 px-4">Created</th>
                  <th className="py-3 px-4">Actions</th>
                </tr>
              </thead>
              <tbody>
                {pipelines.map((p) => (
                  <PipelineRow
                    key={p.id}
                    pipeline={p}
                    onRerun={handleRerun}
                    onCancel={handleCancel}
                    onEdit={setEditingPipeline}
                  />
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {showCreate && (
        <CreatePipelineModal
          onClose={() => setShowCreate(false)}
          onCreated={fetchPipelines}
        />
      )}
      {editingPipeline && (
        <EditPipelineModal
          pipeline={editingPipeline}
          onClose={() => setEditingPipeline(null)}
          onSaved={fetchPipelines}
        />
      )}
    </AppShell>
  );
}
