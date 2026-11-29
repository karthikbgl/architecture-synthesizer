import React, { useMemo, useState } from "react";
import type { ApiClient } from "../api/client";
import type {
  ArchitectureGraphEdge,
  ArchitectureGraphNode,
  OntologyEntity,
  OntologyRelation,
} from "../types/api";
import { RecursiveStructureDrawer } from "./RecursiveStructureDrawer";

type HierarchyNode = ArchitectureGraphNode | OntologyEntity;
type HierarchyEdge = ArchitectureGraphEdge | OntologyRelation;

interface ArchitectureHierarchyExplorerProps {
  title: string;
  nodes: HierarchyNode[];
  edges: HierarchyEdge[];
  api?: ApiClient;
  projectId?: string;
}

const KIND_ORDER: Record<string, number> = {
  system: 0,
  container: 1,
  domain: 2,
  component: 3,
  interface: 4,
  data_asset: 5,
  actor: 6,
  control: 7,
  metric: 8,
};

const KIND_LABELS: Record<string, string> = {
  system: "Systems",
  domain: "Domains & Sub-Domains",
  container: "Services & Microservices",
  interface: "APIs & Interfaces",
  component: "Components & Modules",
  data_asset: "Data Stores",
  actor: "Actors & Users",
  control: "Controls & Guardrails",
  metric: "Metrics",
};

const KIND_ACCENT: Record<string, string> = {
  system: "#3b82f6",
  domain: "#6366f1",
  container: "#0ea5e9",
  interface: "#10b981",
  component: "#8b5cf6",
  data_asset: "#f59e0b",
  actor: "#ec4899",
  control: "#ef4444",
  metric: "#14b8a6",
};

function getParentId(node: HierarchyNode): string | null {
  const rec = node as unknown as { parent_id?: string | null };
  return rec.parent_id ?? null;
}

export const ArchitectureHierarchyExplorer: React.FC<ArchitectureHierarchyExplorerProps> = ({
  title,
  nodes,
  edges,
  api,
  projectId,
}) => {
  const [search, setSearch] = useState("");
  const [groupBy, setGroupBy] = useState<"hierarchy" | "layer">("hierarchy");
  const [stageLayout, setStageLayout] = useState<"columns" | "cards">("columns");
  const [childKindFilter, setChildKindFilter] = useState<string>("all");
  const [expandedTreeIds, setExpandedTreeIds] = useState<Set<string>>(() => new Set());
  const [expandedLayerGroups, setExpandedLayerGroups] = useState<Set<string>>(
    () => new Set(["container", "component", "interface"])
  );
  const [inlineExpandedCards, setInlineExpandedCards] = useState<Set<string>>(() => new Set());
  const [inspectedId, setInspectedId] = useState<string | null>(null);

  const { nodeMap, childrenMap, parentMap, roots } = useMemo(() => {
    const nMap = new Map<string, HierarchyNode>();
    for (const n of nodes) nMap.set(n.id, n);

    const pMap = new Map<string, string>();
    const cMap = new Map<string, Set<string>>();
    const addLink = (parentId: string, childId: string): void => {
      if (parentId === childId || !nMap.has(parentId) || !nMap.has(childId)) return;
      if (!pMap.has(childId)) {
        pMap.set(childId, parentId);
      }
      const bucket = cMap.get(parentId) ?? new Set<string>();
      bucket.add(childId);
      cMap.set(parentId, bucket);
    };

    for (const n of nodes) {
      const pid = getParentId(n);
      if (pid) addLink(pid, n.id);
    }
    for (const e of edges) {
      if (e.predicate === "exposes") {
        addLink(e.source_id, e.target_id);
      } else if (e.predicate === "part_of") {
        addLink(e.target_id, e.source_id);
      }
    }

    const rootList = nodes
      .filter((n) => !pMap.has(n.id))
      .sort(
        (a, b) =>
          (KIND_ORDER[a.kind] ?? 9) - (KIND_ORDER[b.kind] ?? 9) || a.name.localeCompare(b.name)
      );

    // If every node is in a cycle, fall back to the highest-priority node
    const resolvedRoots =
      rootList.length > 0
        ? rootList
        : [...nodes].sort((a, b) => (KIND_ORDER[a.kind] ?? 9) - (KIND_ORDER[b.kind] ?? 9)).slice(0, 1);

    const sortedChildren = new Map<string, HierarchyNode[]>();
    cMap.forEach((childIds, pid) => {
      const list = Array.from(childIds)
        .map((cid) => nMap.get(cid))
        .filter((n): n is HierarchyNode => Boolean(n))
        .sort(
          (a, b) =>
            (KIND_ORDER[a.kind] ?? 9) - (KIND_ORDER[b.kind] ?? 9) || a.name.localeCompare(b.name)
        );
      sortedChildren.set(pid, list);
    });

    return { nodeMap: nMap, childrenMap: sortedChildren, parentMap: pMap, roots: resolvedRoots };
  }, [nodes, edges]);

  const [focusedId, setFocusedId] = useState<string | null>(null);
  const activeId = (focusedId && nodeMap.has(focusedId) ? focusedId : roots[0]?.id) ?? null;
  const activeNode = activeId ? nodeMap.get(activeId) ?? null : null;

  const selectNode = (id: string): void => {
    setFocusedId(id);
    setInspectedId(id);
    setChildKindFilter("all");
    // Auto-expand ancestor path in the left tree so the selected node is always visible
    const toExpand = new Set(expandedTreeIds);
    let cur: string | undefined = id;
    const guard = new Set<string>();
    while (cur && !guard.has(cur)) {
      guard.add(cur);
      toExpand.add(cur);
      cur = parentMap.get(cur);
    }
    setExpandedTreeIds(toExpand);
  };

  const toggleExpand = (id: string): void => {
    setExpandedTreeIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const expandAllTree = (): void => {
    setExpandedTreeIds(new Set(nodes.map((n) => n.id)));
    setExpandedLayerGroups(new Set(Object.keys(KIND_LABELS)));
  };

  const collapseAllTree = (): void => {
    setExpandedTreeIds(new Set());
    setExpandedLayerGroups(new Set());
  };

  const toggleLayerGroup = (kind: string): void => {
    setExpandedLayerGroups((prev) => {
      const next = new Set(prev);
      if (next.has(kind)) next.delete(kind);
      else next.add(kind);
      return next;
    });
  };

  const toggleInlineCard = (id: string): void => {
    setInlineExpandedCards((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const groupedByLayer = useMemo(() => {
    const map = new Map<string, HierarchyNode[]>();
    for (const n of nodes) {
      const list = map.get(n.kind) ?? [];
      list.push(n);
      map.set(n.kind, list);
    }
    return Array.from(map.entries())
      .map(([kind, items]) => [kind, items.sort((a, b) => a.name.localeCompare(b.name))] as const)
      .sort((a, b) => (KIND_ORDER[a[0]] ?? 9) - (KIND_ORDER[b[0]] ?? 9));
  }, [nodes]);

  // Reporting chain (ancestors above the focused node)
  const ancestors = useMemo(() => {
    if (!activeId) return [];
    const chain: HierarchyNode[] = [];
    const seen = new Set<string>([activeId]);
    let pid = parentMap.get(activeId);
    while (pid && !seen.has(pid)) {
      seen.add(pid);
      const node = nodeMap.get(pid);
      if (node) chain.unshift(node);
      pid = parentMap.get(pid);
    }
    return chain;
  }, [activeId, parentMap, nodeMap]);

  const directChildren = useMemo(
    () => (activeId ? childrenMap.get(activeId) ?? [] : []),
    [activeId, childrenMap]
  );

  const childKinds = useMemo(() => {
    const counts = new Map<string, number>();
    for (const c of directChildren) {
      counts.set(c.kind, (counts.get(c.kind) ?? 0) + 1);
    }
    return Array.from(counts.entries()).sort(
      (a, b) => (KIND_ORDER[a[0]] ?? 9) - (KIND_ORDER[b[0]] ?? 9)
    );
  }, [directChildren]);

  const visibleChildren = useMemo(
    () =>
      childKindFilter === "all"
        ? directChildren
        : directChildren.filter((c) => c.kind === childKindFilter),
    [directChildren, childKindFilter]
  );

  // Connected peers (non-containment links) for quick lateral navigation
  const lateralPeers = useMemo(() => {
    if (!activeId) return [];
    const peers: Array<{ node: HierarchyNode; predicate: string; dir: "in" | "out" }> = [];
    const seen = new Set<string>();
    for (const e of edges) {
      if (e.predicate === "part_of" || e.predicate === "exposes") continue;
      if (e.source_id === activeId && e.target_id !== activeId && !seen.has(`out:${e.target_id}`)) {
        const tgt = nodeMap.get(e.target_id);
        if (tgt) {
          seen.add(`out:${e.target_id}`);
          peers.push({ node: tgt, predicate: e.predicate, dir: "out" });
        }
      } else if (
        e.target_id === activeId &&
        e.source_id !== activeId &&
        !seen.has(`in:${e.source_id}`)
      ) {
        const src = nodeMap.get(e.source_id);
        if (src) {
          seen.add(`in:${e.source_id}`);
          peers.push({ node: src, predicate: e.predicate, dir: "in" });
        }
      }
    }
    return peers.slice(0, 12);
  }, [activeId, edges, nodeMap]);

  const searchResults = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return null;
    return nodes
      .filter(
        (n) =>
          n.name.toLowerCase().includes(q) ||
          n.kind.toLowerCase().includes(q) ||
          (n.technology ?? "").toLowerCase().includes(q)
      )
      .slice(0, 40);
  }, [nodes, search]);

  if (nodes.length === 0 || !activeNode) {
    return (
      <p className="muted">
        No architecture structures parsed yet. Attach sources and run synthesis to explore.
      </p>
    );
  }

  const renderTreeBranch = (
    node: HierarchyNode,
    depth: number,
    visited: Set<string>
  ): React.ReactNode => {
    if (visited.has(node.id) || depth > 6) return null;
    const nextVisited = new Set(visited);
    nextVisited.add(node.id);
    const kids = childrenMap.get(node.id) ?? [];
    const isExpanded = depth === 0 || expandedTreeIds.has(node.id);
    const isActive = node.id === activeId;
    const accent = KIND_ACCENT[node.kind] ?? "#64748b";

    return (
      <div key={node.id} style={{ paddingLeft: depth > 0 ? "0.85rem" : 0 }}>
        <div
          className={isActive ? "hierarchy-tree-row hierarchy-tree-row-active" : "hierarchy-tree-row"}
        >
          {kids.length > 0 ? (
            <button
              type="button"
              className="hierarchy-chevron"
              aria-label={`${isExpanded ? "Collapse" : "Expand"} ${node.name}`}
              onClick={() => toggleExpand(node.id)}
            >
              {isExpanded ? "▾" : "▸"}
            </button>
          ) : (
            <span className="hierarchy-chevron-spacer" />
          )}
          <button
            type="button"
            className="hierarchy-tree-label"
            onClick={() => selectNode(node.id)}
          >
            <span className="hierarchy-dot" style={{ background: accent }} />
            <span className="hierarchy-tree-name">{node.name}</span>
            {kids.length > 0 ? <small className="muted">({kids.length})</small> : null}
          </button>
        </div>
        {isExpanded && kids.length > 0 ? (
          <div>{kids.map((k) => renderTreeBranch(k, depth + 1, nextVisited))}</div>
        ) : null}
      </div>
    );
  };

  const renderColumnSubtree = (
    node: HierarchyNode,
    depth: number,
    visited: Set<string>
  ): React.ReactNode => {
    if (visited.has(node.id) || depth > 5) return null;
    const nextVisited = new Set(visited);
    nextVisited.add(node.id);
    const kids = childrenMap.get(node.id) ?? [];
    const isExpanded = depth < 2 || expandedTreeIds.has(node.id);
    const isSelected = (inspectedId ?? activeId) === node.id;
    const accent = KIND_ACCENT[node.kind] ?? "#64748b";

    return (
      <div key={node.id} style={{ marginTop: "0.12rem" }}>
        <div
          className={
            isSelected ? "hierarchy-tree-row hierarchy-tree-row-active" : "hierarchy-tree-row"
          }
        >
          {kids.length > 0 ? (
            <button
              type="button"
              className="hierarchy-chevron"
              aria-label={`${isExpanded ? "Collapse" : "Expand"} column item ${node.name}`}
              onClick={() => toggleExpand(node.id)}
            >
              {isExpanded ? "▾" : "▸"}
            </button>
          ) : (
            <span className="hierarchy-chevron-spacer" />
          )}
          <button
            type="button"
            className="hierarchy-tree-label"
            style={{ fontSize: "0.79rem" }}
            onClick={() => setInspectedId(node.id)}
          >
            <span className="hierarchy-dot" style={{ background: accent }} />
            <span className="hierarchy-tree-name">{node.name}</span>
            {kids.length > 0 ? <small className="muted">({kids.length})</small> : null}
          </button>
        </div>
        {isExpanded && kids.length > 0 ? (
          <div className="hierarchy-column-branch">
            {kids.map((k) => renderColumnSubtree(k, depth + 1, nextVisited))}
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <section aria-label="Architecture Hierarchy Explorer" className="hierarchy-shell">
      {/* Left Collapsible Tree Rail */}
      <aside className="hierarchy-tree-rail" aria-label="Architecture tree navigator">
        <div style={{ marginBottom: "0.5rem" }}>
          <div className="row-between" style={{ marginBottom: "0.25rem" }}>
            <strong style={{ fontSize: "0.88rem" }}>
              {title} ({nodes.length})
            </strong>
            <div className="row-gap" style={{ gap: "0.2rem" }}>
              <button
                type="button"
                className="outline secondary btn-compact"
                style={{ padding: "0.12rem 0.4rem", fontSize: "0.7rem" }}
                onClick={expandAllTree}
              >
                Expand All
              </button>
              <button
                type="button"
                className="outline secondary btn-compact"
                style={{ padding: "0.12rem 0.4rem", fontSize: "0.7rem" }}
                onClick={collapseAllTree}
              >
                Collapse
              </button>
            </div>
          </div>
          <div className="artifact-tab-bar" style={{ marginBottom: "0.4rem" }}>
            <button
              type="button"
              className={groupBy === "hierarchy" ? "" : "outline secondary"}
              onClick={() => setGroupBy("hierarchy")}
            >
              Repo / Tree
            </button>
            <button
              type="button"
              className={groupBy === "layer" ? "" : "outline secondary"}
              onClick={() => setGroupBy("layer")}
            >
              By Layer
            </button>
          </div>
          <input
            type="search"
            aria-label="Search architecture hierarchy"
            placeholder="Search repos, packages, APIs..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ marginBottom: 0, padding: "0.35rem 0.55rem", fontSize: "0.82rem" }}
          />
        </div>

        <div className="hierarchy-tree-scroll">
          {searchResults ? (
            searchResults.length === 0 ? (
              <small className="muted">No matching structures.</small>
            ) : (
              searchResults.map((n) => (
                <div
                  key={n.id}
                  className={
                    n.id === activeId
                      ? "hierarchy-tree-row hierarchy-tree-row-active"
                      : "hierarchy-tree-row"
                  }
                >
                  <button
                    type="button"
                    className="hierarchy-tree-label"
                    onClick={() => selectNode(n.id)}
                  >
                    <span
                      className="hierarchy-dot"
                      style={{ background: KIND_ACCENT[n.kind] ?? "#64748b" }}
                    />
                    <span className="hierarchy-tree-name">{n.name}</span>
                    <small className="muted">{n.kind}</small>
                  </button>
                </div>
              ))
            )
          ) : groupBy === "layer" ? (
            groupedByLayer.map(([kind, items]) => {
              const isOpen = expandedLayerGroups.has(kind);
              const accent = KIND_ACCENT[kind] ?? "#64748b";
              return (
                <div key={kind} style={{ marginBottom: "0.25rem" }}>
                  <div className="hierarchy-tree-row">
                    <button
                      type="button"
                      className="hierarchy-chevron"
                      aria-label={`${isOpen ? "Collapse" : "Expand"} ${KIND_LABELS[kind] ?? kind}`}
                      onClick={() => toggleLayerGroup(kind)}
                    >
                      {isOpen ? "▾" : "▸"}
                    </button>
                    <button
                      type="button"
                      className="hierarchy-tree-label"
                      onClick={() => toggleLayerGroup(kind)}
                    >
                      <span className="hierarchy-dot" style={{ background: accent }} />
                      <strong className="hierarchy-tree-name">{KIND_LABELS[kind] ?? kind}</strong>
                      <small className="muted">({items.length})</small>
                    </button>
                  </div>
                  {isOpen ? (
                    <div style={{ paddingLeft: "1rem" }}>
                      {items.map((item) => (
                        <div
                          key={item.id}
                          className={
                            item.id === activeId
                              ? "hierarchy-tree-row hierarchy-tree-row-active"
                              : "hierarchy-tree-row"
                          }
                        >
                          <button
                            type="button"
                            className="hierarchy-tree-label"
                            onClick={() => selectNode(item.id)}
                          >
                            <span className="hierarchy-tree-name">{item.name}</span>
                          </button>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              );
            })
          ) : (
            roots.map((root) => renderTreeBranch(root, 0, new Set()))
          )}
        </div>
      </aside>

      {/* Right Teams-Style Org-Chart Focus Stage */}
      <div className="hierarchy-stage">
        {/* 1. Ancestor Reporting Chain (Above) */}
        {ancestors.length > 0 ? (
          <div className="hierarchy-ancestors" aria-label="Parent hierarchy chain">
            {ancestors.map((anc) => (
              <React.Fragment key={anc.id}>
                <button
                  type="button"
                  className="hierarchy-ancestor-card"
                  onClick={() => selectNode(anc.id)}
                >
                  <span
                    className="hierarchy-dot"
                    style={{ background: KIND_ACCENT[anc.kind] ?? "#64748b" }}
                  />
                  <strong>{anc.name}</strong>
                  <small className="muted">{anc.kind.replace("_", " ")}</small>
                </button>
                <div className="hierarchy-connector" aria-hidden="true" />
              </React.Fragment>
            ))}
          </div>
        ) : null}

        {/* 2. Focused Hero Card (Center) */}
        <div
          className="hierarchy-focus-card"
          style={{ borderTop: `4px solid ${KIND_ACCENT[activeNode.kind] ?? "#3b82f6"}` }}
        >
          <div className="row-between" style={{ marginBottom: "0.35rem" }}>
            <div>
              <h4 style={{ marginBottom: "0.15rem" }}>{activeNode.name}</h4>
              <div className="row-gap">
                <span className="pill pill-primary">{activeNode.kind.replace("_", " ")}</span>
                {activeNode.technology ? <span className="pill">{activeNode.technology}</span> : null}
                {directChildren.length > 0 ? (
                  <span className="pill pill-ok">{directChildren.length} direct children</span>
                ) : null}
              </div>
            </div>
            {ancestors.length > 0 ? (
              <button
                type="button"
                className="outline secondary btn-compact"
                onClick={() => selectNode(ancestors[ancestors.length - 1].id)}
              >
                ↑ Level Up
              </button>
            ) : null}
          </div>

          {activeNode.description ? (
            <p className="muted" style={{ marginBottom: "0.45rem" }}>
              {activeNode.description}
            </p>
          ) : null}

          {lateralPeers.length > 0 ? (
            <div className="row-gap" style={{ marginBottom: "0.45rem", flexWrap: "wrap" }}>
              <small className="muted">
                <strong>Connections:</strong>
              </small>
              {lateralPeers.map((p) => (
                <button
                  key={`${p.dir}-${p.node.id}`}
                  type="button"
                  className="outline secondary btn-compact"
                  onClick={() => selectNode(p.node.id)}
                >
                  {p.dir === "in" ? `← ${p.node.name}` : `${p.predicate.replace("_", " ")} → ${p.node.name}`}
                </button>
              ))}
            </div>
          ) : null}

          {/* Embedded OpenAPI 3.1 Spec, CFG & Deep-Dive Drawer */}
          <RecursiveStructureDrawer
            nodes={nodes}
            edges={edges}
            selectedNodeId={inspectedId ?? activeNode.id}
            onSelectNode={selectNode}
            api={api}
            projectId={projectId}
          />
        </div>

        {/* 3. Direct Children / Folder-Aligned Columns or Focus Cards (Below) */}
        {directChildren.length > 0 ? (
          <>
            <div className="hierarchy-connector" aria-hidden="true" />
            <div className="row-between" style={{ marginBottom: "0.45rem", flexWrap: "wrap" }}>
              <small className="muted">
                <strong>
                  Inside {activeNode.name} ({visibleChildren.length})
                </strong>
              </small>
              <div className="row-gap" style={{ flexWrap: "wrap" }}>
                <div className="artifact-tab-bar">
                  <button
                    type="button"
                    className={stageLayout === "columns" ? "" : "outline secondary"}
                    onClick={() => setStageLayout("columns")}
                  >
                    Aligned Columns
                  </button>
                  <button
                    type="button"
                    className={stageLayout === "cards" ? "" : "outline secondary"}
                    onClick={() => setStageLayout("cards")}
                  >
                    Focus Cards
                  </button>
                </div>
                {childKinds.length > 1 ? (
                  <div className="row-gap" style={{ flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className={
                        childKindFilter === "all" ? "btn-compact" : "outline secondary btn-compact"
                      }
                      onClick={() => setChildKindFilter("all")}
                    >
                      All ({directChildren.length})
                    </button>
                    {childKinds.map(([kind, count]) => (
                      <button
                        key={kind}
                        type="button"
                        className={
                          childKindFilter === kind ? "btn-compact" : "outline secondary btn-compact"
                        }
                        onClick={() => setChildKindFilter(kind)}
                      >
                        {KIND_LABELS[kind] ?? kind} ({count})
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>
            </div>

            {stageLayout === "columns" ? (
              <div className="hierarchy-columns-board" aria-label="Structure-aligned workspace columns">
                {visibleChildren.map((child) => {
                  const grandChildren = childrenMap.get(child.id) ?? [];
                  const accent = KIND_ACCENT[child.kind] ?? "#64748b";
                  return (
                    <div
                      key={child.id}
                      className="hierarchy-column-card"
                      style={{ borderTop: `4px solid ${accent}` }}
                    >
                      <div className="hierarchy-column-header">
                        <button
                          type="button"
                          className="hierarchy-tree-label"
                          style={{ padding: 0, fontWeight: 700, fontSize: "0.86rem" }}
                          onClick={() => setInspectedId(child.id)}
                        >
                          <span className="hierarchy-dot" style={{ background: accent }} />
                          <span className="hierarchy-tree-name">{child.name}</span>
                        </button>
                        <div className="row-gap" style={{ gap: "0.25rem", flexShrink: 0 }}>
                          <small className="muted">{grandChildren.length}</small>
                          <button
                            type="button"
                            className="outline secondary btn-compact"
                            style={{ padding: "0.1rem 0.4rem", fontSize: "0.7rem" }}
                            aria-label={`Drill into ${child.name}`}
                            onClick={() => selectNode(child.id)}
                          >
                            Focus →
                          </button>
                        </div>
                      </div>
                      <div className="hierarchy-column-body">
                        <small className="muted" style={{ display: "block", marginBottom: "0.3rem" }}>
                          {child.kind.replace("_", " ")}
                          {child.technology ? ` · ${child.technology}` : ""}
                        </small>
                        {grandChildren.length > 0 ? (
                          grandChildren.map((gc) => renderColumnSubtree(gc, 0, new Set([child.id])))
                        ) : child.description ? (
                          <small className="muted">{child.description.slice(0, 120)}</small>
                        ) : (
                          <small className="muted">Leaf node — click to inspect details.</small>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
            <div className="hierarchy-child-grid">
              {visibleChildren.map((child) => {
                const grandChildren = childrenMap.get(child.id) ?? [];
                const isCardExpanded = inlineExpandedCards.has(child.id);
                return (
                  <div
                    key={child.id}
                    className="hierarchy-child-card"
                    style={{ borderLeft: `4px solid ${KIND_ACCENT[child.kind] ?? "#64748b"}` }}
                  >
                    <div className="row-between" style={{ width: "100%", marginBottom: "0.2rem" }}>
                      <button
                        type="button"
                        className="hierarchy-tree-label"
                        style={{ padding: 0, fontWeight: 700 }}
                        onClick={() => selectNode(child.id)}
                      >
                        {child.name}
                      </button>
                      {grandChildren.length > 0 ? (
                        <button
                          type="button"
                          className="outline secondary btn-compact"
                          style={{ padding: "0.1rem 0.4rem", fontSize: "0.72rem" }}
                          aria-label={`${isCardExpanded ? "Collapse" : "Expand"} inline ${child.name}`}
                          onClick={() => toggleInlineCard(child.id)}
                        >
                          {isCardExpanded ? `▾ ${grandChildren.length}` : `▸ ${grandChildren.length}`}
                        </button>
                      ) : null}
                    </div>
                    <small className="muted" style={{ display: "block", textAlign: "left" }}>
                      {child.kind.replace("_", " ")}
                      {child.technology ? ` · ${child.technology}` : ""}
                    </small>
                    {child.description ? (
                      <small
                        className="muted"
                        style={{ display: "block", textAlign: "left", marginTop: "0.2rem" }}
                      >
                        {child.description.slice(0, 85)}
                      </small>
                    ) : null}
                    {isCardExpanded && grandChildren.length > 0 ? (
                      <div
                        style={{
                          width: "100%",
                          marginTop: "0.45rem",
                          paddingTop: "0.35rem",
                          borderTop: "1px dashed var(--pico-muted-border-color)",
                          display: "flex",
                          flexDirection: "column",
                          gap: "0.2rem",
                        }}
                      >
                        {grandChildren.map((gc) => (
                          <button
                            key={gc.id}
                            type="button"
                            className="hierarchy-tree-label"
                            style={{ fontSize: "0.76rem" }}
                            onClick={() => selectNode(gc.id)}
                          >
                            <span
                              className="hierarchy-dot"
                              style={{ background: KIND_ACCENT[gc.kind] ?? "#64748b" }}
                            />
                            <span className="hierarchy-tree-name">{gc.name}</span>
                          </button>
                        ))}
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
            )}
          </>
        ) : null}
      </div>
    </section>
  );
};
