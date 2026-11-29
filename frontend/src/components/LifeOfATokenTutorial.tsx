import React, { useState } from "react";

interface PipelineStage {
  step: number;
  title: string;
  tokenBudget: string;
  summary: string;
  whatHappens: string[];
  outputArtifact: string;
}

const PIPELINE_STAGES: PipelineStage[] = [
  {
    step: 1,
    title: "Project Onboarding and Template Inheritance",
    tokenBudget: "No LLM call",
    summary:
      "A Super Admin defines approved project templates with the model provider, guardrails, and output standard. When a team starts a new project, it selects one of those templates and connects its repositories, documentation, and diagrams.",
    whatHappens: [
      "Each new project inherits its model provider, ontology engine, guardrails, and export format from the chosen template so engineers do not have to configure them manually.",
      "When Local Mode is turned off in Super Admin settings, saving a configuration requires a valid API key and a successful connectivity check against the language model.",
      "The ingestion service reads four source channels: source code repositories, documentation and wikis, architecture diagrams, and project chat messages.",
    ],
    outputArtifact: "A normalized stream of ingested artifacts tagged with their source channel and file path.",
  },
  {
    step: 2,
    title: "Deterministic Static Parsing",
    tokenBudget: "No LLM call",
    summary:
      "Before sending any prompt to a language model, six specialized static parsers inspect the repository in parallel to build a verified baseline of ground-truth facts.",
    whatHappens: [
      "The AST parser strips internal method bodies to shrink source files into compact interface stubs while keeping imports, class definitions, route handlers, dependency injection, and docstrings intact.",
      "The dependency and infrastructure scanner inspects package manifests, Docker Compose files, and Terraform modules to record frameworks, third-party SDKs, message brokers, and runtime services.",
      "The database schema parser reads SQL DDL migrations, SQLAlchemy models, Prisma schemas, and Drizzle definitions to extract tables, columns, primary keys, foreign keys, and an entity-relationship diagram.",
      "The control flow engine builds intra-procedural basic-block graphs on demand so engineers can inspect cyclomatic complexity and catch database or network calls inside loops.",
      "The documentation parser separates machine-readable contracts such as OpenAPI, AsyncAPI, Protobuf, GraphQL, and Mermaid diagrams from prose Architecture Decision Records, skipping boilerplate files like licenses and changelogs.",
    ],
    outputArtifact: "A verified ontology graph backed by a Fact Manifest, database schemas, and parsed documentation contracts.",
  },
  {
    step: 3,
    title: "Context Compression and Packet Assembly",
    tokenBudget: "Input context packet",
    summary:
      "Passing an entire raw repository into a language model wastes tokens and increases hallucinations. Instead, the pipeline packs only compressed interface stubs, verified facts, and key documentation into bounded context packets.",
    whatHappens: [
      "Files are grouped by deployable boundary or folder cluster using markers such as Dockerfiles, package manifests, and import graphs.",
      "The root README and relevant Architecture Decision Records are attached as domain context so the model understands the intended architectural style before reading the code stubs.",
      "Input guardrails redact secrets and personal data, block prompt-injection attempts, and enforce strict context size limits before the request leaves the server.",
    ],
    outputArtifact: "Grounded, size-bounded context packets ready for model synthesis.",
  },
  {
    step: 4,
    title: "Language Model Synthesis and Classification",
    tokenBudget: "Model inference step",
    summary:
      "The configured language model reasons over the compressed context packets to infer business intent, architectural patterns, domain boundaries, and applicable TOGAF BAITS views.",
    whatHappens: [
      "The model groups technical modules into coherent business domains, sub-domains, logical services, and deployable microservices.",
      "Each TOGAF BAITS lens across Business, Application, Information, Technology, and Security is classified as primary, applicable, or optional with a short explanation.",
      "Key components are assigned semantic tiers such as Frontend UI, Backend Service, Database, Event Broker, or Infrastructure.",
      "If the model is unreachable or Local Mode is enabled, the pipeline falls back cleanly to deterministic static estimates without blocking the workspace.",
    ],
    outputArtifact: "An enriched ontology with TOGAF BAITS classifications and domain-to-microservice mappings.",
  },
  {
    step: 5,
    title: "Verification, Guardrails, and Drift Reconciliation",
    tokenBudget: "No LLM call",
    summary:
      "Every claim returned by the language model is checked against the static AST index and dependency manifest, then reconciled against the project documentation to detect architecture drift.",
    whatHappens: [
      "Confirmed Architecture highlights components supported by both source code evidence and documentation evidence.",
      "Shadow Architecture surfaces undocumented reality: components, SDKs, or services that exist in code or infrastructure but are missing from the documentation.",
      "Documentation Drift flags stale claims in READMEs, ADRs, or diagrams that no longer exist in the codebase.",
      "Output guardrails verify grounding citations, redact any leaked sensitive values, and validate the final output against the target schema.",
    ],
    outputArtifact: "A dual-provenance drift report and a schema-validated architecture blueprint.",
  },
  {
    step: 6,
    title: "Interactive Workspace Views, Specs, and Telemetry",
    tokenBudget: "Tracked in Observability",
    summary:
      "The verified architecture is rendered into interactive visual views and downloadable specifications, while every model call is recorded for cost, latency, and quality monitoring.",
    whatHappens: [
      "Teams explore 2D and 3D layered diagrams, domain and microservice mappings, database ER diagrams, and on-demand control flow or deep-dive inspectors.",
      "The Specs and Export step produces clean Structurizr, FINOS CALM, and C4 specifications in JSON, YAML, or Markdown for copying or downloading.",
      "Project members can inspect telemetry for their own project, while Super Admins see an overall cross-project telemetry table.",
    ],
    outputArtifact: "Interactive architecture views, downloadable specifications, and auditable telemetry traces.",
  },
];

interface LayerParserGuide {
  id: string;
  label: string;
  accent: string;
  baitsTarget: string;
  compressionBadge: string;
  inputs: string;
  inputChips: string[];
  staticExtraction: string;
  extractedChips: string[];
  validations: string[];
  outputs: string[];
  llmContext: string;
}

const LAYER_PARSERS: LayerParserGuide[] = [
  {
    id: "frontend",
    label: "Front End",
    accent: "#3b82f6",
    baitsTarget: "Application: Front End",
    compressionBadge: "AST Interface Stubs",
    inputs:
      "The parser reads package.json manifests, React, Vue, Next.js, Angular, and Svelte source files, and Vite or Webpack build configurations.",
    inputChips: ["package.json", "*.tsx / *.jsx", "vite.config.ts", "routes / pages"],
    staticExtraction:
      "It identifies single-page or server-rendered application boundaries, component trees, client routes, and outbound fetch or axios calls.",
    extractedChips: ["App Container", "Component Tree", "Outbound API Calls", "UI Framework"],
    validations: [
      "Checks that outbound HTTP calls match discovered backend route handlers.",
      "Filters out test files, storybook fixtures, and build artifacts before building the prompt.",
      "Verifies that every cited file path exists in the parsed AST index.",
    ],
    outputs: ["Front End Lens", "Frontend-to-API Edges", "Frontend UI Tier"],
    llmContext:
      "The language model maps user-facing pages to backend API contracts, labels UI components clearly, and activates the Front End lens.",
  },
  {
    id: "backend",
    label: "Back End",
    accent: "#8b5cf6",
    baitsTarget: "Application: Back End",
    compressionBadge: "AST Stubs + Control Flow",
    inputs:
      "The parser reads Python (FastAPI, Django, Flask), Node.js (Express, NestJS), Go, and Java or Spring backend source files.",
    inputChips: ["pyproject.toml / go.mod", "routes / controllers", "services / repos", "AST stubs"],
    staticExtraction:
      "It generates compressed AST interface stubs, extracts REST and RPC routes, maps service and repository classes, and builds control flow graphs.",
    extractedChips: ["Interface Stubs", "Route Contracts", "Control Flow Graph", "Complexity Metrics"],
    validations: [
      "Flags database or network I/O calls inside loops as potential N+1 performance risks.",
      "Deduplicates API endpoints that appear at both the container and component levels.",
      "Cross-checks claimed third-party SDKs against the verified dependency manifest.",
    ],
    outputs: ["Domain & Microservice Map", "Control Flow Inspector", "Backend Service Tier"],
    llmContext:
      "The language model infers architectural patterns such as hexagonal or layered design, groups modules into domains and sub-domains, and powers on-demand code deep dives.",
  },
  {
    id: "database",
    label: "Database",
    accent: "#f59e0b",
    baitsTarget: "Information: Database",
    compressionBadge: "Static Schema Extraction",
    inputs:
      "The parser reads SQL DDL migrations, SQLAlchemy ORM models, Prisma schema files, and Drizzle table definitions.",
    inputChips: ["*.sql migrations", "SQLAlchemy models.py", "schema.prisma", "drizzle schema.ts"],
    staticExtraction:
      "It extracts tables, columns, data types, primary and foreign keys, nullability rules, and generates a Mermaid entity-relationship diagram.",
    extractedChips: ["Tables & Columns", "Primary & Foreign Keys", "Cardinality", "Mermaid ER Diagram"],
    validations: [
      "Checks that foreign-key references point to tables discovered in the schema.",
      "Validates column types along with NOT NULL and UNIQUE constraints.",
      "Nests discovered table entities cleanly under their parent database asset.",
    ],
    outputs: ["ER Diagram Inspector", "Database Architecture Lens", "Database Tier"],
    llmContext:
      "The language model uses the verified tables to confirm which services own which data stores and activates the Database Architecture lens.",
  },
  {
    id: "event",
    label: "Event-Driven",
    accent: "#ec4899",
    baitsTarget: "Application: Event-Driven",
    compressionBadge: "Contract & Broker Scanner",
    inputs:
      "The parser reads AsyncAPI specs along with Kafka, RabbitMQ, SQS, PubSub, Celery, and webhook producers and consumers.",
    inputChips: ["asyncapi.yaml", "Kafka / RabbitMQ", "SQS / PubSub", "Celery / Webhooks"],
    staticExtraction:
      "It extracts message topics, queues, publish and subscribe edges, broker dependencies, and asynchronous worker signatures.",
    extractedChips: ["Topics & Queues", "Producers", "Consumers", "Publish/Subscribe Edges"],
    validations: [
      "Matches AsyncAPI channel definitions against actual code producers and consumers.",
      "Flags orphan topics or undocumented message brokers as Shadow Architecture.",
      "Confirms that referenced broker libraries exist in the dependency manifest.",
    ],
    outputs: ["Event-Driven Lens", "Async Event Flow Edges", "Event Broker Tier"],
    llmContext:
      "The language model traces asynchronous producer-to-consumer workflows, identifies retry or outbox patterns, and activates the Event-Driven lens.",
  },
  {
    id: "infra",
    label: "Infra & Cloud",
    accent: "#0ea5e9",
    baitsTarget: "Technology: Infra & Cloud",
    compressionBadge: "Manifest & IaC Parser",
    inputs:
      "The parser reads Dockerfiles, Docker Compose manifests, Kubernetes YAML, Helm charts, Terraform modules, and CI workflows.",
    inputChips: ["Dockerfile", "docker-compose.yml", "k8s / Helm", "Terraform .tf"],
    staticExtraction:
      "It extracts deployable containers, backing services such as Postgres or Redis, exposed ports, environment variables, and cloud SDKs.",
    extractedChips: ["Deployable Units", "Infrastructure Services", "Ports & Networking", "Cloud SDKs"],
    validations: [
      "Cross-checks container definitions against actual application source directories.",
      "Flags infrastructure services that run in code or IaC but are missing from architecture docs.",
      "Redacts secrets and tokens from environment templates before any prompt is assembled.",
    ],
    outputs: ["Infrastructure & Cloud Lenses", "Runtime Topology", "Infrastructure Tier"],
    llmContext:
      "The language model reconciles deployment topology against application services and activates the Infrastructure and Cloud Architecture lenses.",
  },
  {
    id: "docs",
    label: "Docs & ADRs",
    accent: "#10b981",
    baitsTarget: "Business & Drift Engine",
    compressionBadge: "Contract & Heading Parser",
    inputs:
      "The parser reads root README files, Architecture Decision Records in docs/adr, OpenAPI or Protobuf specs, and embedded Mermaid diagrams.",
    inputChips: ["README.md", "docs/adr/*.md", "openapi.yaml / .proto", "Mermaid / PlantUML"],
    staticExtraction:
      "It separates machine-readable contracts from heading-chunked prose decisions, filters boilerplate files, and checks documentation freshness.",
    extractedChips: ["Hard Contracts", "ADR Decisions", "Reference Graph", "Freshness Tags"],
    validations: [
      "Filters out changelogs, license files, and auto-generated boilerplate to save tokens.",
      "Compares documentation evidence against code evidence to detect architecture drift.",
      "Classifies findings into Confirmed Architecture, Shadow Architecture, and Documentation Drift.",
    ],
    outputs: ["Drift & Evidence Report", "Business Glossary", "Grounded Citations"],
    llmContext:
      "The language model uses ADRs and READMEs as high-level business context so technical folders receive accurate human-readable domain names.",
  },
];

interface LifeOfATokenTutorialProps {
  onBackToProjects?: () => void;
}

export const LifeOfATokenTutorial: React.FC<LifeOfATokenTutorialProps> = ({
  onBackToProjects,
}) => {
  const [activeStage, setActiveStage] = useState<number | "all">("all");
  const [selectedLayer, setSelectedLayer] = useState<string>("frontend");

  const activeLayerGuide =
    LAYER_PARSERS.find((l) => l.id === selectedLayer) ?? LAYER_PARSERS[0];
  const visibleStages =
    activeStage === "all"
      ? PIPELINE_STAGES
      : PIPELINE_STAGES.filter((s) => s.step === activeStage);

  return (
    <section>
      <article>
        <header className="row-between" style={{ flexWrap: "wrap", gap: "0.5rem" }}>
          <div>
            <h2 style={{ marginBottom: "0.2rem" }}>Life of a Token · Architecture Pipeline Guide</h2>
            <small className="muted">
              End-to-end walkthrough from project onboarding and multi-layer static parsing to
              compressed LLM context, drift verification, and final user views.
            </small>
          </div>
          {onBackToProjects ? (
            <button
              type="button"
              className="outline secondary btn-compact"
              onClick={onBackToProjects}
            >
              ← Back to Projects
            </button>
          ) : null}
        </header>

        {/* Visual End-to-End Flow Strip */}
        <div
          className="row-gap"
          role="group"
          aria-label="Life of a Token stages"
          style={{ flexWrap: "wrap", gap: "0.35rem", marginBottom: "0.5rem" }}
        >
          <button
            type="button"
            className={activeStage === "all" ? "btn-compact" : "outline secondary btn-compact"}
            onClick={() => setActiveStage("all")}
          >
            All 6 Stages
          </button>
          {PIPELINE_STAGES.map((st) => (
            <button
              key={st.step}
              type="button"
              className={activeStage === st.step ? "btn-compact" : "outline secondary btn-compact"}
              onClick={() => setActiveStage(st.step)}
            >
              {st.step}. {st.title.split(" (")[0]}
            </button>
          ))}
        </div>
      </article>

      {/* Annotated Vertical SVG Dataflow Diagram (Whiteboard Style) */}
      <article>
        <header className="row-between" style={{ flexWrap: "wrap", gap: "0.5rem" }}>
          <div>
            <h4 style={{ marginBottom: "0.15rem" }}>
              How the Parser Adapts by Project Type &amp; Layer
            </h4>
            <small className="muted">
              Select a layer below to watch its inputs, static ground-truth bypass, LLM synthesis,
              and drift reconciliation flow top-to-bottom.
            </small>
          </div>
          <div className="row-gap" style={{ gap: "0.35rem" }}>
            <span className="pill pill-primary">{activeLayerGuide.baitsTarget}</span>
            <span className="pill pill-ok">{activeLayerGuide.compressionBadge}</span>
          </div>
        </header>

        <div
          role="group"
          aria-label="Project layer parser guide"
          style={{ marginBottom: "0.9rem", flexWrap: "wrap" }}
        >
          {LAYER_PARSERS.map((layer) => (
            <button
              key={layer.id}
              type="button"
              className={
                selectedLayer === layer.id ? "btn-compact" : "outline secondary btn-compact"
              }
              onClick={() => setSelectedLayer(layer.id)}
            >
              {layer.label}
            </button>
          ))}
        </div>

        <div style={{ overflowX: "auto", paddingBottom: "0.25rem" }}>
          <svg
            viewBox="0 0 960 880"
            role="img"
            aria-label={`Parallel fan-out and convergence dataflow diagram for ${activeLayerGuide.label}`}
            style={{ width: "100%", maxWidth: "960px", height: "auto", display: "block", margin: "0 auto" }}
          >
            <defs>
              <marker
                id="flow-arrow-green"
                viewBox="0 0 10 10"
                refX="7"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto-start-reverse"
              >
                <path d="M 0 1 L 8 5 L 0 9 z" fill="#16a34a" />
              </marker>
            </defs>

            {/* Top Incoming Stream */}
            <text x="120" y="28" fill="#15803d" fontSize="13" fontStyle="italic">
              1. Project sources enter and immediately fan out
            </text>
            <text x="120" y="46" fill="#15803d" fontSize="13" fontStyle="italic">
              across 6 parallel deterministic parsers (0 LLM tokens)
            </text>
            <rect
              x="330"
              y="60"
              width="300"
              height="38"
              rx="10"
              fill="var(--pico-card-background-color)"
              stroke="currentColor"
              strokeOpacity="0.6"
              strokeDasharray="6 4"
              strokeWidth="1.5"
            />
            <text
              x="480"
              y="84"
              textAnchor="middle"
              fill="currentColor"
              fontSize="13"
              fontWeight="600"
            >
              Ingest · Normalize · Filter Boilerplate
            </text>

            {/* Fan-Out Bus from Ingest to 6 Parallel Layer Parsers */}
            <line x1="480" y1="98" x2="480" y2="124" stroke="#16a34a" strokeWidth="2" />
            <line x1="125" y1="124" x2="835" y2="124" stroke="#16a34a" strokeWidth="2" />
            <text x="500" y="116" fill="#15803d" fontSize="12" fontStyle="italic">
              parallel fan-out (click any lane to inspect)
            </text>

            {/* Outer Blue Rounded Container for Parallel Stage */}
            <rect
              x="44"
              y="138"
              width="872"
              height="160"
              rx="16"
              fill="none"
              stroke="#3b82f6"
              strokeWidth="2"
              strokeDasharray="8 4"
            />
            <text x="60" y="156" fill="#2563eb" fontSize="11.5" fontWeight="700">
              PARALLEL STATIC PARSING (0 LLM TOKENS · RUNS EVEN OFFLINE)
            </text>

            {/* 6 Parallel Layer Boxes */}
            {LAYER_PARSERS.map((layer, idx) => {
              const cx = 125 + idx * 142;
              const bx = cx - 64;
              const isSelected = layer.id === selectedLayer;
              return (
                <g
                  key={layer.id}
                  style={{ cursor: "pointer" }}
                  onClick={() => setSelectedLayer(layer.id)}
                >
                  <line
                    x1={cx}
                    y1="124"
                    x2={cx}
                    y2="168"
                    stroke={isSelected ? layer.accent : "#16a34a"}
                    strokeWidth={isSelected ? "2.4" : "1.6"}
                    markerEnd="url(#flow-arrow-green)"
                  />
                  <rect
                    x={bx}
                    y="172"
                    width="128"
                    height="92"
                    rx="11"
                    fill="var(--pico-card-background-color)"
                    stroke={layer.accent}
                    strokeWidth={isSelected ? "2.8" : "1.4"}
                    strokeOpacity={isSelected ? "1" : "0.65"}
                  />
                  <text
                    x={cx}
                    y="196"
                    textAnchor="middle"
                    fill={layer.accent}
                    fontSize="12.5"
                    fontWeight="700"
                  >
                    {layer.label}
                  </text>
                  <text
                    x={cx}
                    y="216"
                    textAnchor="middle"
                    fill="currentColor"
                    fontSize="10"
                    opacity="0.82"
                  >
                    {layer.inputChips[0]}
                  </text>
                  <text
                    x={cx}
                    y="233"
                    textAnchor="middle"
                    fill="currentColor"
                    fontSize="10"
                    opacity="0.82"
                  >
                    ↓ {layer.extractedChips[0]}
                  </text>
                  <text
                    x={cx}
                    y="250"
                    textAnchor="middle"
                    fill="currentColor"
                    fontSize="9.5"
                    opacity="0.68"
                  >
                    {layer.extractedChips[1]}
                  </text>
                  {/* Downward wire to Fan-In Bus */}
                  <line
                    x1={cx}
                    y1="264"
                    x2={cx}
                    y2="322"
                    stroke={isSelected ? layer.accent : "#16a34a"}
                    strokeWidth={isSelected ? "2.4" : "1.6"}
                  />
                </g>
              );
            })}

            {/* Fan-In Bus into Merge */}
            <line x1="125" y1="322" x2="835" y2="322" stroke="#16a34a" strokeWidth="2" />
            <line
              x1="480"
              y1="322"
              x2="480"
              y2="352"
              stroke="#16a34a"
              strokeWidth="2"
              markerEnd="url(#flow-arrow-green)"
            />

            {/* Merge Node */}
            <rect
              x="430"
              y="356"
              width="100"
              height="30"
              rx="8"
              fill="var(--pico-card-background-color)"
              stroke="currentColor"
              strokeOpacity="0.65"
              strokeWidth="1.6"
            />
            <text
              x="480"
              y="376"
              textAnchor="middle"
              fill="currentColor"
              fontSize="13"
              fontWeight="700"
            >
              merge
            </text>
            <text x="544" y="368" fill="#15803d" fontSize="12" fontStyle="italic">
              all 6 parallel tracks converge here into one unified
            </text>
            <text x="544" y="384" fill="#15803d" fontSize="12" fontStyle="italic">
              AST Index + FactManifest + DB Schemas + ADR Priors
            </text>

            {/* Outer Blue Synthesis & Verification Container */}
            <rect
              x="96"
              y="404"
              width="796"
              height="346"
              rx="18"
              fill="none"
              stroke="#3b82f6"
              strokeWidth="2"
            />

            {/* Left Residual Bypass (Static Ground Truth -> Reconcile) */}
            <path
              d="M 480 422 L 136 422 L 136 716 L 424 716"
              fill="none"
              stroke="#16a34a"
              strokeWidth="2"
              markerEnd="url(#flow-arrow-green)"
            />
            <text x="150" y="544" fill="#15803d" fontSize="11.5" fontStyle="italic">
              ← static ground-truth bypass
            </text>
            <text x="150" y="560" fill="#15803d" fontSize="11.5" fontStyle="italic">
              (skips LLM so hard facts
            </text>
            <text x="150" y="576" fill="#15803d" fontSize="11.5" fontStyle="italic">
              can never be hallucinated)
            </text>

            {/* Arrow Merge -> Input Guardrails */}
            <line
              x1="480"
              y1="386"
              x2="480"
              y2="438"
              stroke="#16a34a"
              strokeWidth="2"
              markerEnd="url(#flow-arrow-green)"
            />

            {/* Box: Dashed Input Guardrails & Context Packet */}
            <rect
              x="250"
              y="442"
              width="460"
              height="44"
              rx="10"
              fill="var(--pico-card-background-color)"
              stroke="currentColor"
              strokeOpacity="0.55"
              strokeDasharray="6 4"
              strokeWidth="1.5"
            />
            <text
              x="480"
              y="469"
              textAnchor="middle"
              fill="currentColor"
              fontSize="13"
              fontWeight="600"
            >
              Input Guardrails &amp; Bounded Context Packet
            </text>
            <text x="724" y="461" fill="currentColor" fontSize="11" opacity="0.72">
              PII redaction
            </text>
            <text x="724" y="475" fill="currentColor" fontSize="11" opacity="0.72">
              context limit
            </text>

            {/* Arrow -> LLM Synthesis */}
            <line
              x1="480"
              y1="486"
              x2="480"
              y2="520"
              stroke="#16a34a"
              strokeWidth="2"
              markerEnd="url(#flow-arrow-green)"
            />
            <text x="496" y="508" fill="#15803d" fontSize="12" fontStyle="italic">
              only block that spends LLM tokens
            </text>

            {/* Box: Orange Solid LLM Synthesis */}
            <rect
              x="250"
              y="524"
              width="460"
              height="72"
              rx="14"
              fill="var(--pico-card-background-color)"
              stroke="#f97316"
              strokeWidth="2.2"
            />
            <text
              x="480"
              y="551"
              textAnchor="middle"
              fill="#ea580c"
              fontSize="14.5"
              fontWeight="700"
            >
              LLM Synthesis · TOGAF BAITS &amp; Domain Estimation
            </text>
            <text
              x="480"
              y="573"
              textAnchor="middle"
              fill="currentColor"
              fontSize="11.5"
              opacity="0.82"
            >
              Domains → Sub-Domains → Services → Microservices + Semantic Tiers
            </text>

            {/* Arrow -> Output Guardrails */}
            <line
              x1="480"
              y1="596"
              x2="480"
              y2="626"
              stroke="#16a34a"
              strokeWidth="2"
              markerEnd="url(#flow-arrow-green)"
            />

            {/* Box: Dashed Output Guardrails & Schema Validation */}
            <rect
              x="250"
              y="630"
              width="460"
              height="44"
              rx="10"
              fill="var(--pico-card-background-color)"
              stroke="currentColor"
              strokeOpacity="0.55"
              strokeDasharray="6 4"
              strokeWidth="1.5"
            />
            <text
              x="480"
              y="657"
              textAnchor="middle"
              fill="currentColor"
              fontSize="13"
              fontWeight="600"
            >
              Output Guardrails &amp; Schema Validation
            </text>
            <text x="724" y="649" fill="currentColor" fontSize="11" opacity="0.72">
              citations &amp;
            </text>
            <text x="724" y="663" fill="currentColor" fontSize="11" opacity="0.72">
              grounding
            </text>

            {/* Arrow -> Reconcile */}
            <line
              x1="480"
              y1="674"
              x2="480"
              y2="698"
              stroke="#16a34a"
              strokeWidth="2"
              markerEnd="url(#flow-arrow-green)"
            />

            {/* Reconcile Node */}
            <rect
              x="428"
              y="702"
              width="104"
              height="28"
              rx="8"
              fill="var(--pico-card-background-color)"
              stroke="currentColor"
              strokeOpacity="0.65"
              strokeWidth="1.6"
            />
            <text
              x="480"
              y="721"
              textAnchor="middle"
              fill="currentColor"
              fontSize="12.5"
              fontWeight="700"
            >
              reconcile
            </text>
            <text x="546" y="714" fill="#15803d" fontSize="12" fontStyle="italic">
              static ground truth merges back → Confirmed,
            </text>
            <text x="546" y="729" fill="#15803d" fontSize="12" fontStyle="italic">
              Shadow Architecture &amp; Documentation Drift
            </text>

            {/* Final Fan-Out to User Views & Exports */}
            <line x1="480" y1="730" x2="480" y2="778" stroke="#16a34a" strokeWidth="2" />
            <line x1="170" y1="778" x2="790" y2="778" stroke="#16a34a" strokeWidth="2" />
            {[
              { x: 170, label: "2D / 3D Diagrams", sub: "TOGAF BAITS" },
              { x: 376, label: "Domain & Microservice Map", sub: "LLM + Static" },
              { x: 584, label: "ER Schema & CFG", sub: "Code Deep Dive" },
              { x: 790, label: "Specs & Telemetry", sub: "CALM · Structurizr · C4" },
            ].map((out) => (
              <g key={out.label}>
                <line
                  x1={out.x}
                  y1="778"
                  x2={out.x}
                  y2="808"
                  stroke="#16a34a"
                  strokeWidth="1.8"
                  markerEnd="url(#flow-arrow-green)"
                />
                <rect
                  x={out.x - 92}
                  y="812"
                  width="184"
                  height="52"
                  rx="10"
                  fill="var(--pico-card-background-color)"
                  stroke="#10b981"
                  strokeWidth="1.8"
                />
                <text
                  x={out.x}
                  y="835"
                  textAnchor="middle"
                  fill="currentColor"
                  fontSize="12"
                  fontWeight="700"
                >
                  {out.label}
                </text>
                <text
                  x={out.x}
                  y="852"
                  textAnchor="middle"
                  fill="currentColor"
                  fontSize="10.5"
                  opacity="0.72"
                >
                  {out.sub}
                </text>
              </g>
            ))}
          </svg>
        </div>

        {/* Compact Layer-Specific Detail Strip */}
        <div className="grid" style={{ marginTop: "0.75rem" }}>
          <div className="provenance-panel" style={{ marginBottom: 0 }}>
            <small className="muted" style={{ fontWeight: 700, display: "block" }}>
              Inputs ({activeLayerGuide.label})
            </small>
            <small>{activeLayerGuide.inputs}</small>
          </div>
          <div className="provenance-panel" style={{ marginBottom: 0 }}>
            <small className="muted" style={{ fontWeight: 700, display: "block" }}>
              Validations Run
            </small>
            <ul style={{ marginBottom: 0, paddingLeft: "1.1rem", fontSize: "0.8rem" }}>
              {activeLayerGuide.validations.map((v) => (
                <li key={v}>{v}</li>
              ))}
            </ul>
          </div>
          <div className="provenance-panel" style={{ marginBottom: 0 }}>
            <small className="muted" style={{ fontWeight: 700, display: "block" }}>
              Verified Outputs
            </small>
            <small>{activeLayerGuide.llmContext}</small>
          </div>
        </div>
      </article>

      {/* Stage-by-Stage Token Journey Cards */}
      {visibleStages.map((stage) => (
        <article key={stage.step}>
          <header className="row-between" style={{ flexWrap: "wrap", gap: "0.4rem" }}>
            <strong>
              Stage {stage.step} · {stage.title}
            </strong>
            <span className="pill pill-primary">{stage.tokenBudget}</span>
          </header>
          <p>{stage.summary}</p>
          <ul style={{ marginBottom: "0.6rem" }}>
            {stage.whatHappens.map((bullet) => (
              <li key={bullet}>{bullet}</li>
            ))}
          </ul>
          <small className="muted">
            <strong>Output →</strong> {stage.outputArtifact}
          </small>
        </article>
      ))}
    </section>
  );
};
