import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type {
  ArchitectureGraphEdge,
  ArchitectureGraphNode,
  DiagramDetailLevel,
  DiagramFramework,
  DiagramStyleConfig,
} from "../types/api";
import { simplifyArchitectureGraph } from "../utils/diagramSimplify";
import {
  computeOrbis3DLayout,
  FRAMEWORK_LANES,
  getFocusNeighborIds,
  project3DTo2D,
} from "../utils/orbisLayout";
import { populateOrbisThreeScene } from "../utils/orbisThreeScene";
import { RecursiveStructureDrawer } from "./RecursiveStructureDrawer";
import { DEFAULT_DIAGRAM_CONFIG, DIAGRAM_FRAMEWORKS } from "./DiagramConfigPanel";

interface Orbis3DArchitectureViewProps {
  title: string;
  nodes: ArchitectureGraphNode[];
  edges: ArchitectureGraphEdge[];
  diagramConfig?: DiagramStyleConfig;
}

const MIN_ZOOM = 0.45;
const MAX_ZOOM = 4.5;

export const Orbis3DArchitectureView: React.FC<Orbis3DArchitectureViewProps> = ({
  title,
  nodes,
  edges,
  diagramConfig,
}) => {
  const baseCfg: DiagramStyleConfig = { ...DEFAULT_DIAGRAM_CONFIG, ...(diagramConfig ?? {}) };
  const [framework, setFramework] = useState<DiagramFramework>(baseCfg.framework);
  const [detailLevel, setDetailLevel] = useState<DiagramDetailLevel>(
    baseCfg.detail_level ?? "simple"
  );
  const [focusedId, setFocusedId] = useState<string | null>(null);
  const [hiddenLayers, setHiddenLayers] = useState<Set<number>>(new Set());
  const [autoRotate, setAutoRotate] = useState(true);
  const [expanded, setExpanded] = useState(false);
  const [yaw, setYaw] = useState(0.68);
  const [pitch, setPitch] = useState(0.46);
  const [zoom, setZoom] = useState(1.0);
  const [pan, setPan] = useState<{ x: number; y: number; z: number }>({ x: 0, y: 0, z: 0 });
  const [webglReady, setWebglReady] = useState(true);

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
    targetY: 0,
    targetZ: 0,
  });

  const [expandedKinds, setExpandedKinds] = useState<Set<string>>(() => new Set());
  const simplified = useMemo(
    () =>
      simplifyArchitectureGraph(
        nodes,
        edges,
        detailLevel,
        baseCfg.show_controls_overlay,
        expandedKinds
      ),
    [nodes, edges, detailLevel, baseCfg.show_controls_overlay, expandedKinds]
  );

  const sceneData = useMemo(
    () =>
      computeOrbis3DLayout(
        simplified.nodes,
        simplified.edges,
        framework,
        hiddenLayers,
        baseCfg.show_controls_overlay
      ),
    [simplified.nodes, simplified.edges, framework, hiddenLayers, baseCfg.show_controls_overlay]
  );

  const focusSet = useMemo(
    () => getFocusNeighborIds(focusedId, sceneData.edges),
    [focusedId, sceneData.edges]
  );

  const focusedItem = focusedId ? sceneData.byId.get(focusedId) ?? null : null;

  useEffect(() => {
    const targetX = (focusedItem ? focusedItem.x : 0) + pan.x;
    const targetY = (focusedItem ? focusedItem.y : 0) + pan.y;
    const targetZ = (focusedItem ? focusedItem.z : 0) + pan.z;
    cameraStateRef.current = { yaw, pitch, zoom, autoRotate, targetX, targetY, targetZ };
  }, [yaw, pitch, zoom, autoRotate, focusedItem, pan]);

  const focusAndFlyTo = useCallback(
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
        setZoom((z) => Math.max(z, 1.85));
      }
    },
    [nodes]
  );

  const resetCamera = (): void => {
    setYaw(0.68);
    setPitch(0.46);
    setZoom(1.0);
    setPan({ x: 0, y: 0, z: 0 });
    setFocusedId(null);
    setHiddenLayers(new Set());
  };

  const adjustZoom = (delta: number): void => {
    setZoom((z) => Number(Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, z + delta)).toFixed(2)));
  };

  // Hardware-accelerated Three.js Orbis 3D Layered Scene (with smooth fly-to-node & deep zoom)
  useEffect(() => {
    const container = mountRef.current;
    if (!container || sceneData.nodes.length === 0) return;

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
    const camera = new THREE.PerspectiveCamera(44, width / viewportH, 0.1, 220);
    const { clickableMeshes, flowParticles } = populateOrbisThreeScene(
      scene,
      sceneData,
      focusedId,
      focusSet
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
        focusAndFlyTo(focusedId === hitId ? null : hitId);
      }
    };
    renderer.domElement.addEventListener("click", handleClick);

    const currentLookAt = new THREE.Vector3(
      cameraStateRef.current.targetX,
      cameraStateRef.current.targetY,
      cameraStateRef.current.targetZ
    );

    let animId = 0;
    const animate = (): void => {
      animId = window.requestAnimationFrame(animate);
      const state = cameraStateRef.current;
      if (state.autoRotate && !dragRef.current.active) {
        state.yaw += 0.0028;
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

      for (const fp of flowParticles) {
        fp.t = (fp.t + 0.0065) % 1;
        fp.mesh.position.copy(fp.curve.getPointAt(fp.t));
      }
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      window.cancelAnimationFrame(animId);
      renderer.domElement.removeEventListener("click", handleClick);
      renderer.dispose();
    };
  }, [sceneData, focusedId, focusSet, expanded, focusAndFlyTo]);

  if (nodes.length === 0) {
    return (
      <p className="muted">No architecture entities yet. Attach sources and build the ontology.</p>
    );
  }

  const allLanes = FRAMEWORK_LANES[framework] ?? FRAMEWORK_LANES.c4;
  const toggleLayer = (idx: number): void => {
    setHiddenLayers((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
  };

  const incomingNodes = focusedItem
    ? sceneData.edges
        .filter((e) => e.target_id === focusedItem.node.id)
        .map((e) => ({ edge: e, peer: sceneData.byId.get(e.source_id)?.node }))
        .filter((item) => Boolean(item.peer))
    : [];
  const outgoingNodes = focusedItem
    ? sceneData.edges
        .filter((e) => e.source_id === focusedItem.node.id)
        .map((e) => ({ edge: e, peer: sceneData.byId.get(e.target_id)?.node }))
        .filter((item) => Boolean(item.peer))
    : [];

  const viewportHeight = expanded ? 620 : 440;
  const isoOffsetX = (focusedItem ? focusedItem.x : 0) + pan.x;
  const isoOffsetY = (focusedItem ? focusedItem.y : 0) + pan.y;
  const isoOffsetZ = (focusedItem ? focusedItem.z : 0) + pan.z;

  return (
    <div className={expanded ? "diagram-frame orbis-expanded" : "diagram-frame"}>
      <div className="row-between" style={{ marginBottom: "0.55rem" }}>
        <div>
          <small className="muted">
            <strong>3D Layered Architecture · {title}</strong> · {sceneData.layers.length}{" "}
            layers · {sceneData.nodes.length} nodes · {sceneData.edges.length} flows
          </small>
        </div>
        <div className="row-gap">
          <select
            aria-label="Orbis 3D detail level"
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
            aria-label="Orbis 3D framework"
            className="diagram-toolbar-select"
            value={framework}
            onChange={(e) => {
              setFramework(e.target.value as DiagramFramework);
              setHiddenLayers(new Set());
            }}
          >
            {DIAGRAM_FRAMEWORKS.map((fw) => (
              <option key={fw.id} value={fw.id}>
                {fw.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Orbis focus node"
            className="diagram-toolbar-select"
            value={focusedId ?? ""}
            onChange={(e) => focusAndFlyTo(e.target.value || null)}
          >
            <option value="">Focus: All Nodes</option>
            {sceneData.nodes.map((n) => (
              <option key={n.node.id} value={n.node.id}>
                Focus: {n.node.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            aria-label="Zoom in 3D"
            className="outline secondary btn-compact"
            onClick={() => adjustZoom(0.35)}
          >
            Zoom +
          </button>
          <span className="pill">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            aria-label="Zoom out 3D"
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

      {/* Layer visibility filter chips + Orbis structural health diagnostics */}
      <div className="row-between" style={{ marginBottom: "0.6rem" }}>
        <div className="row-gap">
          {allLanes.map((lane, idx) => {
            const isHidden = hiddenLayers.has(idx);
            return (
              <button
                key={lane.label}
                type="button"
                className={isHidden ? "outline secondary btn-compact" : "outline btn-compact"}
                style={{ borderLeft: `4px solid ${lane.accent}`, opacity: isHidden ? 0.45 : 1 }}
                onClick={() => toggleLayer(idx)}
              >
                {lane.label}
              </button>
            );
          })}
        </div>
        <div className="row-gap">
          <span className={sceneData.health.cycleCount > 0 ? "pill pill-err" : "pill pill-ok"}>
            Cycles: {sceneData.health.cycleCount}
          </span>
          <span className="pill pill-primary">
            High-Coupling Hubs: {sceneData.health.hubNodes.length}
          </span>
        </div>
      </div>

      {/* Interactive 3D Viewport (WebGL Three.js or seamless 3D Isometric SVG fallback) */}
      <div
        className="orbis-viewport"
        tabIndex={0}
        onContextMenu={(e) => e.preventDefault()}
        onKeyDown={(e) => {
          if (e.key === "+" || e.key === "=") adjustZoom(0.35);
          if (e.key === "-") adjustZoom(-0.35);
          if (e.key.toLowerCase() === "r") resetCamera();
        }}
        onMouseDown={(e) => {
          const mode = e.shiftKey || e.button === 2 ? "pan" : "orbit";
          dragRef.current = { active: true, mode, x: e.clientX, y: e.clientY };
        }}
        onMouseMove={(e) => {
          if (!dragRef.current.active) return;
          const dx = e.clientX - dragRef.current.x;
          const dy = e.clientY - dragRef.current.y;
          const mode = dragRef.current.mode;
          dragRef.current = { active: true, mode, x: e.clientX, y: e.clientY };
          if (mode === "pan") {
            const panScale = 0.03 / Math.max(zoom, 0.5);
            setPan((p) => ({ x: p.x - dx * panScale, y: p.y + dy * panScale, z: p.z }));
          } else {
            setYaw((y) => y + dx * 0.01);
            setPitch((p) => Math.max(0.05, Math.min(1.42, p + dy * 0.01)));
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
            aria-label={`Orbis 3D layered architecture canvas for ${title}`}
            style={{ width: "100%", height: `${viewportHeight}px`, cursor: "grab" }}
          />
        ) : (
          <svg
            role="img"
            aria-label={`Orbis 3D layered architecture view for ${title}`}
            viewBox={`0 0 760 ${viewportHeight}`}
            style={{ width: "100%", height: `${viewportHeight}px`, display: "block", cursor: "grab" }}
          >
            {sceneData.layers.map((layer) => {
              const hw = layer.width / 2;
              const hd = layer.depth / 2;
              const corners = [
                project3DTo2D(-hw - isoOffsetX, layer.y - isoOffsetY, -hd - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight),
                project3DTo2D(hw - isoOffsetX, layer.y - isoOffsetY, -hd - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight),
                project3DTo2D(hw - isoOffsetX, layer.y - isoOffsetY, hd - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight),
                project3DTo2D(-hw - isoOffsetX, layer.y - isoOffsetY, hd - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight),
              ];
              const pts = corners.map((c) => `${c.sx.toFixed(1)},${c.sy.toFixed(1)}`).join(" ");
              return (
                <g key={layer.label}>
                  <polygon
                    points={pts}
                    fill={layer.accent}
                    fillOpacity="0.11"
                    stroke={layer.accent}
                    strokeOpacity="0.6"
                    strokeWidth="1.4"
                  />
                  <text
                    x={corners[3].sx + 8}
                    y={corners[3].sy - 6}
                    fontSize="10"
                    fontWeight="700"
                    fill={layer.accent}
                  >
                    {layer.label.toUpperCase()}
                  </text>
                </g>
              );
            })}

            {sceneData.edges.map((edge) => {
              const src = sceneData.byId.get(edge.source_id);
              const dst = sceneData.byId.get(edge.target_id);
              if (!src || !dst) return null;
              const p1 = project3DTo2D(src.x - isoOffsetX, src.y - isoOffsetY, src.z - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight);
              const p2 = project3DTo2D(dst.x - isoOffsetX, dst.y - isoOffsetY, dst.z - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight);
              const highlighted =
                focusedId === null ||
                (focusSet.has(edge.source_id) && focusSet.has(edge.target_id));
              return (
                <line
                  key={edge.id}
                  x1={p1.sx}
                  y1={p1.sy}
                  x2={p2.sx}
                  y2={p2.sy}
                  stroke={highlighted ? "#0284c7" : "#94a3b8"}
                  strokeOpacity={highlighted ? 0.75 : 0.18}
                  strokeWidth={highlighted ? 1.8 : 1}
                />
              );
            })}

            {sceneData.nodes.map((item) => {
              const pt = project3DTo2D(item.x - isoOffsetX, item.y - isoOffsetY, item.z - isoOffsetZ, yaw, pitch, zoom, 760, viewportHeight);
              const dimmed = focusedId !== null && !focusSet.has(item.node.id);
              const r = Math.min(28, 12 * item.scale * Math.sqrt(zoom));
              return (
                <g
                  key={item.node.id}
                  style={{ cursor: "pointer", opacity: dimmed ? 0.25 : 1 }}
                  onClick={() => focusAndFlyTo(focusedId === item.node.id ? null : item.node.id)}
                >
                  <circle
                    cx={pt.sx}
                    cy={pt.sy}
                    r={r}
                    fill={item.accent}
                    stroke="#ffffff"
                    strokeWidth={focusedId === item.node.id ? 3 : 1.5}
                  />
                  <text
                    x={pt.sx}
                    y={pt.sy - r - 4}
                    fontSize="10.5"
                    fontWeight="700"
                    textAnchor="middle"
                    fill="var(--pico-color, #1e293b)"
                  >
                    {item.node.name.slice(0, 22)}
                  </text>
                </g>
              );
            })}
          </svg>
        )}
      </div>

      {/* Orbis Interactive Node Explorer & Neighbor Hopping Drawer */}
      {focusedItem ? (
        <div className="provenance-panel" style={{ marginTop: "0.7rem", marginBottom: 0 }}>
          <div className="row-between">
            <div>
              <strong>{focusedItem.node.name}</strong>{" "}
              <span className="pill pill-primary">{focusedItem.node.kind}</span>{" "}
              <span className="pill">{focusedItem.layerLabel}</span>{" "}
              {focusedItem.node.technology ? (
                <span className="pill">{focusedItem.node.technology}</span>
              ) : null}
            </div>
            <button
              type="button"
              className="outline secondary btn-compact"
              onClick={() => focusAndFlyTo(null)}
            >
              Clear Focus
            </button>
          </div>
          {focusedItem.node.description ? (
            <p className="muted" style={{ margin: "0.35rem 0" }}>
              {focusedItem.node.description}
            </p>
          ) : null}
          <small className="muted">
            Connections: {focusedItem.degree} · Provenance:{" "}
            {focusedItem.node.provenance?.join(", ") || "ontology"}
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
                          onClick={() => focusAndFlyTo(peer.id)}
                        >
                          ← {peer.name} ({edge.predicate.replace("_", " ")})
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
                          onClick={() => focusAndFlyTo(peer.id)}
                        >
                          {edge.predicate.replace("_", " ")} → {peer.name}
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
            selectedNodeId={focusedItem.node.id}
            onSelectNode={focusAndFlyTo}
          />
        </div>
      ) : (
        <small className="muted" style={{ display: "block", marginTop: "0.45rem" }}>
          Drag to orbit · Shift+Drag or Right-Drag to pan · Scroll or use Zoom +/− (up to 450%) ·
          Click any 3D node to fly in and explore upstream/downstream connections.
        </small>
      )}
    </div>
  );
};
