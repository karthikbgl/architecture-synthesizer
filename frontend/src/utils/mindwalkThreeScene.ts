import * as THREE from "three";
import {
  MINDWALK_STATE_COLORS,
  type MindwalkActivityState,
  type MindwalkSceneData,
} from "./mindwalkLayout";
import { makeSpriteLabel } from "./orbisThreeScene";

export interface BuiltMindwalkScene {
  clickableMeshes: THREE.Mesh[];
  beaconMesh: THREE.Mesh | null;
}

export function populateMindwalkThreeScene(
  scene: THREE.Scene,
  sceneData: MindwalkSceneData,
  stateMap: ReadonlyMap<string, MindwalkActivityState>,
  focusedId: string | null,
  activeEventNodeId: string | null
): BuiltMindwalkScene {
  // Night-map ambient & moonlight directional lighting (Mindwalk aesthetic)
  scene.add(new THREE.AmbientLight(0xcbd5e1, 0.62));
  const moonLight = new THREE.DirectionalLight(0xe2e8f0, 0.95);
  moonLight.position.set(14, 24, 12);
  scene.add(moonLight);
  const rimLight = new THREE.DirectionalLight(0x4ade80, 0.35);
  rimLight.position.set(-14, 10, -14);
  scene.add(rimLight);

  // Subtle dark night terrain grid
  const grid = new THREE.GridHelper(32, 32, 0x334155, 0x1e293b);
  grid.position.y = -0.04;
  scene.add(grid);

  // 1. District ground pads
  sceneData.districts.forEach((district) => {
    const padGeo = new THREE.BoxGeometry(district.width, 0.08, district.depth);
    const padColor = new THREE.Color(district.accent);
    const padMat = new THREE.MeshPhongMaterial({
      color: 0x0f172a,
      emissive: padColor,
      emissiveIntensity: 0.08,
      transparent: true,
      opacity: 0.88,
    });
    const pad = new THREE.Mesh(padGeo, padMat);
    pad.position.set(district.x, 0, district.z);
    scene.add(pad);

    const border = new THREE.LineSegments(
      new THREE.EdgesGeometry(padGeo),
      new THREE.LineBasicMaterial({ color: padColor, transparent: true, opacity: 0.5 })
    );
    border.position.copy(pad.position);
    scene.add(border);

    const label = makeSpriteLabel(district.label, district.accent);
    if (label) {
      label.position.set(district.x, 0.18, district.z + district.depth / 2 + 0.35);
      label.scale.set(2.8, 0.54, 1);
      scene.add(label);
    }
  });

  // 2. Deterministic City Buildings / Radial Tree Towers lit by Replay State
  const clickableMeshes: THREE.Mesh[] = [];
  let beaconMesh: THREE.Mesh | null = null;

  sceneData.buildings.forEach((b) => {
    const activity = stateMap.get(b.node.id) ?? "unvisited";
    const colorHex = MINDWALK_STATE_COLORS[activity];
    const isFocused = focusedId === b.node.id;
    const isActiveStep = activeEventNodeId === b.node.id;
    const isLit = activity !== "unvisited";

    const geo =
      sceneData.mode === "tree"
        ? new THREE.CylinderGeometry(b.width * 0.44, b.width * 0.52, b.height, 8)
        : new THREE.BoxGeometry(b.width, b.height, b.depth);

    const mat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(colorHex),
      roughness: isLit ? 0.28 : 0.72,
      metalness: isLit ? 0.24 : 0.1,
      emissive: new THREE.Color(isLit ? colorHex : "#0f172a"),
      emissiveIntensity: isFocused || isActiveStep ? 0.65 : isLit ? 0.32 : 0.04,
      transparent: focusedId !== null && !isFocused && !isActiveStep,
      opacity: focusedId !== null && !isFocused && !isActiveStep ? 0.45 : 0.96,
    });

    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(b.x, b.y, b.z);
    mesh.userData = { nodeId: b.node.id };
    scene.add(mesh);
    clickableMeshes.push(mesh);

    if (isActiveStep) {
      const ringGeo = new THREE.RingGeometry(0.68, 0.9, 24);
      const ringMat = new THREE.MeshBasicMaterial({
        color: new THREE.Color(colorHex),
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.85,
      });
      beaconMesh = new THREE.Mesh(ringGeo, ringMat);
      beaconMesh.rotation.x = -Math.PI / 2;
      beaconMesh.position.set(b.x, 0.12, b.z);
      scene.add(beaconMesh);
    }

    const label = makeSpriteLabel(b.node.name, colorHex);
    if (label) {
      label.position.set(b.x, b.height + 0.52, b.z);
      scene.add(label);
    }
  });

  // 3. Pathways / Radial Branches connecting buildings
  sceneData.edges.forEach((edge) => {
    const src = sceneData.byId.get(edge.source_id);
    const dst = sceneData.byId.get(edge.target_id);
    if (!src || !dst || src === dst) return;

    const srcState = stateMap.get(src.node.id) ?? "unvisited";
    const dstState = stateMap.get(dst.node.id) ?? "unvisited";
    const bothLit = srcState !== "unvisited" && dstState !== "unvisited";

    const p0 = new THREE.Vector3(src.x, Math.min(src.height, 0.65), src.z);
    const p2 = new THREE.Vector3(dst.x, Math.min(dst.height, 0.65), dst.z);
    const mid = p0.clone().add(p2).multiplyScalar(0.5);
    mid.y += sceneData.mode === "tree" ? 0.55 : 0.85;

    const curve = new THREE.QuadraticBezierCurve3(p0, mid, p2);
    const lineGeo = new THREE.BufferGeometry().setFromPoints(curve.getPoints(18));
    const lineMat = new THREE.LineBasicMaterial({
      color: new THREE.Color(bothLit ? "#4ade80" : "#475569"),
      transparent: true,
      opacity: bothLit ? 0.72 : 0.25,
    });
    scene.add(new THREE.Line(lineGeo, lineMat));
  });

  return { clickableMeshes, beaconMesh };
}
