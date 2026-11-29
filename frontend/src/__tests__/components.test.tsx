import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import mermaid from "mermaid";
import * as THREE from "three";
import { describe, expect, it, vi } from "vitest";
import { ApiKeyHelp } from "../components/ApiKeyHelp";
import { ArchitectureDiagram } from "../components/ArchitectureDiagram";
import { ArchitectureDriftPanel } from "../components/ArchitectureDriftPanel";
import { ArchitectureHierarchyExplorer } from "../components/ArchitectureHierarchyExplorer";
import { ArchitectureLensPanel } from "../components/ArchitectureLensPanel";
import { DomainMappingView } from "../components/DomainMappingView";
import { DEFAULT_DIAGRAM_CONFIG, DiagramConfigPanel } from "../components/DiagramConfigPanel";
import { GenerationProgress } from "../components/GenerationProgress";
import { DEFAULT_GUARDRAILS, GuardrailsPanel } from "../components/GuardrailsPanel";
import { JourneyBuilder } from "../components/JourneyBuilder";
import { LangfuseDashboard } from "../components/LangfuseDashboard";
import type { ApiClient } from "../api/client";
import { MermaidView, parseMermaidFallback } from "../components/MermaidView";
import { Mindwalk3DView } from "../components/Mindwalk3DView";
import { OntologyEvalPanel } from "../components/OntologyEvalPanel";
import { Orbis3DArchitectureView } from "../components/Orbis3DArchitectureView";
import { OutputPreview } from "../components/OutputPreview";
import { PluginConfigForm } from "../components/PluginConfigForm";
import { RecursiveStructureDrawer } from "../components/RecursiveStructureDrawer";
import { ThemeToggle } from "../components/ThemeToggle";
import { TreeSitterNetworkXView } from "../components/TreeSitterNetworkXView";
import { UserPreferencesPanel } from "../components/UserPreferencesPanel";
import type { PluginDescriptor, SynthesisRunRecord, WorkflowNodeSpec } from "../types/api";
import { simplifyArchitectureGraph } from "../utils/diagramSimplify";
import {
  computeMindwalkLayout,
  computeMindwalkStateMap,
} from "../utils/mindwalkLayout";
import { populateMindwalkThreeScene } from "../utils/mindwalkThreeScene";
import { computeOrbis3DLayout, getFocusNeighborIds } from "../utils/orbisLayout";
import { populateOrbisThreeScene } from "../utils/orbisThreeScene";
import { applyTheme, getInitialTheme } from "../utils/theme";

describe("PluginConfigForm & OutputPreview", () => {
  it("renders dynamic JSON Schema controls including sensitive password masking", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const descriptor: PluginDescriptor = {
      name: "github",
      category: "sources",
      display_name: "GitHub",
      description: "GitHub connector",
      version: "1.0.0",
      config_schema: {
        required: ["owner"],
        properties: {
          owner: { type: "string", description: "Org" },
          access_token: { type: "string", description: "PAT" },
          max_files: { type: "integer", default: 25 },
          enabled: { type: "boolean", default: false },
          tags: { type: "array", description: "Tags" },
        },
      },
    };

    render(
      <PluginConfigForm
        descriptor={descriptor}
        value={{ owner: "", access_token: "", max_files: 25, enabled: false, tags: [] }}
        onChange={onChange}
      />
    );

    const tokenInput = screen.getByPlaceholderText("PAT");
    expect(tokenInput).toHaveAttribute("type", "password");

    await user.type(screen.getByPlaceholderText("Org"), "acme");
    await user.click(screen.getByRole("switch"));
    await user.type(screen.getByPlaceholderText("item1, item2"), "a, b");
    await user.type(screen.getByRole("spinbutton"), "5");
    expect(onChange).toHaveBeenCalled();
  });

  it("renders empty-config message when plugin has no schema properties", () => {
    render(
      <PluginConfigForm
        descriptor={{
          name: "c4",
          category: "outputs",
          display_name: "C4 Model",
          description: "C4",
          version: "1.0.0",
          config_schema: {},
        }}
        value={{}}
        onChange={vi.fn()}
      />
    );
    expect(screen.getByText(/No additional configuration required/i)).toBeInTheDocument();
  });

  it("renders valid and invalid OutputPreview with download action", async () => {
    const user = userEvent.setup();
    const createUrl = vi.fn(() => "blob:1");
    const revokeUrl = vi.fn();
    vi.stubGlobal("URL", { createObjectURL: createUrl, revokeObjectURL: revokeUrl });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const run: SynthesisRunRecord = {
      id: "run-1",
      project_id: "prj-1",
      output_target: "calm",
      output_format: "yaml",
      ontology_engine: "nvidia_auto_ontology",
      llm_provider: "mock",
      rendered_output: "name: Demo",
      validation_errors: ["$.nodes: missing"],
      is_valid: false,
      summary: {
        entity_count: 3,
        auto_selected_target: true,
        architecture_lens: {
          id: "security_architect",
          title: "Security Architect",
          tagline: "Trust boundaries and controls",
          diagram_framework: "finos_calm",
          recommended_target: "calm",
          recommended_format: "json",
          focus_areas: ["Trust zones"],
        },
        read_profile: {
          total_artifacts: 2,
          dominant_channel: "hybrid",
          selected_channels: ["code", "document"],
          recommended_output_target: "calm",
          recommendation_reason: "Multi-channel code + docs read.",
          channels: {},
        },
        artifacts: {
          application_summary: {
            project_name: "Demo Platform",
            primary_purpose: "Handles customer orders and payments.",
            executive_summary: "Demo Platform serves Customer through FastAPI services persisted in Orders DB.",
            tech_stack: ["FastAPI", "PostgreSQL"],
            capabilities: ["Exposes 1 API endpoint", "Manages 1 data store"],
            key_workflows: ["Customer uses Demo Platform", "Demo Platform persists in Orders DB"],
            security_and_compliance: ["JWT"],
            lens_id: "security_architect",
            lens_title: "Security Architect",
            lens_insights: ["Security controls mapped (1): JWT."],
            domain_map: {
              pipeline: "two_stage_map_reduce",
              total_files_scanned: 14,
              noise_files_filtered: 4,
              compression_ratio: 0.72,
              anchor_artifacts: ["README.md"],
              service_count: 1,
              services: [
                {
                  service_id: "svc-orders",
                  service_name: "Orders",
                  boundary_path: "services/orders",
                  boundary_signals: ["Dockerfile", "pyproject.toml"],
                  technology: "FastAPI / Python",
                  core_business_problem: "Manages customer checkout orders.",
                  exposed_apis: ["POST /api/v1/orders"],
                  published_events: ["order.created"],
                  consumed_apis: [],
                  subscribed_events: [],
                  owned_data_entities: ["orders_ledger"],
                  depends_on_services: [],
                  anchor_docs: ["README.md"],
                  internal_coupling_ratio: 0.9,
                },
              ],
              dual_lens: {
                tech_lens: {
                  topology_style: "layered_technical",
                  top_level_folders: ["controllers", "services", "repositories"],
                  dominant_patterns: { "Application / Business Logic": 2 },
                  anemic_models: ["InvoiceDTO"],
                  god_objects: [],
                  extracted_classes: 4,
                },
                business_domain_lens: {
                  domains: [
                    {
                      domain_name: "Billing Domain",
                      business_problem: "Manages invoices.",
                      primary_actor: "Finance Operator",
                      core_nouns: ["Invoice"],
                      physical_folders: ["controllers", "services", "repositories"],
                    },
                  ],
                  ubiquitous_nouns: ["Invoice"],
                },
                alignment_matrix: {
                  alignment_score: 0.5,
                  aligned_count: 1,
                  scattered_domains: 1,
                  overloaded_services: 0,
                  leaky_abstraction_count: 1,
                  diagnostics: [
                    {
                      subject: "Billing Domain",
                      diagnosis: "scattered_domain",
                      severity: "warning",
                      physical_folders: ["controllers", "services", "repositories"],
                      business_domains: ["Billing Domain"],
                      evidence: ["src/services/invoice_service.py"],
                      recommendation: "Consolidate Billing Domain into a bounded context.",
                    },
                    {
                      subject: "InvoiceService",
                      diagnosis: "leaky_abstraction",
                      severity: "high",
                      physical_folders: ["services"],
                      business_domains: [],
                      evidence: ["src/services/invoice_service.py"],
                      recommendation: "Remove direct FastAPI import from domain service.",
                    },
                  ],
                  summary_notes: [],
                },
              },
            },
            module_summaries: [
              {
                name: "Demo Platform",
                kind: "system",
                technology: "FastAPI",
                role_summary: "Core order service.",
                source_files: ["app.py"],
              },
            ],
          },
          mermaid_diagram: "flowchart LR\n  a --> b",
          markdown_blueprint: "# Architecture Blueprint: Demo",
          graph_nodes: [
            { id: "act-user", name: "Customer", kind: "actor", technology: "Web" },
            { id: "sys-demo", name: "Demo Platform", kind: "system", technology: "FastAPI", certified: true },
            { id: "data-pg", name: "Orders DB", kind: "data_asset", technology: "PostgreSQL" },
            { id: "ctrl-jwt", name: "JWT", kind: "control", technology: "Auth" },
          ],
          graph_edges: [
            { id: "e1", source_id: "act-user", target_id: "sys-demo", predicate: "uses" },
            { id: "e2", source_id: "sys-demo", target_id: "data-pg", predicate: "persists_in" },
          ],
        },
        storage_publication: {
          provider: "local_storage",
          location: "/data/artifact_store/projects/prj-1/artifacts/run-1",
          uri: "file:///data/artifact_store/projects/prj-1/artifacts/run-1",
          files: ["blueprint.md", "diagram.mmd", "spec-calm.yaml"],
        },
        code_files_read: ["app.py"],
        docs_processed: ["design.md"],
        diagrams_processed: ["flow.svg"],
        conversations_processed: ["Conversational Architecture Transcript"],
        processed_artifacts: [
          {
            title: "app.py",
            artifact_type: "code",
            read_channel: "code",
            read_method: "github_raw",
            plugin_name: "github",
            location: "github://org/repo/app.py",
            char_count: 120,
            source_id: "src-1",
          },
          {
            title: "design.md",
            artifact_type: "document",
            read_channel: "document",
            read_method: "markdown_parser",
            plugin_name: "document",
            location: "inline://design.md",
            char_count: 240,
            source_id: "src-2",
          },
        ],
      },
    };
    const onSaveEdit = vi.fn(async () => {});
    const onPublish = vi.fn(async () => {});
    const onSelectForChat = vi.fn();
    render(
      <OutputPreview
        run={run}
        editable
        storageProvider="local_storage"
        onSaveEdit={onSaveEdit}
        onPublish={onPublish}
        onSelectForChat={onSelectForChat}
      />
    );
    expect(screen.getByText("1 Errors")).toBeInTheDocument();
    expect(screen.getByText("$.nodes: missing")).toBeInTheDocument();
    expect(screen.getByText(/Stored: local_storage/i)).toBeInTheDocument();
    const provenanceHeading = screen.getByText(/Generated From \(How Information Was Read\)/i);
    expect(provenanceHeading).toBeInTheDocument();
    expect(provenanceHeading.closest("details")).not.toHaveAttribute("open");
    expect(screen.getByText("Dominant: hybrid")).toBeInTheDocument();
    expect(screen.getByText("Code Read: 1")).toBeInTheDocument();
    expect(screen.getByText("Docs & Wikis: 1")).toBeInTheDocument();
    expect(screen.getByText("app.py")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Architecture diagram/i })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Edit in Chat" }));
    expect(onSelectForChat).toHaveBeenCalledWith("run-1");
    await user.click(screen.getByRole("button", { name: /Publish \(local_storage\)/i }));
    expect(onPublish).toHaveBeenCalledWith("run-1");

    // Switch live diagram notation (TOGAF, BIAN, FSI) & direction (LR), then test artifact tabs + inline editing
    await user.selectOptions(screen.getByLabelText("Diagram notation view"), "bian");
    await user.selectOptions(screen.getByLabelText("Diagram direction view"), "LR");
    await user.selectOptions(screen.getByLabelText("Diagram notation view"), "togaf");
    await user.selectOptions(screen.getByLabelText("Diagram direction view"), "TB");
    await user.click(screen.getByRole("button", { name: "Download .svg" }));
    await user.click(screen.getByRole("button", { name: "Copy .svg" }));
    await user.click(screen.getByRole("button", { name: "Copy Graph JSON" }));
    await user.click(screen.getByRole("button", { name: "App Summary" }));
    expect(screen.getByText(/What Demo Platform Does/i)).toBeInTheDocument();
    expect(screen.getByText(/Handles customer orders and payments/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Copy Summary" }));
    await user.click(screen.getByRole("button", { name: "3D Layered View" }));
    expect(screen.getByText(/3D Layered Architecture/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "3D Code City" }));
    expect(screen.getByText(/^3D Code City ·/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Architecture Blueprint" }));
    expect(screen.getByText(/# Architecture Blueprint: Demo/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Copy Blueprint" }));
    await user.click(screen.getByRole("button", { name: "Edit Artifact" }));
    await user.type(screen.getByLabelText("Edit artifact content"), "\nEdited");
    await user.click(screen.getByRole("button", { name: "Save Artifact Changes" }));
    expect(onSaveEdit).toHaveBeenCalledWith("run-1", {
      markdown_blueprint: "# Architecture Blueprint: Demo\nEdited",
    });

    await user.click(screen.getByRole("button", { name: "Mermaid View" }));
    expect(screen.getByText(/Mermaid Rendered View/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "View / Edit Code" }));
    expect(screen.getByText(/flowchart LR/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Mermaid Code" }));
    expect(screen.getByText(/flowchart LR/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Edit Artifact" }));
    await user.click(screen.getByRole("button", { name: "Save Artifact Changes" }));
    await user.click(screen.getByRole("button", { name: /CALM Spec \(YAML\)/i }));
    expect(screen.getByText("name: Demo")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Edit Artifact" }));
    await user.click(screen.getByRole("button", { name: "Save Artifact Changes" }));
    expect(onSaveEdit).toHaveBeenCalledTimes(3);
    await user.click(screen.getByRole("button", { name: "Download .md" }));
    await user.click(screen.getByRole("button", { name: "Download .mmd" }));
    await user.click(screen.getByRole("button", { name: /Download \.yaml/i }));
    expect(clickSpy).toHaveBeenCalledTimes(4);

    clickSpy.mockRestore();
    vi.unstubAllGlobals();
  });

  it("supports visual JourneyBuilder palette add, drag-and-drop, reorder, inspector edits, and removal", async () => {
    const user = userEvent.setup();
    let currentNodes: WorkflowNodeSpec[] = [
      { id: "ingest", stage: "ingest", next_node: "render" },
      { id: "render", stage: "render", next_node: null },
    ];
    const handleChange = vi.fn((next: WorkflowNodeSpec[]) => {
      currentNodes = next;
    });

    const { rerender } = render(
      <JourneyBuilder orchestrator="langgraph" nodes={currentNodes} onChange={handleChange} />
    );

    // Add stage via palette button
    await user.click(screen.getByRole("button", { name: "Add LLM Architecture Review" }));
    expect(handleChange).toHaveBeenCalled();
    expect(currentNodes.map((n) => n.stage)).toContain("llm_review");

    rerender(
      <JourneyBuilder orchestrator="langgraph" nodes={currentNodes} onChange={handleChange} />
    );

    // Edit selected step prompt and LangGraph retry edge
    await user.type(screen.getByLabelText("Step Prompt Template"), "Check zero trust");
    await user.selectOptions(screen.getByLabelText("On Validation Error"), "ingest");
    await user.clear(screen.getByLabelText("Step ID"));
    await user.type(screen.getByLabelText("Step ID"), "review");

    // Drag from palette onto canvas and drag node to reorder
    const paletteItem = screen.getByText("Schema Validate").closest("div")!;
    const canvas = screen.getByLabelText("Template Journey Canvas");
    const dt = { setData: vi.fn(), getData: vi.fn(() => "palette:validate") };
    fireEvent.dragStart(paletteItem, { dataTransfer: dt });
    fireEvent.dragOver(canvas);
    fireEvent.drop(canvas, { dataTransfer: dt });
    fireEvent.dragEnd(paletteItem);

    rerender(
      <JourneyBuilder orchestrator="langgraph" nodes={currentNodes} onChange={handleChange} />
    );

    // Move & remove nodes
    await user.click(screen.getByRole("button", { name: "Move ingest right" }));
    rerender(
      <JourneyBuilder orchestrator="langgraph" nodes={currentNodes} onChange={handleChange} />
    );
    await user.click(screen.getByRole("button", { name: "Move ingest left" }));
    await user.click(screen.getByRole("button", { name: "Remove ingest" }));
    expect(currentNodes.some((n) => n.id === "ingest")).toBe(false);
  });

  it("switches between Light and Dark Pico themes and persists selection", async () => {
    const user = userEvent.setup();
    window.localStorage.removeItem("archsynth.theme");
    expect(getInitialTheme()).toBe("light");

    const { unmount } = render(<ThemeToggle />);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");

    await user.click(screen.getByRole("button", { name: "Switch to dark mode" }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(window.localStorage.getItem("archsynth.theme")).toBe("dark");
    expect(getInitialTheme()).toBe("dark");
    unmount();

    // Remounting preserves persisted dark mode and allows switching back to light
    render(<ThemeToggle />);
    await user.click(screen.getByRole("button", { name: "Switch to light mode" }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");

    // Gracefully handles restricted storage errors
    const getSpy = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    const setSpy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("denied");
    });
    expect(getInitialTheme()).toBe("light");
    applyTheme("dark");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    getSpy.mockRestore();
    setSpy.mockRestore();
    window.localStorage.removeItem("archsynth.theme");
    applyTheme("light");
  });

  it("configures LLM guardrails switches, policy, max length, and blocked topics", async () => {
    const user = userEvent.setup();
    let cfg = { ...DEFAULT_GUARDRAILS };
    const onChange = vi.fn((next) => {
      cfg = next;
    });

    const { rerender } = render(<GuardrailsPanel value={cfg} onChange={onChange} />);
    await user.click(screen.getByLabelText("Block Prompt Injection"));
    rerender(<GuardrailsPanel value={cfg} onChange={onChange} />);
    expect(cfg.block_prompt_injection).toBe(false);

    await user.selectOptions(screen.getByLabelText("Response Policy"), "strict_grounded");
    rerender(<GuardrailsPanel value={cfg} onChange={onChange} />);
    expect(cfg.response_format_policy).toBe("strict_grounded");

    await user.type(screen.getByLabelText("Blocked Topics"), "payroll, secrets");
    expect(onChange).toHaveBeenCalled();

    await user.click(screen.getByLabelText("Redact PII & Secrets"));
    await user.click(screen.getByLabelText("Enforce Architecture Scope"));
    await user.click(screen.getByLabelText("Gate 1: Ingestion Scrubbing & RBAC"));
    await user.click(screen.getByLabelText("Gate 3: Context Isolation & Sanitizer"));
    await user.click(screen.getByLabelText("Require Ontology Grounding Citations"));
    await user.clear(screen.getByLabelText("Max Response Length"));
    await user.type(screen.getByLabelText("Max Response Length"), "1200");
    await user.click(screen.getByLabelText("Enable LLM Guardrails"));
    rerender(<GuardrailsPanel value={cfg} onChange={onChange} />);
    expect(cfg.enabled).toBe(false);

    const { rerender: rerenderHelp } = render(<ApiKeyHelp provider="openai" />);
    expect(screen.getByText("OPENAI_API_KEY")).toBeInTheDocument();
    rerenderHelp(<ApiKeyHelp />);
    expect(screen.getByText("ANTHROPIC_API_KEY")).toBeInTheDocument();
  });

  it("animates live generation stages and elapsed timer in GenerationProgress", () => {
    vi.useFakeTimers();
    const { unmount } = render(
      <GenerationProgress mode="synthesis" label="Generating CALM artifacts..." />
    );
    expect(screen.getByText("Generating CALM artifacts...")).toBeInTheDocument();
    expect(screen.getByText("0s")).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(2500);
    });
    expect(screen.getByText("2s")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toBeInTheDocument();
    unmount();

    render(<GenerationProgress mode="ontology" />);
    expect(screen.getByText("Generating architecture artifacts...")).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("configures enterprise and FSI visual diagram frameworks in DiagramConfigPanel", async () => {
    const user = userEvent.setup();
    let cfg = { ...DEFAULT_DIAGRAM_CONFIG };
    const onChange = vi.fn((next) => {
      cfg = next;
    });

    const { rerender } = render(<DiagramConfigPanel value={cfg} onChange={onChange} />);
    await user.selectOptions(screen.getByLabelText("Visual Diagram Framework"), "fsi_payments");
    rerender(<DiagramConfigPanel value={cfg} onChange={onChange} />);
    expect(cfg.framework).toBe("fsi_payments");

    await user.selectOptions(screen.getByLabelText("Diagram Flow Direction"), "LR");
    rerender(<DiagramConfigPanel value={cfg} onChange={onChange} />);
    await user.selectOptions(screen.getByLabelText("3D Visualizer Engine"), "mindwalk");
    rerender(<DiagramConfigPanel value={cfg} onChange={onChange} />);
    await user.selectOptions(screen.getByLabelText("Diagram Detail Level"), "balanced");
    expect(cfg.visualizer_3d).toBe("mindwalk");
    expect(cfg.detail_level).toBe("balanced");
    await user.click(screen.getByLabelText(/Show Trust Boundaries/i));
    await user.click(screen.getByLabelText(/Show Relationship Labels/i));
    await user.click(screen.getByLabelText(/Show Technology Badges/i));
    await user.click(screen.getByLabelText(/Show Security & Governance Controls/i));
    expect(onChange).toHaveBeenCalled();
  });

  it("renders Orbis 3D layered architecture with Three.js scene, layer filters, cycle detection, and focus mode", async () => {
    const user = userEvent.setup();
    const nodes = [
      { id: "act-1", name: "Customer", kind: "actor", technology: "Web", description: "End user" },
      { id: "if-1", name: "Payments API", kind: "interface", technology: "REST" },
      { id: "sys-1", name: "Payment Hub", kind: "system", technology: "Java" },
      { id: "data-1", name: "Ledger DB", kind: "data_asset", technology: "Postgres" },
      { id: "ctrl-1", name: "PCI-DSS", kind: "control", technology: "Compliance" },
    ];
    const edges = [
      { id: "e1", source_id: "act-1", target_id: "if-1", predicate: "uses" },
      { id: "e2", source_id: "if-1", target_id: "sys-1", predicate: "uses" },
      { id: "e3", source_id: "sys-1", target_id: "data-1", predicate: "persists_in" },
      { id: "e4", source_id: "data-1", target_id: "sys-1", predicate: "reads_from" },
      { id: "e5", source_id: "sys-1", target_id: "ctrl-1", predicate: "governed_by" },
    ];

    // Verify Three.js scene construction directly
    const layout = computeOrbis3DLayout(nodes, edges, "bian");
    expect(layout.layers.length).toBeGreaterThanOrEqual(3);
    expect(layout.health.cycleCount).toBeGreaterThanOrEqual(1);
    const focusSet = getFocusNeighborIds("sys-1", layout.edges);
    expect(focusSet.has("data-1")).toBe(true);

    const threeScene = new THREE.Scene();
    const built = populateOrbisThreeScene(threeScene, layout, "sys-1", focusSet);
    expect(built.clickableMeshes).toHaveLength(5);
    expect(built.flowParticles.length).toBeGreaterThanOrEqual(3);

    // Render interactive Orbis 3D component (isometric fallback in jsdom)
    render(<Orbis3DArchitectureView title="Core Payments" nodes={nodes} edges={edges} />);
    expect(screen.getByText(/3D Layered Architecture/i)).toBeInTheDocument();
    expect(screen.getByText(/Cycles: 1/)).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Orbis 3D detail level"), "detailed");
    await user.selectOptions(screen.getByLabelText("Orbis 3D framework"), "togaf");
    await user.selectOptions(screen.getByLabelText("Orbis focus node"), "sys-1");
    expect(screen.getByRole("button", { name: "Clear Focus" })).toBeInTheDocument();
    // Explore by zooming, expanding fullscreen, and hopping to a downstream neighbor
    await user.click(screen.getByRole("button", { name: "Zoom in 3D" }));
    await user.click(screen.getByRole("button", { name: "Zoom out 3D" }));
    await user.click(screen.getByRole("button", { name: "Expand 3D" }));
    await user.click(screen.getByRole("button", { name: "Exit Fullscreen" }));
    await user.click(screen.getByRole("button", { name: /persists in → Ledger DB/i }));
    await user.click(screen.getByRole("button", { name: /← Payment Hub/i }));
    await user.click(screen.getByRole("button", { name: "Clear Focus" }));
    await user.click(screen.getByRole("button", { name: "Orbit: Off" }));
    await user.click(screen.getByRole("button", { name: "Business Architecture" }));
    await user.click(screen.getByRole("button", { name: "Reset 3D" }));

    const viewport = screen.getByRole("img", { name: /Orbis 3D layered architecture view/i }).parentElement!;
    fireEvent.mouseDown(viewport, { clientX: 100, clientY: 100 });
    fireEvent.mouseMove(viewport, { clientX: 140, clientY: 120 });
    fireEvent.mouseUp(viewport);
    fireEvent.mouseDown(viewport, { clientX: 100, clientY: 100, shiftKey: true });
    fireEvent.mouseMove(viewport, { clientX: 130, clientY: 110, shiftKey: true });
    fireEvent.mouseUp(viewport);
    fireEvent.keyDown(viewport, { key: "+" });
    fireEvent.keyDown(viewport, { key: "-" });
    fireEvent.keyDown(viewport, { key: "r" });
    fireEvent.contextMenu(viewport);
    fireEvent.mouseLeave(viewport);
    fireEvent.wheel(viewport, { deltaY: -100 });
    const nodeLabel = screen.getByText("Payment Hub");
    fireEvent.click(nodeLabel.parentElement!);
    expect(screen.getByRole("button", { name: "Clear Focus" })).toBeInTheDocument();
  });

  it("renders Mindwalk 3D City & Radial Tree with Light Replay timeline, Three.js scene, and deep exploration", async () => {
    const user = userEvent.setup();
    const nodes = [
      {
        id: "sys-1",
        name: "Checkout Service",
        kind: "system",
        technology: "Python",
        description: "Orchestrates checkout",
        certified: true,
        provenance: ["services/checkout.py"],
      },
      {
        id: "api-1",
        name: "Checkout API",
        kind: "interface",
        technology: "FastAPI",
        provenance: ["api/routes.py"],
      },
      {
        id: "db-1",
        name: "Orders DB",
        kind: "data_asset",
        technology: "PostgreSQL",
        provenance: ["db/schema.sql"],
      },
    ];
    const edges = [
      { id: "e1", source_id: "api-1", target_id: "sys-1", predicate: "calls" },
      { id: "e2", source_id: "sys-1", target_id: "db-1", predicate: "persists_in" },
    ];
    const artifacts = [
      {
        title: "services/checkout.py",
        artifact_type: "code",
        read_channel: "code",
        read_method: "github_zipball",
        plugin_name: "github",
        location: "github://org/repo/services/checkout.py",
        char_count: 1400,
        source_id: "src-1",
      },
    ];

    // Verify deterministic City & Radial Tree layouts and Three.js night-map scene
    const cityLayout = computeMindwalkLayout(nodes, edges, artifacts, "city");
    const cityLayoutRepeat = computeMindwalkLayout(nodes, edges, artifacts, "city");
    expect(cityLayout.buildings.map((b) => [b.x, b.z])).toEqual(
      cityLayoutRepeat.buildings.map((b) => [b.x, b.z])
    );
    expect(cityLayout.timeline.length).toBeGreaterThanOrEqual(5);

    const stateMap = computeMindwalkStateMap(
      cityLayout.buildings,
      cityLayout.timeline,
      cityLayout.timeline.length
    );
    expect(stateMap.get("sys-1")).toBe("modified");
    expect(stateMap.get("api-1")).toBe("read");

    const cityScene = new THREE.Scene();
    const builtCity = populateMindwalkThreeScene(
      cityScene,
      cityLayout,
      stateMap,
      "sys-1",
      "sys-1"
    );
    expect(builtCity.clickableMeshes).toHaveLength(3);
    expect(builtCity.beaconMesh).not.toBeNull();

    const treeLayout = computeMindwalkLayout(nodes, edges, artifacts, "tree");
    const treeScene = new THREE.Scene();
    const builtTree = populateMindwalkThreeScene(treeScene, treeLayout, stateMap, null, null);
    expect(builtTree.clickableMeshes).toHaveLength(3);

    // Render interactive Mindwalk 3D component (isometric fallback in jsdom)
    render(
      <Mindwalk3DView
        title="Checkout Platform"
        nodes={nodes}
        edges={edges}
        processedArtifacts={artifacts}
      />
    );
    expect(screen.getByText(/^3D Code City ·/)).toBeInTheDocument();

    // Switch City -> Radial Tree -> City & detail level
    await user.selectOptions(screen.getByLabelText("Mindwalk detail level"), "detailed");
    await user.click(screen.getByRole("button", { name: "Radial Tree" }));
    await user.click(screen.getByRole("button", { name: "3D City" }));

    // Scrub timeline & play/pause light replay
    const scrubber = screen.getByLabelText("Mindwalk replay timeline scrubber");
    fireEvent.change(scrubber, { target: { value: "0" } });
    expect(screen.getByText(/Map unlit/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Play Light Replay" }));
    expect(screen.getByRole("button", { name: "Pause Replay" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Pause Replay" }));

    // Focus, zoom, fullscreen, orbit, neighbor hop, reset, viewport gestures
    await user.selectOptions(screen.getByLabelText("Mindwalk focus building"), "sys-1");
    expect(screen.getByRole("button", { name: "Clear Focus" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Mindwalk zoom in" }));
    await user.click(screen.getByRole("button", { name: "Mindwalk zoom out" }));
    await user.click(screen.getByRole("button", { name: "Expand 3D" }));
    await user.click(screen.getByRole("button", { name: "Exit Fullscreen" }));
    await user.click(screen.getByRole("button", { name: "Orbit: Off" }));
    await user.click(screen.getByRole("button", { name: /Orders DB →/i }));
    await user.click(screen.getByRole("button", { name: /← Checkout Service/i }));
    await user.click(screen.getByRole("button", { name: "Clear Focus" }));
    await user.click(screen.getByRole("button", { name: "Reset 3D" }));

    const viewport = screen.getByRole("img", { name: /Mindwalk 3D codebase map view/i }).parentElement!;
    fireEvent.mouseDown(viewport, { clientX: 80, clientY: 80 });
    fireEvent.mouseMove(viewport, { clientX: 110, clientY: 95 });
    fireEvent.mouseUp(viewport);
    fireEvent.mouseDown(viewport, { clientX: 80, clientY: 80, shiftKey: true });
    fireEvent.mouseMove(viewport, { clientX: 100, clientY: 90, shiftKey: true });
    fireEvent.mouseUp(viewport);
    fireEvent.keyDown(viewport, { key: "+" });
    fireEvent.keyDown(viewport, { key: "-" });
    fireEvent.keyDown(viewport, { key: "r" });
    fireEvent.contextMenu(viewport);
    fireEvent.mouseLeave(viewport);
    fireEvent.wheel(viewport, { deltaY: -120 });
    fireEvent.click(screen.getByText("Checkout Service").parentElement!);
    expect(screen.getByRole("button", { name: "Clear Focus" })).toBeInTheDocument();

    // Empty state
    render(<Mindwalk3DView title="Empty" nodes={[]} edges={[]} />);
    expect(screen.getByText(/No architecture entities yet/i)).toBeInTheDocument();
  });

  it("renders ArchitectureLensPanel with all architect personas and forwards batch generation options", async () => {
    const user = userEvent.setup();
    const onSelectLens = vi.fn();
    const onToggleShowAllRuns = vi.fn();
    const onToggleChannel = vi.fn();
    const onGenerateAll = vi.fn(async () => {});

    const onChangeCodeAnalyzer = vi.fn();
    const onClassifyLenses = vi.fn(async () => {});
    const sampleClassifications = {
      category: "TOGAF BAITS",
      categories: ["Business", "Application", "Information", "Technology", "Security"],
      classified_by: "llm:openai",
      applicable_count: 2,
      total_lenses: 14,
      lenses: [
        {
          lens_id: "solution_architect" as const,
          category: "Application",
          title: "Solution Architecture",
          applicable: true,
          priority: "primary" as const,
          rationale: "Core multi-service app",
          source: "llm:openai",
        },
        {
          lens_id: "frontend_architect" as const,
          category: "Application",
          title: "Front End",
          applicable: true,
          priority: "secondary" as const,
          rationale: "React SPA discovered",
          source: "llm:openai",
        },
        {
          lens_id: "information_architect" as const,
          category: "Information",
          title: "Information Architecture",
          applicable: false,
          priority: "not_applicable" as const,
          rationale: "No glossary terms yet",
          source: "llm:openai",
        },
      ],
    };
    const { rerender } = render(
      <ArchitectureLensPanel
        selectedLens="solution_architect"
        onSelectLens={onSelectLens}
        generatedLenses={new Set(["solution_architect", "data_architect"])}
        showAllRuns={false}
        onToggleShowAllRuns={onToggleShowAllRuns}
        totalRunCount={14}
        selectedChannels={["code", "document", "diagram", "conversation"]}
        onToggleChannel={onToggleChannel}
        codeAnalyzer="static_ast"
        onChangeCodeAnalyzer={onChangeCodeAnalyzer}
        configuredTarget="calm"
        configuredFormat="json"
        isSynthesizing={false}
        lensClassifications={sampleClassifications}
        onClassifyLenses={onClassifyLenses}
        onGenerateAll={onGenerateAll}
      />
    );

    expect(screen.getByText(/Application · Solution Architecture/i)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Solution Architecture/i })).toBeChecked();
    expect(screen.getByRole("radio", { name: /Enterprise Architecture/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Database Architecture/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Security Architecture/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Data Architecture/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Information Architecture/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Infrastructure Architecture/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Cloud Architecture/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Front End/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Back End/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Event-Driven & Messaging/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /API & Integration/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /AI & ML \/ Agents/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /DevOps & Observability/i })).toBeInTheDocument();

    // Filter by BAITS domain, Applicable toggle, and trigger Auto-Classify with LLM
    await user.click(screen.getByRole("button", { name: "I · Information" }));
    expect(screen.queryByRole("radio", { name: /Front End/i })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "All BAITS" }));
    await user.click(screen.getByRole("button", { name: /Applicable \(2\)/i }));
    expect(screen.queryByRole("radio", { name: /Information Architecture/i })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /All \(14\)/i }));
    expect(screen.getByRole("radio", { name: /Information Architecture/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Auto-Classify with LLM/i }));
    expect(onClassifyLenses).toHaveBeenCalledTimes(1);

    // Expand Options to exercise analyzer, All Generated toggle, and Read Channels
    await user.click(screen.getByText(/Options · 2\/14 Ready/i));
    await user.selectOptions(screen.getByLabelText("Source Code Analyzer"), "treesitter_networkx");
    expect(onChangeCodeAnalyzer).toHaveBeenCalledWith("treesitter_networkx");
    await user.click(screen.getByRole("button", { name: /All Generated \(14\)/i }));
    expect(onToggleShowAllRuns).toHaveBeenCalledWith(true);

    rerender(
      <ArchitectureLensPanel
        selectedLens="data_architect"
        onSelectLens={onSelectLens}
        generatedLenses={new Set(["solution_architect", "data_architect"])}
        showAllRuns={true}
        onToggleShowAllRuns={onToggleShowAllRuns}
        totalRunCount={14}
        selectedChannels={["code", "document"]}
        onToggleChannel={onToggleChannel}
        configuredTarget="calm"
        configuredFormat="json"
        isSynthesizing={false}
        onGenerateAll={onGenerateAll}
      />
    );

    await user.click(screen.getByRole("radio", { name: /Security Architecture/i }));
    expect(onSelectLens).toHaveBeenCalledWith("security_architect");
    expect(onToggleShowAllRuns).toHaveBeenCalledWith(false);

    await user.click(screen.getByRole("button", { name: "Generate All" }));
    expect(onGenerateAll).toHaveBeenCalledWith(undefined, undefined, false, false);
    await user.click(screen.getByRole("button", { name: "Active Lens" }));
    expect(onToggleShowAllRuns).toHaveBeenCalledWith(false);
    await user.click(screen.getByLabelText("Diagrams"));
    expect(onToggleChannel).toHaveBeenCalledWith("diagram");
  });

  it("simplifies large complex graphs with grouped cards, edge deduplication, and click-to-focus", async () => {
    const user = userEvent.setup();
    const bigNodes = [
      { id: "sys-1", name: "Core Platform", kind: "system", technology: "Python", certified: true },
      { id: "act-1", name: "Customer", kind: "actor", technology: "Web" },
      { id: "db-1", name: "Primary DB", kind: "data_asset", technology: "Postgres" },
      ...Array.from({ length: 14 }, (_, i) => ({
        id: `comp-${i + 1}`,
        name: `Worker Module ${i + 1}`,
        kind: "component",
        technology: "Python",
      })),
    ];
    const bigEdges = [
      { id: "e-use-1", source_id: "act-1", target_id: "sys-1", predicate: "uses" },
      { id: "e-use-2", source_id: "act-1", target_id: "sys-1", predicate: "uses" },
      { id: "e-db-1", source_id: "sys-1", target_id: "db-1", predicate: "persists_in" },
      ...Array.from({ length: 14 }, (_, i) => ({
        id: `e-part-${i + 1}`,
        source_id: `comp-${i + 1}`,
        target_id: "sys-1",
        predicate: "part_of",
      })),
    ];

    const simple = simplifyArchitectureGraph(bigNodes, bigEdges, "simple");
    expect(simple.groupedNodeCount).toBeGreaterThan(0);
    expect(simple.nodes.some((n) => n.isGroup)).toBe(true);
    expect(simple.edges.every((e) => !e.predicate.startsWith("part_of"))).toBe(true);
    expect(simple.edges.some((e) => e.predicate.includes("×2"))).toBe(true);

    const detailed = simplifyArchitectureGraph(bigNodes, bigEdges, "detailed");
    expect(detailed.nodes).toHaveLength(17);
    expect(detailed.groupedNodeCount).toBe(0);

    render(<ArchitectureDiagram title="Large App" nodes={bigNodes} edges={bigEdges} />);
    expect(screen.getByText(/Simplified:/i)).toBeInTheDocument();

    // Click normal card to isolate connections, then clear focus
    fireEvent.click(screen.getAllByText("Core Platform")[0].parentElement!);
    expect(screen.getByText(/Focused: Core Platform/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear Focus" }));

    // Click grouped +N card to expand detail level, and switch directly to Detailed/Simple
    const groupCard = screen.getAllByText(/\+\d+ Components/i)[0];
    fireEvent.click(groupCard.parentElement!);
    await user.click(screen.getByRole("button", { name: "Detailed" }));
    expect(screen.getByText(/17 elements/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Simple" }));
  });

  it("renders Mermaid diagrams in MermaidView with SVG zoom, fullscreen, download, and fallback", async () => {
    const user = userEvent.setup();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    vi.stubGlobal("URL", {
      createObjectURL: vi.fn(() => "blob:mermaid"),
      revokeObjectURL: vi.fn(),
    });

    const sampleCode = [
      "flowchart TD",
      '  subgraph app["Core Zone"]',
      '    api["Payments API"]',
      '    db[("Ledger DB")]',
      "  end",
      "  api -->|persists in| db",
    ].join("\n");

    const parsed = parseMermaidFallback(sampleCode);
    expect(parsed.nodes).toHaveLength(2);
    expect(parsed.edges).toHaveLength(1);

    // 1. Test live Mermaid SVG render path
    const renderSpy = vi
      .spyOn(mermaid, "render")
      .mockResolvedValueOnce({
        svg: '<svg xmlns="http://www.w3.org/2000/svg"><text>Live Mermaid SVG</text></svg>',
        diagramType: "flowchart-v2",
      });
    const onSwitchToCode = vi.fn();

    const { rerender } = render(
      <MermaidView
        title="Payments"
        code={sampleCode}
        onSwitchToCode={onSwitchToCode}
      />
    );
    await waitFor(() =>
      expect(screen.getByRole("img", { name: /Rendered Mermaid diagram for Payments/i })).toBeInTheDocument()
    );
    await user.click(screen.getByRole("button", { name: "Mermaid zoom in" }));
    await user.click(screen.getByRole("button", { name: "Mermaid zoom out" }));
    await user.click(screen.getByRole("button", { name: "Reset" }));
    await user.click(screen.getByRole("button", { name: "Expand" }));
    await user.click(screen.getByRole("button", { name: "Exit Fullscreen" }));
    await user.click(screen.getByRole("button", { name: "Download .svg" }));
    await user.click(screen.getByRole("button", { name: "Copy Mermaid" }));
    await user.click(screen.getByRole("button", { name: "Copy .svg" }));
    await user.click(screen.getByRole("button", { name: "View / Edit Code" }));
    expect(onSwitchToCode).toHaveBeenCalledTimes(1);

    // 2. Test graceful fallback SVG path when mermaid.render rejects
    renderSpy.mockRejectedValueOnce(new Error("getBBox unsupported"));
    rerender(<MermaidView title="Payments" code={`${sampleCode}\n  db --> api`} />);
    await waitFor(() =>
      expect(screen.getByText(/lightweight SVG preview/i)).toBeInTheDocument()
    );
    await user.click(screen.getByRole("button", { name: "Download .svg" }));

    // 3. Test empty code state
    rerender(<MermaidView title="Empty" code="   " />);
    expect(screen.getByText(/No Mermaid diagram source available/i)).toBeInTheDocument();

    renderSpy.mockRestore();
    clickSpy.mockRestore();
    vi.unstubAllGlobals();
  });

  it("renders LangfuseDashboard empty and populated telemetry states plus DiagramConfigPanel defaults", async () => {
    const user = userEvent.setup();
    const getObservabilityDashboard = vi
      .fn()
      .mockResolvedValueOnce({
        telemetry_provider: "langfuse",
        langfuse_configured: false,
        langfuse_host: "",
        total_traces: 0,
        total_generations: 0,
        total_tokens: 0,
        avg_latency_ms: 0,
        error_rate: 0,
        avg_scores: {},
        recent_traces: [],
      })
      .mockResolvedValueOnce({
        telemetry_provider: "langfuse",
        langfuse_configured: true,
        langfuse_host: "https://cloud.langfuse.com",
        total_traces: 2,
        total_generations: 3,
        total_tokens: 1200,
        avg_latency_ms: 210,
        error_rate: 0.1,
        avg_scores: { groundedness: 0.96 },
        recent_traces: [
          {
            id: "tr-1",
            name: "synthesize",
            orchestrator: "",
            llm_provider: "",
            llm_model: "",
            template_id: "",
            total_tokens: 800,
            latency_ms: 190,
            langfuse_synced: true,
            spans: [{ id: "sp-1", name: "plan", span_type: "generation", latency_ms: 90, prompt_tokens: 500, completion_tokens: 300 }],
            scores: [],
          },
          {
            id: "tr-2",
            name: "chat",
            orchestrator: "langgraph",
            llm_provider: "openai",
            llm_model: "gpt-4o",
            template_id: "c4-default",
            total_tokens: 400,
            latency_ms: 230,
            langfuse_synced: false,
            spans: [],
            scores: [],
          },
        ],
      });

    const apiMock = { getObservabilityDashboard } as unknown as ApiClient;
    render(<LangfuseDashboard api={apiMock} projectId="proj-1" />);
    await waitFor(() => expect(screen.getByText(/No traces captured yet/i)).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: "Refresh Telemetry" }));
    await waitFor(() => expect(screen.getByText(/Open Telemetry UI/i)).toBeInTheDocument());
    expect(screen.getByText(/groundedness: 0.96/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "chat" }));
    expect(screen.getByText(/Trace Detail: chat/i)).toBeInTheDocument();

    const onCfg = vi.fn();
    const { rerender: rerenderCfg } = render(<DiagramConfigPanel onChange={onCfg} />);
    rerenderCfg(
      <DiagramConfigPanel
        value={{
          ...DEFAULT_DIAGRAM_CONFIG,
          framework: "unknown" as unknown as "c4",
          visualizer_3d: undefined,
          detail_level: undefined,
        }}
        onChange={onCfg}
      />
    );
    await user.selectOptions(screen.getByLabelText("Diagram Detail Level"), "detailed");
    expect(onCfg).toHaveBeenCalled();

    render(<GuardrailsPanel onChange={vi.fn()} />);

    const updatePreferences = vi
      .fn()
      .mockRejectedValueOnce(new Error("Save failed"))
      .mockRejectedValueOnce("non-error");
    render(
      <UserPreferencesPanel
        api={{ updatePreferences } as unknown as ApiClient}
        user={{
          id: "u-2",
          email: "arch@example.com",
          full_name: "Maya Architect",
          role: "architect",
          is_active: true,
        }}
        onUpdated={vi.fn()}
      />
    );
    await user.click(screen.getByRole("button", { name: "Save Preferences" }));
    await waitFor(() => expect(screen.getByText("Save failed")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Save Preferences" }));
    await waitFor(() => expect(screen.getByText("Failed to save preferences")).toBeInTheDocument());
  });

  it("renders TreeSitterNetworkXView with precomputed codeGraph and ontology fallback", async () => {
    const user = userEvent.setup();
    const { rerender } = render(
      <TreeSitterNetworkXView
        title="Shop"
        nodes={[]}
        edges={[]}
        codeGraph={{
          parser_backend: "tree_sitter",
          graph_backend: "networkx",
          community_count: 2,
          cycles: [["src/api.py", "src/svc.py"]],
          top_central_nodes: [
            { node: "src/api.py", centrality: 0.9, community: 0 },
            { node: "src/svc.py", centrality: 0.7, community: 1 },
          ],
          graph: {
            directed: true,
            nodes: [
              { id: "src/api.py", language: "python", classes: ["Router"], functions: ["handle"] },
              { id: "src/svc.py", language: "python", classes: ["OrderSvc"], functions: ["create"] },
              { id: "web/App.tsx", language: "tsx", classes: ["AppProps"], functions: ["App"] },
            ],
            links: [
              { source: "src/api.py", target: "src/svc.py", relation: "imports" },
              { source: "src/svc.py", target: "src/api.py", relation: "imports" },
            ],
          },
        }}
      />
    );

    expect(screen.getByText(/Tree-sitter \+ NetworkX Code Graph/i)).toBeInTheDocument();
    expect(screen.getByText(/1 Cycles/i)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Filter Code Graph Language"), "python");
    await user.type(screen.getByLabelText("Search Code Graph Modules"), "api");
    expect(screen.getByText(/Module Inspector: src\/api\.py/i)).toBeInTheDocument();

    // Also test ontology projection fallback (no precomputed codeGraph)
    rerender(
      <TreeSitterNetworkXView
        title="Fallback"
        nodes={[
          {
            id: "c1",
            name: "api/orders.py",
            kind: "component",
            description: "",
            technology: "Python",
            provenance: [],
            certified: true,
            confidence: 0.9,
          },
          {
            id: "c2",
            name: "db/ledger.py",
            kind: "data_asset",
            description: "",
            technology: "PostgreSQL",
            provenance: [],
            certified: true,
            confidence: 0.9,
          },
        ]}
        edges={[
          {
            id: "r1",
            source_id: "c1",
            target_id: "c2",
            predicate: "depends_on",
            protocol: "SQL",
          },
        ]}
      />
    );
    await user.clear(screen.getByLabelText("Search Code Graph Modules"));
    await user.selectOptions(screen.getByLabelText("Filter Code Graph Language"), "all");
    expect(screen.getByText(/ontology_projection/i)).toBeInTheDocument();
  });

  it("recursively navigates System -> Module -> API Endpoint with OpenAPI 3.1 spec & symbols", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const nodes = [
      { id: "sys-1", name: "Orders System", kind: "system", technology: "FastAPI" },
      {
        id: "comp-1",
        name: "orders_api.py",
        kind: "component",
        parent_id: "sys-1",
        technology: "Python",
        metadata: {
          symbols: {
            classes: [
              {
                name: "OrderService",
                description: "Core order service",
                methods: [{ name: "create", signature: "def create(self, id: str) -> dict" }],
              },
            ],
            functions: [{ name: "health", signature: "def health() -> bool", description: "Probe" }],
          },
        },
      },
      {
        id: "iface-1",
        name: "POST /api/v1/orders/{order_id}",
        kind: "interface",
        parent_id: "comp-1",
        technology: "HTTP/REST",
        description: "Create a new order",
        metadata: {
          openapi_operation: {
            method: "POST",
            path: "/api/v1/orders/{order_id}",
            operation_id: "create_order",
            signature: "async def create_order(order_id: str, payload: OrderReq) -> OrderRes",
            description: "Create a new order",
            parameters: [
              { name: "order_id", type: "str", in: "path", required: true },
              { name: "payload", type: "OrderReq", in: "body", required: true },
            ],
            response_model: "OrderRes",
            status_code: "201",
            tags: ["orders"],
          },
        },
      },
    ];
    const edges = [
      { id: "e1", source_id: "comp-1", target_id: "iface-1", predicate: "exposes" },
      { id: "e2", source_id: "comp-1", target_id: "sys-1", predicate: "part_of" },
    ];

    const { rerender } = render(
      <RecursiveStructureDrawer
        nodes={nodes}
        edges={edges}
        selectedNodeId="comp-1"
        onSelectNode={onSelect}
      />
    );

    expect(screen.getByText(/Exposed API Endpoints \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/class OrderService/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /POST \/api\/v1\/orders\/\{order_id\}/i }));
    expect(onSelect).toHaveBeenCalledWith("iface-1");

    rerender(
      <RecursiveStructureDrawer
        nodes={nodes}
        edges={edges}
        selectedNodeId="iface-1"
        onSelectNode={onSelect}
      />
    );
    expect(screen.getByText(/async def create_order/i)).toBeInTheDocument();
    expect(screen.getByText("OrderRes")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "OpenAPI 3.1 Spec" }));
    expect(screen.getByText(/"openapi": "3.1.0"/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Orders System" }));
    expect(onSelect).toHaveBeenCalledWith("sys-1");

    // Drill down from System -> Nested Structures + fallback interface without openapi_operation metadata
    rerender(
      <RecursiveStructureDrawer
        nodes={[
          ...nodes,
          { id: "iface-raw", name: "GET /health", kind: "interface", parent_id: "sys-1" },
        ]}
        edges={edges}
        selectedNodeId="sys-1"
        onSelectNode={onSelect}
      />
    );
    await user.click(screen.getByRole("button", { name: /orders_api\.py \(component\)/i }));
    expect(onSelect).toHaveBeenCalledWith("comp-1");

    rerender(
      <RecursiveStructureDrawer
        nodes={[
          ...nodes,
          { id: "iface-raw", name: "GET /health", kind: "interface", parent_id: "sys-1" },
        ]}
        edges={edges}
        selectedNodeId="iface-raw"
        onSelectNode={onSelect}
      />
    );
    expect(screen.getByText("HTTP 200")).toBeInTheDocument();

    rerender(
      <RecursiveStructureDrawer
        nodes={nodes}
        edges={edges}
        selectedNodeId={null}
        onSelectNode={onSelect}
      />
    );
    expect(screen.queryByLabelText("Recursive Structure and OpenAPI Explorer")).toBeNull();
  });

  it("expands +N grouped interface cards in ArchitectureDiagram to inspect endpoints and show inline", async () => {
    const user = userEvent.setup();
    const nodes = [
      { id: "sys-1", name: "Core System", kind: "system", technology: "FastAPI" },
      ...Array.from({ length: 5 }, (_, i) => ({
        id: `if-${i + 1}`,
        name: `GET /api/v1/items/${i + 1}`,
        kind: "interface",
        parent_id: "sys-1",
        technology: "HTTP/REST",
        description: `Fetch item ${i + 1}`,
      })),
      ...Array.from({ length: 6 }, (_, i) => ({
        id: `c-${i + 1}`,
        name: `svc_${i + 1}.py`,
        kind: "component",
        parent_id: "sys-1",
        technology: "Python",
      })),
    ];

    render(
      <ArchitectureDiagram
        title="Items API"
        nodes={nodes}
        edges={[{ id: "e1", source_id: "sys-1", target_id: "if-1", predicate: "exposes" }]}
      />
    );

    const groupedCard = screen.getByText("+2 Interfaces");
    await user.click(groupedCard);
    expect(screen.queryByText("+2 Interfaces")).toBeNull();
    expect(screen.getByLabelText("Recursive Structure and OpenAPI Explorer")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Collapse interfaces/i }));
    expect(screen.getByText("+2 Interfaces")).toBeInTheDocument();

    // Also verify Orbis 3D and Mindwalk 3D expand grouped +2 Interfaces on click/focus and collapse back
    const { unmount: unmountOrbis } = render(
      <Orbis3DArchitectureView
        title="Items API"
        nodes={nodes}
        edges={[{ id: "e1", source_id: "sys-1", target_id: "if-1", predicate: "exposes" }]}
      />
    );
    await user.selectOptions(screen.getByLabelText("Orbis focus node"), "grp-interface");
    expect(screen.getByRole("button", { name: /Collapse interfaces/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Collapse interfaces/i }));
    expect(screen.queryByRole("button", { name: /Collapse interfaces/i })).toBeNull();
    unmountOrbis();

    const { unmount: unmountMindwalk } = render(
      <Mindwalk3DView
        title="Items API"
        nodes={nodes}
        edges={[{ id: "e1", source_id: "sys-1", target_id: "if-1", predicate: "exposes" }]}
      />
    );
    await user.selectOptions(screen.getByLabelText("Mindwalk focus building"), "grp-interface");
    expect(screen.getByRole("button", { name: /Collapse interfaces/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Collapse interfaces/i }));
    expect(screen.queryByRole("button", { name: /Collapse interfaces/i })).toBeNull();
    unmountMindwalk();
  });

  it("navigates Microsoft Teams-style ArchitectureHierarchyExplorer tree, focus stage, and search", async () => {
    const user = userEvent.setup();
    const nodes = [
      { id: "sys-1", name: "Book Club", kind: "system", technology: "FastAPI", description: "Main app" },
      { id: "comp-1", name: "books_api.py", kind: "component", parent_id: "sys-1", technology: "Python" },
      { id: "db-1", name: "PostgreSQL", kind: "data_asset", parent_id: "sys-1", technology: "SQL" },
      {
        id: "if-1",
        name: "GET /api/v1/books",
        kind: "interface",
        parent_id: "comp-1",
        technology: "HTTP/REST",
        description: "List all books",
      },
    ];
    const edges = [
      { id: "e1", source_id: "comp-1", target_id: "if-1", predicate: "exposes" },
      { id: "e2", source_id: "comp-1", target_id: "db-1", predicate: "uses" },
    ];

    const { rerender } = render(
      <ArchitectureHierarchyExplorer title="Book Club" nodes={nodes} edges={edges} />
    );

    expect(screen.getByLabelText("Architecture Hierarchy Explorer")).toBeInTheDocument();
    // Default stage layout is Structure-Aligned Workspace Columns
    expect(screen.getByLabelText("Structure-aligned workspace columns")).toBeInTheDocument();
    // Click an item inside an aligned column to inspect it, and drill into a column via Focus ->
    await user.click(screen.getByRole("button", { name: /GET \/api\/v1\/books/i }));
    await user.click(screen.getByRole("button", { name: "Focus Cards" }));
    // Filter children by kind
    await user.click(screen.getByRole("button", { name: /Data Stores \(1\)/i }));
    await user.click(screen.getByRole("button", { name: /All \(2\)/i }));
    // Test Group By Layer, Expand All / Collapse, and inline card expansion
    await user.click(screen.getByRole("button", { name: "By Layer" }));
    await user.click(screen.getByRole("button", { name: "Expand All" }));
    await user.click(screen.getByRole("button", { name: "Collapse" }));
    await user.click(screen.getByRole("button", { name: "Repo / Tree" }));
    await user.click(screen.getByRole("button", { name: "Expand inline books_api.py" }));
    await user.click(screen.getByRole("button", { name: "Collapse inline books_api.py" }));
    await user.click(screen.getByRole("button", { name: "Aligned Columns" }));

    // Expand branch chevron in left tree, then drill into books_api.py via column Focus -> button
    await user.click(screen.getByRole("button", { name: "Expand books_api.py" }));
    await user.click(screen.getByRole("button", { name: "Drill into books_api.py" }));
    expect(screen.getByRole("button", { name: /↑ Level Up/i })).toBeInTheDocument();
    // Jump via lateral connection to PostgreSQL
    await user.click(screen.getByRole("button", { name: /uses → PostgreSQL/i }));
    // Search in left tree
    await user.type(screen.getByLabelText("Search architecture hierarchy"), "GET /api/v1/books");
    await user.click(screen.getAllByRole("button", { name: /GET \/api\/v1\/books/i })[0]);
    expect(screen.getAllByText("List all books").length).toBeGreaterThan(0);
    // Step up to parent
    await user.click(screen.getByRole("button", { name: /↑ Level Up/i }));

    // Empty state
    rerender(<ArchitectureHierarchyExplorer title="Empty" nodes={[]} edges={[]} />);
    expect(screen.getByText(/No architecture structures parsed yet/i)).toBeInTheDocument();
  });

  it("renders ArchitectureDriftPanel filters and RecursiveStructureDrawer CFG + Deep-Dive", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(
      <ArchitectureDriftPanel
        report={{
          confirmed_count: 1,
          undocumented_reality_count: 1,
          documentation_drift_count: 1,
          unverified_count: 0,
          drift_score: 0.667,
          findings: [
            {
              entity_id: "e-redis",
              entity_name: "Redis",
              kind: "data_asset",
              status: "documentation_drift",
              summary: "Claimed in README but missing in code.",
              code_evidence: [],
              doc_evidence: ["README.md"],
            },
            {
              entity_id: "e-twilio",
              entity_name: "Twilio",
              kind: "system",
              status: "undocumented_reality",
              summary: "Found in code but missing in docs.",
              code_evidence: ["backend/pyproject.toml"],
              doc_evidence: [],
            },
            {
              entity_id: "e-stripe",
              entity_name: "Stripe",
              kind: "system",
              status: "confirmed",
              summary: "Confirmed by both code and docs.",
              code_evidence: ["backend/orders.py"],
              doc_evidence: ["docs/adr/004.md"],
            },
          ],
        }}
        onSelectEntity={onSelect}
      />
    );
    expect(screen.getByLabelText("Architecture Drift and Evidence Reconciliation")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Doc Drift \(1\)/i }));
    await user.click(screen.getByRole("button", { name: "Redis" }));
    expect(onSelect).toHaveBeenCalledWith("e-redis");
    await user.click(screen.getByRole("button", { name: /Shadow Reality \(1\)/i }));
    await user.click(screen.getByRole("button", { name: /Confirmed \(1\)/i }));
    await user.click(screen.getByRole("button", { name: /All \(3\)/i }));

    render(
      <ArchitectureDriftPanel
        report={{
          confirmed_count: 0,
          undocumented_reality_count: 0,
          documentation_drift_count: 0,
          unverified_count: 0,
          drift_score: 0,
          findings: [],
        }}
      />
    );
    expect(screen.getByText(/No findings in this category/i)).toBeInTheDocument();

    const apiMock = {
      getEntityCfg: vi
        .fn()
        .mockRejectedValueOnce(new Error("CFG parse timeout"))
        .mockResolvedValue({
          entity_id: "mod-1",
          entity_name: "orders.py",
          source_path: "backend/orders.py",
          language: "python",
          nodes: [{ id: "n1", label: "Entry", kind: "entry", line_start: 1, line_end: 1, calls: [] }],
          edges: [],
          mermaid: 'flowchart TD\n  n1(["Entry"])',
          cyclomatic_complexity: 4,
          branch_count: 2,
          loop_count: 1,
          exception_handlers: 1,
          io_in_loop_warnings: ["Line 5: potential I/O inside loop"],
        }),
      deepDiveEntity: vi.fn().mockResolvedValue({
        entity_id: "mod-1",
        entity_name: "orders.py",
        source_path: "backend/orders.py",
        summary: "Handles order lifecycle with retry guard.",
        business_logic: ["Creates orders"],
        state_transitions: ["n1 -> n2"],
        error_handling: ["1 handler"],
        risks_and_hotspots: ["Line 5: potential I/O inside loop"],
        callers: ["Gateway"],
        callees: ["OrdersDB"],
        cfg: {
          entity_id: "mod-1",
          entity_name: "orders.py",
          source_path: "backend/orders.py",
          language: "python",
          nodes: [{ id: "n1", label: "Entry", kind: "entry", line_start: 1, line_end: 1, calls: [] }],
          edges: [],
          mermaid: 'flowchart TD\n  n1(["Entry"])',
          cyclomatic_complexity: 4,
          branch_count: 2,
          loop_count: 1,
          exception_handlers: 1,
          io_in_loop_warnings: [],
        },
      }),
    } as unknown as ApiClient;

    render(
      <ArchitectureHierarchyExplorer
        title="Orders"
        nodes={[
          {
            id: "mod-1",
            name: "orders.py",
            kind: "component",
            code_evidence: ["backend/orders.py"],
            doc_evidence: ["README.md"],
            drift_status: "confirmed",
            metadata: {
              cfg_metrics: { cyclomatic_complexity: 4, branch_count: 2, loop_count: 1 },
              db_schema: {
                table_name: "orders",
                dialect: "SQLAlchemy ORM",
                columns: [
                  { name: "id", data_type: "UUID", primary_key: true, nullable: false },
                  { name: "user_id", data_type: "UUID", foreign_key: "users.id", nullable: false, unique: true },
                ],
              },
              database_schemas: {
                table_count: 1,
                tables: [
                  {
                    table_name: "orders",
                    dialect: "SQLAlchemy ORM",
                    columns: [{ name: "id", data_type: "UUID", primary_key: true }],
                  },
                ],
                er_mermaid: "erDiagram\n  orders {\n    UUID id PK\n  }",
              },
            },
          },
        ]}
        edges={[]}
        api={apiMock}
        projectId="proj-1"
      />
    );
    expect(screen.getByLabelText("Database schema for orders")).toBeInTheDocument();
    expect(screen.getByLabelText("Discovered Database Schemas")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Control Flow (CFG)" }));
    await waitFor(() => expect(screen.getByText(/CFG parse timeout/i)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Control Flow (CFG)" }));
    await waitFor(() => expect(apiMock.getEntityCfg).toHaveBeenCalledTimes(2));
    await user.click(screen.getByRole("button", { name: "Deep-Dive Analysis" }));
    await waitFor(() =>
      expect(screen.getByText(/Handles order lifecycle with retry guard/i)).toBeInTheDocument()
    );

    // Read-only OntologyEvalPanel with drift report
    render(
      <OntologyEvalPanel
        api={apiMock}
        projectId="proj-1"
        editable={false}
        ontology={{
          project_id: "proj-1",
          project_name: "Orders",
          version: 2,
          engine: "native_graph",
          entities: [
            {
              id: "e1",
              name: "Orders API",
              kind: "container",
              description: "Core API",
              technology: "FastAPI",
              certified: true,
              confidence: 1,
            },
          ],
          relations: [],
          business_terms: [],
          metadata: {
            drift_report: {
              confirmed_count: 1,
              undocumented_reality_count: 0,
              documentation_drift_count: 0,
              unverified_count: 0,
              drift_score: 0,
              findings: [],
            },
          },
        }}
        onOntologyUpdated={vi.fn()}
      />
    );
    expect(screen.getAllByText(/Orders API/i).length).toBeGreaterThan(0);
  });

  it("renders DomainMappingView with domain, sub-domain, service, and microservice filters", async () => {
    const user = userEvent.setup();
    render(
      <DomainMappingView
        classifiedBy="llm:openai"
        domains={[
          {
            domain_name: "Order Fulfillment",
            sub_domains: ["Checkout", "Shipping"],
            services: ["Orders Service"],
            microservices: ["orders-api", "shipping-worker"],
            baits_domain: "Application",
            architectural_style: "Microservices",
            rationale: "Handles end-to-end order lifecycle",
            source: "llm:openai",
          },
          {
            domain_name: "Customer Ledger",
            sub_domains: [],
            services: [],
            microservices: [],
            baits_domain: "Information",
            architectural_style: "PostgreSQL",
            source: "static",
          },
        ]}
      />
    );

    expect(screen.getByText(/Domain, Sub-Domain & Microservice Mappings \(2\)/i)).toBeInTheDocument();
    expect(screen.getByText("Order Fulfillment")).toBeInTheDocument();
    expect(screen.getByText("Checkout")).toBeInTheDocument();
    expect(screen.getByText("Orders Service")).toBeInTheDocument();
    expect(screen.getByText("orders-api")).toBeInTheDocument();

    // Filter by BAITS domain
    await user.click(screen.getByRole("button", { name: "Information" }));
    expect(screen.queryByText("Order Fulfillment")).not.toBeInTheDocument();
    expect(screen.getByText("Customer Ledger")).toBeInTheDocument();

    // Reset to All and search
    await user.click(screen.getByRole("button", { name: "All" }));
    const search = screen.getByLabelText("Filter domain mappings");
    await user.type(search, "shipping-worker");
    expect(screen.getByText("Order Fulfillment")).toBeInTheDocument();
    expect(screen.queryByText("Customer Ledger")).not.toBeInTheDocument();

    await user.clear(search);
    await user.type(search, "no-such-domain");
    expect(screen.getByText(/No domain mappings match/i)).toBeInTheDocument();
  });
});
