import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ApiClient } from "../api/client";
import { ApiKeyHelp } from "../components/ApiKeyHelp";
import {
  ARCHITECTURE_LENSES,
  ArchitectureLensPanel,
  BAITS_DOMAINS,
} from "../components/ArchitectureLensPanel";
import { DEFAULT_DIAGRAM_CONFIG, DiagramConfigPanel } from "../components/DiagramConfigPanel";
import { DomainMappingView } from "../components/DomainMappingView";
import { GenerationProgress } from "../components/GenerationProgress";
import { DEFAULT_GUARDRAILS, GuardrailsPanel } from "../components/GuardrailsPanel";
import { LangfuseDashboard } from "../components/LangfuseDashboard";
import { OntologyEvalPanel } from "../components/OntologyEvalPanel";
import { OutputPreview } from "../components/OutputPreview";
import { PluginConfigForm } from "../components/PluginConfigForm";
import type {
  ArchitectureLensId,
  ArchitectureOntology,
  ChatMessageRecord,
  CodeAnalyzerMode,
  LensClassificationReport,
  PluginCatalog,
  ProjectConfig,
  ProjectRecord,
  ProjectTemplateRecord,
  ReadChannel,
  SourceRecord,
  SynthesisRunRecord,
  UserPreferences,
} from "../types/api";
import { buildSchemaDefaults } from "../utils/format";
import type { WorkspaceStep } from "../utils/router";

const ALL_READ_CHANNELS: Array<{ key: ReadChannel; label: string }> = [
  { key: "code", label: "Code" },
  { key: "document", label: "Docs & Wikis" },
  { key: "diagram", label: "Diagrams" },
  { key: "conversation", label: "Chat" },
];

const PANE_WIDTHS_KEY = "archsynth.paneWidths";
const DEFAULT_LEFT_WIDTH = 235;
const DEFAULT_RIGHT_WIDTH = 360;

function loadPaneWidths(): { left: number; right: number } {
  try {
    const raw = window.localStorage.getItem(PANE_WIDTHS_KEY);
    if (!raw) return { left: DEFAULT_LEFT_WIDTH, right: DEFAULT_RIGHT_WIDTH };
    const parsed = JSON.parse(raw) as { left?: number; right?: number };
    return {
      left: Math.min(380, Math.max(180, Number(parsed.left) || DEFAULT_LEFT_WIDTH)),
      right: Math.min(620, Math.max(260, Number(parsed.right) || DEFAULT_RIGHT_WIDTH)),
    };
  } catch {
    return { left: DEFAULT_LEFT_WIDTH, right: DEFAULT_RIGHT_WIDTH };
  }
}

const JOURNEY_STEPS: Array<{
  id: WorkspaceStep;
  ariaLabel: string;
  title: string;
  subtitle: string;
  adminOnly?: boolean;
}> = [
  { id: "sources", ariaLabel: "Sources", title: "1. Connect Sources", subtitle: "Repos, docs, diagrams" },
  { id: "ontology", ariaLabel: "Ontology", title: "2. Build Ontology", subtitle: "Discover, graph & eval" },
  {
    id: "synthesize",
    ariaLabel: "Architecture Lens",
    title: "3. Architecture Lens",
    subtitle: "TOGAF BAITS domains & lenses",
  },
  {
    id: "exports",
    ariaLabel: "Specs & Export",
    title: "4. Specs & Export",
    subtitle: "Structurizr, CALM, C4 · JSON, YAML, MD",
  },
  { id: "observability", ariaLabel: "Observability", title: "5. Monitor & Telemetry", subtitle: "Traces & guardrail scores" },
  {
    id: "config",
    ariaLabel: "Config",
    title: "Super Admin · Config",
    subtitle: "LLM, guardrails & template settings",
    adminOnly: true,
  },
];

interface ProjectWorkspaceProps {
  api: ApiClient;
  project: ProjectRecord;
  plugins: PluginCatalog;
  templates: ProjectTemplateRecord[];
  editable: boolean;
  isSuperAdmin?: boolean;
  localMode?: boolean;
  initialStep?: WorkspaceStep;
  initialLens?: ArchitectureLensId;
  onRouteChange?: (step: WorkspaceStep, lens: ArchitectureLensId) => void;
  userPreferences?: UserPreferences;
  onProjectUpdated: (proj: ProjectRecord) => void;
  onBack: () => void;
}

export const ProjectWorkspacePage: React.FC<ProjectWorkspaceProps> = ({
  api,
  project,
  plugins,
  templates,
  editable,
  isSuperAdmin = false,
  localMode = true,
  initialStep = "sources",
  initialLens,
  onRouteChange,
  userPreferences,
  onProjectUpdated,
  onBack,
}) => {
  const [step, setStep] = useState<WorkspaceStep>(initialStep);
  const [messages, setMessages] = useState<ChatMessageRecord[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [sources, setSources] = useState<SourceRecord[]>([]);
  const [expandedSourceIds, setExpandedSourceIds] = useState<Set<string>>(() => new Set());
  const [editingSourceId, setEditingSourceId] = useState<string | null>(null);
  const [editSourceLabel, setEditSourceLabel] = useState("");
  const [editSourceCfg, setEditSourceCfg] = useState<Record<string, unknown>>({});
  const [isSavingSource, setIsSavingSource] = useState(false);
  const [selectedSourcePlugin, setSelectedSourcePlugin] = useState("local_folder");
  const [sourceLabel, setSourceLabel] = useState("");
  const [sourceCfg, setSourceCfg] = useState<Record<string, unknown>>({});
  const [isUploadingFile, setIsUploadingFile] = useState(false);
  const [ontology, setOntology] = useState<ArchitectureOntology | null>(null);
  const [runs, setRuns] = useState<SynthesisRunRecord[]>([]);
  const [runsLoaded, setRunsLoaded] = useState(false);
  const [selectedLens, setSelectedLens] = useState<ArchitectureLensId>(
    initialLens ?? userPreferences?.default_lens ?? "solution_architect"
  );

  useEffect(() => {
    onRouteChange?.(step, selectedLens);
  }, [step, selectedLens, onRouteChange]);
  const [showAllRuns, setShowAllRuns] = useState(false);
  const [showChatDock, setShowChatDock] = useState<boolean>(
    userPreferences?.show_chat_dock_by_default ?? true
  );
  const autoGeneratedLensesRef = useRef(false);
  const [selectedChannels, setSelectedChannels] = useState<ReadChannel[]>([
    "code",
    "document",
    "diagram",
    "conversation",
  ]);
  const [codeAnalyzer, setCodeAnalyzer] = useState<CodeAnalyzerMode>(
    (project.config.ontology_config?.code_analyzer as CodeAnalyzerMode | undefined) ?? "static_ast"
  );
  const [draftConfig, setDraftConfig] = useState<ProjectConfig>({
    ...project.config,
    guardrails: { ...DEFAULT_GUARDRAILS, ...(project.config.guardrails ?? {}) },
    diagram_config: { ...DEFAULT_DIAGRAM_CONFIG, ...(project.config.diagram_config ?? {}) },
    artifact_storage_provider: project.config.artifact_storage_provider ?? "local_storage",
    artifact_storage_config: project.config.artifact_storage_config ?? {},
  });
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isSynthesizing, setIsSynthesizing] = useState(false);
  const [synthesizingLabel, setSynthesizingLabel] = useState("");
  const [exportTarget, setExportTarget] = useState<string>(project.config.output_target || "calm");
  const [exportFormat, setExportFormat] = useState<string>(project.config.output_format || "json");
  const [lensClassifications, setLensClassifications] = useState<LensClassificationReport | null>(
    null
  );
  const [isClassifyingLenses, setIsClassifyingLenses] = useState(false);
  const [isSendingChat, setIsSendingChat] = useState(false);
  const [chatTargetRunId, setChatTargetRunId] = useState<string>("");
  const [chatTargetSection, setChatTargetSection] = useState<string>("all");
  const initialWidths = useMemo(() => loadPaneWidths(), []);
  const [leftWidth, setLeftWidth] = useState<number>(initialWidths.left);
  const [rightWidth, setRightWidth] = useState<number>(initialWidths.right);
  const [draggingPane, setDraggingPane] = useState<"left" | "right" | null>(null);

  useEffect(() => {
    try {
      window.localStorage.setItem(
        PANE_WIDTHS_KEY,
        JSON.stringify({ left: leftWidth, right: rightWidth })
      );
    } catch {
      // Ignore storage errors
    }
  }, [leftWidth, rightWidth]);

  useEffect(() => {
    if (!draggingPane) return;
    const handleMove = (e: MouseEvent): void => {
      if (draggingPane === "left") {
        setLeftWidth(Math.min(380, Math.max(180, e.clientX - 24)));
      } else {
        setRightWidth(Math.min(620, Math.max(260, window.innerWidth - e.clientX - 24)));
      }
    };
    const handleUp = (): void => setDraggingPane(null);
    window.addEventListener("mousemove", handleMove);
    window.addEventListener("mouseup", handleUp);
    return () => {
      window.removeEventListener("mousemove", handleMove);
      window.removeEventListener("mouseup", handleUp);
    };
  }, [draggingPane]);

  const sourceDescriptors = useMemo(() => plugins.sources ?? [], [plugins.sources]);
  const activeSourceDesc = useMemo(
    () => sourceDescriptors.find((d) => d.name === selectedSourcePlugin),
    [sourceDescriptors, selectedSourcePlugin]
  );
  const activeLlmDesc = useMemo(
    () => (plugins.llm ?? []).find((d) => d.name === draftConfig.llm_provider),
    [plugins.llm, draftConfig.llm_provider]
  );
  const activeOntologyDesc = useMemo(
    () => (plugins.ontology ?? []).find((d) => d.name === draftConfig.ontology_engine),
    [plugins.ontology, draftConfig.ontology_engine]
  );
  const activeTelemetryDesc = useMemo(
    () =>
      (plugins.telemetry ?? []).find(
        (d) => d.name === (draftConfig.telemetry_provider ?? "langfuse")
      ),
    [plugins.telemetry, draftConfig.telemetry_provider]
  );
  const activeStorageDesc = useMemo(
    () =>
      (plugins.storage ?? []).find(
        (d) => d.name === (draftConfig.artifact_storage_provider ?? "local_storage")
      ),
    [plugins.storage, draftConfig.artifact_storage_provider]
  );
  const activeGuardrailDesc = useMemo(
    () =>
      (plugins.guardrails ?? []).find(
        (d) => d.name === (draftConfig.guardrail_provider ?? "native_guardrails")
      ),
    [plugins.guardrails, draftConfig.guardrail_provider]
  );

  useEffect(() => {
    setRunsLoaded(false);
    autoGeneratedLensesRef.current = false;
    void Promise.all([
      api.listChat(project.id),
      api.listSources(project.id),
      api.getOntology(project.id),
      api.listRuns(project.id),
    ]).then(([c, s, o, r]) => {
      setMessages(c);
      setSources(s);
      setOntology(o);
      setRuns(r);
      setRunsLoaded(true);
    });
  }, [api, project.id]);

  const handleSendChat = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    if (!chatInput.trim() || isSendingChat) return;
    setErrorMsg(null);
    setIsSendingChat(true);
    try {
      if (chatTargetRunId) {
        const res = await api.chatEditArtifact(
          project.id,
          chatTargetRunId,
          chatInput,
          chatTargetSection
        );
        setRuns((prev) => prev.map((r) => (r.id === res.run.id ? res.run : r)));
        setMessages((prev) => [...prev, ...res.messages]);
        const latestOnt = await api.getOntology(project.id);
        setOntology(latestOnt);
        setNotice(
          res.changes.length > 0
            ? `Artifact updated via chat: ${res.changes.join(" ")}`
            : "Chat request processed."
        );
      } else {
        const added = await api.sendChat(project.id, chatInput);
        setMessages((prev) => [...prev, ...added]);
      }
      setChatInput("");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to send message");
    } finally {
      setIsSendingChat(false);
    }
  };

  const handleSaveArtifactEdit = async (
    runId: string,
    payload: {
      rendered_output?: string;
      markdown_blueprint?: string;
      mermaid_diagram?: string;
    }
  ): Promise<void> => {
    setErrorMsg(null);
    try {
      const updated = await api.updateRunArtifacts(project.id, runId, payload);
      setRuns((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setNotice("Artifact edits saved and re-validated.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save artifact changes");
    }
  };

  const handlePublishArtifact = async (runId: string): Promise<void> => {
    setErrorMsg(null);
    try {
      const published = await api.publishRunArtifacts(project.id, runId);
      setRuns((prev) => prev.map((r) => (r.id === published.id ? published : r)));
      const pub = published.summary.storage_publication as { uri?: string; provider?: string } | undefined;
      setNotice(
        pub?.uri
          ? `Published artifacts to ${pub.provider}: ${pub.uri}`
          : "Published architecture artifacts to storage."
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to publish artifacts");
    }
  };

  const handleAttachSource = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    setErrorMsg(null);
    const created = await api.attachSource(
      project.id,
      selectedSourcePlugin,
      sourceLabel || selectedSourcePlugin,
      sourceCfg
    );
    setSources((prev) => [...prev, created]);
    setSourceLabel("");
    setSourceCfg({});
    setNotice(`Attached source ${created.label}.`);
  };

  const handleUploadLocalFile = async (e: React.ChangeEvent<HTMLInputElement>): Promise<void> => {
    const file = e.target.files?.[0];
    if (!file) return;
    setErrorMsg(null);
    setIsUploadingFile(true);
    try {
      const created = await api.uploadSourceFile(project.id, file, file.name);
      setSources((prev) => [...prev, created]);
      setNotice(`Uploaded and attached ${created.label}.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to upload file");
    } finally {
      setIsUploadingFile(false);
      e.target.value = "";
    }
  };

  const handleSaveConfig = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    setErrorMsg(null);
    const updated = await api.updateProject(project.id, draftConfig);
    onProjectUpdated(updated);
    setNotice("Project template, LLM, guardrails, ontology, and telemetry settings saved.");
  };

  const toggleChannel = (ch: ReadChannel): void => {
    setSelectedChannels((prev) =>
      prev.includes(ch) ? (prev.length > 1 ? prev.filter((c) => c !== ch) : prev) : [...prev, ch]
    );
  };

  const handleSynthesizeAllLenses = useCallback(
    async (
      target?: string,
      fmt?: string,
      autoSelectTarget = false,
      forceRegenerate = false
    ): Promise<void> => {
      setErrorMsg(null);
      setIsSynthesizing(true);
      const prefix = forceRegenerate ? "Force regenerating" : "Generating";
      const targetDesc = autoSelectTarget
        ? `${prefix} all ${ARCHITECTURE_LENSES.length} Architecture Lens personas (auto-matched to read sources)...`
        : target
          ? `${prefix} all ${ARCHITECTURE_LENSES.length} Architecture Lens personas in ${target.toUpperCase()} (${(fmt || project.config.output_format).toUpperCase()})...`
          : `${prefix} tailored artifacts across all ${ARCHITECTURE_LENSES.length} Architecture Lens personas...`;
      setSynthesizingLabel(targetDesc);
      try {
        const channelsArg =
          selectedChannels.length < ALL_READ_CHANNELS.length ? selectedChannels : undefined;
        const generated = await api.synthesizeAllLenses(project.id, target, fmt, {
          read_channels: channelsArg,
          auto_select_target: autoSelectTarget,
          force_regenerate: forceRegenerate,
          code_analyzer: codeAnalyzer,
        });
        setRuns((prev) => {
          const seen = new Set(generated.map((r) => r.id));
          return [...generated, ...prev.filter((r) => !seen.has(r.id))];
        });
        const latestOnt = await api.getOntology(project.id);
        setOntology(latestOnt);
        setNotice(
          forceRegenerate
            ? `Force regenerated ontology & artifacts across all ${generated.length} Architecture Lens personas.`
            : `Generated architecture artifacts across all ${generated.length} Architecture Lens personas.`
        );
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Synthesis failed");
      } finally {
        setIsSynthesizing(false);
        setSynthesizingLabel("");
      }
    },
    [api, codeAnalyzer, project.config.output_format, project.id, selectedChannels]
  );

  // Automatically generate artifacts across all architect personas when opening Step 4 if none exist yet
  useEffect(() => {
    if (
      step === "synthesize" &&
      editable &&
      runsLoaded &&
      runs.length === 0 &&
      !isSynthesizing &&
      !autoGeneratedLensesRef.current
    ) {
      autoGeneratedLensesRef.current = true;
      void handleSynthesizeAllLenses();
    }
  }, [step, editable, runsLoaded, runs.length, isSynthesizing, handleSynthesizeAllLenses]);

  const handleSynthesizeSingleRun = async (
    target?: string,
    fmt?: string,
    forceRegenerate = false,
    lensOverride?: ArchitectureLensId
  ): Promise<void> => {
    setErrorMsg(null);
    setIsSynthesizing(true);
    const activeLensId = lensOverride ?? selectedLens;
    const lensMeta = ARCHITECTURE_LENSES.find((l) => l.id === activeLensId);
    setSynthesizingLabel(
      `[${lensMeta?.title ?? "Architecture"} Lens] Force regenerating ${(target || project.config.output_target).toUpperCase()} artifacts...`
    );
    try {
      const channelsArg =
        selectedChannels.length < ALL_READ_CHANNELS.length ? selectedChannels : undefined;
      const run = await api.synthesize(project.id, target, fmt, {
        read_channels: channelsArg,
        force_regenerate: forceRegenerate,
        architecture_lens: activeLensId,
        code_analyzer: codeAnalyzer,
      });
      const taggedRun: SynthesisRunRecord = run.summary.architecture_lens
        ? run
        : {
            ...run,
            summary: {
              ...run.summary,
              architecture_lens: { id: activeLensId, title: lensMeta?.title ?? activeLensId },
            },
          };
      setRuns((prev) => [taggedRun, ...prev.filter((r) => r.id !== taggedRun.id)]);
      const latestOnt = await api.getOntology(project.id);
      setOntology(latestOnt);
      setNotice(`Force regenerated ${lensMeta?.title ?? "architecture"} artifacts from scratch.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Synthesis failed");
    } finally {
      setIsSynthesizing(false);
      setSynthesizingLabel("");
    }
  };

  const effectiveLensClassifications = useMemo<LensClassificationReport | null>(() => {
    if (lensClassifications) return lensClassifications;
    const raw = ontology?.metadata?.lens_classifications as LensClassificationReport | undefined;
    return raw && Array.isArray(raw.lenses) ? raw : null;
  }, [lensClassifications, ontology]);

  const handleClassifyLenses = async () => {
    setErrorMsg(null);
    setIsClassifyingLenses(true);
    try {
      const report = await api.classifyLenses(project.id);
      setLensClassifications(report);
      setNotice(
        `Classified ${report.applicable_count}/${report.total_lenses} applicable Architecture lenses (${report.classified_by}).`
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Lens classification failed");
    } finally {
      setIsClassifyingLenses(false);
    }
  };

  const generatedLenses = useMemo(() => {
    const ready = new Set<ArchitectureLensId>();
    for (const r of runs) {
      const lensObj = r.summary.architecture_lens as { id?: ArchitectureLensId } | undefined;
      if (lensObj?.id) ready.add(lensObj.id);
    }
    return ready;
  }, [runs]);

  const latestRunsByPersona = useMemo(() => {
    const byLens = new Map<ArchitectureLensId, SynthesisRunRecord>();
    for (const r of runs) {
      const lensObj = r.summary.architecture_lens as { id?: ArchitectureLensId } | undefined;
      if (lensObj?.id && !byLens.has(lensObj.id)) {
        byLens.set(lensObj.id, r);
      }
    }
    if (byLens.size > 0) {
      return ARCHITECTURE_LENSES.map((l) => byLens.get(l.id)).filter(
        (r): r is SynthesisRunRecord => r !== undefined
      );
    }
    return runs.length > 0 ? [runs[0]] : [];
  }, [runs]);

  const visibleRuns = useMemo(() => {
    if (showAllRuns) return latestRunsByPersona;
    const matching = runs.filter((r) => {
      const lensObj = r.summary.architecture_lens as { id?: ArchitectureLensId } | undefined;
      return lensObj?.id === selectedLens;
    });
    if (matching.length > 0) return [matching[0]];
    // If legacy runs exist with no persona tag at all, show the latest one; otherwise let the user generate this persona
    const untagged = runs.filter((r) => !r.summary.architecture_lens);
    return untagged.length > 0 && generatedLenses.size === 0 ? [untagged[0]] : [];
  }, [runs, selectedLens, showAllRuns, generatedLenses.size, latestRunsByPersona]);

  const stepBadge = (id: WorkspaceStep): string => {
    if (id === "sources") return `${sources.length}`;
    if (id === "ontology") return `${ontology?.entities.length ?? 0}`;
    if (id === "config") return draftConfig.guardrails?.enabled !== false ? "Guardrails ON" : "Off";
    if (id === "synthesize") return `${generatedLenses.size}/${ARCHITECTURE_LENSES.length}`;
    if (id === "exports") return `${exportTarget.toUpperCase()} · ${exportFormat.toUpperCase()}`;
    return "Live";
  };

  const guardrailsActive = draftConfig.guardrails?.enabled !== false;

  return (
    <section>
      <div className="row-between" style={{ marginBottom: "1rem" }}>
        <div>
          <button
            type="button"
            className="outline secondary btn-compact"
            style={{ marginBottom: "0.4rem" }}
            onClick={onBack}
          >
            ← All Projects
          </button>
          <h2 style={{ marginBottom: "0.2rem" }}>{project.name}</h2>
          <small className="muted">
            {project.config.template_id ? `Template: ${project.config.template_id} · ` : ""}
            {project.config.output_target.toUpperCase()} ({project.config.output_format.toUpperCase()})
          </small>
        </div>
        <button
          type="button"
          className="outline secondary btn-compact"
          onClick={() => setShowChatDock((prev) => !prev)}
        >
          {showChatDock ? "Hide Chat Dock" : "Show Chat Dock"}
        </button>
      </div>

      {notice ? <div className="notice">{notice}</div> : null}
      {errorMsg ? <div className="error-banner">{errorMsg}</div> : null}

      <div
        className={
          draggingPane
            ? "workspace-layout workspace-resizing"
            : showChatDock
              ? "workspace-layout"
              : "workspace-layout workspace-layout-no-chat"
        }
        style={
          {
            "--left-pane-width": `${leftWidth}px`,
            "--right-pane-width": `${rightWidth}px`,
          } as React.CSSProperties
        }
      >
        {/* LEFT RAIL: Top-to-Bottom Project Onboarding Journey */}
        <aside className="onboarding-rail" aria-label="Project Onboarding Journey">
          <small className="muted" style={{ fontWeight: 700, textTransform: "uppercase" }}>
            Onboarding Journey
          </small>
          <div className="onboarding-steps">
            {JOURNEY_STEPS.filter((item) => !item.adminOnly || isSuperAdmin).map((item) => (
              <React.Fragment key={item.id}>
                <button
                  type="button"
                  aria-label={item.ariaLabel}
                  className={
                    step === item.id
                      ? "step-nav-btn step-nav-active"
                      : "outline secondary step-nav-btn"
                  }
                  onClick={() => setStep(item.id)}
                >
                  <span className="row-between" style={{ width: "100%" }}>
                    <strong>{item.title}</strong>
                    <span className="pill">{stepBadge(item.id)}</span>
                  </span>
                  <small className="muted" style={{ marginBottom: 0 }}>
                    {item.subtitle}
                  </small>
                </button>
                {item.id === "synthesize" ? (
                  <nav className="baits-subnav" aria-label="TOGAF BAITS Architecture Lenses">
                    {BAITS_DOMAINS.map((domain) => {
                      const domainLenses = ARCHITECTURE_LENSES.filter(
                        (l) => l.category === domain.id
                      );
                      return (
                        <div key={domain.id}>
                          <div className="baits-domain-label">{domain.label}</div>
                          {domainLenses.map((lens) => {
                            const isSelected = step === "synthesize" && selectedLens === lens.id;
                            const isReady = generatedLenses.has(lens.id);
                            return (
                              <button
                                key={lens.id}
                                type="button"
                                className={
                                  isSelected
                                    ? "baits-lens-btn baits-lens-active"
                                    : "outline secondary baits-lens-btn"
                                }
                                onClick={() => {
                                  setStep("synthesize");
                                  setSelectedLens(lens.id);
                                  setShowAllRuns(false);
                                  setChatTargetRunId("");
                                }}
                              >
                                <span>{lens.title}</span>
                                {isReady ? <span aria-label="Ready">✓</span> : null}
                              </button>
                            );
                          })}
                        </div>
                      );
                    })}
                  </nav>
                ) : null}
              </React.Fragment>
            ))}
          </div>
        </aside>

        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize left sidebar"
          tabIndex={0}
          className={draggingPane === "left" ? "pane-splitter pane-splitter-active" : "pane-splitter"}
          title="Drag to resize left panel (double-click to reset)"
          onMouseDown={() => setDraggingPane("left")}
          onDoubleClick={() => setLeftWidth(DEFAULT_LEFT_WIDTH)}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") setLeftWidth((w) => Math.min(380, w + 20));
            if (e.key === "ArrowLeft") setLeftWidth((w) => Math.max(180, w - 20));
          }}
        />

        {/* CENTER WORKSPACE: Active Onboarding Step */}
        <div className="workspace-main">
          {step === "sources" ? (
            <section>
              <article>
                <header className="row-between">
                  <h4 style={{ marginBottom: 0 }}>Configured Sources ({sources.length})</h4>
                  <button
                    type="button"
                    className="outline btn-compact"
                    onClick={() => setStep("ontology")}
                  >
                    Next: Build Ontology →
                  </button>
                </header>
                {sources.length === 0 ? (
                  <p className="muted">
                    No sources attached yet. Attach a repo, document, or diagram below — or describe
                    your architecture in the assistant panel on the right.
                  </p>
                ) : (
                  sources.map((src) => {
                    const isOpen = expandedSourceIds.has(src.id);
                    const isEditingThis = editingSourceId === src.id;
                    const cfgEntries = Object.entries(src.config ?? {});
                    const srcDesc = sourceDescriptors.find((d) => d.name === src.plugin_name);
                    return (
                      <div
                        key={src.id}
                        className="list-row"
                        style={{ flexDirection: "column", alignItems: "stretch" }}
                      >
                        <div className="row-between">
                          <div>
                            <strong>{src.label}</strong>{" "}
                            <span className="pill pill-primary">{src.plugin_name}</span>
                          </div>
                          <div className="row-gap">
                            <button
                              type="button"
                              className="outline secondary btn-compact"
                              aria-label={`${isOpen ? "Hide" : "View"} settings for ${src.label}`}
                              onClick={() => {
                                setExpandedSourceIds((prev) => {
                                  const next = new Set(prev);
                                  if (next.has(src.id)) next.delete(src.id);
                                  else next.add(src.id);
                                  return next;
                                });
                                if (isOpen && isEditingThis) {
                                  setEditingSourceId(null);
                                }
                              }}
                            >
                              {isOpen ? "Hide Settings" : "View Settings"}
                            </button>
                            {editable ? (
                              <button
                                type="button"
                                className="outline btn-compact"
                                aria-label={`Edit settings for ${src.label}`}
                                onClick={() => {
                                  setExpandedSourceIds((prev) => new Set(prev).add(src.id));
                                  setEditingSourceId(src.id);
                                  setEditSourceLabel(src.label);
                                  setEditSourceCfg({
                                    ...buildSchemaDefaults(srcDesc?.config_schema.properties),
                                    ...(src.config ?? {}),
                                  });
                                }}
                              >
                                Edit
                              </button>
                            ) : null}
                            {editable ? (
                              <button
                                type="button"
                                className="outline secondary btn-compact"
                                onClick={async () => {
                                  await api.deleteSource(project.id, src.id);
                                  setSources((prev) => prev.filter((item) => item.id !== src.id));
                                }}
                              >
                                Remove
                              </button>
                            ) : null}
                          </div>
                        </div>
                        {isOpen ? (
                          <div
                            className="provenance-panel"
                            style={{ marginTop: "0.45rem", padding: "0.55rem 0.7rem" }}
                            aria-label={`Settings for ${src.label}`}
                          >
                            {isEditingThis && editable ? (
                              <form
                                onSubmit={async (e) => {
                                  e.preventDefault();
                                  setErrorMsg(null);
                                  setIsSavingSource(true);
                                  try {
                                    const updated = await api.updateSource(project.id, src.id, {
                                      label: editSourceLabel,
                                      config: editSourceCfg,
                                    });
                                    setSources((prev) =>
                                      prev.map((item) => (item.id === src.id ? updated : item))
                                    );
                                    setEditingSourceId(null);
                                    setNotice(`Updated settings for source "${updated.label}".`);
                                  } catch (err) {
                                    setErrorMsg(
                                      err instanceof Error
                                        ? err.message
                                        : "Failed to update source settings"
                                    );
                                  } finally {
                                    setIsSavingSource(false);
                                  }
                                }}
                              >
                                <label style={{ marginBottom: "0.5rem" }}>
                                  Source Label
                                  <input
                                    aria-label={`Edit label for ${src.label}`}
                                    value={editSourceLabel}
                                    onChange={(e) => setEditSourceLabel(e.target.value)}
                                    required
                                  />
                                </label>
                                {srcDesc ? (
                                  <PluginConfigForm
                                    descriptor={srcDesc}
                                    value={editSourceCfg}
                                    onChange={setEditSourceCfg}
                                  />
                                ) : null}
                                <div className="row-gap" style={{ marginTop: "0.45rem" }}>
                                  <button
                                    type="submit"
                                    className="btn-compact"
                                    aria-busy={isSavingSource}
                                    disabled={isSavingSource}
                                  >
                                    {isSavingSource ? "Saving..." : "Save Settings"}
                                  </button>
                                  <button
                                    type="button"
                                    className="outline secondary btn-compact"
                                    onClick={() => setEditingSourceId(null)}
                                  >
                                    Cancel
                                  </button>
                                </div>
                              </form>
                            ) : cfgEntries.length === 0 ? (
                              <small className="muted">No custom configuration parameters stored.</small>
                            ) : (
                              <table className="striped" style={{ marginBottom: 0, fontSize: "0.82rem" }}>
                                <tbody>
                                  {cfgEntries.map(([k, v]) => (
                                    <tr key={k}>
                                      <td style={{ width: "32%", fontWeight: 600 }}>
                                        {k.replace(/_/g, " ")}
                                      </td>
                                      <td>
                                        <code>
                                          {v === null || v === undefined || v === ""
                                            ? "—"
                                            : typeof v === "object"
                                              ? JSON.stringify(v)
                                              : String(v)}
                                        </code>
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )}
                          </div>
                        ) : null}
                      </div>
                    );
                  })
                )}
              </article>

              {editable ? (
                <article>
                  <header>
                    <h4 style={{ marginBottom: 0 }}>Step 2 · Attach Pluggable Input Source</h4>
                  </header>
                  <form onSubmit={(e) => void handleAttachSource(e)}>
                    <div className="grid">
                      <select
                        aria-label="Source plugin"
                        value={selectedSourcePlugin}
                        onChange={(e) => {
                          const nextName = e.target.value;
                          setSelectedSourcePlugin(nextName);
                          const desc = sourceDescriptors.find((d) => d.name === nextName);
                          setSourceCfg(buildSchemaDefaults(desc?.config_schema.properties));
                        }}
                      >
                        {sourceDescriptors.map((d) => (
                          <option key={d.name} value={d.name}>
                            {d.display_name}
                          </option>
                        ))}
                      </select>
                      <input
                        placeholder="Source label"
                        value={sourceLabel}
                        onChange={(e) => setSourceLabel(e.target.value)}
                        required
                      />
                    </div>
                    {activeSourceDesc ? (
                      <PluginConfigForm
                        descriptor={activeSourceDesc}
                        value={sourceCfg}
                        onChange={setSourceCfg}
                      />
                    ) : null}
                    <button type="submit" className="btn-compact">
                      Attach Source
                    </button>
                  </form>
                  <hr />
                  <label style={{ marginBottom: 0 }}>
                    Or Upload a Local Repo (.zip), Document (.md / .docx), or Diagram (.svg / .png)
                    <input
                      type="file"
                      aria-label="Upload local repo zip or document"
                      accept=".zip,.md,.txt,.docx,.svg,.png,.jpg,.jpeg,.mmd"
                      disabled={isUploadingFile}
                      onChange={(e) => void handleUploadLocalFile(e)}
                    />
                  </label>
                  <small className="muted">
                    Local paths under your home directory (<code>~/...</code>) are enabled in dev
                    mode, or zip any local folder and upload it above.
                  </small>
                </article>
              ) : null}
            </section>
          ) : null}

          {step === "ontology" ? (
            <OntologyEvalPanel
              api={api}
              projectId={project.id}
              editable={editable}
              ontology={ontology}
              diagramConfig={draftConfig.diagram_config}
              onOntologyUpdated={setOntology}
            />
          ) : null}

          {step === "config" && isSuperAdmin ? (
            <section>
              <article>
                <header>
                  <h4 style={{ marginBottom: 0 }}>Current Configured Overview</h4>
                </header>
                <div className="metrics-grid" style={{ marginTop: 0 }}>
                  <div className="metric-tile">
                    <strong>{sources.length}</strong>
                    <small className="muted">Configured Sources</small>
                  </div>
                  <div className="metric-tile">
                    <strong>{ontology?.entities.length ?? 0}</strong>
                    <small className="muted">
                      Configured Ontology ({project.config.ontology_engine})
                    </small>
                  </div>
                  <div className="metric-tile">
                    <strong>{project.config.output_target.toUpperCase()}</strong>
                    <small className="muted">
                      Output ({project.config.output_format.toUpperCase()}) · LLM:{" "}
                      {project.config.llm_provider}
                    </small>
                  </div>
                  <div className="metric-tile">
                    <strong>{guardrailsActive ? "Active" : "Off"}</strong>
                    <small className="muted">
                      LLM Guardrails · {runs.length} artifact run(s)
                    </small>
                  </div>
                </div>
              </article>

              <article>
                <header>
                  <h4 style={{ marginBottom: 0 }}>
                    Step 1 · Template, LLM, Guardrails &amp; Telemetry Configuration
                  </h4>
                </header>
              <form onSubmit={(e) => void handleSaveConfig(e)}>
                <div className="grid">
                  <label>
                    Workflow Template
                    <select
                      aria-label="Workflow Template"
                      value={draftConfig.template_id ?? ""}
                      onChange={(e) =>
                        setDraftConfig({ ...draftConfig, template_id: e.target.value || null })
                      }
                      disabled={!editable}
                    >
                      <option value="">Direct (No Template)</option>
                      {templates.map((tpl) => (
                        <option key={tpl.id} value={tpl.id}>
                          {tpl.name} ({tpl.orchestrator})
                        </option>
                      ))}
                    </select>
                  </label>

                  <label>
                    Output Standard
                    <select
                      value={draftConfig.output_target}
                      onChange={(e) =>
                        setDraftConfig({ ...draftConfig, output_target: e.target.value })
                      }
                      disabled={!editable}
                    >
                      {(plugins.outputs ?? []).map((p) => (
                        <option key={p.name} value={p.name}>
                          {p.display_name}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label>
                    Output Serialization
                    <select
                      value={draftConfig.output_format}
                      onChange={(e) =>
                        setDraftConfig({ ...draftConfig, output_format: e.target.value })
                      }
                      disabled={!editable}
                    >
                      {(plugins.serializers ?? []).map((p) => (
                        <option key={p.name} value={p.name}>
                          {p.display_name}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                <div className="grid">
                  <label>
                    LLM Provider
                    <select
                      value={draftConfig.llm_provider}
                      onChange={(e) => {
                        const nextLlm = e.target.value;
                        const desc = (plugins.llm ?? []).find((d) => d.name === nextLlm);
                        setDraftConfig({
                          ...draftConfig,
                          llm_provider: nextLlm,
                          llm_config: buildSchemaDefaults(desc?.config_schema.properties),
                        });
                      }}
                      disabled={!editable}
                    >
                      {(plugins.llm ?? []).map((p) => (
                        <option key={p.name} value={p.name}>
                          {p.display_name}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label>
                    Ontology Engine
                    <select
                      value={draftConfig.ontology_engine}
                      onChange={(e) =>
                        setDraftConfig({ ...draftConfig, ontology_engine: e.target.value })
                      }
                      disabled={!editable}
                    >
                      {(plugins.ontology ?? []).map((p) => (
                        <option key={p.name} value={p.name}>
                          {p.display_name}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label>
                    Ontology Eval Module
                    <select
                      value={draftConfig.eval_engine}
                      onChange={(e) =>
                        setDraftConfig({ ...draftConfig, eval_engine: e.target.value })
                      }
                      disabled={!editable}
                    >
                      {(plugins.eval ?? []).map((p) => (
                        <option key={p.name} value={p.name}>
                          {p.display_name}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                <label>
                  Artifact Storage Backend (Decoupled from Source Code)
                  <select
                    aria-label="Artifact Storage Backend"
                    value={draftConfig.artifact_storage_provider ?? "local_storage"}
                    onChange={(e) => {
                      const nextStore = e.target.value;
                      const desc = (plugins.storage ?? []).find((d) => d.name === nextStore);
                      setDraftConfig({
                        ...draftConfig,
                        artifact_storage_provider: nextStore,
                        artifact_storage_config: buildSchemaDefaults(
                          desc?.config_schema.properties
                        ),
                      });
                    }}
                    disabled={!editable}
                  >
                    {(plugins.storage ?? [
                      { name: "local_storage", display_name: "Local Architecture Store (Default)" },
                    ]).map((p) => (
                      <option key={p.name} value={p.name}>
                        {p.display_name}
                      </option>
                    ))}
                  </select>
                </label>

                {activeStorageDesc ? (
                  <details open>
                    <summary>Artifact Storage Settings ({activeStorageDesc.display_name})</summary>
                    <PluginConfigForm
                      descriptor={activeStorageDesc}
                      value={draftConfig.artifact_storage_config ?? {}}
                      onChange={(next) =>
                        setDraftConfig({ ...draftConfig, artifact_storage_config: next })
                      }
                      disabled={!editable}
                    />
                  </details>
                ) : null}

                <details open>
                  <summary>
                    Visual Diagram Structure (
                    {(draftConfig.diagram_config?.framework ?? "c4").toUpperCase()})
                  </summary>
                  <DiagramConfigPanel
                    value={draftConfig.diagram_config}
                    onChange={(next) => setDraftConfig({ ...draftConfig, diagram_config: next })}
                    disabled={!editable}
                  />
                </details>

                <details open>
                  <summary>
                    4-Gate LLM Guardrails ({activeGuardrailDesc?.display_name ?? "Native 4-Gate Guardrails"})
                  </summary>
                  {(plugins.guardrails ?? []).length > 0 ? (
                    <label style={{ marginTop: "0.4rem" }}>
                      Guardrails Adapter
                      <select
                        aria-label="Guardrails Adapter"
                        value={draftConfig.guardrail_provider ?? "native_guardrails"}
                        onChange={(e) => {
                          const nextAdapter = e.target.value;
                          const desc = (plugins.guardrails ?? []).find(
                            (d) => d.name === nextAdapter
                          );
                          setDraftConfig({
                            ...draftConfig,
                            guardrail_provider: nextAdapter,
                            guardrail_config: buildSchemaDefaults(desc?.config_schema.properties),
                          });
                        }}
                        disabled={!editable}
                      >
                        {(plugins.guardrails ?? []).map((p) => (
                          <option key={p.name} value={p.name}>
                            {p.display_name}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : null}
                  {activeGuardrailDesc ? (
                    <PluginConfigForm
                      descriptor={activeGuardrailDesc}
                      value={draftConfig.guardrail_config ?? {}}
                      onChange={(next) =>
                        setDraftConfig({ ...draftConfig, guardrail_config: next })
                      }
                      disabled={!editable}
                    />
                  ) : null}
                  <GuardrailsPanel
                    value={draftConfig.guardrails}
                    onChange={(next) => setDraftConfig({ ...draftConfig, guardrails: next })}
                    disabled={!editable}
                  />
                </details>

                {activeLlmDesc ? (
                  <details open>
                    <summary>LLM Provider Settings ({activeLlmDesc.display_name})</summary>
                    <PluginConfigForm
                      descriptor={activeLlmDesc}
                      value={draftConfig.llm_config}
                      onChange={(next) => setDraftConfig({ ...draftConfig, llm_config: next })}
                      disabled={!editable}
                    />
                    <ApiKeyHelp provider={draftConfig.llm_provider} />
                  </details>
                ) : null}

                {activeOntologyDesc ? (
                  <details>
                    <summary>Ontology Engine Settings ({activeOntologyDesc.display_name})</summary>
                    <PluginConfigForm
                      descriptor={activeOntologyDesc}
                      value={draftConfig.ontology_config}
                      onChange={(next) => setDraftConfig({ ...draftConfig, ontology_config: next })}
                      disabled={!editable}
                    />
                  </details>
                ) : null}

                {(plugins.skills ?? []).length > 0 ? (
                  <details>
                    <summary>
                      Architecture Skill Packs (
                      {(plugins.skills ?? []).filter((s) => {
                        const disabledList = Array.isArray(
                          draftConfig.ontology_config?.disabled_skills
                        )
                          ? (draftConfig.ontology_config.disabled_skills as string[])
                          : [];
                        return !disabledList.includes(s.name);
                      }).length}
                      /{(plugins.skills ?? []).length} active)
                    </summary>
                    <div className="stack-xs" style={{ marginTop: "0.5rem" }}>
                      {(plugins.skills ?? []).map((skill) => {
                        const disabledList = Array.isArray(
                          draftConfig.ontology_config?.disabled_skills
                        )
                          ? (draftConfig.ontology_config.disabled_skills as string[])
                          : [];
                        const isEnabled = !disabledList.includes(skill.name);
                        return (
                          <label key={skill.name} style={{ display: "block", marginBottom: "0.35rem" }}>
                            <input
                              type="checkbox"
                              checked={isEnabled}
                              disabled={!editable}
                              onChange={(e) => {
                                const nextDisabled = e.target.checked
                                  ? disabledList.filter((id) => id !== skill.name)
                                  : [...disabledList, skill.name];
                                setDraftConfig({
                                  ...draftConfig,
                                  ontology_config: {
                                    ...draftConfig.ontology_config,
                                    disabled_skills: nextDisabled,
                                  },
                                });
                              }}
                            />{" "}
                            <strong>{skill.display_name}</strong>{" "}
                            <small className="muted">— {skill.description}</small>
                          </label>
                        );
                      })}
                    </div>
                  </details>
                ) : null}

                {activeTelemetryDesc ? (
                  <details open>
                    <summary>Monitoring Settings ({activeTelemetryDesc.display_name})</summary>
                    <PluginConfigForm
                      descriptor={activeTelemetryDesc}
                      value={draftConfig.telemetry_config ?? {}}
                      onChange={(next) =>
                        setDraftConfig({ ...draftConfig, telemetry_config: next })
                      }
                      disabled={!editable}
                    />
                  </details>
                ) : null}

                {!localMode ? (
                  <div className="notice" style={{ marginBottom: "0.75rem" }}>
                    <strong>Local Mode is OFF:</strong> A live LLM provider with a valid API key and
                    verified connectivity is required to save configuration. Static code/doc parsing
                    still works even if the LLM is unreachable.
                  </div>
                ) : null}

                {editable ? (
                  <div className="row-between">
                    <div className="row-gap">
                      <button type="submit" className="btn-compact">
                        Save Project Configuration
                      </button>
                      <button
                        type="button"
                        className="outline secondary btn-compact"
                        onClick={async () => {
                          setErrorMsg(null);
                          setNotice(null);
                          try {
                            const res = await api.testLlmConnection(
                              draftConfig.llm_provider,
                              draftConfig.llm_config
                            );
                            setNotice(res.message);
                          } catch (err) {
                            setErrorMsg(
                              err instanceof Error ? err.message : "LLM connectivity check failed"
                            );
                          }
                        }}
                      >
                        Test LLM Connection
                      </button>
                    </div>
                    <button
                      type="button"
                      className="outline btn-compact"
                      onClick={() => setStep("sources")}
                    >
                      Next: Connect Sources →
                    </button>
                  </div>
                ) : null}
              </form>
            </article>
            </section>
          ) : null}

          {step === "synthesize" ? (
            <section>
              <ArchitectureLensPanel
                selectedLens={selectedLens}
                onSelectLens={(lens) => {
                  setSelectedLens(lens);
                  setChatTargetRunId("");
                }}
                generatedLenses={generatedLenses}
                showAllRuns={showAllRuns}
                onToggleShowAllRuns={setShowAllRuns}
                totalRunCount={latestRunsByPersona.length}
                selectedChannels={selectedChannels}
                onToggleChannel={toggleChannel}
                codeAnalyzer={codeAnalyzer}
                onChangeCodeAnalyzer={setCodeAnalyzer}
                configuredTarget={project.config.output_target}
                configuredFormat={project.config.output_format}
                isSynthesizing={isSynthesizing}
                editable={editable}
                lensClassifications={effectiveLensClassifications}
                isClassifying={isClassifyingLenses}
                onClassifyLenses={handleClassifyLenses}
                onGenerateSingle={(lens) => handleSynthesizeSingleRun(undefined, undefined, false, lens)}
                onGenerateAll={handleSynthesizeAllLenses}
              />

              {effectiveLensClassifications?.domain_estimates?.length ? (
                <DomainMappingView
                  domains={effectiveLensClassifications.domain_estimates}
                  classifiedBy={effectiveLensClassifications.classified_by}
                />
              ) : null}

              {isSynthesizing ? (
                <GenerationProgress mode="synthesis" label={synthesizingLabel} />
              ) : null}

              {!isSynthesizing && visibleRuns.length === 0 ? (
                <article className="provenance-panel">
                  <div className="row-between">
                    <div>
                      <strong>
                        No{" "}
                        {ARCHITECTURE_LENSES.find((l) => l.id === selectedLens)?.title ?? "Persona"}{" "}
                        view generated yet
                      </strong>
                      <p className="muted" style={{ marginBottom: 0 }}>
                        Generate this persona on demand or switch to an already-ready persona above.
                      </p>
                    </div>
                    <div className="row-gap">
                      {editable ? (
                        <button
                          type="button"
                          className="btn-compact"
                          onClick={() =>
                            void handleSynthesizeSingleRun(undefined, undefined, false, selectedLens)
                          }
                        >
                          Generate{" "}
                          {ARCHITECTURE_LENSES.find((l) => l.id === selectedLens)?.title ?? "Persona"}
                        </button>
                      ) : null}
                      {latestRunsByPersona.length > 0 ? (
                        <button
                          type="button"
                          className="outline secondary btn-compact"
                          onClick={() => setShowAllRuns(true)}
                        >
                          Show All Personas ({latestRunsByPersona.length})
                        </button>
                      ) : null}
                    </div>
                  </div>
                </article>
              ) : null}

              {visibleRuns.map((run) => (
                <OutputPreview
                  key={run.id}
                  run={run}
                  editable={editable}
                  storageProvider={
                    project.config.artifact_storage_provider ??
                    draftConfig.artifact_storage_provider ??
                    "local_storage"
                  }
                  isChatTarget={chatTargetRunId === run.id}
                  onSaveEdit={handleSaveArtifactEdit}
                  onPublish={handlePublishArtifact}
                  onForceRegenerate={(t, f) =>
                    handleSynthesizeSingleRun(
                      t,
                      f,
                      true,
                      ((run.summary.architecture_lens as { id?: ArchitectureLensId } | undefined)
                        ?.id ?? selectedLens)
                    )
                  }
                  onSelectForChat={(rid) =>
                    setChatTargetRunId((curr) => (curr === rid ? "" : rid))
                  }
                />
              ))}
            </section>
          ) : null}

          {step === "exports" ? (
            <section>
              <article>
                <header className="row-between">
                  <div>
                    <h4 style={{ marginBottom: "0.15rem" }}>Step 5 · Specs &amp; Export</h4>
                    <small className="muted">
                      Pick a standard and format to generate, copy, or download your architecture
                      specification.
                    </small>
                  </div>
                  {editable ? (
                    <button
                      type="button"
                      className="btn-compact"
                      aria-busy={isSynthesizing}
                      disabled={isSynthesizing}
                      onClick={() =>
                        void handleSynthesizeSingleRun(exportTarget, exportFormat, false, selectedLens)
                      }
                    >
                      Generate Spec
                    </button>
                  ) : null}
                </header>

                <div
                  className="row-between"
                  style={{ flexWrap: "wrap", gap: "0.75rem", marginBottom: "0.5rem" }}
                >
                  <div className="row-gap" style={{ alignItems: "center" }}>
                    <small className="muted" style={{ fontWeight: 600 }}>
                      Standard:
                    </small>
                    <div role="group" aria-label="Export Standard" style={{ marginBottom: 0 }}>
                      {[
                        { id: "structurizr", label: "Structurizr" },
                        { id: "calm", label: "FINOS CALM" },
                        { id: "c4", label: "C4" },
                      ].map((std) => (
                        <button
                          key={std.id}
                          type="button"
                          className={
                            exportTarget === std.id ? "btn-compact" : "outline secondary btn-compact"
                          }
                          disabled={isSynthesizing}
                          onClick={() => setExportTarget(std.id)}
                        >
                          {std.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="row-gap" style={{ alignItems: "center" }}>
                    <small className="muted" style={{ fontWeight: 600 }}>
                      Format:
                    </small>
                    <div role="group" aria-label="Export Format" style={{ marginBottom: 0 }}>
                      {[
                        { id: "json", label: "JSON" },
                        { id: "yaml", label: "YAML" },
                        { id: "markdown", label: "Markdown" },
                      ].map((fmt) => (
                        <button
                          key={fmt.id}
                          type="button"
                          className={
                            exportFormat === fmt.id ? "btn-compact" : "outline secondary btn-compact"
                          }
                          disabled={isSynthesizing}
                          onClick={() => setExportFormat(fmt.id)}
                        >
                          {fmt.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              </article>

              {isSynthesizing ? (
                <GenerationProgress mode="synthesis" label={synthesizingLabel} />
              ) : null}

              {(() => {
                const activeSpecRun =
                  runs.find(
                    (r) => r.output_target === exportTarget && r.output_format === exportFormat
                  ) ??
                  visibleRuns[0] ??
                  runs[0];
                if (!activeSpecRun) {
                  return (
                    <article className="provenance-panel">
                      <p className="muted" style={{ marginBottom: 0 }}>
                        No specification generated yet. Choose a standard and format above, then
                        click <strong>Generate Spec</strong>.
                      </p>
                    </article>
                  );
                }
                const ext =
                  activeSpecRun.output_format === "markdown"
                    ? "md"
                    : activeSpecRun.output_format === "yaml"
                      ? "yaml"
                      : "json";
                const filename = `${project.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-${activeSpecRun.output_target}.${ext}`;
                return (
                  <article>
                    <header className="row-between">
                      <div className="row-gap" style={{ alignItems: "center" }}>
                        <strong>
                          {activeSpecRun.output_target.toUpperCase()} ·{" "}
                          {activeSpecRun.output_format.toUpperCase()}
                        </strong>
                        <span className={activeSpecRun.is_valid ? "pill pill-ok" : "pill pill-warn"}>
                          {activeSpecRun.is_valid ? "Schema Valid" : "Validation Errors"}
                        </span>
                      </div>
                      <div className="row-gap">
                        <button
                          type="button"
                          className="outline secondary btn-compact"
                          onClick={() => {
                            void navigator.clipboard?.writeText(activeSpecRun.rendered_output);
                            setNotice(`Copied ${filename} to clipboard.`);
                          }}
                        >
                          Copy
                        </button>
                        <button
                          type="button"
                          className="outline btn-compact"
                          onClick={() => {
                            const blob = new Blob([activeSpecRun.rendered_output], {
                              type: "text/plain;charset=utf-8",
                            });
                            const url = URL.createObjectURL(blob);
                            const a = document.createElement("a");
                            a.href = url;
                            a.download = filename;
                            a.click();
                            URL.revokeObjectURL(url);
                          }}
                        >
                          Download .{ext}
                        </button>
                      </div>
                    </header>
                    <pre className="code-block" style={{ maxHeight: "520px", overflow: "auto" }}>
                      <code>{activeSpecRun.rendered_output}</code>
                    </pre>
                  </article>
                );
              })()}
            </section>
          ) : null}

          {step === "observability" ? (
            <LangfuseDashboard api={api} projectId={project.id} />
          ) : null}
        </div>

        {showChatDock ? (
          <>
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize right chat panel"
              tabIndex={0}
              className={
                draggingPane === "right" ? "pane-splitter pane-splitter-active" : "pane-splitter"
              }
              title="Drag to resize chat panel (double-click to reset)"
              onMouseDown={() => setDraggingPane("right")}
              onDoubleClick={() => setRightWidth(DEFAULT_RIGHT_WIDTH)}
              onKeyDown={(e) => {
                if (e.key === "ArrowLeft") setRightWidth((w) => Math.min(620, w + 20));
                if (e.key === "ArrowRight") setRightWidth((w) => Math.max(260, w - 20));
              }}
            />

            {/* RIGHT DOCK: Persistent Conversational Architecture Studio */}
            <aside className="chat-dock" aria-label="Conversational Architecture Assistant">
          <article style={{ marginBottom: 0 }}>
            <header className="row-between">
              <div>
                <h5 style={{ marginBottom: "0.15rem" }}>Conversational Architecture Studio</h5>
                <small className="muted">Always available while onboarding</small>
              </div>
              <span className={guardrailsActive ? "pill pill-ok" : "pill"}>
                {guardrailsActive ? "Guardrails Active" : "Guardrails Off"}
              </span>
            </header>

            <div className="chat-log chat-dock-log">
              {messages.map((m) => {
                const gr = m.metadata?.guardrails;
                return (
                  <div key={m.id} className={`chat-bubble chat-${m.sender}`}>
                    <div className="row-between" style={{ marginBottom: "0.25rem" }}>
                      <strong>{m.sender === "user" ? "You" : "ArchSynth"}</strong>
                      {m.sender === "assistant" && gr ? (
                        <span
                          className={
                            gr.status === "blocked"
                              ? "pill pill-err"
                              : gr.status === "redacted"
                                ? "pill pill-primary"
                                : "pill pill-ok"
                          }
                        >
                          Guardrail: {gr.status}
                        </span>
                      ) : null}
                    </div>
                    <div style={{ whiteSpace: "pre-wrap" }}>{m.content}</div>
                  </div>
                );
              })}
              {isSendingChat ? (
                <div className="chat-bubble" aria-busy="true">
                  <small className="muted">ArchSynth is analyzing your prompt...</small>
                </div>
              ) : null}
              {messages.length === 0 && !isSendingChat ? (
                <p className="muted">
                  Describe actors, services, databases, or security controls here while configuring
                  your project on the left.
                </p>
              ) : null}
            </div>

            {editable ? (
              <form onSubmit={(e) => void handleSendChat(e)} style={{ marginBottom: 0 }}>
                {runs.length > 0 ? (
                  <div className="grid" style={{ marginBottom: "0.45rem" }}>
                    <select
                      aria-label="Chat target artifact"
                      className="diagram-toolbar-select"
                      style={{ width: "100%" }}
                      value={chatTargetRunId}
                      onChange={(e) => setChatTargetRunId(e.target.value)}
                    >
                      <option value="">General Project Chat</option>
                      {runs.map((r) => {
                        const lensTitle = (
                          r.summary.architecture_lens as { title?: string } | undefined
                        )?.title;
                        return (
                          <option key={r.id} value={r.id}>
                            Modify: {lensTitle ? `${lensTitle} · ` : ""}
                            {r.output_target.toUpperCase()} ({r.id.slice(0, 10)})
                          </option>
                        );
                      })}
                    </select>
                    {chatTargetRunId ? (
                      <select
                        aria-label="Chat target section"
                        className="diagram-toolbar-select"
                        style={{ width: "100%" }}
                        value={chatTargetSection}
                        onChange={(e) => setChatTargetSection(e.target.value)}
                      >
                        <option value="all">All Views</option>
                        <option value="diagram">Visual Diagram</option>
                        <option value="blueprint">Blueprint</option>
                        <option value="mermaid">Mermaid</option>
                        <option value="spec">Spec</option>
                      </select>
                    ) : null}
                  </div>
                ) : null}
                <fieldset role="group" style={{ marginBottom: 0 }}>
                  <input
                    aria-label="Architecture prompt"
                    placeholder={
                      chatTargetRunId
                        ? "e.g. Add Fraud Service, Rename API, Switch diagram to BIAN..."
                        : "Ask or describe actors, APIs, controls..."
                    }
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    disabled={isSendingChat}
                  />
                  <button type="submit" aria-busy={isSendingChat} disabled={isSendingChat}>
                    Send
                  </button>
                </fieldset>
              </form>
            ) : null}
          </article>
        </aside>
          </>
        ) : null}
      </div>
    </section>
  );
};
