import type {
  ArchitectureGraphEdge,
  ArchitectureGraphNode,
  ProcessedArtifactSummary,
} from "../types/api";

export type MindwalkViewMode = "city" | "tree";
export type MindwalkActivityState = "unvisited" | "seen" | "read" | "modified";

export const MINDWALK_STATE_COLORS: Record<MindwalkActivityState, string> = {
  unvisited: "#334155", // Dark slate (unexplored)
  seen: "#4ade80", // Moss green (discovered / seen)
  read: "#f8fafc", // Moon white (read / ingested)
  modified: "#f59e0b", // Warm amber (synthesized / certified / modified)
};

export const MINDWALK_STATE_LABELS: Record<MindwalkActivityState, string> = {
  unvisited: "Unvisited",
  seen: "Seen",
  read: "Read",
  modified: "Modified / Certified",
};

const STATE_PRIORITY: Record<MindwalkActivityState, number> = {
  unvisited: 0,
  seen: 1,
  read: 2,
  modified: 3,
};

const DISTRICT_META: Record<string, { label: string; accent: string }> = {
  actor: { label: "Channels & Actors", accent: "#38bdf8" },
  interface: { label: "API & Ingress District", accent: "#0ea5e9" },
  system: { label: "Core Systems District", accent: "#6366f1" },
  container: { label: "Services & Containers", accent: "#3b82f6" },
  component: { label: "Modules & Components", accent: "#8b5cf6" },
  domain: { label: "Domain Logic District", accent: "#a855f7" },
  data_asset: { label: "Data & Ledger Vault", accent: "#14b8a6" },
  control: { label: "Security & Controls", accent: "#10b981" },
  metric: { label: "Telemetry & Metrics", accent: "#22c55e" },
};

export interface MindwalkDistrict {
  key: string;
  label: string;
  accent: string;
  x: number;
  z: number;
  width: number;
  depth: number;
  buildingCount: number;
}

export interface MindwalkBuilding {
  node: ArchitectureGraphNode;
  districtKey: string;
  districtLabel: string;
  districtAccent: string;
  x: number;
  y: number;
  z: number;
  width: number;
  height: number;
  depth: number;
  degree: number;
  charWeight: number;
}

export interface MindwalkReplayEvent {
  step: number;
  nodeId: string;
  nodeName: string;
  state: Exclude<MindwalkActivityState, "unvisited">;
  detail: string;
}

export interface MindwalkSceneData {
  mode: MindwalkViewMode;
  districts: MindwalkDistrict[];
  buildings: MindwalkBuilding[];
  byId: Map<string, MindwalkBuilding>;
  edges: ArchitectureGraphEdge[];
  timeline: MindwalkReplayEvent[];
}

function districtKeyForNode(node: ArchitectureGraphNode): string {
  if (node.provenance && node.provenance.length > 0) {
    const first = node.provenance[0];
    if (first.includes("/")) {
      const folder = first.split("/")[0].trim();
      if (folder) return `dir:${folder}`;
    }
  }
  return node.kind || "component";
}

function districtInfo(key: string): { label: string; accent: string } {
  if (key.startsWith("dir:")) {
    const dirName = key.slice(4);
    return { label: `${dirName}/`, accent: "#38bdf8" };
  }
  return DISTRICT_META[key] ?? { label: key.replace("_", " "), accent: "#60a5fa" };
}

function matchArtifactWeight(
  node: ArchitectureGraphNode,
  artifacts: ProcessedArtifactSummary[]
): number {
  const lowerName = node.name.toLowerCase();
  const prov = new Set((node.provenance ?? []).map((p) => p.toLowerCase()));
  let chars = 0;
  for (const art of artifacts) {
    const titleLower = art.title.toLowerCase();
    if (prov.has(titleLower) || titleLower.includes(lowerName) || lowerName.includes(titleLower)) {
      chars += Math.max(art.char_count || 0, 200);
    }
  }
  return chars;
}

export function buildMindwalkTimeline(
  nodes: ArchitectureGraphNode[],
  artifacts: ProcessedArtifactSummary[] = []
): MindwalkReplayEvent[] {
  const sortedNodes = [...nodes].sort((a, b) => a.name.localeCompare(b.name));
  const events: MindwalkReplayEvent[] = [];
  let step = 1;

  // Phase 1: Discovery / Seen (moss green)
  for (const node of sortedNodes) {
    events.push({
      step: step++,
      nodeId: node.id,
      nodeName: node.name,
      state: "seen",
      detail: `Discovered ${node.kind} "${node.name}"`,
    });
  }

  // Phase 2: Ingested / Read (moon white)
  for (const node of sortedNodes) {
    const weight = matchArtifactWeight(node, artifacts);
    if (weight > 0 || (node.provenance && node.provenance.length > 0)) {
      const srcLabel = node.provenance?.[0] || `${weight} chars read`;
      events.push({
        step: step++,
        nodeId: node.id,
        nodeName: node.name,
        state: "read",
        detail: `Read source context (${srcLabel})`,
      });
    }
  }

  // Phase 3: Synthesized / Certified / Modified (warm amber)
  for (const node of sortedNodes) {
    if (node.certified || node.kind === "system" || node.kind === "control") {
      events.push({
        step: step++,
        nodeId: node.id,
        nodeName: node.name,
        state: "modified",
        detail: node.certified
          ? `Certified architecture entity "${node.name}"`
          : `Synthesized ${node.kind} specification for "${node.name}"`,
      });
    }
  }

  return events;
}

export function computeMindwalkStateMap(
  buildings: MindwalkBuilding[],
  timeline: MindwalkReplayEvent[],
  stepIndex: number
): Map<string, MindwalkActivityState> {
  const stateMap = new Map<string, MindwalkActivityState>();
  for (const b of buildings) {
    stateMap.set(b.node.id, "unvisited");
  }
  const limit = Math.max(0, Math.min(stepIndex, timeline.length));
  for (let i = 0; i < limit; i++) {
    const ev = timeline[i];
    const current = stateMap.get(ev.nodeId) ?? "unvisited";
    if (STATE_PRIORITY[ev.state] >= STATE_PRIORITY[current]) {
      stateMap.set(ev.nodeId, ev.state);
    }
  }
  return stateMap;
}

export function computeMindwalkLayout(
  rawNodes: ArchitectureGraphNode[],
  rawEdges: ArchitectureGraphEdge[],
  processedArtifacts: ProcessedArtifactSummary[] = [],
  mode: MindwalkViewMode = "city"
): MindwalkSceneData {
  const degreeMap = new Map<string, number>();
  for (const e of rawEdges) {
    degreeMap.set(e.source_id, (degreeMap.get(e.source_id) ?? 0) + 1);
    degreeMap.set(e.target_id, (degreeMap.get(e.target_id) ?? 0) + 1);
  }

  // Group deterministically into districts
  const groups = new Map<string, ArchitectureGraphNode[]>();
  const sortedNodes = [...rawNodes].sort((a, b) => a.name.localeCompare(b.name));
  for (const node of sortedNodes) {
    const key = districtKeyForNode(node);
    const list = groups.get(key) ?? [];
    list.push(node);
    groups.set(key, list);
  }

  const districtKeys = Array.from(groups.keys()).sort((a, b) => a.localeCompare(b));
  const districts: MindwalkDistrict[] = [];
  const buildings: MindwalkBuilding[] = [];

  if (mode === "city") {
    const dCols = Math.max(1, Math.ceil(Math.sqrt(districtKeys.length)));
    const dRows = Math.ceil(districtKeys.length / dCols);
    const cellSpacingX = 6.2;
    const cellSpacingZ = 5.4;

    districtKeys.forEach((key, dIdx) => {
      const items = groups.get(key) ?? [];
      const info = districtInfo(key);
      const dCol = dIdx % dCols;
      const dRow = Math.floor(dIdx / dCols);
      const cx = (dCol - (dCols - 1) / 2) * cellSpacingX;
      const cz = (dRow - (dRows - 1) / 2) * cellSpacingZ;

      const bCols = Math.max(1, Math.ceil(Math.sqrt(items.length)));
      const bRows = Math.ceil(items.length / bCols);
      const padW = Math.max(3.6, bCols * 1.65 + 1.4);
      const padD = Math.max(3.2, bRows * 1.65 + 1.4);

      districts.push({
        key,
        label: info.label,
        accent: info.accent,
        x: cx,
        z: cz,
        width: padW,
        depth: padD,
        buildingCount: items.length,
      });

      items.forEach((node, idx) => {
        const col = idx % bCols;
        const row = Math.floor(idx / bCols);
        const bx = cx + (col - (bCols - 1) / 2) * 1.55;
        const bz = cz + (row - (bRows - 1) / 2) * 1.55;
        const degree = degreeMap.get(node.id) ?? 0;
        const charWeight = matchArtifactWeight(node, processedArtifacts);
        const height = Number(
          Math.min(4.6, 0.95 + degree * 0.42 + Math.log10(charWeight + 10) * 0.35).toFixed(2)
        );
        buildings.push({
          node,
          districtKey: key,
          districtLabel: info.label,
          districtAccent: info.accent,
          x: bx,
          y: height / 2,
          z: bz,
          width: 0.92,
          height,
          depth: 0.92,
          degree,
          charWeight,
        });
      });
    });
  } else {
    // Radial Tree Mode: root hub at center, districts arranged around concentric rings
    const hub = sortedNodes.reduce<ArchitectureGraphNode | null>((best, cur) => {
      if (!best) return cur;
      return (degreeMap.get(cur.id) ?? 0) > (degreeMap.get(best.id) ?? 0) ? cur : best;
    }, null);

    const ringRadius = Math.max(4.4, districtKeys.length * 1.15);
    districtKeys.forEach((key, dIdx) => {
      const items = groups.get(key) ?? [];
      const info = districtInfo(key);
      const angle = (dIdx / Math.max(1, districtKeys.length)) * Math.PI * 2;
      const cx = Math.cos(angle) * ringRadius;
      const cz = Math.sin(angle) * ringRadius;

      districts.push({
        key,
        label: info.label,
        accent: info.accent,
        x: cx,
        z: cz,
        width: 3.4,
        depth: 3.4,
        buildingCount: items.length,
      });

      items.forEach((node, idx) => {
        const isHub = hub && node.id === hub.id;
        const subAngle = angle + (idx - (items.length - 1) / 2) * 0.34;
        const r = isHub ? 0 : ringRadius + (idx % 2 === 0 ? 0.65 : 1.75);
        const bx = isHub ? 0 : Math.cos(subAngle) * r;
        const bz = isHub ? 0 : Math.sin(subAngle) * r;
        const degree = degreeMap.get(node.id) ?? 0;
        const charWeight = matchArtifactWeight(node, processedArtifacts);
        const height = Number(Math.min(4.4, 1.0 + degree * 0.4).toFixed(2));

        buildings.push({
          node,
          districtKey: key,
          districtLabel: info.label,
          districtAccent: info.accent,
          x: bx,
          y: height / 2,
          z: bz,
          width: isHub ? 1.2 : 0.86,
          height: isHub ? Math.max(height, 2.4) : height,
          depth: isHub ? 1.2 : 0.86,
          degree,
          charWeight,
        });
      });
    });
  }

  const byId = new Map<string, MindwalkBuilding>();
  buildings.forEach((b) => byId.set(b.node.id, b));
  const visibleEdges = rawEdges.filter((e) => byId.has(e.source_id) && byId.has(e.target_id));
  const timeline = buildMindwalkTimeline(sortedNodes, processedArtifacts);

  return {
    mode,
    districts,
    buildings,
    byId,
    edges: visibleEdges,
    timeline,
  };
}
