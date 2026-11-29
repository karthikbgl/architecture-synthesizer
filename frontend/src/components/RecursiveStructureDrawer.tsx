import React, { useMemo, useState } from "react";
import type {
  ArchitectureGraphEdge,
  ArchitectureGraphNode,
  OntologyEntity,
  OntologyRelation,
} from "../types/api";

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
}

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
}) => {
  const [showRawOpenApi, setShowRawOpenApi] = useState(false);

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
    </section>
  );
};
