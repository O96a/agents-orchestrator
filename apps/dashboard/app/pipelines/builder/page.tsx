"use client";

/**
 * app/pipelines/builder/page.tsx — Visual pipeline DAG editor.
 * Phase 9, Tasks 9.1 – 9.7
 *
 * Features:
 *  - ReactFlow canvas (@xyflow/react)
 *  - Node palette: Researcher, Coder, Writer, Analyst, Custom roles
 *  - Edge connections: drag from output → input; Shift+drag = feedback (dashed)
 *  - Node config panel: right sidebar with prompt editor, agent selector, priority
 *  - Cycle detection: real-time validation, red highlight
 *  - "Test Run" → POST /pipelines/from-dag
 *  - "Save Template" → export as YAML
 */

import { useCallback, useRef, useState, useEffect, DragEvent } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  addEdge,
  useNodesState,
  useEdgesState,
  MarkerType,
  Position,
  Handle,
  NodeProps,
  EdgeProps,
  getStraightPath,
  BaseEdge,
  Connection,
  Node,
  Edge,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { toast } from "sonner";
import {
  Play,
  Save,
  Trash2,
  Plus,
  X,
  AlertTriangle,
  GitBranch,
  ChevronLeft,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import type { DagNodeData, AgentResponse } from "@/lib/types";

// ── Role palette config ───────────────────────────────────────────────────────

const ROLES = [
  { role: "researcher", label: "Researcher", color: "bg-purple-900 border-purple-700 text-purple-200" },
  { role: "coder",      label: "Coder",      color: "bg-blue-900 border-blue-700 text-blue-200" },
  { role: "writer",     label: "Writer",     color: "bg-green-900 border-green-700 text-green-200" },
  { role: "analyst",    label: "Analyst",    color: "bg-yellow-900 border-yellow-700 text-yellow-200" },
  { role: "custom",     label: "Custom",     color: "bg-gray-800 border-gray-600 text-gray-200" },
] as const;

const ROLE_COLOR: Record<string, string> = {
  researcher: "bg-purple-900 border-purple-700 text-purple-200",
  coder:      "bg-blue-900 border-blue-700 text-blue-200",
  writer:     "bg-green-900 border-green-700 text-green-200",
  analyst:    "bg-yellow-900 border-yellow-700 text-yellow-200",
  custom:     "bg-gray-800 border-gray-600 text-gray-200",
};

function roleColor(role: string): string {
  return ROLE_COLOR[role] ?? ROLE_COLOR.custom;
}

// ── Cycle detection (DFS topological sort) ───────────────────────────────────

function hasCycle(nodes: Node[], edges: Edge[]): Set<string> {
  const visited = new Set<string>();
  const inStack = new Set<string>();
  const problematic = new Set<string>();

  const adjNonFeedback: Record<string, string[]> = {};
  nodes.forEach((n) => (adjNonFeedback[n.id] = []));
  edges.forEach((e) => {
    if (!(e.data as { isFeedback?: boolean })?.isFeedback) {
      adjNonFeedback[e.source]?.push(e.target);
    }
  });

  function dfs(id: string): boolean {
    if (inStack.has(id)) return true;
    if (visited.has(id)) return false;
    visited.add(id);
    inStack.add(id);
    for (const neighbour of adjNonFeedback[id] ?? []) {
      if (dfs(neighbour)) {
        problematic.add(id);
        problematic.add(neighbour);
        return true;
      }
    }
    inStack.delete(id);
    return false;
  }

  nodes.forEach((n) => {
    if (!visited.has(n.id)) dfs(n.id);
  });

  return problematic;
}

// ── Custom node ───────────────────────────────────────────────────────────────

function AgentNode({ id, data, selected }: NodeProps<Node<DagNodeData>>) {
  const color = roleColor(data.role);
  return (
    <div
      className={`
        relative rounded-xl border-2 px-4 py-3 shadow-xl min-w-[160px] max-w-[200px]
        ${color}
        ${selected ? "ring-2 ring-white ring-offset-1 ring-offset-gray-950" : ""}
        ${(data as DagNodeData & { hasCycleError?: boolean }).hasCycleError ? "!border-red-500 !ring-2 !ring-red-500" : ""}
      `}
    >
      <Handle type="target" position={Position.Left} className="!bg-gray-400 !w-3 !h-3 !border-2 !border-gray-900" />
      <div className="text-xs font-bold uppercase tracking-widest opacity-60 mb-1">
        {data.role}
      </div>
      <div className="text-sm font-semibold leading-tight line-clamp-2">
        {data.description || "Click to configure"}
      </div>
      {(data as DagNodeData & { hasCycleError?: boolean }).hasCycleError && (
        <div className="mt-2 text-xs text-red-400 flex items-center gap-1">
          <AlertTriangle size={10} /> Cycle!
        </div>
      )}
      <Handle type="source" position={Position.Right} className="!bg-gray-400 !w-3 !h-3 !border-2 !border-gray-900" />
    </div>
  );
}

// ── Custom feedback edge ──────────────────────────────────────────────────────

function FeedbackEdge({ sourceX, sourceY, targetX, targetY, markerEnd }: EdgeProps) {
  const [path] = getStraightPath({ sourceX, sourceY, targetX, targetY });
  return (
    <BaseEdge
      path={path}
      markerEnd={markerEnd}
      style={{ stroke: "#facc15", strokeWidth: 1.5, strokeDasharray: "6,3" }}
    />
  );
}

const NODE_TYPES = { agentNode: AgentNode };
const EDGE_TYPES = { feedbackEdge: FeedbackEdge };

// ── YAML export helper ────────────────────────────────────────────────────────

function dagToYaml(
  nodes: Node[],
  edges: Edge[],
  pipelineName: string,
  description: string,
): string {
  const steps = nodes.map((n) => {
    const deps = edges
      .filter((e) => e.target === n.id && !(e.data as { isFeedback?: boolean })?.isFeedback)
      .map((e) => e.source);
    const feedbackEdges = edges
      .filter((e) => e.target === n.id && (e.data as { isFeedback?: boolean })?.isFeedback)
      .map((e) => e.source);
    const d = n.data as DagNodeData;
    return {
      id: n.id,
      role: d.role,
      description: d.description,
      priority: d.priority ?? 5,
      depends_on: deps,
      ...(feedbackEdges.length > 0 ? { is_feedback: true, feedback_for: feedbackEdges[0] } : {}),
    };
  });

  const lines: string[] = [
    `name: ${pipelineName || "visual-pipeline"}`,
    `description: ${description || "Visually built pipeline"}`,
    `version: "1.0"`,
    `author: dashboard`,
    `category: custom`,
    `steps:`,
    ...steps.flatMap((s) => [
      `  - id: ${s.id}`,
      `    role: ${s.role}`,
      `    description: >-`,
      `      ${s.description}`,
      `    priority: ${s.priority}`,
      ...(s.depends_on.length > 0
        ? [`    depends_on:`, ...s.depends_on.map((d) => `      - ${d}`)]
        : [`    depends_on: []`]),
      ...(s.is_feedback
        ? [`    is_feedback: true`, `    feedback_for: ${s.feedback_for}`]
        : []),
    ]),
  ];
  return lines.join("\n");
}

// ── Main component ────────────────────────────────────────────────────────────

let _nodeCounter = 1;

export default function PipelineBuilderPage() {
  const router = useRouter();
  const reactFlowWrapper = useRef<HTMLDivElement>(null);
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<DagNodeData>>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedNode, setSelectedNode] = useState<Node<DagNodeData> | null>(null);
  const [cycleNodes, setCycleNodes] = useState<Set<string>>(new Set());
  const [agents, setAgents] = useState<AgentResponse[]>([]);
  const [pipelineName, setPipelineName] = useState("");
  const [description, setDescription] = useState("");
  const [running, setRunning] = useState(false);
  const [shiftHeld, setShiftHeld] = useState(false);

  // Track Shift key for feedback edges
  useEffect(() => {
    const down = (e: KeyboardEvent) => { if (e.key === "Shift") setShiftHeld(true); };
    const up = (e: KeyboardEvent) => { if (e.key === "Shift") setShiftHeld(false); };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => { window.removeEventListener("keydown", down); window.removeEventListener("keyup", up); };
  }, []);

  // Load agents for the node config panel
  useEffect(() => {
    apiFetch<AgentResponse[]>("/agents").then(setAgents).catch(() => {});
  }, []);

  // Cycle detection whenever edges/nodes change
  useEffect(() => {
    const problematic = hasCycle(nodes, edges);
    setCycleNodes(problematic);
    setNodes((prev) =>
      prev.map((n) => ({
        ...n,
        data: { ...n.data, hasCycleError: problematic.has(n.id) },
      }))
    );
  }, [edges]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Drag-and-drop from palette ─────────────────────────────────────────────

  const onDragOver = useCallback((e: DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
  }, []);

  const onDrop = useCallback(
    (event: DragEvent) => {
      event.preventDefault();
      const role = event.dataTransfer.getData("application/agentic-role");
      if (!role || !reactFlowWrapper.current) return;

      const bounds = reactFlowWrapper.current.getBoundingClientRect();
      const position = {
        x: event.clientX - bounds.left - 80,
        y: event.clientY - bounds.top - 40,
      };
      const id = `node-${_nodeCounter++}`;
      const newNode: Node<DagNodeData> = {
        id,
        type: "agentNode",
        position,
        data: { role, description: "", priority: 5 },
      };
      setNodes((prev) => [...prev, newNode]);
    },
    [setNodes]
  );

  // ── Edge connection ────────────────────────────────────────────────────────

  const onConnect = useCallback(
    (connection: Connection) => {
      const isFeedback = shiftHeld;
      const newEdge: Edge = {
        id: `${connection.source}-${connection.target}-${Date.now()}`,
        source: connection.source!,
        target: connection.target!,
        sourceHandle: connection.sourceHandle,
        targetHandle: connection.targetHandle,
        type: isFeedback ? "feedbackEdge" : "default",
        animated: !isFeedback,
        markerEnd: { type: MarkerType.ArrowClosed, color: isFeedback ? "#facc15" : "#94a3b8" },
        style: isFeedback ? undefined : { stroke: "#94a3b8", strokeWidth: 1.5 },
        data: { isFeedback },
      };
      setEdges((prev) => addEdge(newEdge, prev));
    },
    [shiftHeld, setEdges]
  );

  // ── Node selection ─────────────────────────────────────────────────────────

  const onNodeClick = useCallback(
    (_: React.MouseEvent, node: Node) => {
      setSelectedNode(node as Node<DagNodeData>);
    },
    []
  );

  const onPaneClick = useCallback(() => setSelectedNode(null), []);

  // ── Node config panel updates ──────────────────────────────────────────────

  const updateNodeData = useCallback(
    (field: keyof DagNodeData, value: string | number) => {
      if (!selectedNode) return;
      const updated = { ...selectedNode.data, [field]: value };
      setNodes((prev) =>
        prev.map((n) => (n.id === selectedNode.id ? { ...n, data: updated } : n))
      );
      setSelectedNode((prev) => (prev ? { ...prev, data: updated } : null));
    },
    [selectedNode, setNodes]
  );

  const deleteSelectedNode = useCallback(() => {
    if (!selectedNode) return;
    setNodes((prev) => prev.filter((n) => n.id !== selectedNode.id));
    setEdges((prev) =>
      prev.filter((e) => e.source !== selectedNode.id && e.target !== selectedNode.id)
    );
    setSelectedNode(null);
  }, [selectedNode, setNodes, setEdges]);

  // ── Test Run ───────────────────────────────────────────────────────────────

  const handleTestRun = useCallback(async () => {
    if (nodes.length === 0) { toast.error("Add at least one node"); return; }
    if (cycleNodes.size > 0) { toast.error("Fix cycle errors before running"); return; }

    const steps = nodes.map((n) => {
      const deps = edges
        .filter((e) => e.target === n.id && !(e.data as { isFeedback?: boolean })?.isFeedback)
        .map((e) => e.source);
      const fb = edges.find(
        (e) => e.target === n.id && (e.data as { isFeedback?: boolean })?.isFeedback
      );
      return {
        id: n.id,
        role: (n.data as DagNodeData).role,
        description: (n.data as DagNodeData).description || `${(n.data as DagNodeData).role} task`,
        priority: (n.data as DagNodeData).priority ?? 5,
        depends_on: deps,
        is_feedback: !!fb,
        feedback_for: fb?.source ?? null,
      };
    });

    setRunning(true);
    try {
      const pipeline = await apiFetch<{ id: string }>("/pipelines/from-dag", {
        method: "POST",
        body: JSON.stringify({
          name: pipelineName || undefined,
          user_input: description || "Visual DAG pipeline",
          channel: "api",
          steps,
        }),
      });
      toast.success("Pipeline dispatched!");
      router.push(`/pipelines/${pipeline.id}`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Dispatch failed");
    } finally {
      setRunning(false);
    }
  }, [nodes, edges, cycleNodes, pipelineName, description, router]);

  // ── Save as YAML template ──────────────────────────────────────────────────

  const handleSaveTemplate = useCallback(() => {
    if (nodes.length === 0) { toast.error("Canvas is empty"); return; }
    const yaml = dagToYaml(nodes, edges, pipelineName, description);
    const blob = new Blob([yaml], { type: "text/yaml" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${pipelineName || "pipeline"}.yaml`;
    a.click();
    URL.revokeObjectURL(url);
    toast.success("Template saved");
  }, [nodes, edges, pipelineName, description]);

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <AppShell>
      <div className="h-full flex flex-col bg-gray-950">
        {/* Header */}
        <div className="flex items-center gap-3 px-6 py-3 border-b border-gray-800 shrink-0">
          <Link href="/pipelines" className="text-gray-400 hover:text-white transition-colors">
            <ChevronLeft size={18} />
          </Link>
          <GitBranch size={18} className="text-blue-400" />
          <h1 className="text-white font-semibold text-base">Pipeline Builder</h1>
          <div className="flex-1" />
          {cycleNodes.size > 0 && (
            <span className="flex items-center gap-1 text-xs text-red-400 bg-red-900/20 px-2 py-1 rounded-lg border border-red-800">
              <AlertTriangle size={12} /> Cycle detected
            </span>
          )}
          <button
            onClick={handleSaveTemplate}
            disabled={nodes.length === 0}
            className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-gray-800 text-gray-200 hover:bg-gray-700 transition-colors disabled:opacity-40"
          >
            <Save size={13} /> Save Template
          </button>
          <button
            onClick={handleTestRun}
            disabled={running || nodes.length === 0 || cycleNodes.size > 0}
            className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-green-700 text-white hover:bg-green-600 transition-colors disabled:opacity-40"
          >
            <Play size={13} /> {running ? "Dispatching…" : "Test Run"}
          </button>
        </div>

        {/* Main area */}
        <div className="flex flex-1 overflow-hidden">
          {/* Node palette */}
          <div className="w-44 shrink-0 border-r border-gray-800 bg-gray-900 p-3 flex flex-col gap-4">
            <div>
              <p className="text-xs text-gray-500 font-semibold uppercase tracking-wider mb-2">Roles</p>
              <div className="flex flex-col gap-2">
                {ROLES.map(({ role, label, color }) => (
                  <div
                    key={role}
                    draggable
                    onDragStart={(e) => e.dataTransfer.setData("application/agentic-role", role)}
                    className={`
                      cursor-grab rounded-lg border-2 px-3 py-2 text-xs font-semibold text-center
                      select-none hover:opacity-90 active:cursor-grabbing transition-opacity
                      ${color}
                    `}
                  >
                    {label}
                  </div>
                ))}
              </div>
            </div>
            <div>
              <p className="text-xs text-gray-500 font-semibold uppercase tracking-wider mb-2">Pipeline</p>
              <input
                className="w-full bg-gray-800 border border-gray-700 rounded-md px-2 py-1.5 text-xs text-white placeholder-gray-500 mb-2 focus:outline-none focus:border-blue-500"
                placeholder="Name…"
                value={pipelineName}
                onChange={(e) => setPipelineName(e.target.value)}
              />
              <textarea
                className="w-full bg-gray-800 border border-gray-700 rounded-md px-2 py-1.5 text-xs text-white placeholder-gray-500 resize-none focus:outline-none focus:border-blue-500"
                placeholder="Description / task…"
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>
            <div className="mt-auto text-xs text-gray-600 leading-relaxed">
              <p><kbd className="bg-gray-800 px-1 py-0.5 rounded">Shift</kbd>+drag → feedback edge</p>
              <p className="mt-1">Drag roles onto canvas</p>
            </div>
          </div>

          {/* Canvas */}
          <div ref={reactFlowWrapper} className="flex-1 relative">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={NODE_TYPES}
              edgeTypes={EDGE_TYPES}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeClick={onNodeClick}
              onPaneClick={onPaneClick}
              onDrop={onDrop}
              onDragOver={onDragOver}
              fitView
              className="bg-gray-950"
            >
              <Background color="#374151" gap={20} />
              <Controls className="!bg-gray-900 !border-gray-700 !text-white" />
              <MiniMap
                className="!bg-gray-900 !border-gray-700"
                nodeColor={(n) => {
                  const role = (n.data as DagNodeData).role;
                  const m: Record<string, string> = {
                    researcher: "#7c3aed",
                    coder: "#2563eb",
                    writer: "#16a34a",
                    analyst: "#ca8a04",
                    custom: "#4b5563",
                  };
                  return m[role] ?? "#4b5563";
                }}
              />
            </ReactFlow>

            {nodes.length === 0 && (
              <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                <div className="text-center">
                  <GitBranch size={40} className="text-gray-700 mx-auto mb-3" />
                  <p className="text-gray-600 text-sm">Drag agent roles onto the canvas</p>
                </div>
              </div>
            )}
          </div>

          {/* Config panel */}
          {selectedNode && (
            <div className="w-72 shrink-0 border-l border-gray-800 bg-gray-900 flex flex-col">
              <div className="flex items-center justify-between px-4 py-3 border-b border-gray-800">
                <h3 className="text-sm font-semibold text-white">Node Config</h3>
                <div className="flex items-center gap-2">
                  <button
                    onClick={deleteSelectedNode}
                    title="Delete node"
                    className="p-1 rounded text-gray-500 hover:text-red-400 hover:bg-red-900/20 transition-colors"
                  >
                    <Trash2 size={14} />
                  </button>
                  <button
                    onClick={() => setSelectedNode(null)}
                    className="p-1 rounded text-gray-500 hover:text-white transition-colors"
                  >
                    <X size={14} />
                  </button>
                </div>
              </div>

              <div className="flex-1 overflow-y-auto p-4 space-y-4">
                {/* Role */}
                <div>
                  <label className="block text-xs text-gray-400 mb-1">Role</label>
                  <select
                    className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
                    value={selectedNode.data.role}
                    onChange={(e) => updateNodeData("role", e.target.value)}
                  >
                    {ROLES.map(({ role, label }) => (
                      <option key={role} value={role}>{label}</option>
                    ))}
                  </select>
                </div>

                {/* Description / Prompt */}
                <div>
                  <label className="block text-xs text-gray-400 mb-1">Prompt / Description</label>
                  <textarea
                    className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-blue-500 resize-none"
                    rows={5}
                    placeholder="Describe what this agent should do…"
                    value={selectedNode.data.description}
                    onChange={(e) => updateNodeData("description", e.target.value)}
                  />
                </div>

                {/* Agent selector */}
                <div>
                  <label className="block text-xs text-gray-400 mb-1">Assign Running Agent (optional)</label>
                  <select
                    className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-blue-500"
                    value={selectedNode.data.agentId ?? ""}
                    onChange={(e) => updateNodeData("agentId", e.target.value)}
                  >
                    <option value="">— auto-select —</option>
                    {agents
                      .filter((a) => a.status === "running")
                      .map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.name} ({a.template_name})
                        </option>
                      ))}
                  </select>
                </div>

                {/* Priority */}
                <div>
                  <label className="block text-xs text-gray-400 mb-1">
                    Priority: <span className="text-white">{selectedNode.data.priority}</span>
                  </label>
                  <input
                    type="range"
                    min={1}
                    max={10}
                    value={selectedNode.data.priority}
                    onChange={(e) => updateNodeData("priority", Number(e.target.value))}
                    className="w-full accent-blue-500"
                  />
                  <div className="flex justify-between text-xs text-gray-600">
                    <span>Low (1)</span>
                    <span>High (10)</span>
                  </div>
                </div>

                {/* Node metadata */}
                <div className="border border-gray-800 rounded-lg p-3 text-xs text-gray-500">
                  <div className="flex justify-between mb-1">
                    <span>Node ID</span>
                    <span className="font-mono text-gray-400">{selectedNode.id}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Incoming edges</span>
                    <span className="text-gray-400">
                      {edges.filter((e) => e.target === selectedNode.id).length}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span>Outgoing edges</span>
                    <span className="text-gray-400">
                      {edges.filter((e) => e.source === selectedNode.id).length}
                    </span>
                  </div>
                  {cycleNodes.has(selectedNode.id) && (
                    <div className="mt-2 text-red-400 flex items-center gap-1">
                      <AlertTriangle size={10} /> Part of a cycle
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
