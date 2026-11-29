import React, { useMemo, useState } from "react";
import type { ApiClient } from "../api/client";
import type {
  ArchitectureGraphEdge,
  ArchitectureGraphNode,
  ControlFlowGraph,
  DriftStatus,
  EntityDeepDiveReport,
  OntologyEntity,
  OntologyRelation,
} from "../types/api";
import { MermaidView } from "./MermaidView";

export interface OpenApiParamSpec {
  name: string;
  type: string;
  in: string;
  required: boolean;
}

export interface OpenApiOperationSpec {
  method: string;
  path: string;
  operation_id: string;
  signature: string;
  description: string;
  parameters: OpenApiParamSpec[];
  response_model: string;
  status_code: string;
  tags: string[];
  line?: number;
}

interface ParsedSymbolMethod {
  name: string;
  signature: string;
  description?: string;
  line?: number;
}

interface ParsedSymbolClass {
  name: string;
  description?: string;
  methods?: ParsedSymbolMethod[];
  line?: number;
}

interface ParsedSymbolsBlock {
  classes?: ParsedSymbolClass[];
  functions?: ParsedSymbolMethod[];
}

type InspectableNode = ArchitectureGraphNode | OntologyEntity;
type InspectableEdge = ArchitectureGraphEdge | OntologyRelation;

interface RecursiveStructureDrawerProps {
  nodes: InspectableNode[];
  edges: InspectableEdge[];
  selectedNodeId: string | null;
  onSelectNode: (nodeId: string) => void;
  api?: ApiClient;
  projectId?: string;
}

const DRIFT_LABELS: Record<DriftStatus, string> = {
  confirmed: "Confirmed (Code + Docs)",
  undocumented_reality: "Shadow Architecture (Code Only)",
  documentation_drift: "Doc Drift (Docs Only)",
  unverified: "Unverified",
};

const HTTP_METHOD_COLORS: Record<string, string> = {
  GET: "#10b981",
  POST: "#3b82f6",
  PUT: "#f59e0b",
  PATCH: "#a855f7",
  DELETE: "#ef4444",
};

function getMetadata(node: InspectableNode): Record<string, unknown> {
  const rec = node as unknown as {
    metadata?: Record<string, unknown>;
    attributes?: Record<string, unknown>;
  };
  return rec.metadata ?? rec.attributes ?? {};
}

function getParentId(node: InspectableNode): string | null {
  const rec = node as unknown as { parent_id?: string | null };
  return rec.parent_id ?? null;
}

function extractOpenApiOp(node: InspectableNode): OpenApiOperationSpec | null {
  const meta = getMetadata(node);
  const op = meta.openapi_operation as OpenApiOperationSpec | undefined;
  if (op && op.method && op.path) {
    return op;
  }
  const match = node.name.match(/^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(\S+)/i);
  if (node.kind === "interface" || match) {
    const method = (match?.[1] ?? "GET").toUpperCase();
    const path = match?.[2] ?? node.name;
    return {
      method,
      path,
      operation_id: node.id,
      signature: `${method} ${path}`,
      description: node.description || `API interface ${node.name}`,
      parameters: [],
      response_model: "JSON",
      status_code: method === "POST" ? "201" : "200",
      tags: [],
    };
  }
  return null;
}

function buildOpenApiSnippet(op: OpenApiOperationSpec): string {
  const spec = {
    openapi: "3.1.0",
    paths: {
      [op.path]: {
        [op.method.toLowerCase()]: {
          operationId: op.operation_id,
          summary: op.description,
          tags: op.tags.length > 0 ? op.tags : ["api"],
          parameters: op.parameters
            .filter((p) => p.in === "path" || p.in === "query")
            .map((p) => ({
              name: p.name,
              in: p.in,
              required: p.required,
              schema: { type: p.type },
            })),
          responses: {
            [op.status_code || "200"]: {
              description: "Successful Response",
              content: {
                "application/json": {
                  schema: { type: op.response_model || "object" },
                },
              },
            },
          },
        },
      },
    },
  };
  return JSON.stringify(spec, null, 2);
}

export const RecursiveStructureDrawer: React.FC<RecursiveStructureDrawerProps> = ({
  nodes,
  edges,
  selectedNodeId,
  onSelectNode,
  api,
  projectId,
}) => {
  const [showRawOpenApi, setShowRawOpenApi] = useState(false);
  const [cfgData, setCfgData] = useState<ControlFlowGraph | null>(null);
  const [deepDive, setDeepDive] = useState<EntityDeepDiveReport | null>(null);
  const [loadingPanel, setLoadingPanel] = useState<"cfg" | "deep_dive" | null>(null);
  const [panelError, setPanelError] = useState<string | null>(null);

  const nodeMap = useMemo(() => {
    const map = new Map<string, InspectableNode>();
    for (const n of nodes) map.set(n.id, n);
    return map;
  }, [nodes]);

  const currentNode = useMemo(() => {
    if (selectedNodeId && nodeMap.has(selectedNodeId)) {
      return nodeMap.get(selectedNodeId) ?? null;
    }
    return null;
  }, [selectedNodeId, nodeMap]);

  // Build recursive ancestor breadcrumb trail (guarding against cycles)
  const breadcrumbs = useMemo(() => {
    if (!currentNode) return [];
    const chain: InspectableNode[] = [];
    const seen = new Set<string>();
    let cursor: InspectableNode | undefined = currentNode;
    while (cursor && !seen.has(cursor.id)) {
      seen.add(cursor.id);
      chain.unshift(cursor);
      const pid = getParentId(cursor);
      cursor = pid ? nodeMap.get(pid) : undefined;
    }
    return chain;
  }, [currentNode, nodeMap]);

  // Child nodes: direct parent_id children OR EXPOSES / PART_OF reverse edges
  const children = useMemo(() => {
    if (!currentNode) return [];
    const childIds = new Set<string>();
    for (const n of nodes) {
      if (getParentId(n) === currentNode.id && n.id !== currentNode.id) {
        childIds.add(n.id);
      }
    }
    for (const e of edges) {
      if (e.source_id === currentNode.id && e.predicate === "exposes") {
        childIds.add(e.target_id);
      } else if (e.target_id === currentNode.id && e.predicate === "part_of") {
        childIds.add(e.source_id);
      }
    }
    return Array.from(childIds)
      .map((id) => nodeMap.get(id))
      .filter((n): n is InspectableNode => Boolean(n));
  }, [currentNode, nodes, edges, nodeMap]);

  const childEndpoints = useMemo(
    () =>
      children
        .map((c) => ({ node: c, op: extractOpenApiOp(c) }))
        .filter((item): item is { node: InspectableNode; op: OpenApiOperationSpec } =>
          Boolean(item.op)
        ),
    [children]
  );

  const nonEndpointChildren = useMemo(
    () => children.filter((c) => !extractOpenApiOp(c)),
    [children]
  );

  if (!currentNode) {
    return null;
  }

  const activeOp = extractOpenApiOp(currentNode);
  const meta = getMetadata(currentNode);
  const symbols = (meta.symbols as ParsedSymbolsBlock | undefined) ?? undefined;
  const classes = symbols?.classes ?? [];
  const functions = symbols?.functions ?? [];

  const handleLoadCfg = async (): Promise<void> => {
    if (!api || !projectId || !currentNode) return;
    setLoadingPanel("cfg");
    setPanelError(null);
    try {
      const result = await api.getEntityCfg(projectId, currentNode.id);
      setCfgData(result);
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : "Failed to build Control Flow Graph");
    } finally {
      setLoadingPanel(null);
    }
  };

  const handleLoadDeepDive = async (): Promise<void> => {
    if (!api || !projectId || !currentNode) return;
    setLoadingPanel("deep_dive");
    setPanelError(null);
    try {
      const result = await api.deepDiveEntity(projectId, currentNode.id);
      setDeepDive(result);
      if (result.cfg) {
        setCfgData(result.cfg);
      }
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : "Failed to run Deep-Dive Analysis");
    } finally {
      setLoadingPanel(null);
    }
  };

  const cfgMetrics = meta.cfg_metrics as
    | {
        cyclomatic_complexity?: number;
        branch_count?: number;
        loop_count?: number;
        exception_handlers?: number;
        io_in_loop_warnings?: string[];
      }
    | undefined;
  const singleTableSchema = meta.db_schema as
    | {
        table_name: string;
        dialect?: string;
        source_file?: string;
        columns?: Array<{
          name: string;
          data_type: string;
          primary_key?: boolean;
          nullable?: boolean;
          unique?: boolean;
          foreign_key?: string | null;
        }>;
      }
    | undefined;
  const dbSchemasBundle = meta.database_schemas as
    | {
        table_count: number;
        tables: Array<{
          table_name: string;
          dialect?: string;
          columns: Array<{
            name: string;
            data_type: string;
            primary_key?: boolean;
            nullable?: boolean;
            unique?: boolean;
            foreign_key?: string | null;
          }>;
        }>;
        er_mermaid?: string;
      }
    | undefined;
  const codeEvidence = currentNode.code_evidence ?? [];
  const docEvidence = currentNode.doc_evidence ?? [];
  const driftStatus = currentNode.drift_status;
  const activeCfg = cfgData && cfgData.entity_id === currentNode.id ? cfgData : null;
  const activeDeepDive = deepDive && deepDive.entity_id === currentNode.id ? deepDive : null;

  return (
    <section
      aria-label="Recursive Structure and OpenAPI Explorer"
      className="provenance-panel"
      style={{ marginTop: "0.75rem" }}
    >
      {/* Breadcrumb Navigation */}
      <div className="row-between" style={{ marginBottom: "0.45rem" }}>
        <nav aria-label="Structure breadcrumb" className="row-gap" style={{ flexWrap: "wrap" }}>
          <small className="muted">
            <strong>Structure Path:</strong>
          </small>
          {breadcrumbs.map((crumb, idx) => (
            <React.Fragment key={crumb.id}>
              {idx > 0 ? <small className="muted">›</small> : null}
              <button
                type="button"
                className={
                  crumb.id === currentNode.id
                    ? "btn-compact"
                    : "outline secondary btn-compact"
                }
                onClick={() => onSelectNode(crumb.id)}
              >
                {crumb.name}
              </button>
            </React.Fragment>
          ))}
        </nav>
        <span className="pill">{currentNode.kind.toUpperCase()}</span>
      </div>

      {/* OpenAPI 3.1 Spec Card when inspecting an API / Endpoint */}
      {activeOp ? (
        <div
          style={{
            border: "1px solid var(--border-color, #334155)",
            borderRadius: "8px",
            padding: "0.7rem",
            marginBottom: "0.65rem",
          }}
        >
          <div className="row-between" style={{ marginBottom: "0.4rem" }}>
            <div className="row-gap">
              <span
                className="pill"
                style={{
                  background: HTTP_METHOD_COLORS[activeOp.method] ?? "#3b82f6",
                  color: "#fff",
                  fontWeight: 700,
                }}
              >
                {activeOp.method}
              </span>
              <code>{activeOp.path}</code>
              <span className="pill pill-ok">HTTP {activeOp.status_code}</span>
            </div>
            <button
              type="button"
              className="outline secondary btn-compact"
              onClick={() => setShowRawOpenApi((v) => !v)}
            >
              {showRawOpenApi ? "Hide OpenAPI 3.1 Spec" : "OpenAPI 3.1 Spec"}
            </button>
          </div>

          <p style={{ marginBottom: "0.4rem" }}>{activeOp.description}</p>

          <div style={{ marginBottom: "0.45rem" }}>
            <small className="muted" style={{ display: "block", fontWeight: 700 }}>
              Signature
            </small>
            <code style={{ display: "block", whiteSpace: "pre-wrap" }}>{activeOp.signature}</code>
          </div>

          {activeOp.parameters.length > 0 ? (
            <div className="overflow-auto" style={{ marginBottom: "0.45rem" }}>
              <table className="striped" style={{ marginBottom: 0 }}>
                <thead>
                  <tr>
                    <th>Parameter</th>
                    <th>In</th>
                    <th>Type</th>
                    <th>Required</th>
                  </tr>
                </thead>
                <tbody>
                  {activeOp.parameters.map((param) => (
                    <tr key={param.name}>
                      <td>
                        <code>{param.name}</code>
                      </td>
                      <td>
                        <span className="pill">{param.in}</span>
                      </td>
                      <td>
                        <code>{param.type}</code>
                      </td>
                      <td>{param.required ? "Yes" : "Optional"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          <small className="muted">
            <strong>Response Schema:</strong> <code>{activeOp.response_model}</code> ·{" "}
            <strong>operationId:</strong> <code>{activeOp.operation_id}</code>
          </small>

          {showRawOpenApi ? (
            <pre className="code-output" style={{ marginTop: "0.5rem", maxHeight: "220px" }}>
              {buildOpenApiSnippet(activeOp)}
            </pre>
          ) : null}
        </div>
      ) : null}

      {/* Child API Endpoints exposed by this Container / Module / System */}
      {childEndpoints.length > 0 ? (
        <div style={{ marginBottom: "0.6rem" }}>
          <small className="muted" style={{ display: "block", fontWeight: 700, marginBottom: "0.3rem" }}>
            Exposed API Endpoints ({childEndpoints.length}) — click any endpoint for signature &amp; OpenAPI docs:
          </small>
          <div style={{ display: "flex", flexDirection: "column", gap: "0.3rem" }}>
            {childEndpoints.map(({ node, op }) => (
              <button
                key={node.id}
                type="button"
                className="outline btn-compact"
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  textAlign: "left",
                }}
                onClick={() => onSelectNode(node.id)}
              >
                <span>
                  <strong style={{ color: HTTP_METHOD_COLORS[op.method] ?? "#3b82f6" }}>
                    {op.method}
                  </strong>{" "}
                  <code>{op.path}</code>
                </span>
                <small className="muted">{op.description.slice(0, 60)}</small>
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {/* Recursive Child Modules / Components */}
      {nonEndpointChildren.length > 0 ? (
        <div style={{ marginBottom: "0.6rem" }}>
          <small className="muted" style={{ display: "block", fontWeight: 700, marginBottom: "0.3rem" }}>
            Nested Structures ({nonEndpointChildren.length}) — click to drill down:
          </small>
          <div className="row-gap" style={{ flexWrap: "wrap" }}>
            {nonEndpointChildren.map((child) => (
              <button
                key={child.id}
                type="button"
                className="outline secondary btn-compact"
                onClick={() => onSelectNode(child.id)}
              >
                {child.name} ({child.kind}) →
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {/* Parsed Classes & Functions inside this module */}
      {classes.length > 0 || functions.length > 0 ? (
        <div>
          <small className="muted" style={{ display: "block", fontWeight: 700, marginBottom: "0.3rem" }}>
            Parsed Code Symbols ({classes.length} classes, {functions.length} functions):
          </small>
          {classes.map((cls) => (
            <details key={cls.name} style={{ marginBottom: "0.35rem" }}>
              <summary>
                <strong>class {cls.name}</strong>
                {cls.description ? <small className="muted"> — {cls.description}</small> : null}
              </summary>
              {(cls.methods ?? []).length > 0 ? (
                <ul style={{ marginBottom: 0 }}>
                  {(cls.methods ?? []).map((m) => (
                    <li key={m.name}>
                      <code>{m.signature}</code>
                      {m.description ? <small className="muted"> — {m.description}</small> : null}
                    </li>
                  ))}
                </ul>
              ) : (
                <small className="muted">No methods parsed.</small>
              )}
            </details>
          ))}
          {functions.length > 0 ? (
            <details>
              <summary>
                <strong>Functions ({functions.length})</strong>
              </summary>
              <ul style={{ marginBottom: 0 }}>
                {functions.map((fn) => (
                  <li key={fn.name}>
                    <code>{fn.signature}</code>
                    {fn.description ? <small className="muted"> — {fn.description}</small> : null}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      ) : null}

      {/* Dual-Provenance Evidence & Lightweight CFG Metrics */}
      {codeEvidence.length > 0 ||
      docEvidence.length > 0 ||
      (cfgMetrics && cfgMetrics.cyclomatic_complexity) ||
      (api && projectId) ? (
        <div
          style={{
            marginTop: "0.65rem",
            paddingTop: "0.55rem",
            borderTop: "1px dashed var(--pico-muted-border-color)",
          }}
        >
          <div className="row-between" style={{ marginBottom: "0.4rem", flexWrap: "wrap" }}>
            <div className="row-gap" style={{ flexWrap: "wrap" }}>
              {driftStatus && driftStatus !== "unverified" ? (
                <span className="pill pill-primary">{DRIFT_LABELS[driftStatus]}</span>
              ) : null}
              {cfgMetrics?.cyclomatic_complexity ? (
                <span className="pill">
                  CFG Complexity: {cfgMetrics.cyclomatic_complexity} ({cfgMetrics.branch_count ?? 0}{" "}
                  branches, {cfgMetrics.loop_count ?? 0} loops)
                </span>
              ) : null}
            </div>
            {api && projectId ? (
              <div className="row-gap">
                <button
                  type="button"
                  className="outline secondary btn-compact"
                  disabled={loadingPanel !== null}
                  onClick={() => void handleLoadCfg()}
                >
                  {loadingPanel === "cfg" ? "Building CFG..." : "Control Flow (CFG)"}
                </button>
                <button
                  type="button"
                  className="btn-compact"
                  disabled={loadingPanel !== null}
                  onClick={() => void handleLoadDeepDive()}
                >
                  {loadingPanel === "deep_dive" ? "Analyzing..." : "Deep-Dive Analysis"}
                </button>
              </div>
            ) : null}
          </div>

          {codeEvidence.length > 0 || docEvidence.length > 0 ? (
            <div className="row-gap" style={{ flexWrap: "wrap", marginBottom: "0.35rem" }}>
              {codeEvidence.map((ev) => (
                <span key={`ce-${ev}`} className="pill">
                  code: {ev}
                </span>
              ))}
              {docEvidence.map((ev) => (
                <span key={`de-${ev}`} className="pill">
                  doc: {ev}
                </span>
              ))}
            </div>
          ) : null}

          {panelError ? <small className="error-banner">{panelError}</small> : null}

          {activeDeepDive ? (
            <div style={{ marginTop: "0.45rem", marginBottom: "0.55rem" }}>
              <small className="muted" style={{ display: "block", fontWeight: 700 }}>
                CFG-Grounded Deep-Dive Summary
              </small>
              <p style={{ marginBottom: "0.35rem", fontSize: "0.84rem" }}>{activeDeepDive.summary}</p>
              {activeDeepDive.risks_and_hotspots.length > 0 ? (
                <ul style={{ marginBottom: "0.35rem", fontSize: "0.8rem" }}>
                  {activeDeepDive.risks_and_hotspots.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}

          {activeCfg ? (
            <div style={{ marginTop: "0.45rem" }}>
              <MermaidView
                title={`Control Flow Graph · ${activeCfg.entity_name}`}
                code={activeCfg.mermaid}
                downloadFilename={`${activeCfg.entity_id}-cfg.svg`}
              />
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Discovered Database Schema (Single Table or Full DB + ER Diagram) */}
      {singleTableSchema ? (
        <div
          aria-label={`Database schema for ${singleTableSchema.table_name}`}
          style={{
            marginTop: "0.65rem",
            paddingTop: "0.55rem",
            borderTop: "1px dashed var(--pico-muted-border-color)",
          }}
        >
          <div className="row-between" style={{ marginBottom: "0.35rem" }}>
            <strong>
              Table Schema: <code>{singleTableSchema.table_name}</code>
            </strong>
            {singleTableSchema.dialect ? (
              <span className="pill">{singleTableSchema.dialect}</span>
            ) : null}
          </div>
          {(singleTableSchema.columns ?? []).length > 0 ? (
            <table className="striped" style={{ fontSize: "0.8rem", marginBottom: 0 }}>
              <thead>
                <tr>
                  <th>Column</th>
                  <th>Type</th>
                  <th>Constraints</th>
                </tr>
              </thead>
              <tbody>
                {(singleTableSchema.columns ?? []).map((col) => (
                  <tr key={col.name}>
                    <td>
                      <code>{col.name}</code>
                    </td>
                    <td>
                      <code>{col.data_type}</code>
                    </td>
                    <td>
                      <div className="row-gap">
                        {col.primary_key ? <span className="pill pill-primary">PK</span> : null}
                        {col.foreign_key ? (
                          <span className="pill pill-ok">FK → {col.foreign_key}</span>
                        ) : null}
                        {col.unique ? <span className="pill">UNIQUE</span> : null}
                        {col.nullable === false && !col.primary_key ? (
                          <span className="pill">NOT NULL</span>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
        </div>
      ) : null}

      {dbSchemasBundle && dbSchemasBundle.table_count > 0 ? (
        <div
          aria-label="Discovered Database Schemas"
          style={{
            marginTop: "0.65rem",
            paddingTop: "0.55rem",
            borderTop: "1px dashed var(--pico-muted-border-color)",
          }}
        >
          <small className="muted" style={{ display: "block", fontWeight: 700, marginBottom: "0.35rem" }}>
            Discovered Database Schemas ({dbSchemasBundle.table_count} tables):
          </small>
          {dbSchemasBundle.tables.map((tbl) => (
            <details key={tbl.table_name} style={{ marginBottom: "0.3rem" }}>
              <summary>
                <strong>{tbl.table_name}</strong>{" "}
                <small className="muted">
                  ({tbl.columns.length} columns{tbl.dialect ? ` · ${tbl.dialect}` : ""})
                </small>
              </summary>
              <table className="striped" style={{ fontSize: "0.78rem", marginBottom: "0.25rem" }}>
                <tbody>
                  {tbl.columns.map((c) => (
                    <tr key={c.name}>
                      <td>
                        <code>{c.name}</code>
                      </td>
                      <td>
                        <code>{c.data_type}</code>
                      </td>
                      <td>
                        {c.primary_key ? "PK " : ""}
                        {c.foreign_key ? `FK → ${c.foreign_key}` : ""}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          ))}
          {dbSchemasBundle.er_mermaid ? (
            <div style={{ marginTop: "0.45rem" }}>
              <MermaidView
                title="Entity-Relationship (ER) Schema Diagram"
                code={dbSchemasBundle.er_mermaid}
                downloadFilename="database-er-diagram.svg"
              />
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
};
