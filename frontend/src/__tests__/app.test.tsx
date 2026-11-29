import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { buildRouteHash, parseRouteHash } from "../utils/router";
import { clearSession, loadSession, loadUiState, saveSession, saveUiState } from "../utils/session";

function mockJson(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("ArchSynth End-to-End UI Flow", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    window.localStorage.clear();
    window.sessionStorage.clear();
    window.history.replaceState(null, "", "/");
  });

  it("authenticates, creates project, chats, configures sources, runs ontology & NVIDIA eval, and synthesizes", async () => {
    const user = userEvent.setup();
    const project = {
      id: "prj-1",
      name: "Payments Platform",
      description: "Core payments",
      owner_id: "usr-1",
      config: {
        output_target: "calm",
        output_format: "json",
        llm_provider: "mock",
        llm_config: {},
        ontology_engine: "native_graph",
        ontology_config: {},
        eval_engine: "nvidia_auto_ontology_eval",
        eval_config: {},
      },
    };
    const ontology = {
      project_id: "prj-1",
      project_name: "Payments Platform",
      version: 1,
      engine: "nvidia_auto_ontology",
      entities: [
        {
          id: "sys-payments",
          name: "Payments Platform",
          kind: "system",
          description: "Primary system",
          technology: "Python",
          certified: false,
          confidence: 0.9,
          provenance: ["services/payments/api.py"],
        },
      ],
      relations: [],
      business_terms: [
        { id: "t-1", term: "Settlement", definition: "Cleared funds", certified: true },
      ],
      metadata: {
        processed_artifacts: [
          {
            title: "services/payments/api.py",
            artifact_type: "code",
            plugin_name: "local_folder",
            location: "/repo/services/payments/api.py",
            char_count: 420,
            source_id: "src-1",
          },
        ],
      },
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/auth/register")) {
        return mockJson({ id: "usr-1", email: "arch@test.io", full_name: "Arch", role: "admin", is_active: true }, 201);
      }
      if (url.endsWith("/auth/login")) {
        return mockJson({
          access_token: "jwt-123",
          token_type: "bearer",
          user: { id: "usr-1", email: "arch@test.io", full_name: "Arch", role: "admin", is_active: true },
        });
      }
      if (url.endsWith("/auth/me")) {
        return mockJson({
          id: "usr-1",
          email: "arch@test.io",
          full_name: "Arch",
          role: "admin",
          is_active: true,
        });
      }
      if (url.endsWith("/plugins")) {
        return mockJson({
          sources: [
            {
              name: "local_folder",
              category: "sources",
              display_name: "Local Source Folder",
              description: "Local dir",
              version: "1.0.0",
              config_schema: { properties: { path: { type: "string", description: "Path" } }, required: ["path"] },
            },
          ],
          outputs: [{ name: "calm", category: "outputs", display_name: "FINOS CALM", description: "CALM", version: "1.0.0", config_schema: {} }],
          serializers: [{ name: "json", category: "serializers", display_name: "JSON", description: "JSON", version: "1.0.0", config_schema: {} }],
          llm: [
            {
              name: "mock",
              category: "llm",
              display_name: "Mock",
              description: "Mock",
              version: "1.0.0",
              config_schema: { properties: { temperature: { type: "number", default: 0 } } },
            },
          ],
          ontology: [
            {
              name: "nvidia_auto_ontology",
              category: "ontology",
              display_name: "NVIDIA Auto Ontology",
              description: "NV",
              version: "1.0.0",
              config_schema: {},
            },
          ],
          eval: [
            {
              name: "nvidia_auto_ontology_eval",
              category: "eval",
              display_name: "NVIDIA Eval",
              description: "Eval",
              version: "1.0.0",
              config_schema: {},
            },
          ],
          telemetry: [
            {
              name: "langfuse",
              category: "telemetry",
              display_name: "Langfuse Observability",
              description: "Langfuse",
              version: "1.0.0",
              config_schema: { properties: { host: { type: "string", description: "Host" } } },
            },
          ],
          storage: [
            {
              name: "local_storage",
              category: "storage",
              display_name: "Local Architecture Store (Default)",
              description: "Local store",
              version: "1.0.0",
              config_schema: { properties: { root_dir: { type: "string", default: "./data/artifact_store" } } },
            },
            {
              name: "s3",
              category: "storage",
              display_name: "Amazon S3",
              description: "S3",
              version: "1.0.0",
              config_schema: { properties: { bucket: { type: "string" } } },
            },
          ],
          skills: [
            {
              name: "tech-stack-runtime",
              category: "skills",
              display_name: "Tech Stack & Runtime",
              description: "Identifies runtimes and frameworks",
              version: "1.0.0",
              config_schema: {},
            },
          ],
          guardrails: [
            {
              name: "native_guardrails",
              category: "guardrails",
              display_name: "Native 4-Gate Guardrails (Built-in)",
              description: "Built-in",
              version: "1.0.0",
              config_schema: { properties: { strict_mode: { type: "boolean", default: false } } },
            },
            {
              name: "nemo_guardrails",
              category: "guardrails",
              display_name: "NVIDIA NeMo Guardrails",
              description: "NeMo",
              version: "1.0.0",
              config_schema: { properties: { base_url: { type: "string", description: "NeMo URL" } } },
            },
            {
              name: "llama_guard",
              category: "guardrails",
              display_name: "Meta Llama Guard",
              description: "Llama Guard",
              version: "1.0.0",
              config_schema: { properties: { model: { type: "string", default: "meta-llama/Llama-Guard-3-8B" } } },
            },
          ],
        });
      }
      if (url.endsWith("/templates") && method === "GET") {
        return mockJson([
          {
            id: "tpl-enterprise-calm-langgraph",
            name: "Enterprise CALM",
            description: "LangGraph blueprint",
            orchestrator: "langgraph",
            tags: ["calm"],
            system_prompt: "sys",
            workflow_nodes: [{ id: "ingest", stage: "ingest" }],
            default_config: project.config,
            is_builtin: true,
            created_by: "system",
          },
        ]);
      }
      if (url.endsWith("/templates") && method === "POST") {
        return mockJson(
          {
            id: "tpl-custom-1",
            name: "My LangChain Blueprint",
            description: "Custom",
            orchestrator: "langchain",
            tags: ["calm"],
            system_prompt: "sys",
            workflow_nodes: [{ id: "ingest", stage: "ingest" }],
            default_config: project.config,
            is_builtin: false,
            created_by: "arch@test.io",
          },
          201
        );
      }
      if (url.includes("/templates/tpl-custom-1") && method === "DELETE") {
        return new Response(null, { status: 204 });
      }
      if (url.includes("/spin-off") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as { name?: string };
        const spunName = body.name || "Spun Off App";
        return mockJson(
          { ...project, id: spunName === "Payments Platform" ? "prj-1" : "prj-2", name: spunName },
          201
        );
      }
      if (url.includes("/observability/dashboard")) {
        return mockJson({
          telemetry_provider: "langfuse",
          langfuse_host: "http://localhost:3000",
          langfuse_configured: true,
          langfuse_sdk_installed: false,
          total_traces: 1,
          total_generations: 1,
          total_tokens: 42,
          avg_latency_ms: 15.2,
          error_rate: 0,
          avg_scores: { schema_valid: 1 },
          by_provider: { mock: 1 },
          by_template: { "tpl-enterprise-calm-langgraph": 1 },
          recent_traces: [
            {
              id: "trc-1",
              name: "synthesis.calm",
              project_id: "prj-1",
              template_id: "tpl-enterprise-calm-langgraph",
              orchestrator: "langgraph",
              llm_provider: "mock",
              llm_model: "mock",
              status: "ok",
              latency_ms: 15.2,
              total_tokens: 42,
              spans: [
                {
                  id: "spn-1",
                  name: "langgraph:discover",
                  span_type: "span",
                  prompt_tokens: 10,
                  completion_tokens: 32,
                  latency_ms: 5,
                  status: "ok",
                },
              ],
              scores: [{ name: "schema_valid", value: 1, comment: "ok" }],
              tags: ["calm"],
              langfuse_synced: true,
            },
          ],
        });
      }
      if (url.endsWith("/projects") && method === "GET") return mockJson([]);
      if (url.endsWith("/projects") && method === "POST") return mockJson(project, 201);
      if (url.endsWith("/projects/prj-1") && method === "PATCH") return mockJson(project);
      if (url.endsWith("/chat") && method === "GET") return mockJson([]);
      if (url.endsWith("/chat") && method === "POST") {
        return mockJson([
          { id: "m1", project_id: "prj-1", sender: "user", content: "Customer uses Checkout API" },
          {
            id: "m2",
            project_id: "prj-1",
            sender: "assistant",
            content: "Captured!",
            metadata: {
              guardrails: {
                enabled: true,
                status: "passed",
                violations: [],
                redactions: [],
                grounded_entities: ["Checkout API"],
                truncated: false,
              },
            },
          },
        ]);
      }
      if (url.includes("/sources/src-1") && method === "PATCH") {
        return mockJson({
          id: "src-1",
          project_id: "prj-1",
          plugin_name: "local_folder",
          label: "Repo Updated",
          config: { path: "." },
        });
      }
      if (url.endsWith("/sources/upload") && method === "POST") {
        return mockJson(
          { id: "src-zip", project_id: "prj-1", plugin_name: "local_folder", label: "repo.zip", config: { path: "/tmp/repo" } },
          201
        );
      }
      if (url.endsWith("/sources") && method === "GET") return mockJson([]);
      if (url.endsWith("/sources") && method === "POST") {
        return mockJson({ id: "src-1", project_id: "prj-1", plugin_name: "local_folder", label: "Repo", config: { path: "." } }, 201);
      }
      if (url.includes("/sources/src-1") && method === "DELETE") return new Response(null, { status: 204 });
      if (url.endsWith("/ontology") && method === "GET") return mockJson(ontology);
      if (url.endsWith("/ontology/build")) return mockJson(ontology);
      if (url.endsWith("/ontology/validate")) {
        return mockJson({ is_valid: true, entity_count: 1, relation_count: 0, term_count: 0, certified_ratio: 0.5, errors: [], warnings: [] });
      }
      if (url.includes("/certify")) {
        const parsedBody = init?.body ? (JSON.parse(String(init.body)) as { certified?: boolean }) : { certified: true };
        return mockJson({
          ...ontology,
          entities: [{ ...ontology.entities[0], certified: parsedBody.certified ?? true }],
        });
      }
      if (url.endsWith("/ontology/terms")) return mockJson(ontology);
      if (url.endsWith("/eval/dual-arm")) {
        return mockJson({ engine: "nvidia_auto_ontology_eval", total_cases: 2, control_avg_score: 0.4, treatment_avg_score: 0.9, score_delta: 0.5 });
      }
      if (url.endsWith("/eval/retrieval")) {
        return mockJson({ engine: "nvidia_auto_ontology_eval", total_queries: 2, precision_at_k: 0.9, recall_at_k: 1.0, mrr: 1.0 });
      }
      if (url.endsWith("/synthesis/runs")) return mockJson([]);
      if (url.includes("/synthesis/runs/run-1/chat-edit") && method === "POST") {
        return mockJson({
          run: {
            id: "run-1",
            project_id: "prj-1",
            output_target: "calm",
            output_format: "json",
            ontology_engine: "nvidia_auto_ontology",
            llm_provider: "mock",
            rendered_output: '{"unique-id": "arch-prj-1"}',
            validation_errors: [],
            is_valid: true,
            summary: { entity_count: 2 },
          },
          messages: [
            { id: "m3", project_id: "prj-1", sender: "user", content: "[Edit CALM] Add Risk Engine" },
            { id: "m4", project_id: "prj-1", sender: "assistant", content: "Updated CALM artifact." },
          ],
          changes: ["Added Risk Engine"],
        });
      }
      if (url.includes("/synthesis/runs/run-1/publish") && method === "POST") {
        return mockJson({
          id: "run-1",
          project_id: "prj-1",
          output_target: "calm",
          output_format: "json",
          ontology_engine: "nvidia_auto_ontology",
          llm_provider: "mock",
          rendered_output: '{"unique-id": "arch-prj-1"}',
          validation_errors: [],
          is_valid: true,
          summary: {
            entity_count: 1,
            storage_publication: { provider: "local_storage", uri: "file:///tmp/run-1", location: "/tmp/run-1", files: ["blueprint.md"] },
          },
        });
      }
      if (url.includes("/synthesis/runs/run-1") && method === "PATCH") {
        return mockJson({
          id: "run-1",
          project_id: "prj-1",
          output_target: "calm",
          output_format: "json",
          ontology_engine: "nvidia_auto_ontology",
          llm_provider: "mock",
          rendered_output: '{"unique-id": "arch-prj-1-edited"}',
          validation_errors: [],
          is_valid: true,
          summary: { entity_count: 1 },
        });
      }
      if (url.endsWith("/synthesis/all-lenses")) {
        return mockJson([
          {
            id: "run-1",
            project_id: "prj-1",
            output_target: "structurizr",
            output_format: "json",
            ontology_engine: "nvidia_auto_ontology",
            llm_provider: "mock",
            rendered_output: '{"name": "Payments Platform"}',
            validation_errors: [],
            is_valid: true,
            summary: {
              entity_count: 1,
              architecture_lens: { id: "solution_architect", title: "Solution Architect" },
            },
          },
          {
            id: "run-sec",
            project_id: "prj-1",
            output_target: "calm",
            output_format: "json",
            ontology_engine: "nvidia_auto_ontology",
            llm_provider: "mock",
            rendered_output: '{"unique-id": "arch-prj-1"}',
            validation_errors: [],
            is_valid: true,
            summary: {
              entity_count: 1,
              architecture_lens: { id: "security_architect", title: "Security Architect" },
            },
          },
        ]);
      }
      if (url.endsWith("/synthesis")) {
        return mockJson({
          id: "run-1",
          project_id: "prj-1",
          output_target: "calm",
          output_format: "json",
          ontology_engine: "nvidia_auto_ontology",
          llm_provider: "mock",
          rendered_output: '{"unique-id": "arch-prj-1"}',
          validation_errors: [],
          is_valid: true,
          summary: { entity_count: 1 },
        });
      }
      return mockJson({});
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    // Toggle light/dark Pico theme on login page
    await user.click(screen.getByRole("button", { name: "Switch to dark mode" }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    await user.click(screen.getByRole("button", { name: "Switch to light mode" }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");

    // Register & login
    await user.click(screen.getByRole("button", { name: "Register" }));
    await user.type(screen.getByLabelText("Full Name"), "Arch User");
    await user.type(screen.getByLabelText("Email"), "arch@test.io");
    await user.type(screen.getByLabelText("Password"), "SuperSecure123!");
    await user.click(screen.getByRole("button", { name: "Create Account" }));

    // Create project from template & open workspace
    await waitFor(() => expect(screen.getByText("New Project")).toBeInTheDocument());
    await user.type(screen.getByPlaceholderText("Project name"), "Payments Platform");
    await user.type(screen.getByPlaceholderText("Short description"), "Core payments");
    await user.selectOptions(screen.getByLabelText("Project Template"), "tpl-enterprise-calm-langgraph");
    await user.click(screen.getByRole("button", { name: "Create Project" }));
    await waitFor(() => expect(screen.getByText("Payments Platform")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Open Workspace" }));

    // Conversational tab
    await waitFor(() => expect(screen.getByText("Conversational Architecture Studio")).toBeInTheDocument());
    await user.type(screen.getByLabelText("Architecture prompt"), "Customer uses Checkout API");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(screen.getByText("Captured!")).toBeInTheDocument());

    // Sources tab
    await user.click(screen.getByRole("button", { name: "Sources" }));
    await user.type(screen.getByPlaceholderText("Source label"), "Repo");
    await user.type(screen.getByPlaceholderText("Path"), ".");
    await user.click(screen.getByRole("button", { name: "Attach Source" }));
    await waitFor(() => expect(screen.getByText("Repo")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "View settings for Repo" }));
    expect(screen.getByLabelText("Settings for Repo")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Edit settings for Repo" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.click(screen.getByRole("button", { name: "Edit settings for Repo" }));
    const editLabelInput = screen.getByLabelText("Edit label for Repo");
    await user.clear(editLabelInput);
    await user.type(editLabelInput, "Repo Updated");
    await user.click(screen.getByRole("button", { name: "Save Settings" }));
    await waitFor(() => expect(screen.getByText("Repo Updated")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Hide settings for Repo Updated" }));
    await user.upload(
      screen.getByLabelText("Upload local repo zip or document"),
      new File(["zipbytes"], "repo.zip", { type: "application/zip" })
    );
    await waitFor(() => expect(screen.getByText("repo.zip")).toBeInTheDocument());
    await user.click(screen.getAllByRole("button", { name: "Remove" })[0]);

    // Ontology & Eval tab (including 3D Layered View toggle)
    await user.click(screen.getByRole("button", { name: "Ontology" }));
    await user.click(screen.getByRole("button", { name: /Build \(Auto-Ontology\)/i }));
    await waitFor(() => expect(screen.getByText(/Ontology v1 built/i)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "3D Layered View" }));
    await user.click(screen.getByRole("button", { name: "2D Layered Diagram" }));
    await user.click(screen.getByRole("button", { name: "Certify" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Uncertify" })).toBeInTheDocument());
    await user.click(screen.getByLabelText("Select all entities"));
    await user.click(screen.getByLabelText("Select all entities"));
    await user.click(screen.getByLabelText("Select all entities"));
    await user.click(screen.getByRole("button", { name: "Uncertify Selected" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Certify" })).toBeInTheDocument());
    await user.click(screen.getByLabelText("Select Payments Platform"));
    await user.click(screen.getByRole("button", { name: /Certify Selected \(1\)/i }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Uncertify" })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Uncertify" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Certify" })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /Certify All Uncertified/i }));
    await waitFor(() => expect(screen.getAllByText("Certified").length).toBeGreaterThanOrEqual(2));
    await user.type(screen.getByPlaceholderText("Certified Business Term"), "Settlement");
    await user.type(screen.getByPlaceholderText("Canonical business definition"), "Cleared funds");
    await user.click(screen.getByRole("button", { name: "Add Term" }));
    await user.click(screen.getByRole("button", { name: "Run Dual-Arm Benchmark" }));
    await waitFor(() => expect(screen.getByText("+0.5")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Run Retrieval Eval" }));
    await waitFor(() => expect(screen.getByText("Precision@K")).toBeInTheDocument());

    // Config tab — exercise dropdown & schema form handlers
    await user.click(screen.getByRole("button", { name: "Config" }));
    await user.selectOptions(screen.getByLabelText("Workflow Template"), "tpl-enterprise-calm-langgraph");
    await user.selectOptions(screen.getByLabelText("Output Standard"), "calm");
    await user.selectOptions(screen.getByLabelText("Output Serialization"), "json");
    await user.selectOptions(screen.getByLabelText("LLM Provider"), "mock");
    await user.selectOptions(screen.getByLabelText("Ontology Engine"), "nvidia_auto_ontology");
    await user.selectOptions(screen.getByLabelText("Ontology Eval Module"), "nvidia_auto_ontology_eval");
    await user.selectOptions(screen.getByLabelText("Artifact Storage Backend"), "s3");
    await user.selectOptions(screen.getByLabelText("Artifact Storage Backend"), "local_storage");
    await user.selectOptions(screen.getByLabelText("Guardrails Adapter"), "nemo_guardrails");
    await user.selectOptions(screen.getByLabelText("Guardrails Adapter"), "llama_guard");
    await user.selectOptions(screen.getByLabelText("Guardrails Adapter"), "native_guardrails");
    await user.type(screen.getByPlaceholderText("Host"), "http://localhost:3000");
    await user.click(screen.getByText(/Architecture Skill Packs/i));
    const skillCheckbox = screen.getByRole("checkbox", { name: /Tech Stack & Runtime/i });
    await user.click(skillCheckbox);
    await user.click(skillCheckbox);
    await user.click(screen.getByRole("button", { name: "Save Project Configuration" }));

    // Architecture Lens tab — auto-generates across all personas on entry, switches personas & runs batch actions
    await user.click(screen.getByRole("button", { name: "Architecture Lens" }));
    await waitFor(() => expect(screen.getAllByText("Schema Valid").length).toBeGreaterThanOrEqual(1));
    await user.click(screen.getByRole("button", { name: /Database Architecture/i }));
    await user.click(screen.getByRole("radio", { name: /Security Architect/i }));
    expect(screen.getByText(/^Lens: Security Architect$/i)).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: /Solution Architect/i }));
    await user.click(screen.getByRole("button", { name: "Generate All" }));
    await user.click(screen.getByText(/Options ·/i));
    await user.click(screen.getByLabelText("Diagrams"));
    await user.click(screen.getByLabelText("Diagrams"));

    // Step 5 · Specs & Export (Structurizr, CALM, C4 · JSON, YAML, Markdown)
    await user.click(screen.getByRole("button", { name: "Specs & Export" }));
    await user.click(screen.getByRole("button", { name: "Structurizr" }));
    await user.click(screen.getByRole("button", { name: "YAML" }));
    await user.click(screen.getByRole("button", { name: "Generate Spec" }));
    await user.click(screen.getByRole("button", { name: "FINOS CALM" }));
    await user.click(screen.getByRole("button", { name: "Markdown" }));
    await user.click(screen.getByRole("button", { name: "Copy" }));
    await user.click(screen.getByRole("button", { name: /Download \./i }));
    await waitFor(() => expect(screen.getAllByText("Schema Valid").length).toBeGreaterThanOrEqual(1));

    // Edit artifact in right-side chat, force regenerate, resize 3 panes, & publish to storage
    await user.click(screen.getByRole("button", { name: "Architecture Lens" }));
    await user.click(screen.getAllByRole("button", { name: "Edit in Chat" })[0]);
    await user.selectOptions(screen.getByLabelText("Chat target section"), "blueprint");
    await user.type(screen.getByLabelText("Architecture prompt"), "Add Risk Engine");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(screen.getByText(/Updated CALM artifact/i)).toBeInTheDocument());
    await user.click(screen.getByText(/Options ·/i));
    await user.click(screen.getByRole("button", { name: "Force Regenerate All" }));
    await user.click(screen.getAllByRole("button", { name: "Force Regenerate" })[0]);
    await user.click(screen.getAllByRole("button", { name: /Publish \(local_storage\)/i })[0]);

    await user.click(screen.getByRole("button", { name: "Hide Chat Dock" }));
    await user.click(screen.getByRole("button", { name: "Show Chat Dock" }));
    const leftSplitter = screen.getByRole("separator", { name: "Resize left sidebar" });
    const rightSplitter = screen.getByRole("separator", { name: "Resize right chat panel" });
    fireEvent.mouseDown(leftSplitter);
    fireEvent.mouseMove(window, { clientX: 300 });
    fireEvent.mouseUp(window);
    fireEvent.keyDown(leftSplitter, { key: "ArrowRight" });
    fireEvent.keyDown(leftSplitter, { key: "ArrowLeft" });
    fireEvent.doubleClick(leftSplitter);
    fireEvent.mouseDown(rightSplitter);
    fireEvent.mouseMove(window, { clientX: 700 });
    fireEvent.mouseUp(window);
    fireEvent.keyDown(rightSplitter, { key: "ArrowLeft" });
    fireEvent.keyDown(rightSplitter, { key: "ArrowRight" });
    fireEvent.doubleClick(rightSplitter);

    // Project Observability tab
    await user.click(screen.getAllByRole("button", { name: "Observability" })[1]);
    await waitFor(() =>
      expect(screen.getByText(/Monitoring & LLM Observability Dashboard/i)).toBeInTheDocument()
    );
    await user.click(screen.getByRole("button", { name: "synthesis.calm" }));
    await user.click(screen.getByRole("button", { name: "Refresh Telemetry" }));

    // Top-level Templates Studio (create custom + spin off) and Langfuse Dashboard
    await user.click(screen.getByRole("button", { name: "Templates" }));
    await waitFor(() => expect(screen.getByText(/LangGraph & LangChain Project Templates/i)).toBeInTheDocument());
    await user.type(screen.getByPlaceholderText("Template name"), "My LangChain Blueprint");
    await user.type(screen.getByPlaceholderText("Template description"), "Custom desc");
    await user.selectOptions(screen.getByLabelText("Template Orchestrator"), "langchain");
    await user.selectOptions(screen.getByLabelText("Template Output Target"), "calm");
    await user.selectOptions(screen.getByLabelText("Template Output Format"), "yaml");
    await user.selectOptions(screen.getByLabelText("Template LLM Provider"), "mock");
    await user.click(screen.getByRole("button", { name: "Save Template" }));
    await waitFor(() => expect(screen.getByText("My LangChain Blueprint")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Delete" }));
    await user.type(screen.getByLabelText("New project name for Enterprise CALM"), "Spun Off App");
    await user.click(screen.getAllByRole("button", { name: "Spin Off Project" })[0]);
    await waitFor(() => expect(screen.getByText("Spun Off App")).toBeInTheDocument());

    await user.click(screen.getAllByRole("button", { name: "Observability" })[0]);
    await waitFor(() => expect(screen.getByText("Total Traces")).toBeInTheDocument());
    expect(screen.getByText(/Overall Telemetry by Project/i)).toBeInTheDocument();

    // Top-right Tutorial ("Life of a Token") walkthrough
    await user.click(screen.getByRole("button", { name: "Tutorial" }));
    expect(window.location.hash).toBe("#/tutorial");
    expect(screen.getByText(/Life of a Token · Architecture Pipeline Guide/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Database" }));
    expect(screen.getAllByText(/SQL DDL migrations/i).length).toBeGreaterThanOrEqual(1);
    await user.click(screen.getByRole("button", { name: "Event-Driven" }));
    expect(screen.getByText(/AsyncAPI specs/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /2\. Deterministic Static Parsing/i }));
    await user.click(screen.getByRole("button", { name: "All 6 Stages" }));
    await user.click(screen.getByRole("button", { name: /Back to Projects/i }));

    // Back to Projects and Sign Out
    await user.click(screen.getByRole("button", { name: "Projects" }));
    await user.click(screen.getByRole("button", { name: "Sign Out" }));
    await waitFor(() =>
      expect(screen.getAllByRole("button", { name: "Sign In" }).length).toBeGreaterThanOrEqual(1)
    );
  });

  it("handles login errors and project creation selectors cleanly", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => mockJson({ detail: "Invalid credentials" }, 401))
    );
    render(<App />);
    await user.click(screen.getByRole("button", { name: "Register" }));
    await user.selectOptions(screen.getByLabelText("Role"), "viewer");
    await user.click(screen.getByRole("button", { name: "Sign In" }));
    await user.type(screen.getByLabelText("Email"), "bad@test.io");
    await user.type(screen.getByLabelText("Password"), "wrongpass123");
    const submitBtn = screen.getAllByRole("button", { name: "Sign In" })[1];
    await user.click(submitBtn);
    await waitFor(() => expect(screen.getByText("Invalid credentials")).toBeInTheDocument());
  });

  it("restores persisted session and active project across page refresh and clears on 401 expiry", async () => {
    const savedUser = {
      id: "usr-1",
      email: "arch@test.io",
      full_name: "Arch",
      role: "architect" as const,
      is_active: true,
    };
    const savedProject = {
      id: "prj-saved",
      name: "Persisted Platform",
      description: "Restored on reload",
      owner_id: "usr-1",
      config: {
        output_target: "calm",
        output_format: "json",
        llm_provider: "mock",
        llm_config: {},
        ontology_engine: "native_graph",
        ontology_config: {},
        eval_engine: "nvidia_auto_ontology_eval",
        eval_config: {},
      },
    };
    saveSession({ access_token: "jwt-persisted", user: savedUser });
    saveUiState({ view: "projects", activeProjectId: "prj-saved" });
    expect(loadSession()?.access_token).toBe("jwt-persisted");
    expect(loadUiState().activeProjectId).toBe("prj-saved");

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) return mockJson(savedUser);
        if (url.endsWith("/plugins")) return mockJson({ sources: [], outputs: [], serializers: [], llm: [], ontology: [], eval: [], telemetry: [] });
        if (url.endsWith("/projects")) return mockJson([savedProject]);
        if (url.endsWith("/auth/settings")) {
          return mockJson({ local_mode: true, require_llm_connectivity_check: true });
        }
        if (url.endsWith("/templates")) return mockJson([]);
        if (url.endsWith("/chat")) return mockJson([]);
        if (url.endsWith("/sources")) return mockJson([]);
        if (url.endsWith("/ontology")) return mockJson({ project_id: "prj-saved", project_name: "Persisted Platform", version: 1, engine: "native_graph", entities: [], relations: [], business_terms: [], metadata: {} });
        if (url.endsWith("/synthesis/runs")) return mockJson([]);
        return mockJson({});
      })
    );

    // Mount simulates a full page refresh — should stay logged in & reopen saved project
    const user = userEvent.setup();
    const { unmount } = render(<App />);
    await waitFor(() => expect(screen.getByText("Persisted Platform")).toBeInTheDocument());
    // Non-admin architects cannot see Super Admin Config or overall Observability; Specs & Export shows clean empty state
    expect(screen.queryByRole("button", { name: "Config" })).not.toBeInTheDocument();
    // Only the per-project Observability step exists in the workspace; no top-level global Observability tab
    expect(screen.getAllByRole("button", { name: "Observability" })).toHaveLength(1);
    await waitFor(() => expect(screen.getByText("Conversational Architecture Studio")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Specs & Export" }));
    expect(screen.getByText(/No specification generated yet/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Templates" }));
    expect(screen.queryByText(/Create Custom Template/i)).not.toBeInTheDocument();
    unmount();

    // Expired JWT (401 from /auth/me) should automatically clear session and show Login
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => mockJson({ detail: "Token expired" }, 401))
    );
    render(<App />);
    await waitFor(() => expect(screen.getAllByRole("button", { name: "Sign In" }).length).toBeGreaterThanOrEqual(1));
    expect(loadSession()).toBeNull();

    // Corrupted storage values & restricted storage errors degrade gracefully
    window.localStorage.setItem("archsynth.session", "{bad-json");
    window.sessionStorage.setItem("archsynth.ui", "{bad-json");
    expect(loadSession()).toBeNull();
    expect(loadUiState()).toEqual({ view: "projects", activeProjectId: null });

    const setSpy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("denied");
    });
    const removeSpy = vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => {
      throw new Error("denied");
    });
    saveSession({ access_token: "x", user: savedUser });
    saveUiState({ view: "templates", activeProjectId: null });
    clearSession();
    setSpy.mockRestore();
    removeSpy.mockRestore();
  });

  it("supports Super User vs Architect login, directory selection, and RBAC user management", async () => {
    const user = userEvent.setup();
    const superUser = {
      id: "usr-su",
      email: "superuser@archsynth.local",
      full_name: "ArchSynth Super User",
      role: "admin" as const,
      is_active: true,
    };
    const architectUser = {
      id: "usr-arch",
      email: "architect@archsynth.local",
      full_name: "Enterprise Architect",
      role: "architect" as const,
      is_active: true,
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method ?? "GET").toUpperCase();
        if (url.endsWith("/auth/providers")) {
          return mockJson([
            { name: "local", category: "identity", display_name: "Local Account (Built-in)", description: "Local", version: "1.0.0", config_schema: {} },
            { name: "ldap", category: "identity", display_name: "LDAP / Active Directory", description: "LDAP", version: "1.0.0", config_schema: {} },
            { name: "oidc", category: "identity", display_name: "OIDC / Entra ID / Okta", description: "OIDC", version: "1.0.0", config_schema: {} },
          ]);
        }
        if (url.endsWith("/auth/login")) {
          return mockJson({ access_token: "jwt-su", token_type: "bearer", user: superUser });
        }
        if (url.endsWith("/auth/me/preferences") && method === "PATCH") {
          return mockJson({
            ...superUser,
            preferences: {
              theme: "dark",
              ui_density: "compact",
              default_lens: "security_architect",
              default_diagram_framework: "finos_calm",
              default_visualizer_3d: "mindwalk",
              default_output_target: "calm",
              default_output_format: "yaml",
              show_chat_dock_by_default: false,
            },
          });
        }
        if (url.endsWith("/auth/me")) return mockJson(superUser);
        if (url.endsWith("/auth/users") && method === "GET") {
          return mockJson([superUser, architectUser]);
        }
        if (url.includes("/auth/users/usr-arch/role") && method === "PATCH") {
          return mockJson({ ...architectUser, role: "admin" });
        }
        if (url.endsWith("/auth/users/usr-arch") && method === "PATCH") {
          const body = JSON.parse(String(init?.body ?? "{}"));
          if (body.email === "duplicate@archsynth.local") {
            return new Response(JSON.stringify({ detail: "Email already in use" }), {
              status: 400,
              headers: { "Content-Type": "application/json" },
            });
          }
          return mockJson({
            ...architectUser,
            email: body.email ?? architectUser.email,
            is_active: body.is_active ?? architectUser.is_active,
          });
        }
        if (url.endsWith("/auth/users/usr-arch") && method === "DELETE") {
          return new Response(null, { status: 204 });
        }
        if (url.endsWith("/plugins")) return mockJson({ sources: [], outputs: [], serializers: [], llm: [], ontology: [], eval: [], telemetry: [] });
        if (url.endsWith("/projects") && method === "GET") {
          return mockJson([
            {
              id: "prj-del",
              name: "Legacy Billing",
              description: "To be soft deleted",
              owner_id: "usr-arch",
              config: {
                output_target: "calm",
                output_format: "json",
                llm_provider: "mock",
                llm_config: {},
                ontology_engine: "native_graph",
                ontology_config: {},
                eval_engine: "native_eval",
                eval_config: {},
              },
            },
          ]);
        }
        if (url.endsWith("/projects/prj-del") && method === "DELETE") {
          return new Response(null, { status: 204 });
        }
        if (url.endsWith("/auth/settings") && method === "GET") {
          return mockJson({ local_mode: true, require_llm_connectivity_check: true });
        }
        if (url.endsWith("/auth/settings") && method === "PATCH") {
          return mockJson(JSON.parse(String(init?.body ?? "{}")));
        }
        if (url.endsWith("/templates")) return mockJson([]);
        return mockJson({});
      })
    );

    render(<App />);
    await waitFor(() => expect(screen.getByLabelText("Identity Directory")).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText("Identity Directory"), "ldap");
    await user.selectOptions(screen.getByLabelText("Identity Directory"), "local");
    await user.click(screen.getByRole("button", { name: "Fill Architect" }));
    await user.click(screen.getByRole("button", { name: "Fill Super User" }));
    await user.click(screen.getAllByRole("button", { name: "Sign In" })[1]);

    await waitFor(() => expect(screen.getByText("Super User")).toBeInTheDocument());
    await waitFor(() => expect(screen.getByText("Legacy Billing")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Delete Legacy Billing" }));
    await waitFor(() => expect(screen.queryByText("Legacy Billing")).not.toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /Super Admin/i }));
    await waitFor(() => expect(screen.getByLabelText("Local Mode")).toBeInTheDocument());
    await user.click(screen.getByLabelText("Local Mode"));
    expect(screen.getByText(/Local Mode: OFF · API Key Required/i)).toBeInTheDocument();
    await user.click(screen.getByLabelText("Local Mode"));
    expect(screen.getByLabelText("Default Ontology Engine")).toHaveValue("nvidia_auto_ontology");
    await user.selectOptions(screen.getByLabelText("Default Ontology Engine"), "native_graph");
    expect(screen.getByLabelText("Default Ontology Engine")).toHaveValue("native_graph");
    await user.click(screen.getByLabelText("LLM Enrichment"));
    await waitFor(() => expect(screen.getByText("Enterprise Architect")).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText("Role for architect@archsynth.local"), "admin");
    await user.click(screen.getByLabelText("Toggle active status for architect@archsynth.local"));
    await waitFor(() => expect(screen.getByText(/marked inactive/i)).toBeInTheDocument());
    await user.click(screen.getByLabelText("Toggle active status for architect@archsynth.local"));
    await waitFor(() => expect(screen.getByText(/marked active/i)).toBeInTheDocument());
    await user.click(screen.getByLabelText("Edit profile for architect@archsynth.local"));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.click(screen.getByLabelText("Edit profile for architect@archsynth.local"));
    const emailInput = screen.getByLabelText("Edit email for architect@archsynth.local");
    await user.clear(emailInput);
    await user.type(emailInput, "duplicate@archsynth.local");
    await user.click(screen.getByRole("button", { name: "Save Profile" }));
    await waitFor(() => expect(screen.getByText(/Email already in use/i)).toBeInTheDocument());
    await user.clear(emailInput);
    await user.type(emailInput, "lead@archsynth.local");
    await user.type(
      screen.getByLabelText("Set password for architect@archsynth.local"),
      "NewSecurePass123!"
    );
    await user.click(screen.getByRole("button", { name: "Save Profile" }));
    await waitFor(() => expect(screen.getByText(/Updated profile for lead@archsynth.local/i)).toBeInTheDocument());
    await user.click(screen.getByLabelText("Delete profile for lead@archsynth.local"));
    await waitFor(() => expect(screen.getByText(/Deleted profile for lead@archsynth.local/i)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Refresh Users" }));
    await user.click(screen.getByRole("button", { name: "Preferences" }));
    await waitFor(() => expect(screen.getByLabelText("Default Architecture Persona")).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText("Preferred Theme"), "dark");
    await user.selectOptions(screen.getByLabelText("UI Density"), "compact");
    await user.selectOptions(screen.getByLabelText("Default Architecture Persona"), "security_architect");
    await user.selectOptions(screen.getByLabelText("Default Diagram Framework"), "finos_calm");
    await user.selectOptions(screen.getByLabelText("Default 3D Visualizer"), "mindwalk");
    await user.selectOptions(screen.getByLabelText("Default Output Target"), "c4");
    await user.selectOptions(screen.getByLabelText("Default Format"), "yaml");
    await user.click(screen.getByLabelText("Show Right Chat Assistant Dock by default"));
    await user.click(screen.getByRole("button", { name: "Save Preferences" }));
    await waitFor(() => expect(screen.getByText(/personal preferences have been saved/i)).toBeInTheDocument());
    expect(window.location.hash).toBe("#/preferences");
  });

  it("maps every page, workspace step, and BAITS lens to a unique bookmarkable hash URL", () => {
    expect(buildRouteHash({ view: "projects", projectId: null })).toBe("#/projects");
    expect(buildRouteHash({ view: "templates", projectId: null })).toBe("#/templates");
    expect(buildRouteHash({ view: "observability", projectId: null })).toBe("#/observability");
    expect(buildRouteHash({ view: "preferences", projectId: null })).toBe("#/preferences");
    expect(buildRouteHash({ view: "rbac", projectId: null })).toBe("#/admin");
    expect(buildRouteHash({ view: "tutorial", projectId: null })).toBe("#/tutorial");
    expect(buildRouteHash({ view: "projects", projectId: "prj-1", step: "exports" })).toBe(
      "#/projects/prj-1/exports"
    );
    expect(
      buildRouteHash({
        view: "projects",
        projectId: "prj-1",
        step: "synthesize",
        lens: "database_architect",
      })
    ).toBe("#/projects/prj-1/lens/database_architect");
    expect(parseRouteHash("#/projects/prj-1/lens/database_architect")).toEqual({
      view: "projects",
      projectId: "prj-1",
      step: "synthesize",
      lens: "database_architect",
    });
    expect(parseRouteHash("#/templates")).toEqual({ view: "templates", projectId: null });
    expect(parseRouteHash("#/observability")).toEqual({ view: "observability", projectId: null });
    expect(parseRouteHash("#/preferences")).toEqual({ view: "preferences", projectId: null });
    expect(parseRouteHash("#/admin")).toEqual({ view: "rbac", projectId: null });
    expect(parseRouteHash("#/tutorial")).toEqual({ view: "tutorial", projectId: null });
    expect(parseRouteHash("#/projects")).toEqual({ view: "projects", projectId: null });
    expect(parseRouteHash("#/projects/prj-1/ontology")).toEqual({
      view: "projects",
      projectId: "prj-1",
      step: "ontology",
    });
    expect(parseRouteHash("#/unknown")).toBeNull();
    expect(parseRouteHash("")).toBeNull();
  });
});
