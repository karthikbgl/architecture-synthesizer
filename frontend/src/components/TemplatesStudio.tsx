import React, { useMemo, useState } from "react";
import type { ApiClient } from "../api/client";
import type {
  PluginCatalog,
  ProjectConfig,
  ProjectRecord,
  ProjectTemplateRecord,
  WorkflowNodeSpec,
} from "../types/api";
import { buildSchemaDefaults } from "../utils/format";
import { JourneyBuilder } from "./JourneyBuilder";
import { PluginConfigForm } from "./PluginConfigForm";

const DEFAULT_JOURNEY_NODES: WorkflowNodeSpec[] = [
  { id: "ingest", stage: "ingest", next_node: "discover" },
  { id: "discover", stage: "discover_ontology", next_node: "ground" },
  { id: "ground", stage: "ground_ontology", next_node: "render" },
  { id: "render", stage: "render", next_node: "validate" },
  { id: "validate", stage: "validate", next_node: null, on_validation_error: "discover" },
];

interface TemplatesStudioProps {
  api: ApiClient;
  plugins: PluginCatalog;
  templates: ProjectTemplateRecord[];
  editable: boolean;
  canAuthor?: boolean;
  onTemplatesChange: (next: ProjectTemplateRecord[]) => void;
  onProjectSpunOff: (project: ProjectRecord) => void;
}

export const TemplatesStudio: React.FC<TemplatesStudioProps> = ({
  api,
  plugins,
  templates,
  editable,
  canAuthor = editable,
  onTemplatesChange,
  onProjectSpunOff,
}) => {
  const [spinNames, setSpinNames] = useState<Record<string, string>>({});
  const [tplName, setTplName] = useState("");
  const [tplDesc, setTplDesc] = useState("");
  const [orchestrator, setOrchestrator] = useState<"langgraph" | "langchain">("langgraph");
  const [target, setTarget] = useState("calm");
  const [format, setFormat] = useState("yaml");
  const [llmProvider, setLlmProvider] = useState("mock");
  const [llmConfig, setLlmConfig] = useState<Record<string, unknown>>({});
  const [journeyNodes, setJourneyNodes] = useState<WorkflowNodeSpec[]>(DEFAULT_JOURNEY_NODES);
  const [notice, setNotice] = useState<string | null>(null);

  const llmDescriptors = useMemo(() => plugins.llm ?? [], [plugins.llm]);
  const activeLlmDesc = useMemo(
    () => llmDescriptors.find((d) => d.name === llmProvider),
    [llmDescriptors, llmProvider]
  );

  const handleCreateTemplate = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    if (!tplName.trim()) return;
    const defaultConfig: ProjectConfig = {
      output_target: target,
      output_format: format,
      llm_provider: llmProvider,
      llm_config: llmConfig,
      ontology_engine: "native_graph",
      ontology_config: {},
      eval_engine: "nvidia_auto_ontology_eval",
      eval_config: {},
      telemetry_provider: "langfuse",
      telemetry_config: {},
    };
    const created = await api.createTemplate({
      name: tplName,
      description: tplDesc,
      orchestrator,
      default_config: defaultConfig,
      workflow_nodes: journeyNodes,
    });
    onTemplatesChange([...templates, created]);
    setTplName("");
    setTplDesc("");
    setLlmConfig({});
    setNotice(`Created ${orchestrator} template "${created.name}".`);
  };

  const handleSpinOff = async (tpl: ProjectTemplateRecord): Promise<void> => {
    const projectName = (spinNames[tpl.id] || "").trim() || `${tpl.name} Project`;
    const created = await api.spinOffProject(tpl.id, { name: projectName });
    onProjectSpunOff(created);
  };

  return (
    <section>
      {notice ? <div className="notice">{notice}</div> : null}

      <article>
        <header>
          <h3 style={{ marginBottom: "0.2rem" }}>
            LangGraph &amp; LangChain Project Templates ({templates.length})
          </h3>
          <small className="muted">
            Spin off a ready-to-run project from any blueprint or build a custom journey below.
          </small>
        </header>

        {templates.map((tpl) => (
          <div key={tpl.id} className="list-row">
            <div className="row-between" style={{ marginBottom: "0.4rem" }}>
              <div>
                <strong>{tpl.name}</strong>{" "}
                <span className="pill pill-primary">{tpl.orchestrator}</span>{" "}
                <span className="pill">
                  {tpl.default_config.output_target.toUpperCase()} /{" "}
                  {tpl.default_config.output_format.toUpperCase()}
                </span>{" "}
                <span className="pill">LLM: {tpl.default_config.llm_provider}</span>
                <p className="muted" style={{ marginTop: "0.25rem" }}>
                  {tpl.description}
                </p>
                <small className="muted">
                  Journey: {tpl.workflow_nodes.map((n) => n.id).join(" → ")}
                </small>
              </div>
              {canAuthor && !tpl.is_builtin ? (
                <button
                  type="button"
                  className="outline secondary btn-compact"
                  onClick={async () => {
                    await api.deleteTemplate(tpl.id);
                    onTemplatesChange(templates.filter((t) => t.id !== tpl.id));
                  }}
                >
                  Delete
                </button>
              ) : null}
            </div>

            {editable ? (
              <fieldset role="group" style={{ marginBottom: "0.25rem" }}>
                <input
                  aria-label={`New project name for ${tpl.name}`}
                  placeholder={`New project name (from ${tpl.name})`}
                  value={spinNames[tpl.id] ?? ""}
                  onChange={(e) => setSpinNames({ ...spinNames, [tpl.id]: e.target.value })}
                />
                <button type="button" onClick={() => void handleSpinOff(tpl)}>
                  Spin Off Project
                </button>
              </fieldset>
            ) : null}
          </div>
        ))}
      </article>

      {canAuthor ? (
        <article>
          <header>
            <h3 style={{ marginBottom: 0 }}>Create Custom Template (Super Admin)</h3>
          </header>
          <form onSubmit={(e) => void handleCreateTemplate(e)}>
            <div className="grid">
              <input
                placeholder="Template name"
                value={tplName}
                onChange={(e) => setTplName(e.target.value)}
                required
              />
              <input
                placeholder="Template description"
                value={tplDesc}
                onChange={(e) => setTplDesc(e.target.value)}
              />
            </div>

            <div className="grid">
              <select
                aria-label="Template Orchestrator"
                value={orchestrator}
                onChange={(e) => setOrchestrator(e.target.value as "langgraph" | "langchain")}
              >
                <option value="langgraph">LangGraph StateGraph</option>
                <option value="langchain">LangChain Chain</option>
              </select>
              <select
                aria-label="Template Output Target"
                value={target}
                onChange={(e) => setTarget(e.target.value)}
              >
                <option value="calm">FINOS CALM</option>
                <option value="c4">C4 Model</option>
                <option value="structurizr">Structurizr</option>
                <option value="ontology_graph">Ontology JSON-LD</option>
              </select>
              <select
                aria-label="Template Output Format"
                value={format}
                onChange={(e) => setFormat(e.target.value)}
              >
                <option value="yaml">YAML</option>
                <option value="json">JSON</option>
                <option value="markdown">Markdown (.md)</option>
              </select>
              <select
                aria-label="Template LLM Provider"
                value={llmProvider}
                onChange={(e) => {
                  const next = e.target.value;
                  setLlmProvider(next);
                  const desc = llmDescriptors.find((d) => d.name === next);
                  setLlmConfig(buildSchemaDefaults(desc?.config_schema.properties));
                }}
              >
                {llmDescriptors.map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.display_name}
                  </option>
                ))}
              </select>
            </div>

            <JourneyBuilder
              orchestrator={orchestrator}
              nodes={journeyNodes}
              onChange={setJourneyNodes}
            />

            {activeLlmDesc ? (
              <details open>
                <summary>Default LLM Configuration ({activeLlmDesc.display_name})</summary>
                <PluginConfigForm
                  descriptor={activeLlmDesc}
                  value={llmConfig}
                  onChange={setLlmConfig}
                />
              </details>
            ) : null}

            <button type="submit">Save Template</button>
          </form>
        </article>
      ) : null}
    </section>
  );
};
