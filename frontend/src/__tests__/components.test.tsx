import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import mermaid from "mermaid";
import * as THREE from "three";
import { describe, expect, it, vi } from "vitest";
import { ApiKeyHelp } from "../components/ApiKeyHelp";
import { ArchitectureDiagram } from "../components/ArchitectureDiagram";
import { ArchitectureLensPanel } from "../components/ArchitectureLensPanel";
import { DEFAULT_DIAGRAM_CONFIG, DiagramConfigPanel } from "../components/DiagramConfigPanel";
import { GenerationProgress } from "../components/GenerationProgress";
import { DEFAULT_GUARDRAILS, GuardrailsPanel } from "../components/GuardrailsPanel";
import { JourneyBuilder } from "../components/JourneyBuilder";
import { LangfuseDashboard } from "../components/LangfuseDashboard";
import type { ApiClient } from "../api/client";
import { MermaidView, parseMermaidFallback } from "../components/MermaidView";
import { Mindwalk3DView } from "../components/Mindwalk3DView";
import { Orbis3DArchitectureView } from "../components/Orbis3DArchitectureView";
import { OutputPreview } from "../components/OutputPreview";
import { PluginConfigForm } from "../components/PluginConfigForm";
import { ThemeToggle } from "../components/ThemeToggle";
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
    await user.click(screen.getByRole("button", { name: "3D Layered (Orbis)" }));
    expect(screen.getByText(/Orbis 3D Layered Architecture/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "3D City (Mindwalk)" }));
    expect(screen.getByText(/Mindwalk 3D Codebase Map/i)).toBeInTheDocument();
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
    expect(screen.getByText(/Orbis 3D Layered Architecture/i)).toBeInTheDocument();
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
    expect(screen.getByText(/Mindwalk 3D Codebase Map/i)).toBeInTheDocument();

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

    const { rerender } = render(
      <ArchitectureLensPanel
        selectedLens="solution_architect"
        onSelectLens={onSelectLens}
        generatedLenses={new Set(["solution_architect", "data_architect"])}
        showAllRuns={false}
        onToggleShowAllRuns={onToggleShowAllRuns}
        totalRunCount={6}
        selectedChannels={["code", "document", "diagram", "conversation"]}
        onToggleChannel={onToggleChannel}
        configuredTarget="calm"
        configuredFormat="json"
        isSynthesizing={false}
        onGenerateAll={onGenerateAll}
      />
    );

    expect(screen.getByText(/Step 4 · Architecture Lens/i)).toBeInTheDocument();
    expect(screen.getByText(/2 \/ 6 Personas Ready/i)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Solution Architect/i })).toBeChecked();
    expect(screen.getByRole("radio", { name: /Enterprise Architect/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Security Architect/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Data Architect/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Information Architect/i })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Cloud & Platform Architect/i })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /All Personas \(6\)/i }));
    expect(onToggleShowAllRuns).toHaveBeenCalledWith(true);

    rerender(
      <ArchitectureLensPanel
        selectedLens="data_architect"
        onSelectLens={onSelectLens}
        generatedLenses={new Set(["solution_architect", "data_architect"])}
        showAllRuns={true}
        onToggleShowAllRuns={onToggleShowAllRuns}
        totalRunCount={6}
        selectedChannels={["code", "document"]}
        onToggleChannel={onToggleChannel}
        configuredTarget="calm"
        configuredFormat="json"
        isSynthesizing={false}
        onGenerateAll={onGenerateAll}
      />
    );

    await user.click(screen.getByRole("radio", { name: /Security Architect/i }));
    expect(onSelectLens).toHaveBeenCalledWith("security_architect");
    expect(onToggleShowAllRuns).toHaveBeenCalledWith(false);

    await user.click(screen.getByRole("button", { name: /Generate All 6 Personas/i }));
    expect(onGenerateAll).toHaveBeenCalledWith(undefined, undefined, false, false);
    await user.click(screen.getByRole("button", { name: "Active Persona" }));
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
    await waitFor(() => expect(screen.getByText(/Open Langfuse UI/i)).toBeInTheDocument());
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
});
