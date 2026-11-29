import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type {
  ArchitectureGraphEdge,
  ArchitectureGraphNode,
  DiagramDetailLevel,
  ProcessedArtifactSummary,
} from "../types/api";
import { simplifyArchitectureGraph } from "../utils/diagramSimplify";
import {
  computeMindwalkLayout,
  computeMindwalkStateMap,
  MINDWALK_STATE_COLORS,
  MINDWALK_STATE_LABELS,
  type MindwalkActivityState,
  type MindwalkViewMode,
} from "../utils/mindwalkLayout";
import { populateMindwalkThreeScene } from "../utils/mindwalkThreeScene";
import { RecursiveStructureDrawer } from "./RecursiveStructureDrawer";
import { project3DTo2D } from "../utils/orbisLayout";

interface Mindwalk3DViewProps {
  title: string;
  nodes: ArchitectureGraphNode[];
  edges: ArchitectureGraphEdge[];
  processedArtifacts?: ProcessedArtifactSummary[];
}

const MIN_ZOOM = 0.45;
const MAX_ZOOM = 4.5;

export const Mindwalk3DView: React.FC<Mindwalk3DViewProps> = ({
  title,
  nodes,
  edges,
  processedArtifacts = [],
}) => {
  const [mode, setMode] = useState<MindwalkViewMode>("city");
  const [detailLevel, setDetailLevel] = useState<DiagramDetailLevel>("simple");
  const [focusedId, setFocusedId] = useState<string | null>(null);
  const [autoRotate, setAutoRotate] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [yaw, setYaw] = useState(0.62);
  const [pitch, setPitch] = useState(0.54);
  const [zoom, setZoom] = useState(1.0);
  const [pan, setPan] = useState<{ x: number; y: number; z: number }>({ x: 0, y: 0, z: 0 });
  const [webglReady, setWebglReady] = useState(true);

  const [expandedKinds, setExpandedKinds] = useState<Set<string>>(() => new Set());
  const simplified = useMemo(
    () => simplifyArchitectureGraph(nodes, edges, detailLevel, true, expandedKinds),
    [nodes, edges, detailLevel, expandedKinds]
  );

  const sceneData = useMemo(
    () => computeMindwalkLayout(simplified.nodes, simplified.edges, processedArtifacts, mode),
    [simplified.nodes, simplified.edges, processedArtifacts, mode]
  );

  const totalSteps = sceneData.timeline.length;
  const [stepIndex, setStepIndex] = useState<number>(totalSteps);
  const [isPlaying, setIsPlaying] = useState(false);

  useEffect(() => {
    setStepIndex(totalSteps);
    setIsPlaying(false);
  }, [totalSteps]);

  // Replay-as-Light playback timer
  useEffect(() => {
    if (!isPlaying || totalSteps === 0) return;
    const timer = window.setInterval(() => {
      setStepIndex((prev) => {
        if (prev >= totalSteps) {
          setIsPlaying(false);
          return totalSteps;
        }
        return prev + 1;
      });
    }, 650);
    return () => window.clearInterval(timer);
  }, [isPlaying, totalSteps]);

  const stateMap = useMemo(
    () => computeMindwalkStateMap(sceneData.buildings, sceneData.timeline, stepIndex),
    [sceneData.buildings, sceneData.timeline, stepIndex]
  );

  const activeEvent =
    stepIndex > 0 && stepIndex <= sceneData.timeline.length
      ? sceneData.timeline[stepIndex - 1]
      : null;

  const focusedBuilding = focusedId ? sceneData.byId.get(focusedId) ?? null : null;

  const mountRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{ active: boolean; mode: "orbit" | "pan"; x: number; y: number }>({
    active: false,
    mode: "orbit",
    x: 0,
    y: 0,
  });
  const cameraStateRef = useRef({
    yaw,
    pitch,
    zoom,
    autoRotate,
    targetX: 0,
    targetY: 0.8,
    targetZ: 0,
  });

  useEffect(() => {
    const targetX = (focusedBuilding ? focusedBuilding.x : 0) + pan.x;
    const targetY = (focusedBuilding ? focusedBuilding.height * 0.55 : 0.8) + pan.y;
    const targetZ = (focusedBuilding ? focusedBuilding.z : 0) + pan.z;
    cameraStateRef.current = { yaw, pitch, zoom, autoRotate, targetX, targetY, targetZ };
  }, [yaw, pitch, zoom, autoRotate, focusedBuilding, pan]);

  const focusBuilding = useCallback(
    (nodeId: string | null): void => {
      if (nodeId && nodeId.startsWith("grp-")) {
        const kind = nodeId.slice(4);
        setExpandedKinds((prev) => {
          const next = new Set(prev);
          next.add(kind);
          return next;
        });
        const firstOfKind = nodes.find((n) => n.kind === kind);
        setFocusedId(firstOfKind?.id ?? null);
        setPan({ x: 0, y: 0, z: 0 });
        return;
      }
      setFocusedId(nodeId);
      setPan({ x: 0, y: 0, z: 0 });
      if (nodeId) {
        setAutoRotate(false);
        setZoom((z) => Math.max(z, 1.75));
      }
    },
    [nodes]
  );

  const adjustZoom = (delta: number): void => {
    setZoom((z) => Number(Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, z + delta)).toFixed(2)));
  };

  const resetCamera = (): void => {
    setYaw(0.62);
    setPitch(0.54);
    setZoom(1.0);
    setPan({ x: 0, y: 0, z: 0 });
    setFocusedId(null);
  };

  const togglePlay = (): void => {
    if (totalSteps === 0) return;
    if (!isPlaying && stepIndex >= totalSteps) {
      setStepIndex(0);
    }
    setIsPlaying((prev) => !prev);
  };

  // Hardware-accelerated Three.js Mindwalk Night-Map Scene
  useEffect(() => {
    const container = mountRef.current;
    if (!container || sceneData.buildings.length === 0) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      setWebglReady(true);
    } catch {
      setWebglReady(false);
      return;
    }

    const viewportH = expanded ? 620 : 440;
    const width = Math.max(container.clientWidth || 720, 480);
    renderer.setSize(width, viewportH);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, width / viewportH, 0.1, 220);
    const { clickableMeshes, beaconMesh } = populateMindwalkThreeScene(
      scene,
      sceneData,
      stateMap,
      focusedId,
      activeEvent?.nodeId ?? null
    );

    const raycaster = new THREE.Raycaster();
    const handleClick = (ev: MouseEvent): void => {
      const rect = renderer.domElement.getBoundingClientRect();
      const pointer = new THREE.Vector2(
        ((ev.clientX - rect.left) / rect.width) * 2 - 1,
        -((ev.clientY - rect.top) / rect.height) * 2 + 1
      );
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(clickableMeshes, false);
      if (hits.length > 0) {
        const hitId = String(hits[0].object.userData.nodeId || "");
        focusBuilding(focusedId === hitId ? null : hitId);
      }
    };
    renderer.domElement.addEventListener("click", handleClick);

    const currentLookAt = new THREE.Vector3(
      cameraStateRef.current.targetX,
      cameraStateRef.current.targetY,
      cameraStateRef.current.targetZ
    );

    let pulse = 0;
    let animId = 0;
    const animate = (): void => {
      animId = window.requestAnimationFrame(animate);
      const state = cameraStateRef.current;
      if (state.autoRotate && !dragRef.current.active) {
        state.yaw += 0.0026;
      }
      const desiredLookAt = new THREE.Vector3(state.targetX, state.targetY, state.targetZ);
      currentLookAt.lerp(desiredLookAt, 0.1);

      const radius = 19 / state.zoom;
      camera.position.set(
        currentLookAt.x + Math.sin(state.yaw) * Math.cos(state.pitch) * radius,
        currentLookAt.y + Math.sin(state.pitch) * radius,
        currentLookAt.z + Math.cos(state.yaw) * Math.cos(state.pitch) * radius
      );
      camera.lookAt(currentLookAt);

      if (beaconMesh) {
        pulse += 0.05;
        const s = 1 + Math.sin(pulse) * 0.18;
        beaconMesh.scale.set(s, s, 1);
      }
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      window.cancelAnimationFrame(animId);
      renderer.domElement.removeEventListener("click", handleClick);
      renderer.dispose();
    };
  }, [sceneData, stateMap, focusedId, activeEvent?.nodeId, expanded, focusBuilding]);

  if (nodes.length === 0) {
    return (
      <p className="muted">No architecture entities yet. Attach sources and build the ontology.</p>
    );
  }

  const incomingNodes = focusedBuilding
    ? sceneData.edges
        .filter((e) => e.target_id === focusedBuilding.node.id)
        .map((e) => ({ edge: e, peer: sceneData.byId.get(e.source_id)?.node }))
        .filter((item) => Boolean(item.peer))
    : [];
  const outgoingNodes = focusedBuilding
    ? sceneData.edges
        .filter((e) => e.source_id === focusedBuilding.node.id)
        .map((e) => ({ edge: e, peer: sceneData.byId.get(e.target_id)?.node }))
        .filter((item) => Boolean(item.peer))
    : [];

  const viewportHeight = expanded ? 620 : 440;
  const isoOffsetX = (focusedBuilding ? focusedBuilding.x : 0) + pan.x;
  const isoOffsetY = (focusedBuilding ? focusedBuilding.height * 0.45 : 0.6) + pan.y;
  const isoOffsetZ = (focusedBuilding ? focusedBuilding.z : 0) + pan.z;

  const stateCounts: Record<MindwalkActivityState, number> = {
    seen: 0,
    read: 0,
    modified: 0,
    unvisited: 0,
  };
  stateMap.forEach((st) => {
    stateCounts[st] += 1;
  });

  return (
    <div className={expanded ? "diagram-frame orbis-expanded" : "diagram-frame"}>
      <div className="row-between" style={{ marginBottom: "0.55rem" }}>
        <div>
          <small className="muted">
            <strong>3D Code City · {title}</strong> · {sceneData.districts.length}{" "}
            districts · {sceneData.buildings.length} buildings · {sceneData.edges.length} links
          </small>
        </div>
        <div className="row-gap">
          <div role="group" style={{ marginBottom: 0 }}>
            <button
              type="button"
              className={mode === "city" ? "btn-compact" : "outline secondary btn-compact"}
              onClick={() => setMode("city")}
            >
              3D City
            </button>
            <button
              type="button"
              className={mode === "tree" ? "btn-compact" : "outline secondary btn-compact"}
              onClick={() => setMode("tree")}
            >
              Radial Tree
            </button>
          </div>
          <select
            aria-label="Mindwalk detail level"
            className="diagram-toolbar-select"
            value={detailLevel}
            onChange={(e) => {
              setFocusedId(null);
              setExpandedKinds(new Set());
              setDetailLevel(e.target.value as DiagramDetailLevel);
            }}
          >
            <option value="simple">Detail: Simple</option>
            <option value="balanced">Detail: Balanced</option>
            <option value="detailed">Detail: Detailed</option>
          </select>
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
              Collapse {kind}s ×
            </button>
          ))}
          <select
            aria-label="Mindwalk focus building"
            className="diagram-toolbar-select"
            value={focusedId ?? ""}
            onChange={(e) => focusBuilding(e.target.value || null)}
          >
            <option value="">Focus: All Buildings</option>
            {sceneData.buildings.map((b) => (
              <option key={b.node.id} value={b.node.id}>
                Focus: {b.node.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            aria-label="Mindwalk zoom in"
            className="outline secondary btn-compact"
            onClick={() => adjustZoom(0.35)}
          >
            Zoom +
          </button>
          <span className="pill">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            aria-label="Mindwalk zoom out"
            className="outline secondary btn-compact"
            onClick={() => adjustZoom(-0.35)}
          >
            Zoom −
          </button>
          <button
            type="button"
            className={autoRotate ? "btn-compact" : "outline secondary btn-compact"}
            onClick={() => setAutoRotate((v) => !v)}
          >
            {autoRotate ? "Orbit: On" : "Orbit: Off"}
          </button>
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={() => setExpanded((v) => !v)}
          >
            {expanded ? "Exit Fullscreen" : "Expand 3D"}
          </button>
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={resetCamera}
          >
            Reset 3D
          </button>
        </div>
      </div>

      {/* Mindwalk Replay-as-Light Playback Deck & Legend */}
      <div className="mindwalk-replay-deck">
        <div className="row-between" style={{ marginBottom: "0.35rem" }}>
          <div className="row-gap">
            <button
              type="button"
              className="btn-compact"
              onClick={togglePlay}
            >
              {isPlaying ? "Pause Replay" : "Play Light Replay"}
            </button>
            <small className="muted">
              Step <strong>{stepIndex}</strong> / {totalSteps}
              {activeEvent ? ` · ${activeEvent.detail}` : " · Map unlit (scrub or press Play)"}
            </small>
          </div>
          <div className="row-gap">
            {(["seen", "read", "modified", "unvisited"] as MindwalkActivityState[]).map((st) => (
              <span key={st} className="pill mindwalk-legend-pill">
                <span
                  className="mindwalk-dot"
                  style={{ backgroundColor: MINDWALK_STATE_COLORS[st] }}
                />
                {MINDWALK_STATE_LABELS[st]}: {stateCounts[st]}
              </span>
            ))}
          </div>
        </div>
        <input
          type="range"
          aria-label="Mindwalk replay timeline scrubber"
          min={0}
          max={totalSteps}
          value={stepIndex}
          onChange={(e) => {
            setIsPlaying(false);
            setStepIndex(Number(e.target.value));
          }}
          style={{ marginBottom: 0 }}
        />
      </div>

      {/* Interactive 3D Night-Map Viewport (WebGL Three.js or 3D Isometric SVG fallback) */}
      <div
        className="mindwalk-viewport"
        tabIndex={0}
        onContextMenu={(e) => e.preventDefault()}
        onKeyDown={(e) => {
          if (e.key === "+" || e.key === "=") adjustZoom(0.35);
          if (e.key === "-") adjustZoom(-0.35);
          if (e.key.toLowerCase() === "r") resetCamera();
        }}
        onMouseDown={(e) => {
          const dragMode = e.shiftKey || e.button === 2 ? "pan" : "orbit";
          dragRef.current = { active: true, mode: dragMode, x: e.clientX, y: e.clientY };
        }}
        onMouseMove={(e) => {
          if (!dragRef.current.active) return;
          const dx = e.clientX - dragRef.current.x;
          const dy = e.clientY - dragRef.current.y;
          const dragMode = dragRef.current.mode;
          dragRef.current = { active: true, mode: dragMode, x: e.clientX, y: e.clientY };
          if (dragMode === "pan") {
            const panScale = 0.03 / Math.max(zoom, 0.5);
            setPan((p) => ({ x: p.x - dx * panScale, y: p.y + dy * panScale, z: p.z }));
          } else {
            setYaw((y) => y + dx * 0.01);
            setPitch((p) => Math.max(0.08, Math.min(1.42, p + dy * 0.01)));
          }
        }}
        onMouseUp={() => {
          dragRef.current.active = false;
        }}
        onMouseLeave={() => {
          dragRef.current.active = false;
        }}
        onWheel={(e) => {
          e.preventDefault();
          adjustZoom(-e.deltaY * 0.0022);
        }}
      >
        {webglReady ? (
          <div
            ref={mountRef}
            aria-label={`Mindwalk 3D codebase map canvas for ${title}`}
            style={{ width: "100%", height: `${viewportHeight}px`, cursor: "grab" }}
          />
        ) : (
          <svg
            role="img"
            aria-label={`Mindwalk 3D codebase map view for ${title}`}
            viewBox={`0 0 760 ${viewportHeight}`}
            style={{ width: "100%", height: `${viewportHeight}px`, display: "block", cursor: "grab" }}
          >
            {sceneData.districts.map((d) => {
              const hw = d.width / 2;
              const hd = d.depth / 2;
              const corners = [
                project3DTo2D(d.x - hw - isoOffsetX, -isoOffsetY, d.z - hd - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight),
                project3DTo2D(d.x + hw - isoOffsetX, -isoOffsetY, d.z - hd - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight),
                project3DTo2D(d.x + hw - isoOffsetX, -isoOffsetY, d.z + hd - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight),
                project3DTo2D(d.x - hw - isoOffsetX, -isoOffsetY, d.z + hd - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight),
              ];
              const pts = corners.map((c) => `${c.sx.toFixed(1)},${c.sy.toFixed(1)}`).join(" ");
              return (
                <g key={d.key}>
                  <polygon
                    points={pts}
                    fill="#0f172a"
                    fillOpacity="0.82"
                    stroke={d.accent}
                    strokeOpacity="0.65"
                    strokeWidth="1.2"
                  />
                  <text
                    x={corners[3].sx + 6}
                    y={corners[3].sy + 12}
                    fontSize="9.5"
                    fontWeight="700"
                    fill={d.accent}
                  >
                    {d.label.toUpperCase()}
                  </text>
                </g>
              );
            })}

            {sceneData.edges.map((edge) => {
              const src = sceneData.byId.get(edge.source_id);
              const dst = sceneData.byId.get(edge.target_id);
              if (!src || !dst) return null;
              const p1 = project3DTo2D(src.x - isoOffsetX, 0.3 - isoOffsetY, src.z - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight);
              const p2 = project3DTo2D(dst.x - isoOffsetX, 0.3 - isoOffsetY, dst.z - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight);
              const bothLit =
                (stateMap.get(src.node.id) ?? "unvisited") !== "unvisited" &&
                (stateMap.get(dst.node.id) ?? "unvisited") !== "unvisited";
              return (
                <line
                  key={edge.id}
                  x1={p1.sx}
                  y1={p1.sy}
                  x2={p2.sx}
                  y2={p2.sy}
                  stroke={bothLit ? "#4ade80" : "#475569"}
                  strokeOpacity={bothLit ? 0.72 : 0.25}
                  strokeWidth={bothLit ? 1.6 : 1}
                />
              );
            })}

            {sceneData.buildings.map((b) => {
              const base = project3DTo2D(b.x - isoOffsetX, -isoOffsetY, b.z - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight);
              const top = project3DTo2D(b.x - isoOffsetX, b.height - isoOffsetY, b.z - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight);
              const activity = stateMap.get(b.node.id) ?? "unvisited";
              const fill = MINDWALK_STATE_COLORS[activity];
              const isSelected = focusedId === b.node.id;
              const isCurrent = activeEvent?.nodeId === b.node.id;
              const bw = Math.max(12, Math.min(34, 16 * Math.sqrt(zoom)));
              const bh = Math.max(14, base.sy - top.sy);
              return (
                <g
                  key={b.node.id}
                  style={{ cursor: "pointer" }}
                  onClick={() => focusBuilding(isSelected ? null : b.node.id)}
                >
                  <rect
                    x={top.sx - bw / 2}
                    y={top.sy}
                    width={bw}
                    height={bh}
                    rx={mode === "tree" ? bw / 2 : 3}
                    fill={fill}
                    fillOpacity={activity === "unvisited" ? 0.65 : 0.95}
                    stroke={isSelected || isCurrent ? "#ffffff" : "#0f172a"}
                    strokeWidth={isSelected || isCurrent ? 2.4 : 1.2}
                  />
                  <text
                    x={top.sx}
                    y={top.sy - 6}
                    fontSize="10"
                    fontWeight="700"
                    textAnchor="middle"
                    fill="#e2e8f0"
                  >
                    {b.node.name.slice(0, 20)}
                  </text>
                </g>
              );
            })}
          </svg>
        )}
      </div>

      {/* Building Inspector Drawer */}
      {focusedBuilding ? (
        <div className="provenance-panel" style={{ marginTop: "0.7rem", marginBottom: 0 }}>
          <div className="row-between">
            <div>
              <strong>{focusedBuilding.node.name}</strong>{" "}
              <span className="pill pill-primary">{focusedBuilding.districtLabel}</span>{" "}
              <span className="pill">
                State: {MINDWALK_STATE_LABELS[stateMap.get(focusedBuilding.node.id) ?? "unvisited"]}
              </span>{" "}
              {focusedBuilding.node.technology ? (
                <span className="pill">{focusedBuilding.node.technology}</span>
              ) : null}
            </div>
            <button
              type="button"
              className="outline secondary btn-compact"
              onClick={() => focusBuilding(null)}
            >
              Clear Focus
            </button>
          </div>
          {focusedBuilding.node.description ? (
            <p className="muted" style={{ margin: "0.35rem 0" }}>
              {focusedBuilding.node.description}
            </p>
          ) : null}
          <small className="muted">
            Connections: {focusedBuilding.degree} · Building Height: {focusedBuilding.height}u ·
            Provenance: {focusedBuilding.node.provenance?.join(", ") || "ontology"}
          </small>
          {incomingNodes.length > 0 || outgoingNodes.length > 0 ? (
            <div className="grid" style={{ marginTop: "0.55rem" }}>
              <div>
                <small className="muted" style={{ fontWeight: 700, display: "block" }}>
                  Upstream (Incoming):
                </small>
                <div className="row-gap">
                  {incomingNodes.length === 0 ? (
                    <small className="muted">None</small>
                  ) : (
                    incomingNodes.map(({ edge, peer }) =>
                      peer ? (
                        <button
                          key={edge.id}
                          type="button"
                          className="outline secondary btn-compact"
                          onClick={() => focusBuilding(peer.id)}
                        >
                          ← {peer.name}
                        </button>
                      ) : null
                    )
                  )}
                </div>
              </div>
              <div>
                <small className="muted" style={{ fontWeight: 700, display: "block" }}>
                  Downstream (Outgoing):
                </small>
                <div className="row-gap">
                  {outgoingNodes.length === 0 ? (
                    <small className="muted">None</small>
                  ) : (
                    outgoingNodes.map(({ edge, peer }) =>
                      peer ? (
                        <button
                          key={edge.id}
                          type="button"
                          className="outline btn-compact"
                          onClick={() => focusBuilding(peer.id)}
                        >
                          {peer.name} →
                        </button>
                      ) : null
                    )
                  )}
                </div>
              </div>
            </div>
          ) : null}
          <RecursiveStructureDrawer
            nodes={nodes}
            edges={edges}
            selectedNodeId={focusedBuilding.node.id}
            onSelectNode={focusBuilding}
          />
        </div>
      ) : (
        <small className="muted" style={{ display: "block", marginTop: "0.45rem" }}>
          Deterministic 3D code city · Drag to orbit · Shift+Drag to pan · Scroll or Zoom +/−
          (up to 450%) · Scrub the timeline or press Play to replay Seen → Read → Modified as light.
        </small>
      )}
    </div>
  );
};
