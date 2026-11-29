import type {
  ArchitectureGraphEdge,
  ArchitectureGraphNode,
  DiagramFramework,
} from "../types/api";

export interface LaneSpec {
  label: string;
  kinds: string[];
  accent: string;
}

export const FRAMEWORK_LANES: Record<DiagramFramework, LaneSpec[]> = {
  c4: [
    { label: "People & Actors", kinds: ["actor"], accent: "#08427b" },
    { label: "Software Systems", kinds: ["system"], accent: "#1168bd" },
    { label: "APIs & Interfaces", kinds: ["interface"], accent: "#0891b2" },
    { label: "Containers & Services", kinds: ["container"], accent: "#0284c7" },
    { label: "Components & Modules", kinds: ["component", "domain"], accent: "#2563eb" },
    { label: "Data Stores & Controls", kinds: ["data_asset", "control", "metric"], accent: "#059669" },
  ],
  togaf: [
    { label: "Business Architecture", kinds: ["actor", "domain"], accent: "#b45309" },
    { label: "APIs & Integration Interfaces", kinds: ["interface"], accent: "#0891b2" },
    { label: "Application Architecture", kinds: ["system", "container", "component"], accent: "#1d4ed8" },
    { label: "Data Architecture", kinds: ["data_asset"], accent: "#0f766e" },
    { label: "Technology & Security Governance", kinds: ["control", "metric"], accent: "#047857" },
  ],
  bian: [
    { label: "Channels & Touchpoints", kinds: ["actor", "interface"], accent: "#1e40af" },
    { label: "BIAN Service Domains & Execution", kinds: ["system", "container", "component", "domain"], accent: "#0369a1" },
    { label: "Information & Ledger Records", kinds: ["data_asset"], accent: "#0f766e" },
    { label: "Risk, Compliance & Controls", kinds: ["control", "metric"], accent: "#059669" },
  ],
  finos_calm: [
    { label: "Trust Zone: External Actors (DMZ)", kinds: ["actor"], accent: "#7c3aed" },
    { label: "Trust Zone: Ingress & API Perimeter", kinds: ["interface"], accent: "#0284c7" },
    { label: "Trust Zone: Core Workloads (App Zone)", kinds: ["system", "container", "component", "domain"], accent: "#1d4ed8" },
    { label: "Trust Zone: Regulated Data & CALM Controls (Vault)", kinds: ["data_asset", "control", "metric"], accent: "#059669" },
  ],
  archimate: [
    { label: "Motivation & Stakeholders", kinds: ["actor", "control", "metric"], accent: "#7e22ce" },
    { label: "Business & Domain Layer", kinds: ["domain", "system"], accent: "#b45309" },
    { label: "Application Interfaces & APIs", kinds: ["interface"], accent: "#0891b2" },
    { label: "Application Containers & Components", kinds: ["container", "component"], accent: "#0284c7" },
    { label: "Data & Infrastructure Layer", kinds: ["data_asset"], accent: "#047857" },
  ],
  fsi_payments: [
    { label: "Front Office · Client Channels", kinds: ["actor", "interface"], accent: "#1d4ed8" },
    { label: "Middle Office · Order, Risk & Routing", kinds: ["system", "container"], accent: "#0369a1" },
    { label: "Back Office · Settlement, Core & Ledger", kinds: ["component", "domain", "data_asset"], accent: "#0f766e" },
    { label: "Regulatory, Audit & Security Controls", kinds: ["control", "metric"], accent: "#059669" },
  ],
};

export interface Orbis3DLayer {
  index: number;
  label: string;
  accent: string;
  y: number;
  width: number;
  depth: number;
  nodeCount: number;
}

export interface Orbis3DNode {
  node: ArchitectureGraphNode;
  layerIndex: number;
  layerLabel: string;
  accent: string;
  x: number;
  y: number;
  z: number;
  degree: number;
  scale: number;
}

export interface OrbisStructuralHealth {
  cycleCount: number;
  hubNodes: string[];
}

export interface Orbis3DSceneData {
  layers: Orbis3DLayer[];
  nodes: Orbis3DNode[];
  byId: Map<string, Orbis3DNode>;
  edges: ArchitectureGraphEdge[];
  health: OrbisStructuralHealth;
}

export function laneIndexForKind(lanes: LaneSpec[], kind: string): number {
  const idx = lanes.findIndex((l) => l.kinds.includes(kind));
  return idx >= 0 ? idx : Math.min(2, lanes.length - 1);
}

export function analyzeStructuralHealth(
  nodes: ArchitectureGraphNode[],
  edges: ArchitectureGraphEdge[]
): OrbisStructuralHealth {
  const degree = new Map<string, number>();
  const adj = new Map<string, string[]>();
  for (const n of nodes) {
    degree.set(n.id, 0);
    adj.set(n.id, []);
  }
  for (const e of edges) {
    if (e.source_id === e.target_id) continue;
    degree.set(e.source_id, (degree.get(e.source_id) ?? 0) + 1);
    degree.set(e.target_id, (degree.get(e.target_id) ?? 0) + 1);
    adj.get(e.source_id)?.push(e.target_id);
  }

  // Detect directed cycles (Orbis anti-pattern check)
  const visited = new Set<string>();
  const inStack = new Set<string>();
  let cycleCount = 0;

  const dfs = (id: string): void => {
    visited.add(id);
    inStack.add(id);
    for (const nxt of adj.get(id) ?? []) {
      if (inStack.has(nxt)) {
        cycleCount += 1;
      } else if (!visited.has(nxt)) {
        dfs(nxt);
      }
    }
    inStack.delete(id);
  };

  for (const n of nodes) {
    if (!visited.has(n.id)) dfs(n.id);
  }

  const hubNodes = nodes
    .filter((n) => (degree.get(n.id) ?? 0) >= 4)
    .map((n) => n.name);

  return { cycleCount, hubNodes };
}

export function computeOrbis3DLayout(
  rawNodes: ArchitectureGraphNode[],
  rawEdges: ArchitectureGraphEdge[],
  framework: DiagramFramework,
  hiddenLayers: ReadonlySet<number> = new Set(),
  showControls = true
): Orbis3DSceneData {
  const lanes = FRAMEWORK_LANES[framework] ?? FRAMEWORK_LANES.c4;
  const filteredNodes = showControls
    ? rawNodes
    : rawNodes.filter((n) => n.kind !== "control");

  const degreeMap = new Map<string, number>();
  for (const e of rawEdges) {
    degreeMap.set(e.source_id, (degreeMap.get(e.source_id) ?? 0) + 1);
    degreeMap.set(e.target_id, (degreeMap.get(e.target_id) ?? 0) + 1);
  }

  const grouped: ArchitectureGraphNode[][] = lanes.map(() => []);
  for (const n of filteredNodes) {
    grouped[laneIndexForKind(lanes, n.kind)].push(n);
  }

  const activeLaneIndices = grouped
    .map((items, idx) => (items.length > 0 && !hiddenLayers.has(idx) ? idx : -1))
    .filter((idx) => idx >= 0);

  const layerSpacing = 3.2;
  const totalHeight = Math.max(0, (activeLaneIndices.length - 1) * layerSpacing);
  const layers: Orbis3DLayer[] = [];
  const positioned: Orbis3DNode[] = [];

  let maxSlabW = 10;
  let maxSlabD = 6;

  activeLaneIndices.forEach((laneIdx, stackPos) => {
    const items = grouped[laneIdx];
    const cols = Math.min(4, Math.max(1, Math.ceil(Math.sqrt(items.length))));
    const rows = Math.ceil(items.length / cols);
    maxSlabW = Math.max(maxSlabW, cols * 3.0 + 2.4);
    maxSlabD = Math.max(maxSlabD, rows * 2.4 + 2.2);

    const y = totalHeight / 2 - stackPos * layerSpacing;
    layers.push({
      index: laneIdx,
      label: lanes[laneIdx].label,
      accent: lanes[laneIdx].accent,
      y,
      width: maxSlabW,
      depth: maxSlabD,
      nodeCount: items.length,
    });

    items.forEach((node, idx) => {
      const col = idx % cols;
      const row = Math.floor(idx / cols);
      const x = (col - (cols - 1) / 2) * 2.9;
      const z = (row - (rows - 1) / 2) * 2.3;
      const deg = degreeMap.get(node.id) ?? 0;
      const scale = Math.min(1.45, 0.92 + deg * 0.08);
      positioned.push({
        node,
        layerIndex: laneIdx,
        layerLabel: lanes[laneIdx].label,
        accent: lanes[laneIdx].accent,
        x,
        y: y + 0.52,
        z,
        degree: deg,
        scale,
      });
    });
  });

  // Harmonize slab dimensions so the stacked 3D planes align cleanly
  for (const layer of layers) {
    layer.width = maxSlabW;
    layer.depth = maxSlabD;
  }

  const byId = new Map<string, Orbis3DNode>();
  positioned.forEach((p) => byId.set(p.node.id, p));
  const visibleEdges = rawEdges.filter((e) => byId.has(e.source_id) && byId.has(e.target_id));

  return {
    layers,
    nodes: positioned,
    byId,
    edges: visibleEdges,
    health: analyzeStructuralHealth(filteredNodes, rawEdges),
  };
}

export function getFocusNeighborIds(
  focusedId: string | null,
  edges: ArchitectureGraphEdge[]
): Set<string> {
  if (!focusedId) return new Set();
  const connected = new Set<string>([focusedId]);
  for (const e of edges) {
    if (e.source_id === focusedId) connected.add(e.target_id);
    if (e.target_id === focusedId) connected.add(e.source_id);
  }
  return connected;
}

export function project3DTo2D(
  x: number,
  y: number,
  z: number,
  yawRad: number,
  pitchRad: number,
  zoom: number,
  width: number,
  height: number
): { sx: number; sy: number; depth: number } {
  const cosY = Math.cos(yawRad);
  const sinY = Math.sin(yawRad);
  const rx = x * cosY - z * sinY;
  const rz = x * sinY + z * cosY;

  const cosP = Math.cos(pitchRad);
  const sinP = Math.sin(pitchRad);
  const ry = y * cosP - rz * sinP;
  const depth = y * sinP + rz * cosP;

  const scale = (32 * zoom) / (1 + Math.max(-0.4, -depth * 0.015));
  return {
    sx: width / 2 + rx * scale,
    sy: height / 2 - ry * scale,
    depth,
  };
}
