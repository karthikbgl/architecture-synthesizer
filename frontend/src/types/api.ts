export type Role = "admin" | "architect" | "viewer";

export interface UserPreferences {
  theme: "light" | "dark";
  ui_density: "comfortable" | "compact";
  default_lens: ArchitectureLensId;
  default_diagram_framework: DiagramFramework;
  default_visualizer_3d: Visualizer3DEngine;
  default_output_target: string;
  default_output_format: "json" | "yaml" | "markdown";
  show_chat_dock_by_default: boolean;
}

export interface OntologyRulesConfig {
  enable_llm_enrichment: boolean;
  auto_link_terms: boolean;
  use_map_reduce: boolean;
  min_confidence: number;
}

export interface SystemRuntimeSettings {
  local_mode: boolean;
  require_llm_connectivity_check: boolean;
  default_ontology_engine?: "nvidia_auto_ontology" | "native_graph";
  ontology_rules?: OntologyRulesConfig;
}

export interface UserRecord {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  preferences?: UserPreferences;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserRecord;
}

export type CodeAnalyzerMode = "static_ast" | "treesitter_networkx" | "hybrid";

export interface JsonSchemaProperty {
  type?: string;
  title?: string;
  description?: string;
  default?: unknown;
  anyOf?: Array<{ type?: string }>;
  items?: { type?: string };
}

export interface PluginDescriptor {
  name: string;
  category: string;
  display_name: string;
  description: string;
  version: string;
  config_schema: {
    properties?: Record<string, JsonSchemaProperty>;
    required?: string[];
  };
}

export type PluginCatalog = Record<string, PluginDescriptor[]>;

export interface LLMGuardrailsConfig {
  enabled: boolean;
  enable_ingestion_gate?: boolean;
  enforce_architecture_scope: boolean;
  block_prompt_injection: boolean;
  redact_pii_and_secrets: boolean;
  enable_context_gate?: boolean;
  context_confidence_threshold?: number;
  max_context_chars?: number;
  require_grounding_citations: boolean;
  fallback_on_output_fail?: boolean;
  response_format_policy: "structured_concise" | "strict_grounded" | "freeform";
  max_response_chars: number;
  blocked_topics: string[];
}

export interface GuardrailReport {
  enabled: boolean;
  status: "passed" | "redacted" | "blocked" | string;
  violations: string[];
  redactions: string[];
  grounded_entities: string[];
  truncated: boolean;
}

export type DiagramFramework =
  | "c4"
  | "togaf"
  | "bian"
  | "finos_calm"
  | "archimate"
  | "fsi_payments";

export type Visualizer3DEngine = "orbis" | "mindwalk" | "treesitter_networkx";
export type DiagramDetailLevel = "simple" | "balanced" | "detailed";

export interface DiagramStyleConfig {
  framework: DiagramFramework;
  layout_direction: "TB" | "LR";
  show_trust_boundaries: boolean;
  show_edge_labels: boolean;
  show_technology_badges: boolean;
  show_controls_overlay: boolean;
  visualizer_3d?: Visualizer3DEngine;
  detail_level?: DiagramDetailLevel;
}

export interface ProjectConfig {
  output_target: string;
  output_format: string;
  llm_provider: string;
  llm_config: Record<string, unknown>;
  ontology_engine: string;
  ontology_config: Record<string, unknown>;
  eval_engine: string;
  eval_config: Record<string, unknown>;
  template_id?: string | null;
  telemetry_provider?: string;
  telemetry_config?: Record<string, unknown>;
  guardrail_provider?: string;
  guardrail_config?: Record<string, unknown>;
  guardrails?: LLMGuardrailsConfig;
  diagram_config?: DiagramStyleConfig;
  artifact_storage_provider?: string;
  artifact_storage_config?: Record<string, unknown>;
}

export interface WorkflowNodeSpec {
  id: string;
  stage: string;
  prompt_template?: string;
  next_node?: string | null;
  on_validation_error?: string | null;
}

export type ReadChannel = "code" | "document" | "diagram" | "conversation";

export interface ProcessedArtifactSummary {
  title: string;
  artifact_type: string;
  read_channel?: ReadChannel | string;
  read_method?: string;
  plugin_name: string;
  location: string;
  char_count: number;
  source_id: string;
}

export interface ReadChannelStats {
  count: number;
  char_count: number;
  methods: string[];
  plugins: string[];
  titles: string[];
}

export interface ReadProfile {
  total_artifacts: number;
  dominant_channel: string;
  selected_channels: string[];
  recommended_output_target: string;
  recommendation_reason: string;
  channels: Record<string, ReadChannelStats>;
}

export interface ProjectTemplateRecord {
  id: string;
  name: string;
  description: string;
  orchestrator: "langgraph" | "langchain";
  tags: string[];
  system_prompt: string;
  workflow_nodes: WorkflowNodeSpec[];
  default_config: ProjectConfig;
  is_builtin: boolean;
  created_by: string;
}

export interface SpanRecord {
  id: string;
  name: string;
  span_type: string;
  model?: string | null;
  provider?: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  status: string;
}

export interface TraceScore {
  name: string;
  value: number;
  comment: string;
}

export interface TraceRecord {
  id: string;
  name: string;
  project_id?: string | null;
  template_id?: string | null;
  orchestrator?: string | null;
  llm_provider?: string | null;
  llm_model?: string | null;
  status: string;
  latency_ms: number;
  total_tokens: number;
  spans: SpanRecord[];
  scores: TraceScore[];
  tags: string[];
  langfuse_synced: boolean;
}

export interface ObservabilityDashboard {
  telemetry_provider: string;
  langfuse_host?: string | null;
  langfuse_configured: boolean;
  langfuse_sdk_installed: boolean;
  total_traces: number;
  total_generations: number;
  total_tokens: number;
  avg_latency_ms: number;
  error_rate: number;
  avg_scores: Record<string, number>;
  by_provider: Record<string, number>;
  by_template: Record<string, number>;
  recent_traces: TraceRecord[];
}

export interface ProjectRecord {
  id: string;
  name: string;
  description: string;
  owner_id: string;
  config: ProjectConfig;
}

export interface SourceRecord {
  id: string;
  project_id: string;
  plugin_name: string;
  label: string;
  config: Record<string, unknown>;
}

export interface ChatMessageRecord {
  id: string;
  project_id: string;
  sender: "user" | "assistant" | "system";
  content: string;
  metadata?: {
    guardrails?: GuardrailReport;
    [key: string]: unknown;
  };
}

export type DriftStatus =
  | "confirmed"
  | "undocumented_reality"
  | "documentation_drift"
  | "unverified";

export interface DriftFinding {
  entity_id: string;
  entity_name: string;
  kind: string;
  status: DriftStatus;
  summary: string;
  code_evidence: string[];
  doc_evidence: string[];
  potentially_stale_docs?: string[];
}

export interface ArchitectureDriftReport {
  confirmed_count: number;
  undocumented_reality_count: number;
  documentation_drift_count: number;
  unverified_count: number;
  drift_score: number;
  findings: DriftFinding[];
}

export interface ControlFlowNode {
  id: string;
  label: string;
  kind: string;
  line_start: number;
  line_end: number;
  calls: string[];
}

export interface ControlFlowEdge {
  source: string;
  target: string;
  label: string;
}

export interface ControlFlowGraph {
  entity_id: string;
  entity_name: string;
  source_path: string;
  language: string;
  nodes: ControlFlowNode[];
  edges: ControlFlowEdge[];
  mermaid: string;
  cyclomatic_complexity: number;
  branch_count: number;
  loop_count: number;
  exception_handlers: number;
  io_in_loop_warnings: string[];
}

export interface EntityDeepDiveReport {
  entity_id: string;
  entity_name: string;
  source_path: string;
  summary: string;
  business_logic: string[];
  state_transitions: string[];
  error_handling: string[];
  risks_and_hotspots: string[];
  callers: string[];
  callees: string[];
  cfg: ControlFlowGraph | null;
}

export interface OntologyEntity {
  id: string;
  name: string;
  kind: string;
  description: string;
  technology: string;
  certified: boolean;
  confidence: number;
  provenance?: string[];
  code_evidence?: string[];
  doc_evidence?: string[];
  drift_status?: DriftStatus;
  tags?: string[];
  attributes?: Record<string, unknown>;
}

export interface OntologyRelation {
  id: string;
  source_id: string;
  target_id: string;
  predicate: string;
  protocol: string;
}

export interface BusinessTerm {
  id: string;
  term: string;
  definition: string;
  certified: boolean;
}

export interface ArchitectureOntology {
  project_id: string;
  project_name: string;
  version: number;
  engine: string;
  entities: OntologyEntity[];
  relations: OntologyRelation[];
  business_terms: BusinessTerm[];
  metadata: Record<string, unknown>;
}

export interface OntologyValidationReport {
  is_valid: boolean;
  entity_count: number;
  relation_count: number;
  term_count: number;
  certified_ratio: number;
  errors: string[];
  warnings: string[];
}

export interface DualArmBenchmarkReport {
  engine: string;
  total_cases: number;
  control_avg_score: number;
  treatment_avg_score: number;
  score_delta: number;
}

export interface RetrievalReport {
  engine: string;
  total_queries: number;
  precision_at_k: number;
  recall_at_k: number;
  mrr: number;
}

export interface ArchitectureGraphNode {
  id: string;
  name: string;
  kind: string;
  technology?: string;
  description?: string;
  parent_id?: string | null;
  certified?: boolean;
  provenance?: string[];
  code_evidence?: string[];
  doc_evidence?: string[];
  drift_status?: DriftStatus;
  metadata?: Record<string, unknown>;
}

export interface ArchitectureGraphEdge {
  id: string;
  source_id: string;
  target_id: string;
  predicate: string;
  protocol?: string;
}

export interface ModuleSummary {
  name: string;
  kind: string;
  technology: string;
  role_summary: string;
  source_files: string[];
}

export type ArchitectureLensId =
  | "enterprise_architect"
  | "solution_architect"
  | "database_architect"
  | "security_architect"
  | "data_architect"
  | "information_architect"
  | "infrastructure_architect"
  | "cloud_platform_architect"
  | "frontend_architect"
  | "backend_architect"
  | "event_driven_architect"
  | "api_integration_architect"
  | "ai_ml_architect"
  | "devops_observability_architect";

export interface LensClassificationItem {
  lens_id: ArchitectureLensId;
  category: string;
  title: string;
  applicable: boolean;
  priority: "primary" | "secondary" | "not_applicable";
  rationale: string;
  source: string;
}

export interface DomainEstimateItem {
  domain_name: string;
  sub_domains: string[];
  services?: string[];
  microservices?: string[];
  baits_domain: string;
  architectural_style: string;
  rationale?: string;
  source: string;
}

export interface LensClassificationReport {
  category: string;
  categories?: string[];
  classified_by: string;
  applicable_count: number;
  total_lenses: number;
  lenses: LensClassificationItem[];
  domain_estimates?: DomainEstimateItem[];
  entity_tiers?: Record<string, string>;
}

export interface ArchitectureLensProfile {
  id: ArchitectureLensId;
  category?: string;
  title: string;
  tagline: string;
  diagram_framework: DiagramFramework;
  recommended_target: string;
  recommended_format: string;
  focus_areas: string[];
}

export interface ServiceDomainSummary {
  service_id: string;
  service_name: string;
  boundary_path: string;
  boundary_signals: string[];
  technology: string;
  core_business_problem: string;
  exposed_apis: string[];
  published_events: string[];
  consumed_apis: string[];
  subscribed_events: string[];
  owned_data_entities: string[];
  depends_on_services: string[];
  anchor_docs: string[];
  internal_coupling_ratio: number;
}

export interface AlignmentDiagnosis {
  subject: string;
  diagnosis: "aligned_bounded_context" | "scattered_domain" | "overloaded_service" | "leaky_abstraction" | string;
  severity: "info" | "warning" | "high" | string;
  physical_folders: string[];
  business_domains: string[];
  evidence: string[];
  recommendation: string;
}

export interface DualLensSummary {
  tech_lens: {
    topology_style: string;
    top_level_folders: string[];
    dominant_patterns: Record<string, number>;
    anemic_models: string[];
    god_objects: string[];
    extracted_classes: number;
  };
  business_domain_lens: {
    domains: Array<{
      domain_name: string;
      business_problem: string;
      primary_actor: string;
      core_nouns: string[];
      physical_folders: string[];
    }>;
    ubiquitous_nouns: string[];
  };
  alignment_matrix: {
    alignment_score: number;
    aligned_count: number;
    scattered_domains: number;
    overloaded_services: number;
    leaky_abstraction_count: number;
    diagnostics: AlignmentDiagnosis[];
    summary_notes: string[];
  };
}

export interface DomainMapSummary {
  pipeline: string;
  total_files_scanned: number;
  noise_files_filtered: number;
  compression_ratio: number;
  anchor_artifacts: string[];
  service_count: number;
  services: ServiceDomainSummary[];
  dual_lens?: DualLensSummary;
}

export interface ApplicationSummary {
  project_name: string;
  primary_purpose: string;
  executive_summary: string;
  tech_stack: string[];
  capabilities: string[];
  key_workflows: string[];
  security_and_compliance: string[];
  module_summaries: ModuleSummary[];
  domain_map?: DomainMapSummary;
  lens_id?: ArchitectureLensId;
  lens_title?: string;
  lens_tagline?: string;
  lens_insights?: string[];
}

export interface SynthesizedArtifactsBundle {
  diagram_config?: DiagramStyleConfig;
  architecture_lens?: ArchitectureLensProfile;
  application_summary?: ApplicationSummary;
  mermaid_diagram: string;
  markdown_blueprint: string;
  graph_nodes: ArchitectureGraphNode[];
  graph_edges: ArchitectureGraphEdge[];
  drift_report?: ArchitectureDriftReport;
  fact_manifest?: Record<string, unknown>;
}

export interface StoragePublication {
  provider: string;
  location: string;
  uri: string;
  files: string[];
}

export interface ChatModifyArtifactResponse {
  run: SynthesisRunRecord;
  messages: ChatMessageRecord[];
  changes: string[];
}

export interface SynthesisRunRecord {
  id: string;
  project_id: string;
  output_target: string;
  output_format: string;
  ontology_engine: string;
  llm_provider: string;
  rendered_output: string;
  validation_errors: string[];
  is_valid: boolean;
  summary: Record<string, unknown>;
}
