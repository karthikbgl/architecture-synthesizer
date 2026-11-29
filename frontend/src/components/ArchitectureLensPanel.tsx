import React, { useMemo, useState } from "react";
import type {
  ArchitectureLensId,
  ArchitectureLensProfile,
  CodeAnalyzerMode,
  LensClassificationItem,
  LensClassificationReport,
  ReadChannel,
} from "../types/api";

export const BAITS_DOMAINS = [
  { key: "B", id: "Business", label: "B · Business Architecture" },
  { key: "A", id: "Application", label: "A · Application Architecture" },
  { key: "I", id: "Information", label: "I · Information & Data Architecture" },
  { key: "T", id: "Technology", label: "T · Technology & Infrastructure" },
  { key: "S", id: "Security", label: "S · Security Architecture" },
] as const;

export const ARCHITECTURE_LENSES: ArchitectureLensProfile[] = [
  {
    id: "enterprise_architect",
    category: "Business",
    title: "Enterprise Architecture",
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
    id: "solution_architect",
    category: "Application",
    title: "Solution Architecture",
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
    id: "frontend_architect",
    category: "Application",
    title: "Front End",
    tagline: "UI apps, React/Vue/Next.js components, routing, state & client-to-API flows",
    diagram_framework: "c4",
    recommended_target: "c4",
    recommended_format: "json",
    focus_areas: [
      "SPA/SSR pages, component hierarchy & client state",
      "User journeys & frontend-to-API integration",
      "Build tooling, bundles & client performance",
    ],
  },
  {
    id: "backend_architect",
    category: "Application",
    title: "Back End",
    tagline: "API servers, controllers, domain services, repositories & business logic",
    diagram_framework: "c4",
    recommended_target: "structurizr",
    recommended_format: "json",
    focus_areas: [
      "Transport handlers, controllers & middleware",
      "Domain services, repositories & transaction boundaries",
      "Server-side control flow & error handling",
    ],
  },
  {
    id: "api_integration_architect",
    category: "Application",
    title: "API & Integration",
    tagline: "REST/GraphQL/gRPC contracts, OpenAPI specs, external SDKs & partner webhooks",
    diagram_framework: "c4",
    recommended_target: "structurizr",
    recommended_format: "json",
    focus_areas: [
      "OpenAPI, GraphQL & gRPC interface contracts",
      "Third-party commercial SDK & SaaS integrations",
      "Versioning, rate limiting & contract drift",
    ],
  },
  {
    id: "event_driven_architect",
    category: "Application",
    title: "Event-Driven & Messaging",
    tagline: "Kafka/RabbitMQ/SQS topics, queues, async producers/consumers & webhooks",
    diagram_framework: "fsi_payments",
    recommended_target: "calm",
    recommended_format: "yaml",
    focus_areas: [
      "Event brokers, topics, queues & AsyncAPI contracts",
      "Producer/consumer decoupling & dead-letter handling",
      "Outbox patterns, idempotency & saga workflows",
    ],
  },
  {
    id: "ai_ml_architect",
    category: "Application",
    title: "AI & ML / Agents",
    tagline: "LLM providers, agent workflows, vector stores, embeddings & safety guardrails",
    diagram_framework: "c4",
    recommended_target: "calm",
    recommended_format: "json",
    focus_areas: [
      "LLM model providers, prompt pipelines & agent graphs",
      "RAG retrieval, embeddings & vector databases",
      "Guardrails, evaluations & hallucination controls",
    ],
  },
  {
    id: "information_architect",
    category: "Information",
    title: "Information Architecture",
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
    id: "data_architect",
    category: "Information",
    title: "Data Architecture",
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
    id: "database_architect",
    category: "Information",
    title: "Database Architecture",
    tagline: "Tables, columns, PK/FK constraints, ORM models & ER schemas",
    diagram_framework: "fsi_payments",
    recommended_target: "calm",
    recommended_format: "json",
    focus_areas: [
      "Discovered tables, columns & ER diagrams",
      "ORM models, SQL migrations & indexes",
      "Persistence boundaries & referential integrity",
    ],
  },
  {
    id: "infrastructure_architect",
    category: "Technology",
    title: "Infrastructure Architecture",
    tagline: "Docker/Kubernetes, Terraform IaC, networking, compute & deployment",
    diagram_framework: "c4",
    recommended_target: "c4",
    recommended_format: "yaml",
    focus_areas: [
      "Container orchestration & Kubernetes manifests",
      "Infrastructure-as-Code (Terraform/Helm) topology",
      "Networking, ingress & runtime isolation",
    ],
  },
  {
    id: "cloud_platform_architect",
    category: "Technology",
    title: "Cloud Architecture",
    tagline: "Runtime topology, containers, protocols, resilience & observability",
    diagram_framework: "c4",
    recommended_target: "c4",
    recommended_format: "json",
    focus_areas: [
      "Deployable workloads & cloud topology",
      "Network protocols & service mesh",
      "Observability, SLIs & resilience",
    ],
  },
  {
    id: "devops_observability_architect",
    category: "Technology",
    title: "DevOps & Observability",
    tagline: "CI/CD pipelines, containers, tracing, metrics, logging & SRE readiness",
    diagram_framework: "c4",
    recommended_target: "c4",
    recommended_format: "yaml",
    focus_areas: [
      "CI/CD build, test & release automation",
      "Distributed tracing, metrics & structured logging",
      "Health checks, SLOs & deployment resilience",
    ],
  },
  {
    id: "security_architect",
    category: "Security",
    title: "Security Architecture",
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
  configuredTarget?: string;
  configuredFormat?: string;
  isSynthesizing: boolean;
  editable?: boolean;
  lensClassifications?: LensClassificationReport | null;
  isClassifying?: boolean;
  onClassifyLenses?: () => Promise<void>;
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
  isSynthesizing,
  editable = true,
  lensClassifications = null,
  isClassifying = false,
  onClassifyLenses,
  onGenerateSingle,
  onGenerateAll,
}) => {
  const [filterMode, setFilterMode] = useState<"all" | "applicable">("all");
  const [selectedDomain, setSelectedDomain] = useState<string>("all");
  const classificationMap = useMemo(() => {
    const map = new Map<ArchitectureLensId, LensClassificationItem>();
    for (const item of lensClassifications?.lenses ?? []) {
      map.set(item.lens_id, item);
    }
    return map;
  }, [lensClassifications]);

  const visibleLenses = useMemo(() => {
    let list = ARCHITECTURE_LENSES;
    if (selectedDomain !== "all") {
      list = list.filter((l) => l.category === selectedDomain);
    }
    if (filterMode === "applicable" && classificationMap.size > 0) {
      const filtered = list.filter((l) => classificationMap.get(l.id)?.applicable);
      return filtered.length > 0 ? filtered : list;
    }
    return list;
  }, [filterMode, selectedDomain, classificationMap]);

  const activeProfile =
    ARCHITECTURE_LENSES.find((l) => l.id === selectedLens) ?? ARCHITECTURE_LENSES[0];
  const activeClassification = classificationMap.get(activeProfile.id);

  return (
    <article>
      <header className="row-between" style={{ flexWrap: "wrap", gap: "0.5rem" }}>
        <div>
          <h4 style={{ marginBottom: "0.15rem" }}>
            {activeProfile.category} · {activeProfile.title}
          </h4>
          <small className="muted">
            {activeClassification?.rationale || activeProfile.tagline}
          </small>
        </div>
        <div className="row-gap" style={{ gap: "0.4rem" }}>
          {onClassifyLenses ? (
            <button
              type="button"
              className="outline secondary btn-compact"
              aria-busy={isClassifying}
              disabled={isClassifying || isSynthesizing}
              onClick={() => void onClassifyLenses()}
            >
              {isClassifying ? "Classifying…" : "Auto-Classify with LLM"}
            </button>
          ) : null}
          {editable && onGenerateSingle ? (
            <button
              type="button"
              className="btn-compact"
              aria-busy={isSynthesizing}
              disabled={isSynthesizing}
              onClick={() => void onGenerateSingle(activeProfile.id)}
            >
              {generatedLenses.has(activeProfile.id) ? "Regenerate" : "Generate"}
            </button>
          ) : null}
          {editable ? (
            <button
              type="button"
              className="outline btn-compact"
              aria-busy={isSynthesizing}
              disabled={isSynthesizing}
              onClick={() => void onGenerateAll(undefined, undefined, false, false)}
            >
              Generate All
            </button>
          ) : null}
        </div>
      </header>

      {/* Compact TOGAF BAITS Domain Filter + Applicability Toggle */}
      <div
        className="row-between"
        style={{ marginBottom: "0.6rem", flexWrap: "wrap", gap: "0.4rem" }}
      >
        <div role="group" aria-label="TOGAF BAITS Domains" style={{ marginBottom: 0 }}>
          <button
            type="button"
            className={selectedDomain === "all" ? "btn-compact" : "outline secondary btn-compact"}
            onClick={() => setSelectedDomain("all")}
          >
            All BAITS
          </button>
          {BAITS_DOMAINS.map((domain) => (
            <button
              key={domain.id}
              type="button"
              className={
                selectedDomain === domain.id ? "btn-compact" : "outline secondary btn-compact"
              }
              onClick={() => setSelectedDomain(domain.id)}
            >
              {domain.key} · {domain.id}
            </button>
          ))}
        </div>
        {lensClassifications ? (
          <div role="group" style={{ marginBottom: 0 }}>
            <button
              type="button"
              className={
                filterMode === "applicable" ? "btn-compact" : "outline secondary btn-compact"
              }
              onClick={() => setFilterMode("applicable")}
            >
              Applicable ({lensClassifications.applicable_count})
            </button>
            <button
              type="button"
              className={filterMode === "all" ? "btn-compact" : "outline secondary btn-compact"}
              onClick={() => setFilterMode("all")}
            >
              All ({ARCHITECTURE_LENSES.length})
            </button>
          </div>
        ) : null}
      </div>

      {/* Compact Lens Selector Pills */}
      <div
        className="row-gap"
        role="radiogroup"
        aria-label="Architecture Lens Personas"
        style={{ marginBottom: "0.75rem", gap: "0.35rem" }}
      >
        {visibleLenses.map((lens) => {
          const isActive = lens.id === activeProfile.id;
          const isReady = generatedLenses.has(lens.id);
          const cls = classificationMap.get(lens.id);
          return (
            <button
              key={lens.id}
              type="button"
              role="radio"
              aria-checked={isActive}
              className={isActive ? "btn-compact" : "outline secondary btn-compact"}
              onClick={() => {
                onSelectLens(lens.id);
                if (showAllRuns) onToggleShowAllRuns(false);
              }}
            >
              {lens.title}
              {cls?.priority === "primary" ? " ★" : ""}
              {isReady ? " ✓" : ""}
            </button>
          );
        })}
      </div>

      {/* Collapsible Advanced Options (Read Channels, Analyzer, Batch) */}
      {editable || totalRunCount > 0 ? (
        <details style={{ marginBottom: 0 }}>
          <summary style={{ fontSize: "0.84rem" }}>
            Options · {generatedLenses.size}/{ARCHITECTURE_LENSES.length} Ready ·{" "}
            {activeProfile.diagram_framework.toUpperCase()}
          </summary>
          <div style={{ paddingTop: "0.5rem" }}>
            {totalRunCount > 0 ? (
              <div className="row-gap" style={{ marginBottom: "0.65rem" }}>
                <div role="group" style={{ marginBottom: 0 }}>
                  <button
                    type="button"
                    className={!showAllRuns ? "btn-compact" : "outline secondary btn-compact"}
                    onClick={() => onToggleShowAllRuns(false)}
                  >
                    Active Lens
                  </button>
                  <button
                    type="button"
                    className={showAllRuns ? "btn-compact" : "outline secondary btn-compact"}
                    onClick={() => onToggleShowAllRuns(true)}
                  >
                    All Generated ({totalRunCount})
                  </button>
                </div>
              </div>
            ) : null}

            {editable ? (
              <>
                <fieldset style={{ marginBottom: "0.65rem" }}>
                  <legend>Read Channels</legend>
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
                  <label style={{ marginBottom: "0.65rem" }}>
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
                      <option value="hybrid">Hybrid (Static AST + Tree-sitter / NetworkX)</option>
                    </select>
                  </label>
                ) : null}

                <div className="row-gap">
                  <button
                    type="button"
                    className="outline secondary btn-compact"
                    disabled={isSynthesizing}
                    onClick={() => void onGenerateAll(undefined, undefined, false, true)}
                  >
                    Force Regenerate All
                  </button>
                </div>
              </>
            ) : null}
          </div>
        </details>
      ) : null}
    </article>
  );
};
