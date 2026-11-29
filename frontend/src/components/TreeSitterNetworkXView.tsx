import React, { useMemo, useState } from "react";
import type {
  ArchitectureGraphEdge,
  ArchitectureGraphNode,
  OntologyEntity,
  OntologyRelation,
} from "../types/api";
import { RecursiveStructureDrawer } from "./RecursiveStructureDrawer";

interface NetworkXNodeItem {
  id: string;
  label: string;
  language: string;
  classes: string[];
  functions: string[];
  centrality: number;
  community: number;
}

interface NetworkXLinkItem {
  source: string;
  target: string;
  relation: string;
}

interface NetworkXCodeGraphPayload {
  parser_backend?: string;
  graph_backend?: string;
  languages?: string[];
  node_count?: number;
  edge_count?: number;
  community_count?: number;
  cycles?: string[][];
  top_central_nodes?: Array<{ node: string; centrality: number; community: number }>;
  graph?: {
    directed?: boolean;
    nodes?: Array<{
      id: string;
      language?: string;
      classes?: string[];
      functions?: string[];
    }>;
    links?: Array<{ source: string; target: string; relation?: string }>;
  };
}

interface TreeSitterNetworkXViewProps {
  title: string;
  nodes: Array<ArchitectureGraphNode | OntologyEntity>;
  edges: Array<ArchitectureGraphEdge | OntologyRelation>;
  codeGraph?: Record<string, unknown> | null;
}

const CLUSTER_COLORS = [
  "#3b82f6",
  "#10b981",
  "#8b5cf6",
  "#f59e0b",
  "#ec4899",
  "#06b6d4",
  "#6366f1",
  "#84cc16",
];

function shortLabel(id: string): string {
  const parts = id.split("/");
  return parts[parts.length - 1] || id;
}

export const TreeSitterNetworkXView: React.FC<TreeSitterNetworkXViewProps> = ({
  title,
  nodes,
  edges,
  codeGraph,
}) => {
  const [selectedLang, setSelectedLang] = useState<string>("all");
  const [search, setSearch] = useState<string>("");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const parsed = useMemo(() => {
    const cg = (codeGraph ?? null) as NetworkXCodeGraphPayload | null;
    const rawNodes = cg?.graph?.nodes ?? [];
    const rawLinks = cg?.graph?.links ?? [];

    if (rawNodes.length > 0) {
      const centralMap = new Map<string, { centrality: number; community: number }>();
      for (const item of cg?.top_central_nodes ?? []) {
        centralMap.set(item.node, { centrality: item.centrality, community: item.community });
      }
      const graphNodes: NetworkXNodeItem[] = rawNodes.map((n, idx) => {
        const meta = centralMap.get(n.id);
        return {
          id: n.id,
          label: shortLabel(n.id),
          language: n.language ?? "code",
          classes: n.classes ?? [],
          functions: n.functions ?? [],
          centrality: meta?.centrality ?? 0,
          community: meta?.community ?? idx % 4,
        };
      });
      const graphLinks: NetworkXLinkItem[] = rawLinks.map((l) => ({
        source: l.source,
        target: l.target,
        relation: l.relation ?? "imports",
      }));
      return {
        nodes: graphNodes,
        links: graphLinks,
        cycles: cg?.cycles ?? [],
        parserBackend: cg?.parser_backend ?? "tree_sitter",
        graphBackend: cg?.graph_backend ?? "networkx",
        communityCount: cg?.community_count ?? new Set(graphNodes.map((n) => n.community)).size,
      };
    }

    // Derive NetworkX-style dependency graph from ontology entities/relations when codeGraph wasn't precomputed
    const degMap = new Map<string, number>();
    for (const e of edges) {
      degMap.set(e.source_id, (degMap.get(e.source_id) ?? 0) + 1);
      degMap.set(e.target_id, (degMap.get(e.target_id) ?? 0) + 1);
    }
    const denom = Math.max(1, nodes.length - 1);
    const kindClusters = Array.from(new Set(nodes.map((n) => n.kind)));
    const derivedNodes: NetworkXNodeItem[] = nodes.map((n) => {
      const rec = n as unknown as { metadata?: Record<string, unknown> };
      const tsMeta = rec.metadata?.treesitter_networkx as
        | { language?: string; classes?: string[]; functions?: string[]; community?: number }
        | undefined;
      return {
        id: n.id,
        label: shortLabel(n.name),
        language: tsMeta?.language ?? (n.technology || n.kind),
        classes: tsMeta?.classes ?? [],
        functions: tsMeta?.functions ?? [],
        centrality: Number(((degMap.get(n.id) ?? 0) / denom).toFixed(3)),
        community: tsMeta?.community ?? Math.max(0, kindClusters.indexOf(n.kind)),
      };
    });
    const nodeIds = new Set(derivedNodes.map((n) => n.id));
    const derivedLinks: NetworkXLinkItem[] = edges
      .filter((e) => nodeIds.has(e.source_id) && nodeIds.has(e.target_id) && e.source_id !== e.target_id)
      .map((e) => ({
        source: e.source_id,
        target: e.target_id,
        relation: e.predicate,
      }));
    return {
      nodes: derivedNodes,
      links: derivedLinks,
      cycles: [] as string[][],
      parserBackend: "ontology_projection",
      graphBackend: "networkx_view",
      communityCount: Math.max(1, kindClusters.length),
    };
  }, [codeGraph, nodes, edges]);

  const languages = useMemo(
    () => Array.from(new Set(parsed.nodes.map((n) => n.language))).sort(),
    [parsed.nodes]
  );

  const cycleNodes = useMemo(() => new Set(parsed.cycles.flat()), [parsed.cycles]);

  const filteredNodes = useMemo(() => {
    const q = search.trim().toLowerCase();
    return parsed.nodes.filter((n) => {
      if (selectedLang !== "all" && n.language !== selectedLang) return false;
      if (q && !n.id.toLowerCase().includes(q) && !n.label.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [parsed.nodes, selectedLang, search]);

  const positions = useMemo(() => {
    const map = new Map<string, { x: number; y: number }>();
    const count = Math.max(1, filteredNodes.length);
    const cx = 420;
    const cy = 220;
    const rx = 310;
    const ry = 165;
    filteredNodes.forEach((node, idx) => {
      const angle = (2 * Math.PI * idx) / count - Math.PI / 2;
      const ringScale = 0.65 + (node.community % 3) * 0.16;
      map.set(node.id, {
        x: cx + Math.cos(angle) * rx * ringScale,
        y: cy + Math.sin(angle) * ry * ringScale,
      });
    });
    return map;
  }, [filteredNodes]);

  const visibleLinks = useMemo(
    () => parsed.links.filter((l) => positions.has(l.source) && positions.has(l.target)),
    [parsed.links, positions]
  );

  const selectedNode = useMemo(
    () => parsed.nodes.find((n) => n.id === selectedNodeId) ?? filteredNodes[0] ?? null,
    [parsed.nodes, filteredNodes, selectedNodeId]
  );

  return (
    <section aria-label="Tree-sitter and NetworkX Code Graph">
      <div className="row-between" style={{ marginBottom: "0.6rem" }}>
        <div>
          <strong>{title} · Tree-sitter + NetworkX Code Graph</strong>
          <small className="muted" style={{ display: "block" }}>
            Parser: <code>{parsed.parserBackend}</code> · Graph: <code>{parsed.graphBackend}</code>
          </small>
        </div>
        <div className="row-gap">
          <span className="pill">{parsed.nodes.length} Nodes</span>
          <span className="pill">{parsed.links.length} Edges</span>
          <span className="pill pill-primary">{parsed.communityCount} Clusters</span>
          {parsed.cycles.length > 0 ? (
            <span className="pill pill-warn">{parsed.cycles.length} Cycles</span>
          ) : (
            <span className="pill pill-ok">0 Cycles</span>
          )}
        </div>
      </div>

      <div className="grid" style={{ marginBottom: "0.6rem" }}>
        <label style={{ marginBottom: 0 }}>
          Filter Language / Layer
          <select
            aria-label="Filter Code Graph Language"
            value={selectedLang}
            onChange={(e) => setSelectedLang(e.target.value)}
          >
            <option value="all">All ({parsed.nodes.length})</option>
            {languages.map((lang) => (
              <option key={lang} value={lang}>
                {lang}
              </option>
            ))}
          </select>
        </label>
        <label style={{ marginBottom: 0 }}>
          Search Modules
          <input
            type="search"
            aria-label="Search Code Graph Modules"
            placeholder="Filter by file or module name..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
      </div>

      <div className="diagram-shell" style={{ overflowX: "auto" }}>
        <svg
          viewBox="0 0 840 440"
          role="img"
          aria-label="Tree-sitter NetworkX dependency graph"
          style={{ width: "100%", minHeight: "340px", background: "var(--card-bg, #0f172a)" }}
        >
          <defs>
            <marker
              id="nx-arrow"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8" />
            </marker>
          </defs>

          {visibleLinks.map((link, idx) => {
            const p1 = positions.get(link.source);
            const p2 = positions.get(link.target);
            if (!p1 || !p2) return null;
            const isCycle = cycleNodes.has(link.source) && cycleNodes.has(link.target);
            return (
              <line
                key={`${link.source}-${link.target}-${idx}`}
                x1={p1.x}
                y1={p1.y}
                x2={p2.x}
                y2={p2.y}
                stroke={isCycle ? "#ef4444" : "#64748b"}
                strokeOpacity={isCycle ? 0.9 : 0.55}
                strokeWidth={isCycle ? 2.2 : 1.3}
                markerEnd="url(#nx-arrow)"
              />
            );
          })}

          {filteredNodes.map((node) => {
            const pos = positions.get(node.id);
            if (!pos) return null;
            const radius = 10 + Math.min(14, Math.round(node.centrality * 18));
            const color = cycleNodes.has(node.id)
              ? "#ef4444"
              : CLUSTER_COLORS[node.community % CLUSTER_COLORS.length];
            const isSelected = selectedNode?.id === node.id;
            return (
              <g
                key={node.id}
                style={{ cursor: "pointer" }}
                onClick={() => setSelectedNodeId(node.id)}
              >
                <circle
                  cx={pos.x}
                  cy={pos.y}
                  r={radius}
                  fill={color}
                  stroke={isSelected ? "#f8fafc" : "#0f172a"}
                  strokeWidth={isSelected ? 3 : 1.5}
                />
                <text
                  x={pos.x}
                  y={pos.y + radius + 13}
                  textAnchor="middle"
                  fill="#e2e8f0"
                  fontSize="11"
                  fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
                >
                  {node.label.slice(0, 22)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {selectedNode ? (
        <div className="provenance-panel" style={{ marginTop: "0.75rem" }}>
          <div className="row-between">
            <strong>Module Inspector: {selectedNode.id}</strong>
            <div className="row-gap">
              <span className="pill">{selectedNode.language}</span>
              <span className="pill pill-primary">Centrality: {selectedNode.centrality}</span>
              <span className="pill">Cluster #{selectedNode.community}</span>
            </div>
          </div>
          {selectedNode.classes.length > 0 ? (
            <small className="muted" style={{ display: "block", marginTop: "0.3rem" }}>
              <strong>Classes / Types:</strong> {selectedNode.classes.join(", ")}
            </small>
          ) : null}
          {selectedNode.functions.length > 0 ? (
            <small className="muted" style={{ display: "block", marginTop: "0.2rem" }}>
              <strong>Functions:</strong> {selectedNode.functions.join(", ")}
            </small>
          ) : null}
        </div>
      ) : null}

      <RecursiveStructureDrawer
        nodes={nodes}
        edges={edges}
        selectedNodeId={selectedNode?.id ?? null}
        onSelectNode={(id) => setSelectedNodeId(id)}
      />
    </section>
  );
};
