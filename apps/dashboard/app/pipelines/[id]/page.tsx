"use client";

/**
 * app/pipelines/[id]/page.tsx — Pipeline detail: DAG visualization, task status dots,
 * info panel, token/duration stats, and real-time WebSocket updates.
 * Phase 6, Task 6.14
 */

import { useEffect, useState, useCallback, useRef } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { toast } from "sonner";
import {
  ArrowLeft,
  GitBranch,
  CheckCircle,
  XCircle,
  Clock,
  AlertTriangle,
  Loader2,
  RotateCcw,
  Copy,
  ChevronRight,
  Zap,
  Timer,
  Coins,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, getWsUrl } from "@/lib/api";
import type { PipelineDetail, TaskDetail, PipelineStatus, TaskStatus } from "@/lib/types";

// ── Status helpers ────────────────────────────────────────────────────────────

const TASK_STATUS_DOT: Record<TaskStatus, string> = {
  pending: "bg-gray-600",
  running: "bg-yellow-400 animate-pulse",
  completed: "bg-green-500",
  failed: "bg-red-500",
  cancelled: "bg-gray-500",
};

const TASK_STATUS_ICON: Record<TaskStatus, React.ReactNode> = {
  pending: <Clock size={13} className="text-gray-400" />,
  running: <Loader2 size={13} className="text-yellow-400 animate-spin" />,
  completed: <CheckCircle size={13} className="text-green-400" />,
  failed: <AlertTriangle size={13} className="text-red-400" />,
  cancelled: <XCircle size={13} className="text-gray-400" />,
};

const PIPELINE_STATUS_COLOR: Record<PipelineStatus, string> = {
  pending: "text-blue-400 bg-blue-900/30 border-blue-800",
  running: "text-yellow-400 bg-yellow-900/30 border-yellow-800",
  completed: "text-green-400 bg-green-900/30 border-green-800",
  failed: "text-red-400 bg-red-900/30 border-red-800",
  cancelled: "text-gray-400 bg-gray-800/30 border-gray-700",
};

// ── DAG visualization ────────────────────────────────────────────────────────

function DagNode({
  task,
  isSelected,
  onClick,
}: {
  task: TaskDetail;
  isSelected: boolean;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className={`
        flex flex-col items-start gap-1 p-3 rounded-xl border min-w-[140px] max-w-[180px]
        text-left transition-all duration-200 cursor-pointer
        ${
          isSelected
            ? "border-blue-500 bg-blue-900/20 shadow-lg shadow-blue-900/30"
            : "border-gray-700 bg-gray-900 hover:border-gray-600 hover:bg-gray-800/60"
        }
      `}
    >
      <div className="flex items-center gap-2 w-full">
        <span className={`w-2 h-2 rounded-full shrink-0 ${TASK_STATUS_DOT[task.status as TaskStatus]}`} />
        <span className="text-xs font-semibold text-gray-300 truncate uppercase tracking-wide">
          {task.role}
        </span>
      </div>
      <p className="text-xs text-gray-500 line-clamp-2 leading-relaxed">
        {task.prompt.slice(0, 80)}{task.prompt.length > 80 ? "…" : ""}
      </p>
      <div className="flex items-center gap-1 mt-1">
        {TASK_STATUS_ICON[task.status as TaskStatus]}
        <span className="text-xs text-gray-500">{task.status}</span>
      </div>
      {task.duration_ms && (
        <span className="text-xs text-gray-600 font-mono">{task.duration_ms}ms</span>
      )}
    </button>
  );
}

function DagLevel({ tasks, selectedId, onSelect }: {
  tasks: TaskDetail[];
  selectedId: string | null;
  onSelect: (t: TaskDetail) => void;
}) {
  return (
    <div className="flex items-center justify-center gap-4 flex-wrap py-2">
      {tasks.map((task) => (
        <DagNode
          key={task.id}
          task={task}
          isSelected={selectedId === task.id}
          onClick={() => onSelect(task)}
        />
      ))}
    </div>
  );
}

function DagConnector() {
  return (
    <div className="flex justify-center py-1">
      <div className="flex flex-col items-center gap-0.5">
        <div className="w-px h-4 bg-gray-700" />
        <ChevronRight size={10} className="text-gray-600 rotate-90" />
      </div>
    </div>
  );
}

function DagVisualization({
  tasks,
  selectedId,
  onSelect,
}: {
  tasks: TaskDetail[];
  selectedId: string | null;
  onSelect: (t: TaskDetail) => void;
}) {
  // Build topological levels for display
  const taskMap: Record<string, TaskDetail> = {};
  tasks.forEach((t) => (taskMap[t.id] = t));

  const inDegree: Record<string, number> = {};
  const dependents: Record<string, string[]> = {};
  tasks.forEach((t) => {
    inDegree[t.id] = (t.depends_on || []).length;
    dependents[t.id] = [];
  });
  tasks.forEach((t) => {
    (t.depends_on || []).forEach((dep) => {
      if (dependents[dep]) dependents[dep].push(t.id);
    });
  });

  const levels: TaskDetail[][] = [];
  let ready = tasks.filter((t) => inDegree[t.id] === 0);
  const localDegree = { ...inDegree };

  while (ready.length > 0) {
    const primary = ready.filter((t) => !t.is_feedback);
    if (primary.length > 0) levels.push(primary);
    const next: TaskDetail[] = [];
    ready.forEach((t) => {
      dependents[t.id].forEach((childId) => {
        localDegree[childId]--;
        if (localDegree[childId] === 0) next.push(taskMap[childId]);
      });
    });
    ready = next;
  }

  if (levels.length === 0) {
    return (
      <div className="flex items-center justify-center py-8 text-gray-500 text-sm">
        No tasks yet
      </div>
    );
  }

  return (
    <div className="py-4">
      {levels.map((level, idx) => (
        <div key={idx}>
          <DagLevel tasks={level} selectedId={selectedId} onSelect={onSelect} />
          {idx < levels.length - 1 && <DagConnector />}
        </div>
      ))}
    </div>
  );
}

// ── Task info panel ──────────────────────────────────────────────────────────

function TaskPanel({ task, onRetry }: { task: TaskDetail; onRetry: () => void }) {
  const [copied, setCopied] = useState(false);

  const copy = () => {
    navigator.clipboard.writeText(task.result || "");
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wider">{task.role}</p>
          <p className="text-sm font-medium text-white mt-0.5">{task.status}</p>
        </div>
        {task.status === "failed" && (
          <button
            onClick={onRetry}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-orange-900/40 hover:bg-orange-900
                       text-orange-300 text-xs rounded-lg border border-orange-800"
          >
            <RotateCcw size={11} /> Retry
          </button>
        )}
      </div>

      {/* Stats row */}
      <div className="grid grid-cols-3 gap-2">
        {[
          { icon: <Timer size={12} />, label: "Duration", value: task.duration_ms ? `${task.duration_ms}ms` : "—" },
          { icon: <Coins size={12} />, label: "In tokens", value: task.token_input || "—" },
          { icon: <Coins size={12} />, label: "Out tokens", value: task.token_output || "—" },
        ].map(({ icon, label, value }) => (
          <div key={label} className="bg-gray-800 rounded-lg p-2.5 text-center">
            <div className="flex items-center justify-center gap-1 text-gray-500 mb-1">
              {icon}
              <span className="text-xs">{label}</span>
            </div>
            <p className="text-sm font-mono text-gray-300">{value}</p>
          </div>
        ))}
      </div>

      {/* Prompt */}
      <div>
        <p className="text-xs text-gray-500 uppercase tracking-wider mb-2">Prompt</p>
        <div className="bg-gray-800 rounded-lg p-3 text-xs text-gray-300 leading-relaxed max-h-32 overflow-y-auto">
          {task.prompt}
        </div>
      </div>

      {/* Attempts */}
      {task.attempts > 0 && (
        <p className="text-xs text-gray-600">
          Attempts: {task.attempts} / {task.max_attempts}
        </p>
      )}

      {/* Result */}
      {task.result && (
        <div>
          <div className="flex items-center justify-between mb-2">
            <p className="text-xs text-gray-500 uppercase tracking-wider">Result</p>
            <button
              onClick={copy}
              className="flex items-center gap-1 text-xs text-gray-500 hover:text-white transition-colors"
            >
              <Copy size={11} /> {copied ? "Copied!" : "Copy"}
            </button>
          </div>
          <div className="bg-gray-800 rounded-lg p-3 text-xs text-gray-200 leading-relaxed max-h-64 overflow-y-auto whitespace-pre-wrap font-mono">
            {task.result}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Main page ──────────────────────────────────────────────────────────────────

export default function PipelineDetailPage() {
  const params = useParams();
  const router = useRouter();
  const id = params.id as string;

  const [pipeline, setPipeline] = useState<PipelineDetail | null>(null);
  const [selectedTask, setSelectedTask] = useState<TaskDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [liveStatus, setLiveStatus] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  const fetchPipeline = useCallback(async () => {
    try {
      const data = await apiFetch<PipelineDetail>(`/pipelines/${id}`);
      setPipeline(data);
      if (selectedTask) {
        const updated = data.tasks.find((t) => t.id === selectedTask.id);
        if (updated) setSelectedTask(updated);
      }
    } catch {
      toast.error("Failed to load pipeline");
    } finally {
      setLoading(false);
    }
  }, [id, selectedTask]);

  // Initial load
  useEffect(() => {
    fetchPipeline();
  }, [id]);

  // WebSocket for live updates
  useEffect(() => {
    if (!id) return;
    const wsUrl = getWsUrl(`/ws/pipelines/${id}`);
    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data.type === "pipeline_update") {
          setLiveStatus(data.status);
          fetchPipeline();
        }
      } catch {}
    };

    ws.onerror = () => {};
    ws.onclose = () => {};

    return () => {
      ws.close();
    };
  }, [id, fetchPipeline]);

  const handleRetry = async (taskId: string) => {
    try {
      await apiFetch(`/tasks/${taskId}/retry`, {
        method: "POST",
        body: JSON.stringify({ reset_result: true }),
      });
      toast.success("Task retried");
      fetchPipeline();
    } catch {
      toast.error("Failed to retry task");
    }
  };

  const handleRerun = async () => {
    if (!pipeline) return;
    try {
      await apiFetch(`/pipelines/${pipeline.id}/rerun`, {
        method: "POST",
        body: JSON.stringify({ reset_tasks: true }),
      });
      toast.success("Pipeline requeued");
      fetchPipeline();
    } catch {
      toast.error("Failed to rerun pipeline");
    }
  };

  const handleCancel = async () => {
    if (!pipeline) return;
    try {
      await apiFetch(`/pipelines/${pipeline.id}`, { method: "DELETE" });
      toast.success("Pipeline cancelled");
      fetchPipeline();
    } catch {
      toast.error("Failed to cancel pipeline");
    }
  };

  if (loading) {
    return (
      <AppShell>
        <div className="flex items-center justify-center h-64 text-gray-500">
          <Loader2 size={20} className="animate-spin mr-2" /> Loading pipeline…
        </div>
      </AppShell>
    );
  }

  if (!pipeline) {
    return (
      <AppShell>
        <div className="p-6 text-gray-400">Pipeline not found.</div>
      </AppShell>
    );
  }

  const displayStatus = (liveStatus || pipeline.status) as PipelineStatus;
  const completedTasks = pipeline.tasks.filter((t) => t.status === "completed").length;
  const totalTasks = pipeline.tasks.length;
  const progressPct = totalTasks > 0 ? Math.round((completedTasks / totalTasks) * 100) : 0;

  const duration =
    pipeline.started_at && pipeline.completed_at
      ? Math.round(
          (new Date(pipeline.completed_at).getTime() - new Date(pipeline.started_at).getTime()) / 1000
        )
      : null;

  const totalTokens = pipeline.tasks.reduce((sum, t) => sum + (t.token_output || 0), 0);

  return (
    <AppShell>
      <div className="p-6 max-w-7xl mx-auto space-y-6">
        {/* Header */}
        <div className="flex items-start justify-between">
          <div className="flex items-start gap-3">
            <Link
              href="/pipelines"
              className="mt-1 p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-gray-800"
            >
              <ArrowLeft size={16} />
            </Link>
            <div>
              <h1 className="text-xl font-bold text-white flex items-center gap-2">
                <GitBranch size={20} className="text-blue-400" />
                {pipeline.name || "Pipeline"}
              </h1>
              <p className="text-sm text-gray-400 mt-0.5 line-clamp-1">{pipeline.user_input}</p>
              <p className="text-xs text-gray-600 font-mono mt-1">{pipeline.id}</p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <span
              className={`text-xs px-3 py-1 rounded-full border font-medium ${PIPELINE_STATUS_COLOR[displayStatus]}`}
            >
              {displayStatus}
            </span>
            {["running", "pending"].includes(displayStatus) && (
              <button
                onClick={handleCancel}
                className="px-3 py-1.5 text-xs rounded-lg bg-red-900/40 text-red-300 hover:bg-red-900 border border-red-800"
              >
                Cancel
              </button>
            )}
            {["completed", "failed", "cancelled"].includes(displayStatus) && (
              <button
                onClick={handleRerun}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg bg-blue-900/40
                           text-blue-300 hover:bg-blue-900 border border-blue-800"
              >
                <RotateCcw size={11} /> Rerun
              </button>
            )}
          </div>
        </div>

        {/* Stats strip */}
        <div className="grid grid-cols-4 gap-4">
          {[
            { icon: <GitBranch size={14} />, label: "Tasks", value: `${completedTasks}/${totalTasks}` },
            { icon: <Timer size={14} />, label: "Duration", value: duration !== null ? `${duration}s` : "—" },
            { icon: <Coins size={14} />, label: "Total Tokens", value: totalTokens || "—" },
            { icon: <Zap size={14} />, label: "Channel", value: pipeline.channel },
          ].map(({ icon, label, value }) => (
            <div key={label} className="bg-gray-900 border border-gray-800 rounded-xl p-4">
              <div className="flex items-center gap-1.5 text-gray-500 mb-1">
                {icon}
                <span className="text-xs uppercase tracking-wider">{label}</span>
              </div>
              <p className="text-lg font-bold text-white">{value}</p>
            </div>
          ))}
        </div>

        {/* Progress bar */}
        {displayStatus === "running" && (
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-4 space-y-2">
            <div className="flex justify-between text-xs text-gray-400">
              <span>Pipeline Progress</span>
              <span className="font-mono">{progressPct}%</span>
            </div>
            <div className="h-2 bg-gray-700 rounded-full overflow-hidden">
              <div
                className="h-full bg-blue-500 rounded-full transition-all duration-700"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>
        )}

        {/* DAG + Task panel */}
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
          {/* DAG visualization */}
          <div className="lg:col-span-3 bg-gray-900 border border-gray-800 rounded-xl p-4">
            <h2 className="text-sm font-semibold text-gray-300 mb-3 flex items-center gap-2">
              <GitBranch size={14} className="text-blue-400" /> DAG Visualization
            </h2>
            {pipeline.tasks.length > 0 ? (
              <DagVisualization
                tasks={pipeline.tasks}
                selectedId={selectedTask?.id || null}
                onSelect={setSelectedTask}
              />
            ) : (
              <div className="flex items-center justify-center py-12 text-gray-500 text-sm">
                No tasks in this pipeline
              </div>
            )}
          </div>

          {/* Task info panel */}
          <div className="lg:col-span-2 bg-gray-900 border border-gray-800 rounded-xl p-4">
            <h2 className="text-sm font-semibold text-gray-300 mb-3">
              {selectedTask ? "Task Detail" : "Select a task"}
            </h2>
            {selectedTask ? (
              <TaskPanel
                task={selectedTask}
                onRetry={() => handleRetry(selectedTask.id)}
              />
            ) : (
              <div className="flex flex-col items-center justify-center py-12 text-gray-500 text-sm">
                <GitBranch size={28} className="mb-2 opacity-40" />
                <p>Click a task node to inspect it</p>
              </div>
            )}
          </div>
        </div>

        {/* Final assembled result */}
        {pipeline.result && (
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold text-gray-300 flex items-center gap-2">
                <CheckCircle size={14} className="text-green-400" /> Assembled Result
              </h2>
              <button
                onClick={() => {
                  navigator.clipboard.writeText(pipeline.result || "");
                  toast.success("Copied to clipboard");
                }}
                className="flex items-center gap-1.5 text-xs text-gray-500 hover:text-white transition-colors"
              >
                <Copy size={12} /> Copy
              </button>
            </div>
            <div className="bg-gray-800 rounded-lg p-4 text-sm text-gray-200 leading-relaxed whitespace-pre-wrap font-mono max-h-[600px] overflow-y-auto">
              {pipeline.result}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
