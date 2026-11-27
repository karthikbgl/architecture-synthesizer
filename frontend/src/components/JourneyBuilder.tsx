import React, { useState } from "react";
import type { WorkflowNodeSpec } from "../types/api";

export interface StagePaletteItem {
  stage: string;
  label: string;
  description: string;
}

export const STAGE_PALETTE: StagePaletteItem[] = [
  {
    stage: "ingest",
    label: "Ingest Sources",
    description: "Read GitHub/GitLab/local code, Confluence wikis, Word docs, diagrams & chat",
  },
  {
    stage: "discover_ontology",
    label: "Discover Ontology",
    description: "Run deterministic AST/SQL/IaC/doc analyzers + optional LLM enrichment",
  },
  {
    stage: "ground_ontology",
    label: "Ground Ontology",
    description: "Reconcile entities with certified enterprise glossary & NVIDIA Auto Ontology",
  },
  {
    stage: "llm_review",
    label: "LLM Architecture Review",
    description: "Run custom prompt review & gap check before rendering output",
  },
  {
    stage: "render",
    label: "Render Target Spec",
    description: "Project ontology to FINOS CALM, C4 Model, Structurizr, or JSON-LD",
  },
  {
    stage: "validate",
    label: "Schema Validate",
    description: "Validate output against Draft 2020-12 JSON Schema (supports LangGraph retry)",
  },
];

function rewireSequentialEdges(nodes: WorkflowNodeSpec[]): WorkflowNodeSpec[] {
  return nodes.map((node, idx) => ({
    ...node,
    next_node: idx < nodes.length - 1 ? nodes[idx + 1].id : null,
  }));
}

function stageLabel(stage: string): string {
  return STAGE_PALETTE.find((s) => s.stage === stage)?.label ?? stage;
}

interface JourneyBuilderProps {
  orchestrator: "langgraph" | "langchain";
  nodes: WorkflowNodeSpec[];
  onChange: (next: WorkflowNodeSpec[]) => void;
}

export const JourneyBuilder: React.FC<JourneyBuilderProps> = ({
  orchestrator,
  nodes,
  onChange,
}) => {
  const [selectedIdx, setSelectedIdx] = useState<number | null>(nodes.length > 0 ? 0 : null);
  const [draggedIdx, setDraggedIdx] = useState<number | null>(null);
  const [draggedStage, setDraggedStage] = useState<string | null>(null);

  const addStage = (stage: string, insertAt?: number): void => {
    const base = stage.replace("_ontology", "");
    const existingIds = new Set(nodes.map((n) => n.id));
    let id = base;
    let counter = 2;
    while (existingIds.has(id)) {
      id = `${base}_${counter++}`;
    }
    const newNode: WorkflowNodeSpec = {
      id,
      stage,
      prompt_template: "",
      next_node: null,
      on_validation_error: null,
    };
    const next = [...nodes];
    const targetPos = insertAt !== undefined ? insertAt : next.length;
    next.splice(targetPos, 0, newNode);
    onChange(rewireSequentialEdges(next));
    setSelectedIdx(targetPos);
  };

  const moveNode = (fromIdx: number, toIdx: number): void => {
    if (toIdx < 0 || toIdx >= nodes.length || fromIdx === toIdx) return;
    const next = [...nodes];
    const [moved] = next.splice(fromIdx, 1);
    next.splice(toIdx, 0, moved);
    onChange(rewireSequentialEdges(next));
    setSelectedIdx(toIdx);
  };

  const removeNode = (idx: number): void => {
    const next = nodes.filter((_, i) => i !== idx);
    onChange(rewireSequentialEdges(next));
    setSelectedIdx(next.length > 0 ? Math.min(idx, next.length - 1) : null);
  };

  const updateSelected = (patch: Partial<WorkflowNodeSpec>): void => {
    if (selectedIdx === null || !nodes[selectedIdx]) return;
    const next = nodes.map((n, i) => (i === selectedIdx ? { ...n, ...patch } : n));
    onChange(rewireSequentialEdges(next));
  };

  const selectedNode = selectedIdx !== null ? nodes[selectedIdx] : null;

  return (
    <section className="journey-shell">
      <div className="row-between" style={{ marginBottom: "0.5rem" }}>
        <div>
          <strong>Visual Template Journey Builder ({orchestrator.toUpperCase()})</strong>
          <p className="muted">
            Drag stages onto the journey canvas, drag cards to reorder, or click a step to edit
            prompts &amp; retry edges.
          </p>
        </div>
        <span className="pill pill-primary">{nodes.length} steps</span>
      </div>

      <div className="journey-palette" aria-label="Journey Stage Palette">
        {STAGE_PALETTE.map((item) => (
          <div
            key={item.stage}
            draggable
            className="palette-chip"
            title={item.description}
            onDragStart={(e) => {
              setDraggedStage(item.stage);
              setDraggedIdx(null);
              e.dataTransfer.setData("text/plain", `palette:${item.stage}`);
            }}
            onDragEnd={() => setDraggedStage(null)}
          >
            <span>{item.label}</span>
            <button
              type="button"
              className="outline btn-compact"
              aria-label={`Add ${item.label}`}
              onClick={() => addStage(item.stage)}
            >
              +
            </button>
          </div>
        ))}
      </div>

      <div
        className="journey-canvas"
        aria-label="Template Journey Canvas"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          const payload = e.dataTransfer.getData("text/plain");
          const stage = draggedStage || (payload.startsWith("palette:") ? payload.slice(8) : null);
          if (stage) {
            addStage(stage);
            setDraggedStage(null);
          }
        }}
      >
        {nodes.length === 0 ? (
          <p className="muted">Drop workflow blocks here to compose your architecture journey.</p>
        ) : (
          nodes.map((node, idx) => (
            <React.Fragment key={`${node.id}-${idx}`}>
              <div
                draggable
                className={`journey-node ${selectedIdx === idx ? "journey-node-selected" : ""}`}
                onClick={() => setSelectedIdx(idx)}
                onDragStart={(e) => {
                  setDraggedIdx(idx);
                  setDraggedStage(null);
                  e.dataTransfer.setData("text/plain", `node:${idx}`);
                }}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  const payload = e.dataTransfer.getData("text/plain");
                  if (draggedStage || payload.startsWith("palette:")) {
                    const st = draggedStage || payload.slice(8);
                    addStage(st, idx);
                    setDraggedStage(null);
                  } else {
                    const srcIdx =
                      draggedIdx !== null
                        ? draggedIdx
                        : payload.startsWith("node:")
                          ? Number(payload.slice(5))
                          : -1;
                    if (srcIdx >= 0) {
                      moveNode(srcIdx, idx);
                    }
                    setDraggedIdx(null);
                  }
                }}
              >
                <div className="row-between">
                  <span className="pill pill-primary">{idx + 1}</span>
                  <div className="row-gap">
                    <button
                      type="button"
                      className="outline secondary btn-compact"
                      aria-label={`Move ${node.id} left`}
                      disabled={idx === 0}
                      onClick={(e) => {
                        e.stopPropagation();
                        moveNode(idx, idx - 1);
                      }}
                    >
                      ←
                    </button>
                    <button
                      type="button"
                      className="outline secondary btn-compact"
                      aria-label={`Move ${node.id} right`}
                      disabled={idx === nodes.length - 1}
                      onClick={(e) => {
                        e.stopPropagation();
                        moveNode(idx, idx + 1);
                      }}
                    >
                      →
                    </button>
                    <button
                      type="button"
                      className="outline secondary btn-compact"
                      aria-label={`Remove ${node.id}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        removeNode(idx);
                      }}
                    >
                      ✕
                    </button>
                  </div>
                </div>
                <strong>{stageLabel(node.stage)}</strong>
                <small className="muted">id: {node.id}</small>
                {node.on_validation_error ? (
                  <span className="pill pill-ok">↺ retry → {node.on_validation_error}</span>
                ) : null}
              </div>
              {idx < nodes.length - 1 ? <span className="journey-arrow">━━▶</span> : null}
            </React.Fragment>
          ))
        )}
      </div>

      {selectedNode ? (
        <article style={{ marginBottom: 0 }}>
          <header>
            <strong style={{ fontSize: "0.95rem" }}>Step Inspector: {selectedNode.id}</strong>
          </header>
          <div className="grid">
            <label>
              Step ID
              <input
                aria-label="Step ID"
                value={selectedNode.id}
                onChange={(e) => updateSelected({ id: e.target.value })}
              />
            </label>
            <label>
              Prompt Template ({"{project_name}"}, {"{output_target}"})
              <input
                aria-label="Step Prompt Template"
                placeholder="Optional prompt instructions for this journey stage"
                value={selectedNode.prompt_template ?? ""}
                onChange={(e) => updateSelected({ prompt_template: e.target.value })}
              />
            </label>
            {orchestrator === "langgraph" ? (
              <label>
                On Validation Error (LangGraph Retry)
                <select
                  aria-label="On Validation Error"
                  value={selectedNode.on_validation_error ?? ""}
                  onChange={(e) =>
                    updateSelected({ on_validation_error: e.target.value || null })
                  }
                >
                  <option value="">None (Continue)</option>
                  {nodes
                    .filter((n) => n.id !== selectedNode.id)
                    .map((n) => (
                      <option key={n.id} value={n.id}>
                        Loop back to {n.id}
                      </option>
                    ))}
                </select>
              </label>
            ) : null}
          </div>
        </article>
      ) : null}
    </section>
  );
};
