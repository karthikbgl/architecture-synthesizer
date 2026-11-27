import * as THREE from "three";
import type { Orbis3DSceneData } from "./orbisLayout";

export interface OrbisFlowParticle {
  mesh: THREE.Mesh;
  curve: THREE.QuadraticBezierCurve3;
  t: number;
}

export interface BuiltOrbisScene {
  clickableMeshes: THREE.Mesh[];
  flowParticles: OrbisFlowParticle[];
}

export function geometryForArchitectureKind(kind: string): THREE.BufferGeometry {
  if (kind === "data_asset") return new THREE.CylinderGeometry(0.46, 0.46, 0.72, 20);
  if (kind === "actor") return new THREE.SphereGeometry(0.42, 20, 20);
  if (kind === "control") return new THREE.OctahedronGeometry(0.46);
  if (kind === "interface") return new THREE.CylinderGeometry(0.42, 0.42, 0.34, 6);
  return new THREE.BoxGeometry(0.92, 0.54, 0.64);
}

export function makeSpriteLabel(text: string, accent: string): THREE.Sprite | null {
  try {
    const canvas = document.createElement("canvas");
    canvas.width = 256;
    canvas.height = 64;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.fillStyle = "rgba(15, 23, 42, 0.84)";
    ctx.fillRect(4, 8, 248, 48);
    ctx.strokeStyle = accent;
    ctx.lineWidth = 3;
    ctx.strokeRect(4, 8, 248, 48);
    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 20px system-ui, -apple-system, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const clipped = text.length > 20 ? `${text.slice(0, 19)}…` : text;
    ctx.fillText(clipped, 128, 32);

    const texture = new THREE.CanvasTexture(canvas);
    const mat = new THREE.SpriteMaterial({ map: texture, transparent: true });
    const sprite = new THREE.Sprite(mat);
    sprite.scale.set(2.3, 0.58, 1);
    return sprite;
  } catch {
    return null;
  }
}

export function populateOrbisThreeScene(
  scene: THREE.Scene,
  sceneData: Orbis3DSceneData,
  focusedId: string | null,
  focusSet: ReadonlySet<string>
): BuiltOrbisScene {
  scene.add(new THREE.AmbientLight(0xffffff, 0.72));
  const dirLight = new THREE.DirectionalLight(0xffffff, 0.9);
  dirLight.position.set(12, 20, 14);
  scene.add(dirLight);
  const fillLight = new THREE.DirectionalLight(0x38bdf8, 0.4);
  fillLight.position.set(-10, -8, -12);
  scene.add(fillLight);

  // 1. Stacked 3D Translucent Layer Slabs
  sceneData.layers.forEach((layer) => {
    const slabGeo = new THREE.BoxGeometry(layer.width, 0.1, layer.depth);
    const color = new THREE.Color(layer.accent);
    const slabMat = new THREE.MeshPhongMaterial({
      color,
      transparent: true,
      opacity: 0.14,
      depthWrite: false,
    });
    const slab = new THREE.Mesh(slabGeo, slabMat);
    slab.position.set(0, layer.y, 0);
    scene.add(slab);

    const border = new THREE.LineSegments(
      new THREE.EdgesGeometry(slabGeo),
      new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.55 })
    );
    border.position.copy(slab.position);
    scene.add(border);

    const laneSprite = makeSpriteLabel(layer.label, layer.accent);
    if (laneSprite) {
      laneSprite.position.set(-layer.width / 2 + 1.4, layer.y + 0.16, layer.depth / 2 + 0.35);
      laneSprite.scale.set(3.2, 0.6, 1);
      scene.add(laneSprite);
    }
  });

  // 2. 3D Architecture Entity Nodes
  const clickableMeshes: THREE.Mesh[] = [];
  sceneData.nodes.forEach((item) => {
    const isDimmed = focusedId !== null && !focusSet.has(item.node.id);
    const geo = geometryForArchitectureKind(item.node.kind);
    const mat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(item.accent),
      roughness: 0.35,
      metalness: 0.18,
      emissive: new THREE.Color(focusedId === item.node.id ? item.accent : "#000000"),
      emissiveIntensity: focusedId === item.node.id ? 0.45 : 0,
      transparent: isDimmed,
      opacity: isDimmed ? 0.22 : 0.96,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(item.x, item.y, item.z);
    mesh.scale.setScalar(item.scale);
    mesh.userData = { nodeId: item.node.id };
    scene.add(mesh);
    clickableMeshes.push(mesh);

    const sprite = makeSpriteLabel(item.node.name, item.accent);
    if (sprite) {
      sprite.position.set(item.x, item.y + 0.72 * item.scale, item.z);
      sprite.material.opacity = isDimmed ? 0.25 : 0.95;
      scene.add(sprite);
    }
  });

  // 3. Curved 3D Dependency Arcs + Animated Flow Particles (Orbis style)
  const flowParticles: OrbisFlowParticle[] = [];
  const particleGeo = new THREE.SphereGeometry(0.11, 10, 10);
  sceneData.edges.forEach((edge, idx) => {
    const src = sceneData.byId.get(edge.source_id);
    const dst = sceneData.byId.get(edge.target_id);
    if (!src || !dst || src === dst) return;
    const isHighlighted =
      focusedId === null || (focusSet.has(edge.source_id) && focusSet.has(edge.target_id));
    const p0 = new THREE.Vector3(src.x, src.y, src.z);
    const p2 = new THREE.Vector3(dst.x, dst.y, dst.z);
    const mid = p0.clone().add(p2).multiplyScalar(0.5);
    mid.x += idx % 2 === 0 ? 0.65 : -0.65;
    mid.z += 0.45;
    const curve = new THREE.QuadraticBezierCurve3(p0, mid, p2);
    const lineGeo = new THREE.BufferGeometry().setFromPoints(curve.getPoints(24));
    const lineMat = new THREE.LineBasicMaterial({
      color: new THREE.Color(isHighlighted ? "#0284c7" : "#64748b"),
      transparent: true,
      opacity: isHighlighted ? 0.78 : 0.14,
    });
    scene.add(new THREE.Line(lineGeo, lineMat));

    if (isHighlighted) {
      const pMat = new THREE.MeshBasicMaterial({ color: new THREE.Color("#38bdf8") });
      const pMesh = new THREE.Mesh(particleGeo, pMat);
      scene.add(pMesh);
      flowParticles.push({ mesh: pMesh, curve, t: (idx * 0.23) % 1 });
    }
  });

  return { clickableMeshes, flowParticles };
}
