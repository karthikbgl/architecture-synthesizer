import React from "react";
import type {
  DiagramDetailLevel,
  DiagramFramework,
  DiagramStyleConfig,
  Visualizer3DEngine,
} from "../types/api";

export const DEFAULT_DIAGRAM_CONFIG: DiagramStyleConfig = {
  framework: "c4",
  layout_direction: "TB",
  show_trust_boundaries: true,
  show_edge_labels: true,
  show_technology_badges: true,
  show_controls_overlay: true,
  visualizer_3d: "orbis",
  detail_level: "simple",
};

export const DIAGRAM_FRAMEWORKS: Array<{
  id: DiagramFramework;
  label: string;
  summary: string;
}> = [
  { id: "c4", label: "C4 Model", summary: "People → Software Systems → Containers/APIs → Components → Data" },
  { id: "togaf", label: "TOGAF ADM (BDAT)", summary: "Business → Application → Data → Technology & Governance" },
  { id: "bian", label: "BIAN (Banking Landscape)", summary: "Channels → BIAN Service Domains → Ledger/Info → Risk & Controls" },
  { id: "finos_calm", label: "FINOS CALM (Trust Zones)", summary: "DMZ External → Perimeter APIs → App Zone → Vault & Controls" },
  { id: "archimate", label: "ArchiMate 3.2", summary: "Motivation/Stakeholders → Business → Application → Data/Tech" },
  { id: "fsi_payments", label: "FSI Front / Middle / Back Office", summary: "Client Channels → Order/Risk Routing → Settlement/Ledger → Regulatory" },
];

interface DiagramConfigPanelProps {
  value?: DiagramStyleConfig;
  onChange: (next: DiagramStyleConfig) => void;
  disabled?: boolean;
}

export const DiagramConfigPanel: React.FC<DiagramConfigPanelProps> = ({
  value,
  onChange,
  disabled = false,
}) => {
  const cfg: DiagramStyleConfig = { ...DEFAULT_DIAGRAM_CONFIG, ...(value ?? {}) };
  const activeMeta =
    DIAGRAM_FRAMEWORKS.find((f) => f.id === cfg.framework) ?? DIAGRAM_FRAMEWORKS[0];

  const patch = (partial: Partial<DiagramStyleConfig>): void => {
    onChange({ ...cfg, ...partial });
  };

  return (
    <div className="guardrails-box">
      <div className="grid">
        <label>
          Visual Diagram Framework
          <select
            aria-label="Visual Diagram Framework"
            value={cfg.framework}
            onChange={(e) => patch({ framework: e.target.value as DiagramFramework })}
            disabled={disabled}
          >
            {DIAGRAM_FRAMEWORKS.map((fw) => (
              <option key={fw.id} value={fw.id}>
                {fw.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Diagram Flow Direction
          <select
            aria-label="Diagram Flow Direction"
            value={cfg.layout_direction}
            onChange={(e) => patch({ layout_direction: e.target.value as "TB" | "LR" })}
            disabled={disabled}
          >
            <option value="TB">Top-to-Bottom Swimlanes (TB)</option>
            <option value="LR">Left-to-Right Columns (LR)</option>
          </select>
        </label>
        <label>
          3D Visualizer Engine
          <select
            aria-label="3D Visualizer Engine"
            value={cfg.visualizer_3d ?? "orbis"}
            onChange={(e) => patch({ visualizer_3d: e.target.value as Visualizer3DEngine })}
            disabled={disabled}
          >
            <option value="orbis">3D Layered Architecture</option>
            <option value="mindwalk">3D Code City &amp; Activity Replay</option>
            <option value="treesitter_networkx">
              Tree-sitter + NetworkX (Code Graph &amp; Centrality)
            </option>
          </select>
        </label>
        <label>
          Diagram Detail Level
          <select
            aria-label="Diagram Detail Level"
            value={cfg.detail_level ?? "simple"}
            onChange={(e) => patch({ detail_level: e.target.value as DiagramDetailLevel })}
            disabled={disabled}
          >
            <option value="simple">Simple (Executive Overview)</option>
            <option value="balanced">Balanced (Key Containers)</option>
            <option value="detailed">Detailed (All Elements)</option>
          </select>
        </label>
      </div>

      <p className="muted" style={{ marginTop: "-0.25rem", marginBottom: "0.75rem" }}>
        <small>Layers: {activeMeta.summary}</small>
      </p>

      <div className="grid">
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={cfg.show_trust_boundaries}
            onChange={(e) => patch({ show_trust_boundaries: e.target.checked })}
            disabled={disabled}
          />
          Show Trust Boundaries &amp; Layers
        </label>
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={cfg.show_edge_labels}
            onChange={(e) => patch({ show_edge_labels: e.target.checked })}
            disabled={disabled}
          />
          Show Relationship Labels
        </label>
      </div>

      <div className="grid">
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={cfg.show_technology_badges}
            onChange={(e) => patch({ show_technology_badges: e.target.checked })}
            disabled={disabled}
          />
          Show Technology Badges
        </label>
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={cfg.show_controls_overlay}
            onChange={(e) => patch({ show_controls_overlay: e.target.checked })}
            disabled={disabled}
          />
          Show Security &amp; Governance Controls
        </label>
      </div>
    </div>
  );
};
