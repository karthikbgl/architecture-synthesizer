import React, { useMemo, useRef, useState } from "react";
import type {
  ArchitectureGraphEdge,
  ArchitectureGraphNode,
  DiagramDetailLevel,
  DiagramFramework,
  DiagramStyleConfig,
} from "../types/api";
import { simplifyArchitectureGraph, type SimplifiedGraphNode } from "../utils/diagramSimplify";
import { copyTextToClipboard, triggerFileDownload } from "../utils/format";
import { FRAMEWORK_LANES, getFocusNeighborIds, laneIndexForKind } from "../utils/orbisLayout";
import { DEFAULT_DIAGRAM_CONFIG, DIAGRAM_FRAMEWORKS } from "./DiagramConfigPanel";
import { RecursiveStructureDrawer } from "./RecursiveStructureDrawer";

interface ArchitectureDiagramProps {
  title: string;
  nodes: ArchitectureGraphNode[];
  edges: ArchitectureGraphEdge[];
  diagramConfig?: DiagramStyleConfig;
  downloadFilename?: string;
}

interface PositionedNode {
  node: SimplifiedGraphNode;
  x: number;
  y: number;
  w: number;
  h: number;
  accent: string;
}

const CARD_W = 204;
const CARD_H = 62;
const GAP_X = 32;
const GAP_Y = 26;
const LAYER_GAP = 54;
const PAD_X = 30;
const PAD_Y = 24;
const MAX_PER_ROW = 4;

function truncateLabel(text: string, max = 23): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

export const ArchitectureDiagram: React.FC<ArchitectureDiagramProps> = ({
  title,
  nodes,
  edges,
  diagramConfig,
  downloadFilename = "architecture-diagram.svg",
}) => {
  const baseConfig: DiagramStyleConfig = { ...DEFAULT_DIAGRAM_CONFIG, ...(diagramConfig ?? {}) };
  const [overrideFramework, setOverrideFramework] = useState<DiagramFramework | null>(null);
  const [overrideDirection, setOverrideDirection] = useState<"TB" | "LR" | null>(null);
  const [detailLevel, setDetailLevel] = useState<DiagramDetailLevel>(
    baseConfig.detail_level ?? "simple"
  );
  const [focusedId, setFocusedId] = useState<string | null>(null);
  const [expandedKinds, setExpandedKinds] = useState<Set<string>>(() => new Set());
  const [inspectedNodeId, setInspectedNodeId] = useState<string | null>(null);
  const [copiedSvg, setCopiedSvg] = useState(false);
  const svgRef = useRef<SVGSVGElement | null>(null);

  const activeFramework = overrideFramework ?? baseConfig.framework;
  const activeDirection = overrideDirection ?? baseConfig.layout_direction;

  const simplified = useMemo(
    () =>
      simplifyArchitectureGraph(
        nodes,
        edges,
        detailLevel,
        baseConfig.show_controls_overlay,
        expandedKinds
      ),
    [nodes, edges, detailLevel, baseConfig.show_controls_overlay, expandedKinds]
  );

  const visibleNodes = simplified.nodes;
  const visibleEdges = simplified.edges;

  const focusSet = useMemo(
    () => getFocusNeighborIds(focusedId, visibleEdges),
    [focusedId, visibleEdges]
  );

  const layout = useMemo(() => {
    const lanes = FRAMEWORK_LANES[activeFramework] ?? FRAMEWORK_LANES.c4;
    const grouped: SimplifiedGraphNode[][] = lanes.map(() => []);
    for (const node of visibleNodes) {
      grouped[laneIndexForKind(lanes, node.kind)].push(node);
    }

    const positioned: PositionedNode[] = [];
    const layerBands: Array<{ label: string; x: number; y: number; w: number; h: number; accent: string }> = [];

    if (activeDirection === "LR") {
      let cursorX = PAD_X;
      let maxHeight = 260;
      grouped.forEach((items, laneIdx) => {
        if (items.length === 0) return;
        const lane = lanes[laneIdx];
        const colW = CARD_W + 30;
        const colH = 38 + items.length * (CARD_H + GAP_Y) + 8;
        maxHeight = Math.max(maxHeight, colH + PAD_Y * 2);
        layerBands.push({
          label: lane.label,
          x: cursorX - 15,
          y: PAD_Y,
          w: colW,
          h: colH,
          accent: lane.accent,
        });
        items.forEach((node, rowIdx) => {
          positioned.push({
            node,
            x: cursorX,
            y: PAD_Y + 34 + rowIdx * (CARD_H + GAP_Y),
            w: CARD_W,
            h: CARD_H,
            accent: lane.accent,
          });
        });
        cursorX += colW + 34;
      });

      const byId = new Map<string, PositionedNode>();
      positioned.forEach((p) => byId.set(p.node.id, p));
      return {
        positioned,
        byId,
        layerBands,
        width: Math.max(760, cursorX + 12),
        height: maxHeight,
      };
    }

    // First pass: calculate total canvas width so rows & parallel C4 columns center cleanly
    const useC4ParallelSplit = activeFramework === "c4";
    const parallelIndices = useC4ParallelSplit ? [2, 3, 4] : [];
    const activeParallelCols = parallelIndices.filter((idx) => (grouped[idx]?.length ?? 0) > 0);
    const PARALLEL_COL_W = CARD_W + 32;
    const PARALLEL_COL_GAP = 24;

    let maxWidth = 780;
    grouped.forEach((items, idx) => {
      if (parallelIndices.includes(idx)) return;
      const cols = Math.min(MAX_PER_ROW, items.length);
      if (cols > 0) {
        const rowW = cols * CARD_W + (cols - 1) * GAP_X;
        maxWidth = Math.max(maxWidth, rowW + PAD_X * 2);
      }
    });
    if (activeParallelCols.length > 0) {
      const parallelW =
        activeParallelCols.length * PARALLEL_COL_W +
        (activeParallelCols.length - 1) * PARALLEL_COL_GAP;
      maxWidth = Math.max(maxWidth, parallelW + PAD_X * 2);
    }

    let cursorY = PAD_Y;
    const renderHorizontalBand = (items: SimplifiedGraphNode[], laneIdx: number): void => {
      if (items.length === 0) return;
      const lane = lanes[laneIdx];
      const rows = Math.ceil(items.length / MAX_PER_ROW);
      const bandTop = cursorY;
      cursorY += 28;
      for (let r = 0; r < rows; r += 1) {
        const slice = items.slice(r * MAX_PER_ROW, (r + 1) * MAX_PER_ROW);
        const rowWidth = slice.length * CARD_W + (slice.length - 1) * GAP_X;
        const startX = (maxWidth - rowWidth) / 2;
        slice.forEach((node, colIdx) => {
          positioned.push({
            node,
            x: startX + colIdx * (CARD_W + GAP_X),
            y: cursorY,
            w: CARD_W,
            h: CARD_H,
            accent: lane.accent,
          });
        });
        cursorY += CARD_H + (r < rows - 1 ? GAP_Y : 16);
      }
      layerBands.push({
        label: lane.label,
        x: 12,
        y: bandTop,
        w: maxWidth - 24,
        h: cursorY - bandTop,
        accent: lane.accent,
      });
      cursorY += LAYER_GAP;
    };

    if (useC4ParallelSplit) {
      // C4 Level 1 (Top): People & Actors + Software Systems
      renderHorizontalBand(grouped[0] ?? [], 0);
      renderHorizontalBand(grouped[1] ?? [], 1);

      // C4 Level 2/3 Parallel Split (Middle): APIs & Interfaces | Containers & Services | Components & Modules
      if (activeParallelCols.length > 0) {
        const totalParallelW =
          activeParallelCols.length * PARALLEL_COL_W +
          (activeParallelCols.length - 1) * PARALLEL_COL_GAP;
        const startColX = (maxWidth - totalParallelW) / 2;
        const maxItemsInCol = Math.max(...activeParallelCols.map((idx) => grouped[idx].length));
        const bandTop = cursorY;
        const bandHeight = 36 + maxItemsInCol * (CARD_H + GAP_Y) + 8;

        activeParallelCols.forEach((laneIdx, colPos) => {
          const lane = lanes[laneIdx];
          const colX = startColX + colPos * (PARALLEL_COL_W + PARALLEL_COL_GAP);
          layerBands.push({
            label: lane.label,
            x: colX,
            y: bandTop,
            w: PARALLEL_COL_W,
            h: bandHeight,
            accent: lane.accent,
          });
          grouped[laneIdx].forEach((node, rowIdx) => {
            positioned.push({
              node,
              x: colX + (PARALLEL_COL_W - CARD_W) / 2,
              y: bandTop + 32 + rowIdx * (CARD_H + GAP_Y),
              w: CARD_W,
              h: CARD_H,
              accent: lane.accent,
            });
          });
        });
        cursorY = bandTop + bandHeight + LAYER_GAP;
      }

      // C4 Data & Governance (Bottom): Data Stores & Controls
      renderHorizontalBand(grouped[5] ?? [], 5);
    } else {
      grouped.forEach((items, laneIdx) => renderHorizontalBand(items, laneIdx));
    }

    const byId = new Map<string, PositionedNode>();
    positioned.forEach((p) => byId.set(p.node.id, p));

    return {
      positioned,
      byId,
      layerBands,
      width: maxWidth,
      height: Math.max(220, cursorY),
    };
  }, [visibleNodes, activeFramework, activeDirection]);

  const handleDownloadSvg = (): void => {
    if (!svgRef.current) return;
    const serialized = new XMLSerializer().serializeToString(svgRef.current);
    triggerFileDownload(downloadFilename, serialized, "image/svg+xml");
  };

  const handleCopySvg = async (): Promise<void> => {
    if (!svgRef.current) return;
    const serialized = new XMLSerializer().serializeToString(svgRef.current);
    const ok = await copyTextToClipboard(serialized);
    if (ok) {
      setCopiedSvg(true);
      window.setTimeout(() => setCopiedSvg(false), 1800);
    }
  };

  const handleNodeClick = (node: SimplifiedGraphNode): void => {
    if (node.isGroup) {
      expandGroupOnDiagram(node.kind);
      const firstHidden = node.groupedItems?.[0];
      if (firstHidden) {
        setInspectedNodeId(firstHidden.id);
        setFocusedId(firstHidden.id);
      }
      return;
    }
    setFocusedId((curr) => {
      const next = curr === node.id ? null : node.id;
      setInspectedNodeId(next);
      return next;
    });
  };

  const expandGroupOnDiagram = (kind: string): void => {
    setExpandedKinds((prev) => {
      const next = new Set(prev);
      next.add(kind);
      return next;
    });
    setFocusedId(null);
  };

  if (visibleNodes.length === 0) {
    return (
      <p className="muted">No architecture entities yet. Attach sources and build the ontology.</p>
    );
  }

  const focusedNode = focusedId ? layout.byId.get(focusedId)?.node ?? null : null;

  return (
    <div className="diagram-frame">
      <div className="row-between" style={{ marginBottom: "0.6rem" }}>
        <small className="muted">
          <strong>{title}</strong> ·{" "}
          {simplified.groupedNodeCount > 0
            ? `Simplified: ${visibleNodes.length} cards (covering ${simplified.totalNodes} elements)`
            : `${visibleNodes.length} elements`}{" "}
          · {visibleEdges.length} links
        </small>
        <div className="row-gap">
          <div role="group" aria-label="Diagram detail level" style={{ marginBottom: 0 }}>
            {(
              [
                { id: "simple", label: "Simple" },
                { id: "balanced", label: "Balanced" },
                { id: "detailed", label: "Detailed" },
              ] as Array<{ id: DiagramDetailLevel; label: string }>
            ).map((lvl) => (
              <button
                key={lvl.id}
                type="button"
                className={detailLevel === lvl.id ? "btn-compact" : "outline secondary btn-compact"}
                onClick={() => {
                  setFocusedId(null);
                  setDetailLevel(lvl.id);
                }}
              >
                {lvl.label}
              </button>
            ))}
          </div>
          <select
            aria-label="Diagram notation view"
            className="diagram-toolbar-select"
            value={activeFramework}
            onChange={(e) => setOverrideFramework(e.target.value as DiagramFramework)}
          >
            {DIAGRAM_FRAMEWORKS.map((fw) => (
              <option key={fw.id} value={fw.id}>
                {fw.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Diagram direction view"
            className="diagram-toolbar-select"
            value={activeDirection}
            onChange={(e) => setOverrideDirection(e.target.value as "TB" | "LR")}
          >
            <option value="TB">Top → Bottom</option>
            <option value="LR">Left → Right</option>
          </select>
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={() => void handleCopySvg()}
          >
            {copiedSvg ? "Copied SVG!" : "Copy .svg"}
          </button>
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={handleDownloadSvg}
          >
            Download .svg
          </button>
        </div>
      </div>

      {focusedNode ? (
        <div className="row-between" style={{ marginBottom: "0.45rem" }}>
          <small className="muted">
            <span className="pill pill-primary">Focused: {focusedNode.name}</span>{" "}
            Showing only direct connections ({Math.max(0, focusSet.size - 1)} neighbor(s)).
          </small>
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={() => setFocusedId(null)}
          >
            Clear Focus
          </button>
        </div>
      ) : null}

      <div className="overflow-auto">
        <svg
          ref={svgRef}
          xmlns="http://www.w3.org/2000/svg"
          role="img"
          aria-label={`Architecture diagram for ${title} (${activeFramework})`}
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          style={{ width: "100%", height: "auto", minWidth: "560px", display: "block" }}
        >
          <defs>
            <marker
              id="arch-arrow"
              viewBox="0 0 10 10"
              refX="8.5"
              refY="5"
              markerWidth="6.5"
              markerHeight="6.5"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--pico-primary, #0172ad)" />
            </marker>
          </defs>

          {baseConfig.show_trust_boundaries ? (
            <g>
              {layout.layerBands.map((band) => (
                <g key={band.label}>
                  <rect
                    x={band.x}
                    y={band.y}
                    width={band.w}
                    height={band.h}
                    rx={10}
                    fill="var(--pico-card-sectioning-background-color, rgba(1, 114, 173, 0.04))"
                    stroke={band.accent}
                    strokeOpacity="0.35"
                    strokeDasharray="6 4"
                  />
                  <text
                    x={band.x + 14}
                    y={band.y + 18}
                    fontSize="10.5"
                    fontWeight="700"
                    letterSpacing="0.04em"
                    fill={band.accent}
                  >
                    {band.label.toUpperCase()}
                  </text>
                </g>
              ))}
            </g>
          ) : null}

          <g>
            {visibleEdges.map((edge, idx) => {
              const src = layout.byId.get(edge.source_id);
              const dst = layout.byId.get(edge.target_id);
              if (!src || !dst || src === dst) return null;

              const isHighlighted =
                focusedId === null ||
                (focusSet.has(edge.source_id) && focusSet.has(edge.target_id));
              const spread = ((idx % 5) - 2) * 10;

              let d: string;
              let labelX: number;
              let labelY: number;
              if (activeDirection === "LR") {
                const x1 = src.x <= dst.x ? src.x + src.w : src.x;
                const y1 = src.y + src.h / 2;
                const x2 = src.x <= dst.x ? dst.x : dst.x + dst.w;
                const y2 = dst.y + dst.h / 2;
                const cx = (x1 + x2) / 2;
                d = `M ${x1} ${y1} C ${cx} ${y1 + spread}, ${cx} ${y2 + spread}, ${x2} ${y2}`;
                labelX = cx;
                labelY = (y1 + y2) / 2 + spread * 0.5 - 5;
              } else {
                const x1 = src.x + src.w / 2;
                const y1 = src.y <= dst.y ? src.y + src.h : src.y;
                const x2 = dst.x + dst.w / 2;
                const y2 = src.y <= dst.y ? dst.y : dst.y + dst.h;
                const cy = (y1 + y2) / 2;
                d = `M ${x1} ${y1} C ${x1 + spread} ${cy}, ${x2 + spread} ${cy}, ${x2} ${y2}`;
                labelX = (x1 + x2) / 2 + spread * 0.5;
                labelY = cy - 4;
              }

              const showThisLabel =
                baseConfig.show_edge_labels &&
                isHighlighted &&
                (focusedId !== null || visibleEdges.length <= 8);

              return (
                <g key={edge.id} style={{ opacity: isHighlighted ? 1 : 0.14 }}>
                  <path
                    d={d}
                    fill="none"
                    stroke="var(--pico-primary, #0172ad)"
                    strokeOpacity={focusedId !== null && isHighlighted ? 0.9 : 0.55}
                    strokeWidth={focusedId !== null && isHighlighted ? 2.1 : 1.5}
                    markerEnd="url(#arch-arrow)"
                  />
                  {showThisLabel ? (
                    <text
                      x={labelX}
                      y={labelY}
                      fontSize="9.5"
                      fontWeight="600"
                      textAnchor="middle"
                      fill="var(--pico-muted-color, #64748b)"
                    >
                      {edge.predicate.replace("_", " ")}
                    </text>
                  ) : null}
                </g>
              );
            })}
          </g>

          <g>
            {layout.positioned.map(({ node, x, y, w, h, accent }) => {
              const isData = node.kind === "data_asset";
              const isDimmed = focusedId !== null && !focusSet.has(node.id);
              const isSelected = focusedId === node.id;
              const subtitle = node.isGroup
                ? "Grouped · click to expand"
                : baseConfig.show_technology_badges
                  ? `${node.kind.replace("_", " ")}${node.technology ? ` · ${node.technology}` : ""}`
                  : node.kind.replace("_", " ");
              return (
                <g
                  key={node.id}
                  style={{ cursor: "pointer", opacity: isDimmed ? 0.22 : 1 }}
                  onClick={() => handleNodeClick(node)}
                >
                  <title>{node.description || node.name}</title>
                  <rect
                    x={x}
                    y={y}
                    width={w}
                    height={h}
                    rx={isData ? 16 : 9}
                    fill="var(--pico-card-background-color, #ffffff)"
                    stroke={accent}
                    strokeDasharray={node.isGroup ? "5 3" : undefined}
                    strokeWidth={isSelected ? 2.8 : node.certified ? 2.2 : 1.4}
                  />
                  {!node.isGroup ? (
                    <rect
                      x={x}
                      y={y + 8}
                      width={4}
                      height={h - 16}
                      rx={2}
                      fill={accent}
                    />
                  ) : null}
                  <text
                    x={x + 14}
                    y={y + 25}
                    fontSize="12.5"
                    fontWeight="700"
                    fill="var(--pico-color, #1e293b)"
                  >
                    {truncateLabel(node.name, 22)}
                  </text>
                  <text
                    x={x + 14}
                    y={y + 44}
                    fontSize="10.5"
                    fill="var(--pico-muted-color, #64748b)"
                  >
                    {truncateLabel(subtitle, 27)}
                  </text>
                </g>
              );
            })}
          </g>
        </svg>
      </div>

      <small className="muted" style={{ display: "block", marginTop: "0.45rem" }}>
        Tip: Click any card to inspect its endpoints, signatures &amp; OpenAPI docs
        {simplified.groupedNodeCount > 0 ? ", or click any +N grouped card to view & expand all hidden items" : ""}.
      </small>

      {expandedKinds.size > 0 ? (
        <div className="row-gap" style={{ marginTop: "0.45rem" }}>
          <small className="muted">Expanded groups:</small>
          {Array.from(expandedKinds).map((kind) => (
            <button
              key={kind}
              type="button"
              className="outline secondary btn-compact"
              onClick={() =>
                setExpandedKinds((prev) => {
                  const next = new Set(prev);
                  next.delete(kind);
                  return next;
                })
              }
            >
              Collapse {kind.replace("_", " ")}s ×
            </button>
          ))}
        </div>
      ) : null}

      <RecursiveStructureDrawer
        nodes={nodes}
        edges={edges}
        selectedNodeId={inspectedNodeId}
        onSelectNode={(id) => {
          setInspectedNodeId(id);
          if (layout.byId.has(id)) {
            setFocusedId(id);
          }
        }}
      />
    </div>
  );
};
