import type {
  ArchitectureOntology,
  ChatMessageRecord,
  ChatModifyArtifactResponse,
  ControlFlowGraph,
  DualArmBenchmarkReport,
  EntityDeepDiveReport,
  LensClassificationReport,
  ObservabilityDashboard,
  OntologyValidationReport,
  PluginCatalog,
  PluginDescriptor,
  ProjectConfig,
  ProjectRecord,
  ProjectTemplateRecord,
  RetrievalReport,
  Role,
  SourceRecord,
  SynthesisRunRecord,
  SystemRuntimeSettings,
  TokenResponse,
  TraceRecord,
  UserPreferences,
  UserRecord,
} from "../types/api";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export class ApiClient {
  private baseUrl: string;
  private tokenGetter: () => string | null;

  constructor(baseUrl: string, tokenGetter: () => string | null) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.tokenGetter = tokenGetter;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    const token = this.tokenGetter();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const res = await fetch(`${this.baseUrl}${path}`, { ...init, headers });
    if (!res.ok) {
      let message = `HTTP ${res.status}`;
      try {
        const errBody = (await res.json()) as { detail?: string };
        if (errBody.detail) {
          message = errBody.detail;
        }
      } catch {
        // Fallback to status text
      }
      throw new ApiError(message, res.status);
    }
    if (res.status === 204) {
      return undefined as T;
    }
    return (await res.json()) as T;
  }

  // Auth
  register(email: string, full_name: string, password: string, role: Role): Promise<UserRecord> {
    return this.request("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, full_name, password, role }),
    });
  }

  login(
    email: string,
    password: string,
    provider = "local",
    provider_config?: Record<string, unknown>
  ): Promise<TokenResponse> {
    return this.request("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({
        email,
        password,
        provider,
        ...(provider_config ? { provider_config } : {}),
      }),
    });
  }

  listIdentityProviders(): Promise<PluginDescriptor[]> {
    return this.request("/api/v1/auth/providers");
  }

  me(): Promise<UserRecord> {
    return this.request("/api/v1/auth/me");
  }

  getPreferences(): Promise<UserPreferences> {
    return this.request("/api/v1/auth/me/preferences");
  }

  updatePreferences(preferences: UserPreferences): Promise<UserRecord> {
    return this.request("/api/v1/auth/me/preferences", {
      method: "PATCH",
      body: JSON.stringify(preferences),
    });
  }

  listUsers(): Promise<UserRecord[]> {
    return this.request("/api/v1/auth/users");
  }

  updateUserRole(userId: string, role: Role): Promise<UserRecord> {
    return this.request(`/api/v1/auth/users/${userId}/role`, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    });
  }

  adminUpdateUser(
    userId: string,
    payload: {
      email?: string;
      full_name?: string;
      role?: Role;
      is_active?: boolean;
      password?: string;
    }
  ): Promise<UserRecord> {
    return this.request(`/api/v1/auth/users/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  adminDeleteUser(userId: string): Promise<void> {
    return this.request(`/api/v1/auth/users/${userId}`, {
      method: "DELETE",
    });
  }

  getSystemSettings(): Promise<SystemRuntimeSettings> {
    return this.request("/api/v1/auth/settings");
  }

  updateSystemSettings(payload: SystemRuntimeSettings): Promise<SystemRuntimeSettings> {
    return this.request("/api/v1/auth/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  testLlmConnection(
    llm_provider: string,
    llm_config: Record<string, unknown>
  ): Promise<{ ok: boolean; provider: string; message: string }> {
    return this.request("/api/v1/auth/settings/test-llm", {
      method: "POST",
      body: JSON.stringify({ llm_provider, llm_config }),
    });
  }

  // Plugins
  listPlugins(): Promise<PluginCatalog> {
    return this.request("/api/v1/plugins");
  }

  // Projects
  listProjects(): Promise<ProjectRecord[]> {
    return this.request("/api/v1/projects");
  }

  createProject(name: string, description: string, config: ProjectConfig): Promise<ProjectRecord> {
    return this.request("/api/v1/projects", {
      method: "POST",
      body: JSON.stringify({ name, description, config }),
    });
  }

  updateProject(projectId: string, config: ProjectConfig): Promise<ProjectRecord> {
    return this.request(`/api/v1/projects/${projectId}`, {
      method: "PATCH",
      body: JSON.stringify({ config }),
    });
  }

  deleteProject(projectId: string): Promise<void> {
    return this.request(`/api/v1/projects/${projectId}`, {
      method: "DELETE",
    });
  }

  // Sources
  listSources(projectId: string): Promise<SourceRecord[]> {
    return this.request(`/api/v1/projects/${projectId}/sources`);
  }

  attachSource(
    projectId: string,
    plugin_name: string,
    label: string,
    config: Record<string, unknown>
  ): Promise<SourceRecord> {
    return this.request(`/api/v1/projects/${projectId}/sources`, {
      method: "POST",
      body: JSON.stringify({ plugin_name, label, config }),
    });
  }

  uploadSourceFile(projectId: string, file: File, caption: string): Promise<SourceRecord> {
    const form = new FormData();
    form.append("file", file);
    form.append("caption", caption);
    return this.request(`/api/v1/projects/${projectId}/sources/upload`, {
      method: "POST",
      body: form,
    });
  }

  updateSource(
    projectId: string,
    sourceId: string,
    payload: { label?: string; config?: Record<string, unknown> }
  ): Promise<SourceRecord> {
    return this.request(`/api/v1/projects/${projectId}/sources/${sourceId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  deleteSource(projectId: string, sourceId: string): Promise<void> {
    return this.request(`/api/v1/projects/${projectId}/sources/${sourceId}`, {
      method: "DELETE",
    });
  }

  // Chat
  listChat(projectId: string): Promise<ChatMessageRecord[]> {
    return this.request(`/api/v1/projects/${projectId}/chat`);
  }

  sendChat(projectId: string, content: string): Promise<ChatMessageRecord[]> {
    return this.request(`/api/v1/projects/${projectId}/chat`, {
      method: "POST",
      body: JSON.stringify({ content }),
    });
  }

  // Ontology
  getOntology(projectId: string): Promise<ArchitectureOntology> {
    return this.request(`/api/v1/projects/${projectId}/ontology`);
  }

  buildOntology(projectId: string, engine_override?: string): Promise<ArchitectureOntology> {
    return this.request(`/api/v1/projects/${projectId}/ontology/build`, {
      method: "POST",
      body: JSON.stringify({ engine_override }),
    });
  }

  validateOntology(projectId: string): Promise<OntologyValidationReport> {
    return this.request(`/api/v1/projects/${projectId}/ontology/validate`);
  }

  certifyEntity(
    projectId: string,
    entityId: string,
    certified = true
  ): Promise<ArchitectureOntology> {
    return this.request(`/api/v1/projects/${projectId}/ontology/entities/${entityId}/certify`, {
      method: "POST",
      body: JSON.stringify({ certified }),
    });
  }

  certifyEntitiesBatch(
    projectId: string,
    entityIds: string[],
    certified = true
  ): Promise<ArchitectureOntology> {
    return this.request(`/api/v1/projects/${projectId}/ontology/entities/certify-batch`, {
      method: "POST",
      body: JSON.stringify({ entity_ids: entityIds, certified }),
    });
  }

  addBusinessTerm(
    projectId: string,
    term: string,
    definition: string
  ): Promise<ArchitectureOntology> {
    return this.request(`/api/v1/projects/${projectId}/ontology/terms`, {
      method: "POST",
      body: JSON.stringify({ term, definition, certified: true }),
    });
  }

  nvidiaReadiness(projectId: string): Promise<Record<string, unknown>> {
    return this.request(`/api/v1/projects/${projectId}/ontology/nvidia/readiness`);
  }

  getEntityCfg(projectId: string, entityId: string): Promise<ControlFlowGraph> {
    return this.request(
      `/api/v1/projects/${projectId}/ontology/entities/${encodeURIComponent(entityId)}/cfg`
    );
  }

  deepDiveEntity(projectId: string, entityId: string): Promise<EntityDeepDiveReport> {
    return this.request(
      `/api/v1/projects/${projectId}/ontology/entities/${encodeURIComponent(entityId)}/deep-dive`,
      { method: "POST" }
    );
  }

  // Evals
  runDualArmEval(projectId: string, engine_override?: string): Promise<DualArmBenchmarkReport> {
    return this.request(`/api/v1/projects/${projectId}/eval/dual-arm`, {
      method: "POST",
      body: JSON.stringify({ engine_override }),
    });
  }

  runRetrievalEval(projectId: string, engine_override?: string): Promise<RetrievalReport> {
    return this.request(`/api/v1/projects/${projectId}/eval/retrieval`, {
      method: "POST",
      body: JSON.stringify({ engine_override }),
    });
  }

  // Synthesis
  synthesize(
    projectId: string,
    output_target?: string,
    output_format?: string,
    options?: {
      read_channels?: string[];
      auto_select_target?: boolean;
      force_regenerate?: boolean;
      architecture_lens?: string;
      code_analyzer?: string;
    }
  ): Promise<SynthesisRunRecord> {
    return this.request(`/api/v1/projects/${projectId}/synthesis`, {
      method: "POST",
      body: JSON.stringify({
        output_target,
        output_format,
        rebuild_ontology: true,
        read_channels: options?.read_channels,
        auto_select_target: options?.auto_select_target ?? false,
        force_regenerate: options?.force_regenerate ?? false,
        architecture_lens: options?.architecture_lens,
        code_analyzer: options?.code_analyzer,
      }),
    });
  }

  classifyLenses(projectId: string): Promise<LensClassificationReport> {
    return this.request(`/api/v1/projects/${projectId}/synthesis/classify-lenses`, {
      method: "POST",
    });
  }

  synthesizeAllLenses(
    projectId: string,
    output_target?: string,
    output_format?: string,
    options?: {
      read_channels?: string[];
      auto_select_target?: boolean;
      force_regenerate?: boolean;
      code_analyzer?: string;
    }
  ): Promise<SynthesisRunRecord[]> {
    return this.request(`/api/v1/projects/${projectId}/synthesis/all-lenses`, {
      method: "POST",
      body: JSON.stringify({
        output_target,
        output_format,
        rebuild_ontology: true,
        read_channels: options?.read_channels,
        auto_select_target: options?.auto_select_target ?? false,
        force_regenerate: options?.force_regenerate ?? false,
        code_analyzer: options?.code_analyzer,
      }),
    });
  }

  listRuns(projectId: string): Promise<SynthesisRunRecord[]> {
    return this.request(`/api/v1/projects/${projectId}/synthesis/runs`);
  }

  updateRunArtifacts(
    projectId: string,
    runId: string,
    payload: {
      rendered_output?: string;
      markdown_blueprint?: string;
      mermaid_diagram?: string;
    }
  ): Promise<SynthesisRunRecord> {
    return this.request(`/api/v1/projects/${projectId}/synthesis/runs/${runId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  chatEditArtifact(
    projectId: string,
    runId: string,
    instruction: string,
    target_section = "all"
  ): Promise<ChatModifyArtifactResponse> {
    return this.request(`/api/v1/projects/${projectId}/synthesis/runs/${runId}/chat-edit`, {
      method: "POST",
      body: JSON.stringify({ instruction, target_section }),
    });
  }

  publishRunArtifacts(
    projectId: string,
    runId: string,
    provider_override?: string
  ): Promise<SynthesisRunRecord> {
    return this.request(`/api/v1/projects/${projectId}/synthesis/runs/${runId}/publish`, {
      method: "POST",
      body: JSON.stringify({ provider_override }),
    });
  }

  // Templates (LangGraph / LangChain)
  listTemplates(): Promise<ProjectTemplateRecord[]> {
    return this.request("/api/v1/templates");
  }

  createTemplate(payload: {
    name: string;
    description: string;
    orchestrator: "langgraph" | "langchain";
    default_config: ProjectConfig;
    workflow_nodes?: Array<{
      id: string;
      stage: string;
      prompt_template?: string;
      next_node?: string | null;
      on_validation_error?: string | null;
    }>;
    system_prompt?: string;
    tags?: string[];
  }): Promise<ProjectTemplateRecord> {
    return this.request("/api/v1/templates", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  deleteTemplate(templateId: string): Promise<void> {
    return this.request(`/api/v1/templates/${templateId}`, { method: "DELETE" });
  }

  spinOffProject(
    templateId: string,
    payload: {
      name: string;
      description?: string;
      llm_provider?: string;
      llm_config?: Record<string, unknown>;
    }
  ): Promise<ProjectRecord> {
    return this.request(`/api/v1/templates/${templateId}/spin-off`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  // Langfuse Observability Dashboard
  getObservabilityDashboard(projectId?: string): Promise<ObservabilityDashboard> {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
    return this.request(`/api/v1/observability/dashboard${query}`);
  }

  listTraces(projectId?: string): Promise<TraceRecord[]> {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
    return this.request(`/api/v1/observability/traces${query}`);
  }
}
