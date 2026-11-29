import type {
  ArchitectureGraphEdge,
  ArchitectureGraphNode,
  DiagramDetailLevel,
} from "../types/api";

export interface SimplifiedGraphNode extends ArchitectureGraphNode {
  isGroup?: boolean;
  groupedCount?: number;
  groupedNames?: string[];
  groupedItems?: ArchitectureGraphNode[];
}

export interface SimplifiedGraphResult {
  nodes: SimplifiedGraphNode[];
  edges: ArchitectureGraphEdge[];
  totalNodes: number;
  totalEdges: number;
  groupedNodeCount: number;
  hiddenEdgeCount: number;
}

const KIND_PRIORITY: Record<string, number> = {
  system: 5,
  actor: 4,
  data_asset: 4,
  interface: 3,
  container: 3,
  control: 2,
  domain: 2,
  component: 1,
  metric: 1,
};

function pluralKindLabel(kind: string, count: number): string {
  const clean = kind.replace("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
  return count === 1 ? clean : `${clean}s`;
}

export function simplifyArchitectureGraph(
  rawNodes: ArchitectureGraphNode[],
  rawEdges: ArchitectureGraphEdge[],
  detailLevel: DiagramDetailLevel = "simple",
  showControls = true,
  expandedKinds?: ReadonlySet<string>
): SimplifiedGraphResult {
  const filteredNodes = showControls
    ? rawNodes
    : rawNodes.filter((n) => n.kind !== "control");

  // Compute non-containment degree so high-signal hubs stay visible in simplified views
  const nonPartOfEdges = rawEdges.filter((e) => e.predicate !== "part_of");
  const effectiveSourceEdges =
    detailLevel !== "detailed" && nonPartOfEdges.length > 0 ? nonPartOfEdges : rawEdges;

  const degree = new Map<string, number>();
  for (const e of effectiveSourceEdges) {
    if (e.source_id === e.target_id) continue;
    degree.set(e.source_id, (degree.get(e.source_id) ?? 0) + 1);
    degree.set(e.target_id, (degree.get(e.target_id) ?? 0) + 1);
  }

  let keptNodes: SimplifiedGraphNode[] = [];
  const remap = new Map<string, string>();
  let groupedNodeCount = 0;

  if (detailLevel === "detailed") {
    keptNodes = filteredNodes;
  } else {
    const maxTotal = detailLevel === "simple" ? 10 : 22;
    const maxPerKind = detailLevel === "simple" ? 3 : 6;

    if (filteredNodes.length <= maxTotal) {
      keptNodes = filteredNodes;
    } else {
      const ranked = [...filteredNodes].sort((a, b) => {
        const scoreA =
          (a.certified ? 4 : 0) + (KIND_PRIORITY[a.kind] ?? 1) + (degree.get(a.id) ?? 0);
        const scoreB =
          (b.certified ? 4 : 0) + (KIND_PRIORITY[b.kind] ?? 1) + (degree.get(b.id) ?? 0);
        if (scoreB !== scoreA) return scoreB - scoreA;
        return a.name.localeCompare(b.name);
      });

      const perKindCount = new Map<string, number>();
      const overflowByKind = new Map<string, ArchitectureGraphNode[]>();

      for (const node of ranked) {
        const cur = perKindCount.get(node.kind) ?? 0;
        const isKindExpanded = expandedKinds?.has(node.kind) ?? false;
        if (isKindExpanded || (keptNodes.length < maxTotal && cur < maxPerKind)) {
          keptNodes.push(node);
          perKindCount.set(node.kind, cur + 1);
        } else {
          const bucket = overflowByKind.get(node.kind) ?? [];
          bucket.push(node);
          overflowByKind.set(node.kind, bucket);
        }
      }

      overflowByKind.forEach((hiddenItems, kind) => {
        if (hiddenItems.length === 0) return;
        const grpId = `grp-${kind}`;
        groupedNodeCount += hiddenItems.length;
        const sample = hiddenItems
          .slice(0, 4)
          .map((n) => n.name)
          .join(", ");
        keptNodes.push({
          id: grpId,
          name: `+${hiddenItems.length} ${pluralKindLabel(kind, hiddenItems.length)}`,
          kind,
          technology: "Click to inspect or expand",
          description: `Grouped ${hiddenItems.length} ${kind.replace("_", " ")} elements: ${sample}${hiddenItems.length > 4 ? "…" : ""}`,
          isGroup: true,
          groupedCount: hiddenItems.length,
          groupedNames: hiddenItems.map((n) => n.name),
          groupedItems: hiddenItems,
        });
        hiddenItems.forEach((item) => remap.set(item.id, grpId));
      });
    }
  }

  const keptIds = new Set(keptNodes.map((n) => n.id));
  const edgeBucket = new Map<string, { edge: ArchitectureGraphEdge; count: number }>();

  for (const edge of effectiveSourceEdges) {
    const srcId = remap.get(edge.source_id) ?? edge.source_id;
    const dstId = remap.get(edge.target_id) ?? edge.target_id;
    if (!keptIds.has(srcId) || !keptIds.has(dstId) || srcId === dstId) continue;

    const pairKey = `${srcId}-->${dstId}`;
    const existing = edgeBucket.get(pairKey);
    if (existing) {
      existing.count += 1;
    } else {
      edgeBucket.set(pairKey, {
        edge: { ...edge, id: `${edge.id}-${pairKey}`, source_id: srcId, target_id: dstId },
        count: 1,
      });
    }
  }

  const maxEdges = detailLevel === "simple" ? 16 : detailLevel === "balanced" ? 36 : 250;
  const dedupedEdges: ArchitectureGraphEdge[] = Array.from(edgeBucket.values())
    .slice(0, maxEdges)
    .map(({ edge, count }) => ({
      ...edge,
      predicate: count > 1 ? `${edge.predicate} (×${count})` : edge.predicate,
    }));

  return {
    nodes: keptNodes,
    edges: dedupedEdges,
    totalNodes: filteredNodes.length,
    totalEdges: rawEdges.length,
    groupedNodeCount,
    hiddenEdgeCount: Math.max(0, rawEdges.length - dedupedEdges.length),
  };
}
