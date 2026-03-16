"use client";

/**
 * app/pipelines/[id]/collaboration/page.tsx — Chat-style collaboration timeline.
 * Phase 9, Task 9.8
 *
 * Shows agent-to-agent communication within a pipeline as a chat timeline,
 * with real-time WebSocket updates via /ws/pipelines/{id}.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import {
  ChevronLeft,
  Users,
  CheckCircle,
  Clock,
  Loader2,
  AlertTriangle,
  XCircle,
  Bot,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, getWsUrl } from "@/lib/api";
import type { PipelineDetail, TaskDetail, TaskStatus, PipelineStatus, PipelineUpdateEvent } from "@/lib/types";

// ── Helpers ────────────────────────────────────────────────────────────────────

const ROLE_AVATAR_COLOR: Record<string, string> = {
  researcher: "bg-purple-700",
  coder:      "bg-blue-700",
  writer:     "bg-green-700",
  analyst:    "bg-yellow-700",
  custom:     "bg-gray-700",
};

const STATUS_ICON: Record<TaskStatus, React.ReactNode> = {
  pending:   <Clock size={12} className="text-gray-400" />,
  running:   <Loader2 size={12} className="text-yellow-400 animate-spin" />,
  completed: <CheckCircle size={12} className="text-green-400" />,
  failed:    <AlertTriangle size={12} className="text-red-400" />,
  cancelled: <XCircle size={12} className="text-gray-400" />,
};

const PIPELINE_STATUS_LABEL: Record<PipelineStatus, { label: string; color: string }> = {
  pending:   { label: "Pending",   color: "text-blue-400" },
  running:   { label: "Running",   color: "text-yellow-400" },
  completed: { label: "Completed", color: "text-green-400" },
  failed:    { label: "Failed",    color: "text-red-400" },
  cancelled: { label: "Cancelled", color: "text-gray-400" },
};

function fmt(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString();
}

function roleAvatar(role: string): string {
  return (ROLE_AVATAR_COLOR[role] ?? "bg-gray-700");
}

// ── Task card as chat bubble ──────────────────────────────────────────────────

function TaskBubble({
  task,
  prev,
  isNew,
}: {
  task: TaskDetail;
  prev: TaskDetail | null;
  isNew: boolean;
}) {
  const deps = task.depends_on ?? [];
  const hasDep = deps.length > 0;
  const isFeedback = task.is_feedback;

  return (
    <div className={`flex gap-3 ${isNew ? "animate-pulse-once" : ""}`}>
      {/* Avatar */}
      <div
        className={`shrink-0 w-9 h-9 rounded-full flex items-center justify-center text-white font-bold text-xs uppercase ${roleAvatar(task.role)}`}
        title={task.role}
      >
        {task.role.slice(0, 2)}
      </div>

      {/* Content */}
      <div className="flex-1 min-w-0">
        {/* Header */}
        <div className="flex items-center gap-2 mb-1">
          <span className="text-sm font-semibold text-white capitalize">{task.role}</span>
          {isFeedback && (
            <span className="text-xs px-1.5 py-0.5 rounded bg-yellow-900/40 text-yellow-400 border border-yellow-800">
              feedback
            </span>
          )}
          {hasDep && prev && (
            <span className="text-xs text-gray-500">← {prev.role}</span>
          )}
          <span className="ml-auto text-xs text-gray-600">{fmt(task.started_at ?? task.created_at)}</span>
        </div>

        {/* Prompt */}
        <div className="mb-1 text-sm text-gray-300 bg-gray-800 rounded-lg px-3 py-2 border border-gray-700">
          <p className="text-xs text-gray-500 mb-1 font-semibold uppercase tracking-wide">Prompt</p>
          <p className="line-clamp-3 leading-relaxed">{task.prompt}</p>
        </div>

        {/* Result */}
        {task.result && (
          <div className="text-sm text-gray-200 bg-gray-900 rounded-lg px-3 py-2 border border-gray-700">
            <p className="text-xs text-gray-500 mb-1 font-semibold uppercase tracking-wide">Output</p>
            <p className="whitespace-pre-wrap leading-relaxed">{task.result}</p>
          </div>
        )}

        {/* Stats row */}
        <div className="flex items-center gap-3 mt-1.5">
          {STATUS_ICON[task.status]}
          <span className="text-xs text-gray-500 capitalize">{task.status}</span>
          {task.duration_ms != null && (
            <span className="text-xs text-gray-600">{(task.duration_ms / 1000).toFixed(1)}s</span>
          )}
          {(task.token_input > 0 || task.token_output > 0) && (
            <span className="text-xs text-gray-600">
              {task.token_input}↑ {task.token_output}↓ tokens
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function CollaborationViewPage() {
  const { id } = useParams<{ id: string }>();
  const [pipeline, setPipeline] = useState<PipelineDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const [newTaskIds, setNewTaskIds] = useState<Set<string>>(new Set());

  const load = useCallback(async () => {
    try {
      const data = await apiFetch<PipelineDetail>(`/pipelines/${id}`);
      setPipeline(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load pipeline");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => { load(); }, [load]);

  // WebSocket for real-time updates
  useEffect(() => {
    const ws = new WebSocket(getWsUrl(`/ws/pipelines/${id}`));
    wsRef.current = ws;

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as PipelineUpdateEvent;
        if (msg.type === "pipeline_update") {
          // Re-fetch full pipeline to get updated task results
          load().then(() => {
            const updated = Object.keys(msg.task_statuses).filter(
              (tid) => msg.task_statuses[tid] === "completed" || msg.task_statuses[tid] === "running"
            );
            setNewTaskIds(new Set(updated));
            setTimeout(() => setNewTaskIds(new Set()), 3000);
          });
        }
      } catch { /* ignore parse errors */ }
    };

    return () => { ws.close(); };
  }, [id, load]);

  // Auto-scroll to bottom on new tasks
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [pipeline?.tasks?.length]);

  if (loading) {
    return (
      <AppShell>
        <div className="flex items-center justify-center h-full">
          <Loader2 size={24} className="text-blue-400 animate-spin" />
        </div>
      </AppShell>
    );
  }

  if (error || !pipeline) {
    return (
      <AppShell>
        <div className="flex items-center justify-center h-full text-red-400">{error ?? "Not found"}</div>
      </AppShell>
    );
  }

  const pl = PIPELINE_STATUS_LABEL[pipeline.status] ?? { label: pipeline.status, color: "text-gray-400" };

  // Build ordered task list (topological by depends_on)
  const taskMap = new Map(pipeline.tasks.map((t) => [t.id, t]));
  const ordered: TaskDetail[] = [...pipeline.tasks].sort((a, b) => {
    const aTime = a.started_at ?? a.created_at;
    const bTime = b.started_at ?? b.created_at;
    return aTime < bTime ? -1 : 1;
  });

  return (
    <AppShell>
      <div className="flex flex-col h-full bg-gray-950">
        {/* Header */}
        <div className="flex items-center gap-3 px-6 py-3 border-b border-gray-800 shrink-0">
          <Link href={`/pipelines/${id}`} className="text-gray-400 hover:text-white transition-colors">
            <ChevronLeft size={18} />
          </Link>
          <Users size={18} className="text-blue-400" />
          <div className="flex-1 min-w-0">
            <h1 className="text-white font-semibold text-sm truncate">
              {pipeline.name ?? `Pipeline ${id.slice(0, 8)}`}
            </h1>
            <p className="text-xs text-gray-500 truncate">Collaboration Timeline</p>
          </div>
          <span className={`text-xs font-semibold ${pl.color}`}>{pl.label}</span>
          {(pipeline.status === "running" || pipeline.status === "pending") && (
            <Loader2 size={14} className="text-yellow-400 animate-spin" />
          )}
        </div>

        {/* Chat timeline */}
        <div className="flex-1 overflow-y-auto px-6 py-4 space-y-6">
          {/* Pipeline header card */}
          <div className="flex gap-3">
            <div className="shrink-0 w-9 h-9 rounded-full bg-blue-800 flex items-center justify-center">
              <Bot size={16} className="text-blue-200" />
            </div>
            <div className="flex-1">
              <div className="flex items-center gap-2 mb-1">
                <span className="text-sm font-semibold text-white">Pipeline Coordinator</span>
                <span className="text-xs text-gray-600">{fmt(pipeline.created_at)}</span>
              </div>
              <div className="text-sm text-gray-300 bg-gray-800 rounded-lg px-3 py-2 border border-gray-700">
                <p className="text-xs text-gray-500 mb-1 font-semibold uppercase tracking-wide">Goal</p>
                <p className="leading-relaxed">{pipeline.user_input}</p>
              </div>
              <div className="flex items-center gap-3 mt-1.5 text-xs text-gray-600">
                <span>{pipeline.tasks.length} task{pipeline.tasks.length !== 1 ? "s" : ""}</span>
                <span>Started {fmt(pipeline.started_at)}</span>
              </div>
            </div>
          </div>

          {/* Divider */}
          {ordered.length > 0 && (
            <div className="flex items-center gap-3">
              <div className="flex-1 h-px bg-gray-800" />
              <span className="text-xs text-gray-600 uppercase tracking-widest">Agent Work</span>
              <div className="flex-1 h-px bg-gray-800" />
            </div>
          )}

          {ordered.length === 0 && (
            <div className="text-center py-12">
              <Loader2 size={24} className="text-gray-700 animate-spin mx-auto mb-3" />
              <p className="text-gray-600 text-sm">Waiting for agents to start…</p>
            </div>
          )}

          {/* Task bubbles */}
          {ordered.map((task, i) => {
            const prevTask = i > 0 ? ordered[i - 1] : null;
            return (
              <TaskBubble
                key={task.id}
                task={task}
                prev={prevTask}
                isNew={newTaskIds.has(task.id)}
              />
            );
          })}

          {/* Final result */}
          {pipeline.status === "completed" && pipeline.result && (
            <>
              <div className="flex items-center gap-3">
                <div className="flex-1 h-px bg-gray-800" />
                <span className="text-xs text-green-500 uppercase tracking-widest">Final Output</span>
                <div className="flex-1 h-px bg-gray-800" />
              </div>
              <div className="flex gap-3">
                <div className="shrink-0 w-9 h-9 rounded-full bg-green-800 flex items-center justify-center">
                  <CheckCircle size={16} className="text-green-200" />
                </div>
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-sm font-semibold text-white">Pipeline Result</span>
                    <span className="text-xs text-gray-600">{fmt(pipeline.completed_at)}</span>
                  </div>
                  <div className="text-sm text-gray-200 bg-green-950/30 rounded-lg px-3 py-2 border border-green-800">
                    <p className="whitespace-pre-wrap leading-relaxed">{pipeline.result}</p>
                  </div>
                </div>
              </div>
            </>
          )}

          <div ref={bottomRef} />
        </div>
      </div>
    </AppShell>
  );
}
