import React from "react";
import type {
  ArchitectureLensId,
  ArchitectureLensProfile,
  CodeAnalyzerMode,
  ReadChannel,
} from "../types/api";

export const ARCHITECTURE_LENSES: ArchitectureLensProfile[] = [
  {
    id: "solution_architect",
    title: "Solution Architect",
    tagline: "Containers, APIs, modules & end-to-end application workflows",
    diagram_framework: "c4",
    recommended_target: "structurizr",
    recommended_format: "json",
    focus_areas: [
      "Container & service decomposition",
      "API contracts & runtime protocols",
      "End-to-end user & request flows",
    ],
  },
  {
    id: "enterprise_architect",
    title: "Enterprise Architect",
    tagline: "Business capabilities, cross-system landscape & TOGAF/BIAN alignment",
    diagram_framework: "togaf",
    recommended_target: "calm",
    recommended_format: "yaml",
    focus_areas: [
      "Business-to-application alignment",
      "Enterprise domains & reuse",
      "Standards conformance & governance",
    ],
  },
  {
    id: "security_architect",
    title: "Security Architect",
    tagline: "Trust boundaries, ingress perimeter, threat surface & compliance",
    diagram_framework: "finos_calm",
    recommended_target: "calm",
    recommended_format: "json",
    focus_areas: [
      "DMZ, ingress perimeter & trust zones",
      "Auth, encryption & regulatory controls",
      "Protected data vault isolation",
    ],
  },
  {
    id: "data_architect",
    title: "Data Architect",
    tagline: "Data stores, ledgers, persistence lineage & analytical flows",
    diagram_framework: "fsi_payments",
    recommended_target: "calm",
    recommended_format: "json",
    focus_areas: [
      "Databases, ledgers & event streams",
      "Read/write persistence & lineage",
      "Data governance & retention controls",
    ],
  },
  {
    id: "information_architect",
    title: "Information Architect",
    tagline: "Domain taxonomy, certified business glossary & semantic clarity",
    diagram_framework: "archimate",
    recommended_target: "calm",
    recommended_format: "yaml",
    focus_areas: [
      "Canonical business glossary",
      "Domain taxonomy & semantics",
      "Conceptual information flows",
    ],
  },
  {
    id: "cloud_platform_architect",
    title: "Cloud & Platform Architect",
    tagline: "Runtime topology, containers, protocols, resilience & observability",
    diagram_framework: "c4",
    recommended_target: "c4",
    recommended_format: "json",
    focus_areas: [
      "Deployable workloads & topology",
      "Network protocols & service mesh",
      "Observability, SLIs & resilience",
    ],
  },
];

const ALL_READ_CHANNELS: Array<{ key: ReadChannel; label: string }> = [
  { key: "code", label: "Code" },
  { key: "document", label: "Docs & Wikis" },
  { key: "diagram", label: "Diagrams" },
  { key: "conversation", label: "Chat" },
];

interface ArchitectureLensPanelProps {
  selectedLens: ArchitectureLensId;
  onSelectLens: (lens: ArchitectureLensId) => void;
  generatedLenses: ReadonlySet<ArchitectureLensId>;
  showAllRuns: boolean;
  onToggleShowAllRuns: (showAll: boolean) => void;
  totalRunCount: number;
  selectedChannels: ReadChannel[];
  onToggleChannel: (ch: ReadChannel) => void;
  codeAnalyzer?: CodeAnalyzerMode;
  onChangeCodeAnalyzer?: (mode: CodeAnalyzerMode) => void;
  configuredTarget: string;
  configuredFormat: string;
  isSynthesizing: boolean;
  editable?: boolean;
  onGenerateSingle?: (lens: ArchitectureLensId) => Promise<void>;
  onGenerateAll: (
    target?: string,
    fmt?: string,
    autoSelectTarget?: boolean,
    forceRegenerate?: boolean
  ) => Promise<void>;
}

export const ArchitectureLensPanel: React.FC<ArchitectureLensPanelProps> = ({
  selectedLens,
  onSelectLens,
  generatedLenses,
  showAllRuns,
  onToggleShowAllRuns,
  totalRunCount,
  selectedChannels,
  onToggleChannel,
  codeAnalyzer = "static_ast",
  onChangeCodeAnalyzer,
  configuredTarget,
  configuredFormat,
  isSynthesizing,
  editable = true,
  onGenerateSingle,
  onGenerateAll,
}) => {
  const activeProfile =
    ARCHITECTURE_LENSES.find((l) => l.id === selectedLens) ?? ARCHITECTURE_LENSES[0];

  return (
    <article>
      <header className="row-between">
        <div>
          <h4 style={{ marginBottom: "0.2rem" }}>Step 4 · Architecture Lens</h4>
          <small className="muted">
            Artifacts are generated automatically across all {ARCHITECTURE_LENSES.length} architect
            personas at once. Click any persona below to inspect its tailored views.
          </small>
        </div>
        <span className="pill pill-primary">
          {generatedLenses.size} / {ARCHITECTURE_LENSES.length} Personas Ready
        </span>
      </header>

      {/* Role-Based Architecture Persona Selector */}
      <div className="lens-grid" role="radiogroup" aria-label="Architecture Lens Personas">
        {ARCHITECTURE_LENSES.map((lens) => {
          const isActive = lens.id === activeProfile.id;
          const isReady = generatedLenses.has(lens.id);
          return (
            <button
              key={lens.id}
              type="button"
              role="radio"
              aria-checked={isActive}
              className={isActive ? "lens-card lens-card-active" : "outline secondary lens-card"}
              onClick={() => {
                onSelectLens(lens.id);
                if (showAllRuns) onToggleShowAllRuns(false);
              }}
            >
              <div className="row-between" style={{ width: "100%", marginBottom: "0.25rem" }}>
                <strong>{lens.title}</strong>
                <div className="row-gap" style={{ gap: "0.25rem" }}>
                  {isReady ? <span className="pill pill-ok">Ready</span> : null}
                  <span className={isActive ? "pill pill-primary" : "pill"}>
                    {lens.diagram_framework.toUpperCase()}
                  </span>
                </div>
              </div>
              <small className="muted" style={{ display: "block", marginBottom: "0.35rem" }}>
                {lens.tagline}
              </small>
              <small className="muted">
                Default: <code>{lens.recommended_target.toUpperCase()}</code> (
                {lens.recommended_format.toUpperCase()})
              </small>
            </button>
          );
        })}
      </div>

      {/* Active Persona Focus Strip */}
      <div className="provenance-panel" style={{ marginTop: "0.85rem" }}>
        <div className="row-between" style={{ marginBottom: "0.35rem" }}>
          <strong>Active Lens: {activeProfile.title}</strong>
          <div className="row-gap">
            <span className="pill pill-primary">
              Notation: {activeProfile.diagram_framework.toUpperCase()}
            </span>
            {totalRunCount > 0 ? (
              <div role="group" style={{ marginBottom: 0 }}>
                <button
                  type="button"
                  className={!showAllRuns ? "btn-compact" : "outline secondary btn-compact"}
                  onClick={() => onToggleShowAllRuns(false)}
                >
                  Active Persona
                </button>
                <button
                  type="button"
                  className={showAllRuns ? "btn-compact" : "outline secondary btn-compact"}
                  onClick={() => onToggleShowAllRuns(true)}
                >
                  All Personas ({totalRunCount})
                </button>
              </div>
            ) : null}
          </div>
        </div>
        <div className="row-gap">
          {activeProfile.focus_areas.map((area) => (
            <span key={area} className="provenance-chip">
              {area}
            </span>
          ))}
        </div>
      </div>

      {/* Information Read Channel Filters & Batch Controls (Editable Roles) */}
      {editable ? (
        <>
          <fieldset style={{ marginBottom: "0.9rem" }}>
            <legend>Information Read Channels</legend>
            <div className="row-gap">
              {ALL_READ_CHANNELS.map((ch) => (
                <label
                  key={ch.key}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "0.35rem",
                    marginBottom: 0,
                  }}
                >
                  <input
                    type="checkbox"
                    checked={selectedChannels.includes(ch.key)}
                    onChange={() => onToggleChannel(ch.key)}
                  />
                  {ch.label}
                </label>
              ))}
            </div>
          </fieldset>

          {onChangeCodeAnalyzer ? (
            <label style={{ marginBottom: "0.9rem" }}>
              Source Code Analyzer
              <select
                aria-label="Source Code Analyzer"
                value={codeAnalyzer}
                disabled={isSynthesizing}
                onChange={(e) => onChangeCodeAnalyzer(e.target.value as CodeAnalyzerMode)}
              >
                <option value="static_ast">Static AST (Default Multi-Language)</option>
                <option value="treesitter_networkx">
                  Tree-sitter + NetworkX (Polyglot Code Graph &amp; Centrality)
                </option>
                <option value="hybrid">
                  Hybrid (Static AST + Tree-sitter / NetworkX)
                </option>
              </select>
            </label>
          ) : null}

          <div className="row-gap">
            {onGenerateSingle ? (
              <button
                type="button"
                className="btn-compact"
                aria-busy={isSynthesizing}
                disabled={isSynthesizing}
                onClick={() => void onGenerateSingle(activeProfile.id)}
              >
                Generate {activeProfile.title}
              </button>
            ) : null}
            <button
              type="button"
              className={onGenerateSingle ? "outline btn-compact" : "btn-compact"}
              aria-busy={isSynthesizing}
              disabled={isSynthesizing}
              onClick={() => void onGenerateAll(undefined, undefined, false, false)}
            >
              Generate All {ARCHITECTURE_LENSES.length} Personas
            </button>
            <button
              type="button"
              className="outline btn-compact"
              disabled={isSynthesizing}
              onClick={() => void onGenerateAll(undefined, undefined, true, false)}
            >
              Auto-Generate From How Info Was Read
            </button>
            <button
              type="button"
              className="outline btn-compact"
              disabled={isSynthesizing}
              onClick={() => void onGenerateAll(configuredTarget, configuredFormat, false, false)}
            >
              Run Configured ({configuredTarget.toUpperCase()} / {configuredFormat.toUpperCase()})
            </button>
            <button
              type="button"
              className="outline btn-compact"
              disabled={isSynthesizing}
              onClick={() => void onGenerateAll(undefined, undefined, false, true)}
            >
              Force Regenerate All
            </button>
            <button
              type="button"
              className="outline btn-compact"
              disabled={isSynthesizing}
              onClick={() => void onGenerateAll("calm", "yaml", false, false)}
            >
              Quick CALM YAML
            </button>
            <button
              type="button"
              className="outline btn-compact"
              disabled={isSynthesizing}
              onClick={() => void onGenerateAll("structurizr", "json", false, false)}
            >
              Quick Structurizr JSON
            </button>
          </div>
        </>
      ) : null}
    </article>
  );
};
