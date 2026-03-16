"use client";

/**
 * app/templates/editor/page.tsx — Monaco YAML template editor with validation,
 * live preview panel, and drag-and-drop upload.
 * Phase 9, Task 9.12
 */

import { useState, useCallback, useRef, DragEvent } from "react";
import dynamic from "next/dynamic";
import { toast } from "sonner";
import {
  FileCode,
  Upload,
  Save,
  Eye,
  EyeOff,
  AlertTriangle,
  CheckCircle,
  ChevronLeft,
  Loader2,
} from "lucide-react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

const MonacoEditor = dynamic(() => import("@monaco-editor/react"), { ssr: false });

// ── YAML validation (minimal structural check) ────────────────────────────────

interface ValidationResult {
  valid: boolean;
  errors: string[];
}

function validateYaml(content: string): ValidationResult {
  const errors: string[] = [];
  const lines = content.split("\n");

  // Required top-level keys for a pipeline template
  const required = ["name", "steps"];
  required.forEach((key) => {
    if (!lines.some((l) => l.trimStart().startsWith(`${key}:`))) {
      errors.push(`Missing required field: "${key}"`);
    }
  });

  // Check indentation is consistent (no mixed tabs/spaces)
  lines.forEach((line, i) => {
    if (/^\t/.test(line)) {
      errors.push(`Line ${i + 1}: Tab character found — use spaces`);
    }
  });

  // Check no duplicate top-level keys
  const topKeys: string[] = [];
  lines.forEach((line, i) => {
    const match = line.match(/^([a-zA-Z_][a-zA-Z0-9_]*):/);
    if (match) {
      if (topKeys.includes(match[1])) {
        errors.push(`Line ${i + 1}: Duplicate key "${match[1]}"`);
      }
      topKeys.push(match[1]);
    }
  });

  return { valid: errors.length === 0, errors };
}

// ── Preview renderer ──────────────────────────────────────────────────────────

function YamlPreview({ content }: { content: string }) {
  function parseSimpleYaml(yaml: string): Record<string, unknown> {
    const obj: Record<string, unknown> = {};
    let currentKey = "";
    let inList = false;
    const list: unknown[] = [];

    yaml.split("\n").forEach((line) => {
      if (line.startsWith("#") || !line.trim()) return;
      const topMatch = line.match(/^([a-zA-Z_][a-zA-Z0-9_]*):\s*(.*)/);
      if (topMatch && !line.startsWith(" ")) {
        if (currentKey && inList) obj[currentKey] = list.splice(0);
        currentKey = topMatch[1];
        inList = false;
        if (topMatch[2]) obj[currentKey] = topMatch[2].replace(/^["']|["']$/g, "");
      } else if (line.match(/^\s{2,}-\s+/) && currentKey) {
        inList = true;
        list.push(line.replace(/^\s+-\s+/, ""));
      }
    });
    if (currentKey && inList) obj[currentKey] = list.splice(0);
    return obj;
  }

  const parsed = parseSimpleYaml(content);

  return (
    <div className="p-4 space-y-4">
      {!!parsed.name && (
        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-1">Name</p>
          <p className="text-white font-semibold">{String(parsed.name)}</p>
        </div>
      )}
      {!!parsed.description && (
        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-1">Description</p>
          <p className="text-gray-300 text-sm">{String(parsed.description)}</p>
        </div>
      )}
      {!!parsed.version && (
        <div className="flex items-center gap-2">
          <span className="text-xs text-gray-500">Version:</span>
          <span className="text-xs font-mono text-blue-400">{String(parsed.version)}</span>
        </div>
      )}
      {!!parsed.category && (
        <div>
          <span className="text-xs px-2 py-0.5 rounded-full bg-purple-900 text-purple-300 font-medium">
            {String(parsed.category)}
          </span>
        </div>
      )}
      {Array.isArray(parsed.steps) && (
        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-2">Steps</p>
          <div className="space-y-2">
            {(parsed.steps as string[]).map((s, i) => (
              <div key={i} className="bg-gray-800 rounded-lg px-3 py-2 text-xs text-gray-300">
                {s}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Default template scaffold ─────────────────────────────────────────────────

const DEFAULT_TEMPLATE = `name: my-pipeline
description: >-
  Describe what this pipeline does.
version: "1.0"
author: dashboard
category: custom
variables: []

steps:
  - id: step_1
    role: researcher
    description: Research the topic thoroughly.
    priority: 5
    depends_on: []

  - id: step_2
    role: writer
    description: Write a report based on the research.
    priority: 5
    depends_on:
      - step_1
`;

// ── Main page ─────────────────────────────────────────────────────────────────

export default function TemplateEditorPage() {
  const [content, setContent] = useState(DEFAULT_TEMPLATE);
  const [preview, setPreview] = useState(false);
  const [validation, setValidation] = useState<ValidationResult>({ valid: true, errors: [] });
  const [saving, setSaving] = useState(false);
  const [templateName, setTemplateName] = useState("my-pipeline");
  const dragRef = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState(false);

  const handleChange = useCallback((val: string | undefined) => {
    const v = val ?? "";
    setContent(v);
    setValidation(validateYaml(v));
    // Sync template name from content
    const m = v.match(/^name:\s*(.+)/m);
    if (m) setTemplateName(m[1].trim().replace(/^["']|["']$/g, ""));
  }, []);

  // ── Drag-and-drop upload ──────────────────────────────────────────────────

  const onDragOver = (e: DragEvent) => { e.preventDefault(); setDragging(true); };
  const onDragLeave = () => setDragging(false);
  const onDrop = useCallback((e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    if (!file.name.endsWith(".yaml") && !file.name.endsWith(".yml")) {
      toast.error("Only .yaml / .yml files accepted");
      return;
    }
    const reader = new FileReader();
    reader.onload = (ev) => {
      const text = ev.target?.result as string;
      setContent(text);
      setValidation(validateYaml(text));
      toast.success(`Loaded ${file.name}`);
    };
    reader.readAsText(file);
  }, []);

  // ── Save to API ───────────────────────────────────────────────────────────

  const handleSave = useCallback(async () => {
    const v = validateYaml(content);
    if (!v.valid) {
      toast.error("Fix validation errors before saving");
      return;
    }

    // Parse out the key fields for the API
    const lines = content.split("\n");
    const get = (key: string) => {
      const l = lines.find((l) => l.startsWith(`${key}:`));
      return l ? l.replace(`${key}:`, "").trim().replace(/^["'>-]+\s*/g, "").replace(/["']$/g, "") : "";
    };

    // Build steps array from YAML (simplified parse)
    const stepsStart = content.indexOf("\nsteps:");
    const stepsYaml = stepsStart >= 0 ? content.slice(stepsStart) : "";
    const stepIds = [...stepsYaml.matchAll(/^\s{2,4}-\s+id:\s+(.+)/gm)].map((m) => m[1].trim());

    setSaving(true);
    try {
      await apiFetch("/pipeline-templates", {
        method: "POST",
        body: JSON.stringify({
          name: get("name") || templateName,
          description: get("description") || undefined,
          category: get("category") || undefined,
          plan: { yaml: content, step_ids: stepIds },
          variables: [],
        }),
      });
      toast.success("Template saved to library");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }, [content, templateName]);

  // ── Download as file ──────────────────────────────────────────────────────

  const handleDownload = () => {
    const blob = new Blob([content], { type: "text/yaml" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${templateName || "template"}.yaml`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <AppShell>
      <div className="flex flex-col h-full bg-gray-950">
        {/* Header */}
        <div className="flex items-center gap-3 px-6 py-3 border-b border-gray-800 shrink-0">
          <Link href="/templates" className="text-gray-400 hover:text-white transition-colors">
            <ChevronLeft size={18} />
          </Link>
          <FileCode size={18} className="text-blue-400" />
          <h1 className="text-white font-semibold text-base flex-1">Template Editor</h1>

          {/* Validation badge */}
          {validation.valid ? (
            <span className="flex items-center gap-1 text-xs text-green-400 bg-green-900/20 px-2 py-1 rounded-lg border border-green-800">
              <CheckCircle size={11} /> Valid YAML
            </span>
          ) : (
            <span className="flex items-center gap-1 text-xs text-red-400 bg-red-900/20 px-2 py-1 rounded-lg border border-red-800">
              <AlertTriangle size={11} /> {validation.errors.length} error{validation.errors.length !== 1 ? "s" : ""}
            </span>
          )}

          <button
            onClick={() => setPreview((v) => !v)}
            className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-gray-800 text-gray-200 hover:bg-gray-700 transition-colors"
          >
            {preview ? <EyeOff size={13} /> : <Eye size={13} />}
            {preview ? "Hide Preview" : "Preview"}
          </button>

          <button
            onClick={handleDownload}
            className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-gray-800 text-gray-200 hover:bg-gray-700 transition-colors"
          >
            <Upload size={13} className="rotate-180" /> Download
          </button>

          <button
            onClick={handleSave}
            disabled={saving || !validation.valid}
            className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-blue-600 text-white hover:bg-blue-500 transition-colors disabled:opacity-40"
          >
            {saving ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />}
            Save to Library
          </button>
        </div>

        {/* Drag-and-drop overlay + main content */}
        <div
          ref={dragRef}
          onDragOver={onDragOver}
          onDragLeave={onDragLeave}
          onDrop={onDrop}
          className={`flex flex-1 overflow-hidden relative ${dragging ? "ring-inset ring-2 ring-blue-500" : ""}`}
        >
          {dragging && (
            <div className="absolute inset-0 z-50 flex items-center justify-center bg-gray-950/80 backdrop-blur-sm pointer-events-none">
              <div className="flex flex-col items-center gap-2 text-blue-400">
                <Upload size={36} />
                <p className="text-lg font-semibold">Drop YAML file</p>
              </div>
            </div>
          )}

          {/* Editor */}
          <div className={`${preview ? "w-1/2" : "flex-1"} flex flex-col`}>
            {/* Validation errors */}
            {!validation.valid && (
              <div className="px-4 py-2 bg-red-950/30 border-b border-red-900">
                {validation.errors.map((e, i) => (
                  <p key={i} className="text-xs text-red-400 flex items-center gap-1">
                    <AlertTriangle size={10} /> {e}
                  </p>
                ))}
              </div>
            )}
            <div className="flex-1">
              <MonacoEditor
                height="100%"
                language="yaml"
                theme="vs-dark"
                value={content}
                onChange={handleChange}
                options={{
                  fontSize: 13,
                  minimap: { enabled: false },
                  wordWrap: "on",
                  lineNumbers: "on",
                  scrollBeyondLastLine: false,
                  tabSize: 2,
                  insertSpaces: true,
                }}
              />
            </div>
          </div>

          {/* Preview panel */}
          {preview && (
            <div className="w-1/2 border-l border-gray-800 bg-gray-900 overflow-y-auto">
              <div className="px-4 py-2.5 border-b border-gray-800">
                <p className="text-xs text-gray-500 font-semibold uppercase tracking-wide">Preview</p>
              </div>
              <YamlPreview content={content} />
            </div>
          )}
        </div>

        {/* Footer hint */}
        <div className="px-6 py-2 border-t border-gray-800 flex items-center gap-4 text-xs text-gray-600">
          <Upload size={12} className="text-gray-700" />
          <span>Drag & drop a .yaml file to load it</span>
          <span className="ml-auto">
            {content.split("\n").length} lines · {new Blob([content]).size} bytes
          </span>
        </div>
      </div>
    </AppShell>
  );
}
