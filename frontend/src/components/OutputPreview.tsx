import React, { useState } from "react";
import type {
  ProcessedArtifactSummary,
  ReadProfile,
  StoragePublication,
  SynthesisRunRecord,
  SynthesizedArtifactsBundle,
} from "../types/api";
import {
  copyTextToClipboard,
  formatApplicationSummaryMarkdown,
  triggerFileDownload,
} from "../utils/format";
import { ArchitectureDiagram } from "./ArchitectureDiagram";
import { ArchitectureDriftPanel } from "./ArchitectureDriftPanel";
import { ArchitectureHierarchyExplorer } from "./ArchitectureHierarchyExplorer";
import { MermaidView } from "./MermaidView";
import { Mindwalk3DView } from "./Mindwalk3DView";
import { Orbis3DArchitectureView } from "./Orbis3DArchitectureView";
import { TreeSitterNetworkXView } from "./TreeSitterNetworkXView";

interface OutputPreviewProps {
  run: SynthesisRunRecord;
  editable?: boolean;
  storageProvider?: string;
  isChatTarget?: boolean;
  onSaveEdit?: (
    runId: string,
    payload: {
      rendered_output?: string;
      markdown_blueprint?: string;
      mermaid_diagram?: string;
    }
  ) => Promise<void>;
  onPublish?: (runId: string) => Promise<void>;
  onForceRegenerate?: (target: string, format: string) => Promise<void>;
  onSelectForChat?: (runId: string) => void;
}

type ArtifactTab =
  | "summary"
  | "hierarchy"
  | "diagram"
  | "mermaidView"
  | "orbis3d"
  | "mindwalk3d"
  | "treesitter_networkx"
  | "drift"
  | "blueprint"
  | "mermaid"
  | "spec";

export const OutputPreview: React.FC<OutputPreviewProps> = ({
  run,
  editable = false,
  storageProvider = "local_storage",
  isChatTarget = false,
  onSaveEdit,
  onPublish,
  onForceRegenerate,
  onSelectForChat,
}) => {
  const ext =
    run.output_format === "markdown" ? "md" : run.output_format === "yaml" ? "yaml" : "json";
  const mime =
    run.output_format === "markdown"
      ? "text/markdown"
      : run.output_format === "yaml"
        ? "application/yaml"
        : "application/json";

  const codeFiles = Array.isArray(run.summary.code_files_read)
    ? (run.summary.code_files_read as string[])
    : [];
  const docsProcessed = Array.isArray(run.summary.docs_processed)
    ? (run.summary.docs_processed as string[])
    : [];
  const diagramsProcessed = Array.isArray(run.summary.diagrams_processed)
    ? (run.summary.diagrams_processed as string[])
    : [];
  const conversations = Array.isArray(run.summary.conversations_processed)
    ? (run.summary.conversations_processed as string[])
    : [];
  const processedArtifacts = Array.isArray(run.summary.processed_artifacts)
    ? (run.summary.processed_artifacts as ProcessedArtifactSummary[])
    : [];
  const readProfile =
    run.summary.read_profile && typeof run.summary.read_profile === "object"
      ? (run.summary.read_profile as ReadProfile)
      : null;
  const autoSelected = Boolean(run.summary.auto_selected_target);
  const bundle =
    run.summary.artifacts && typeof run.summary.artifacts === "object"
      ? (run.summary.artifacts as SynthesizedArtifactsBundle)
      : null;
  const publication =
    run.summary.storage_publication && typeof run.summary.storage_publication === "object"
      ? (run.summary.storage_publication as StoragePublication)
      : null;
  const activeLens =
    run.summary.architecture_lens && typeof run.summary.architecture_lens === "object"
      ? (run.summary.architecture_lens as { id?: string; title?: string; tagline?: string })
      : bundle?.architecture_lens ?? null;

  const hasVisualArtifacts = Boolean(bundle && bundle.graph_nodes && bundle.graph_nodes.length > 0);
  const [activeTab, setActiveTab] = useState<ArtifactTab>(hasVisualArtifacts ? "diagram" : "spec");
  const [isEditing, setIsEditing] = useState(false);
  const [draftText, setDraftText] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [isPublishing, setIsPublishing] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const handleCopyArtifact = async (key: string, text: string): Promise<void> => {
    const ok = await copyTextToClipboard(text);
    if (ok) {
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey((curr) => (curr === key ? null : curr)), 1800);
    }
  };

  const resolveActiveCopyPayload = (): { label: string; content: string } => {
    if (activeTab === "summary" && bundle?.application_summary) {
      return {
        label: "Copy Summary",
        content: formatApplicationSummaryMarkdown(bundle.application_summary),
      };
    }
    if (activeTab === "blueprint" && bundle?.markdown_blueprint) {
      return { label: "Copy Blueprint", content: bundle.markdown_blueprint };
    }
    if ((activeTab === "mermaid" || activeTab === "mermaidView") && bundle?.mermaid_diagram) {
      return { label: "Copy Mermaid", content: bundle.mermaid_diagram };
    }
    if ((activeTab === "orbis3d" || activeTab === "mindwalk3d" || activeTab === "diagram") && bundle) {
      return {
        label: "Copy Graph JSON",
        content: JSON.stringify(
          { nodes: bundle.graph_nodes, edges: bundle.graph_edges },
          null,
          2
        ),
      };
    }
    return { label: `Copy .${ext}`, content: run.rendered_output };
  };

  const activeCopy = resolveActiveCopyPayload();

  const canInlineEdit =
    editable &&
    Boolean(onSaveEdit) &&
    activeTab !== "diagram" &&
    activeTab !== "mermaidView" &&
    activeTab !== "orbis3d" &&
    activeTab !== "mindwalk3d" &&
    activeTab !== "summary";

  const startEdit = (): void => {
    if (activeTab === "blueprint" && bundle) {
      setDraftText(bundle.markdown_blueprint);
    } else if (activeTab === "mermaid" && bundle) {
      setDraftText(bundle.mermaid_diagram);
    } else {
      setDraftText(run.rendered_output);
    }
    setIsEditing(true);
  };

  const handleSave = async (): Promise<void> => {
    if (!onSaveEdit) return;
    setIsSaving(true);
    try {
      if (activeTab === "blueprint") {
        await onSaveEdit(run.id, { markdown_blueprint: draftText });
      } else if (activeTab === "mermaid") {
        await onSaveEdit(run.id, { mermaid_diagram: draftText });
      } else {
        await onSaveEdit(run.id, { rendered_output: draftText });
      }
      setIsEditing(false);
    } finally {
      setIsSaving(false);
    }
  };

  const handlePublish = async (): Promise<void> => {
    if (!onPublish) return;
    setIsPublishing(true);
    try {
      await onPublish(run.id);
    } finally {
      setIsPublishing(false);
    }
  };

  return (
    <article className={isChatTarget ? "artifact-targeted" : undefined}>
      <header className="row-between">
        <div>
          <h4 style={{ marginBottom: "0.2rem" }}>
            {run.output_target.toUpperCase()} Architecture Artifacts ({run.output_format.toUpperCase()})
            {activeLens?.title ? (
              <>
                {" "}
                <span className="pill pill-primary">Lens: {activeLens.title}</span>
              </>
            ) : null}
          </h4>
          <small className="muted">
            Engine: {run.ontology_engine} · LLM: {run.llm_provider} · Entities:{" "}
            {String(run.summary.entity_count ?? 0)}
          </small>
        </div>
        <div className="row-gap">
          <span className={run.is_valid ? "pill pill-ok" : "pill pill-err"}>
            {run.is_valid ? "Schema Valid" : `${run.validation_errors.length} Errors`}
          </span>
          {editable && onSelectForChat ? (
            <button
              type="button"
              className={isChatTarget ? "btn-compact" : "outline btn-compact"}
              onClick={() => onSelectForChat(run.id)}
            >
              {isChatTarget ? "Targeted in Chat" : "Edit in Chat"}
            </button>
          ) : null}
          {editable && onForceRegenerate ? (
            <button
              type="button"
              className="outline secondary btn-compact"
              onClick={() => void onForceRegenerate(run.output_target, run.output_format)}
            >
              Force Regenerate
            </button>
          ) : null}
          {editable && onPublish ? (
            <button
              type="button"
              className="outline secondary btn-compact"
              aria-busy={isPublishing}
              disabled={isPublishing}
              onClick={() => void handlePublish()}
            >
              Publish ({storageProvider})
            </button>
          ) : null}
          {bundle?.markdown_blueprint ? (
            <button
              type="button"
              className="outline secondary btn-compact"
              onClick={() =>
                triggerFileDownload(
                  `${run.project_id}-blueprint.md`,
                  bundle.markdown_blueprint,
                  "text/markdown"
                )
              }
            >
              Download .md
            </button>
          ) : null}
          {bundle?.mermaid_diagram ? (
            <button
              type="button"
              className="outline secondary btn-compact"
              onClick={() =>
                triggerFileDownload(
                  `${run.project_id}-architecture.mmd`,
                  bundle.mermaid_diagram,
                  "text/plain"
                )
              }
            >
              Download .mmd
            </button>
          ) : null}
          <button
            type="button"
            className="outline secondary btn-compact"
            onClick={() => void handleCopyArtifact("header-spec", run.rendered_output)}
          >
            {copiedKey === "header-spec" ? "Copied Spec!" : `Copy .${ext}`}
          </button>
          <button
            type="button"
            className="outline btn-compact"
            onClick={() =>
              triggerFileDownload(
                `${run.project_id}-${run.output_target}.${ext}`,
                run.rendered_output,
                mime
              )
            }
          >
            Download .{ext}
          </button>
        </div>
      </header>

      {publication ? (
        <div className="row-between" style={{ marginBottom: "0.75rem" }}>
          <small className="muted">
            <span className="pill pill-primary">Stored: {publication.provider}</span>{" "}
            <code>{publication.uri}</code> ({publication.files.length} files)
          </small>
        </div>
      ) : null}

      {processedArtifacts.length > 0 || readProfile?.dominant_channel ? (
        <details className="provenance-panel" style={{ paddingBottom: "0.5rem" }}>
          <summary style={{ marginBottom: 0 }}>
            <strong>
              Generated From (How Information Was Read)
              {autoSelected ? " · Auto-Selected Target" : ""}
            </strong>{" "}
            <small className="muted">
              ({processedArtifacts.length} sources · Code: {codeFiles.length} · Docs:{" "}
              {docsProcessed.length})
            </small>
          </summary>
          <div className="row-gap" style={{ marginTop: "0.55rem" }}>
            {readProfile?.dominant_channel ? (
              <span className="pill pill-primary">
                Dominant: {readProfile.dominant_channel}
              </span>
            ) : null}
            <span className="pill pill-primary">Code Read: {codeFiles.length}</span>
            <span className="pill">Docs &amp; Wikis: {docsProcessed.length}</span>
            <span className="pill">Diagrams: {diagramsProcessed.length}</span>
            <span className="pill">Chat: {conversations.length}</span>
          </div>
          {readProfile?.recommendation_reason ? (
            <p className="muted" style={{ margin: "0.4rem 0" }}>
              <small>{readProfile.recommendation_reason}</small>
            </p>
          ) : null}
          <div className="provenance-list">
            {processedArtifacts.slice(0, 50).map((art, idx) => (
              <div key={`${art.source_id}-${art.title}-${idx}`} className="provenance-chip">
                <span className="pill pill-ok">{art.artifact_type}</span> <code>{art.title}</code>{" "}
                <small className="muted">
                  ({art.read_method ? `${art.plugin_name} · ${art.read_method}` : art.plugin_name})
                </small>
              </div>
            ))}
            {processedArtifacts.length > 50 ? (
              <div className="provenance-chip">
                <small className="muted">
                  +{processedArtifacts.length - 50} more files processed
                </small>
              </div>
            ) : null}
          </div>
        </details>
      ) : null}

      {run.validation_errors.length > 0 ? (
        <ul className="error-banner">
          {run.validation_errors.map((err) => (
            <li key={err}>{err}</li>
          ))}
        </ul>
      ) : null}

      {bundle ? (
        <div className="row-between" style={{ marginBottom: "0.75rem", gap: "0.5rem" }}>
          <div className="artifact-tab-bar">
            {bundle.application_summary ? (
              <button
                type="button"
                className={activeTab === "summary" ? "" : "outline secondary"}
                onClick={() => {
                  setIsEditing(false);
                  setActiveTab("summary");
                }}
              >
                App Summary
              </button>
            ) : null}
            <button
              type="button"
              className={activeTab === "hierarchy" ? "" : "outline secondary"}
              onClick={() => {
                setIsEditing(false);
                setActiveTab("hierarchy");
              }}
            >
              Hierarchy Explorer
            </button>
            <button
              type="button"
              className={activeTab === "diagram" ? "" : "outline secondary"}
              onClick={() => {
                setIsEditing(false);
                setActiveTab("diagram");
              }}
            >
              Visual Diagram
            </button>
            <button
              type="button"
              className={activeTab === "mermaidView" ? "" : "outline secondary"}
              onClick={() => {
                setIsEditing(false);
                setActiveTab("mermaidView");
              }}
            >
              Mermaid View
            </button>
            <button
              type="button"
              className={activeTab === "orbis3d" ? "" : "outline secondary"}
              onClick={() => {
                setIsEditing(false);
                setActiveTab("orbis3d");
              }}
            >
              3D Layered View
            </button>
            <button
              type="button"
              className={activeTab === "mindwalk3d" ? "" : "outline secondary"}
              onClick={() => {
                setIsEditing(false);
                setActiveTab("mindwalk3d");
              }}
            >
              3D Code City
            </button>
            <button
              type="button"
              className={activeTab === "treesitter_networkx" ? "" : "outline secondary"}
              onClick={() => {
                setIsEditing(false);
                setActiveTab("treesitter_networkx");
              }}
            >
              Code Graph (Tree-sitter + NetworkX)
            </button>
            {bundle.drift_report ? (
              <button
                type="button"
                className={activeTab === "drift" ? "" : "outline secondary"}
                onClick={() => {
                  setIsEditing(false);
                  setActiveTab("drift");
                }}
              >
                Drift &amp; Evidence ({bundle.drift_report.documentation_drift_count + bundle.drift_report.undocumented_reality_count})
              </button>
            ) : null}
            <button
              type="button"
              className={activeTab === "blueprint" ? "" : "outline secondary"}
              onClick={() => {
                setIsEditing(false);
                setActiveTab("blueprint");
              }}
            >
              Architecture Blueprint
            </button>
            <button
              type="button"
              className={activeTab === "mermaid" ? "" : "outline secondary"}
              onClick={() => {
                setIsEditing(false);
                setActiveTab("mermaid");
              }}
            >
              Mermaid Code
            </button>
            <button
              type="button"
              className={activeTab === "spec" ? "" : "outline secondary"}
              onClick={() => {
                setIsEditing(false);
                setActiveTab("spec");
              }}
            >
              {run.output_target.toUpperCase()} Spec ({ext.toUpperCase()})
            </button>
          </div>
          <div className="row-gap">
            <button
              type="button"
              className="outline secondary btn-compact"
              onClick={() => void handleCopyArtifact(`tab-${activeTab}`, activeCopy.content)}
            >
              {copiedKey === `tab-${activeTab}` ? "Copied!" : activeCopy.label}
            </button>
            {canInlineEdit && !isEditing ? (
              <button type="button" className="outline btn-compact" onClick={startEdit}>
                Edit Artifact
              </button>
            ) : null}
          </div>
        </div>
      ) : canInlineEdit && !isEditing ? (
        <div className="row-between" style={{ marginBottom: "0.5rem" }}>
          <small className="muted">Direct artifact editor</small>
          <div className="row-gap">
            <button
              type="button"
              className="outline secondary btn-compact"
              onClick={() => void handleCopyArtifact("raw-spec", run.rendered_output)}
            >
              {copiedKey === "raw-spec" ? "Copied!" : `Copy .${ext}`}
            </button>
            <button type="button" className="outline btn-compact" onClick={startEdit}>
              Edit Artifact
            </button>
          </div>
        </div>
      ) : null}

      {isEditing ? (
        <div>
          <textarea
            aria-label="Edit artifact content"
            className="artifact-editor"
            rows={14}
            value={draftText}
            onChange={(e) => setDraftText(e.target.value)}
          />
          <div className="row-gap">
            <button
              type="button"
              className="btn-compact"
              aria-busy={isSaving}
              disabled={isSaving}
              onClick={() => void handleSave()}
            >
              Save Artifact Changes
            </button>
            <button
              type="button"
              className="outline secondary btn-compact"
              disabled={isSaving}
              onClick={() => setIsEditing(false)}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : activeTab === "summary" && bundle?.application_summary ? (
        <section className="app-summary-card">
          <h5>What {bundle.application_summary.project_name} Does</h5>
          <p>{bundle.application_summary.executive_summary}</p>
          {bundle.application_summary.lens_title &&
          bundle.application_summary.lens_insights &&
          bundle.application_summary.lens_insights.length > 0 ? (
            <div className="provenance-panel" style={{ marginBottom: "0.85rem" }}>
              <strong>{bundle.application_summary.lens_title} Lens Insights</strong>
              <ul style={{ marginBottom: 0, marginTop: "0.35rem" }}>
                {bundle.application_summary.lens_insights.map((insight) => (
                  <li key={insight}>{insight}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <p className="muted">
            <small>{bundle.application_summary.primary_purpose}</small>
          </p>

          {bundle.application_summary.tech_stack.length > 0 ? (
            <div style={{ marginBottom: "0.85rem" }}>
              <small className="muted" style={{ fontWeight: 700, display: "block", marginBottom: "0.3rem" }}>
                Detected Technology Stack
              </small>
              <div className="row-gap">
                {bundle.application_summary.tech_stack.map((tech) => (
                  <span key={tech} className="pill pill-primary">
                    {tech}
                  </span>
                ))}
              </div>
            </div>
          ) : null}

          <div className="grid">
            <div>
              <strong>Core Capabilities</strong>
              <ul>
                {bundle.application_summary.capabilities.map((cap) => (
                  <li key={cap}>{cap}</li>
                ))}
              </ul>
            </div>
            <div>
              <strong>Key Application Flows</strong>
              {bundle.application_summary.key_workflows.length > 0 ? (
                <ul>
                  {bundle.application_summary.key_workflows.map((wf) => (
                    <li key={wf}>{wf}</li>
                  ))}
                </ul>
              ) : (
                <p className="muted">Attach more sources or describe flows in chat to map workflows.</p>
              )}
            </div>
          </div>

          {bundle.application_summary.security_and_compliance.length > 0 ? (
            <div style={{ marginBottom: "0.85rem" }}>
              <small className="muted" style={{ fontWeight: 700, display: "block", marginBottom: "0.3rem" }}>
                Security &amp; Compliance Controls
              </small>
              <div className="row-gap">
                {bundle.application_summary.security_and_compliance.map((ctrl) => (
                  <span key={ctrl} className="pill pill-ok">
                    {ctrl}
                  </span>
                ))}
              </div>
            </div>
          ) : null}

          {bundle.application_summary.domain_map &&
          bundle.application_summary.domain_map.services.length > 0 ? (
            <div className="provenance-panel" style={{ marginBottom: "0.85rem" }}>
              <div className="row-between" style={{ marginBottom: "0.4rem" }}>
                <strong>Structural Service Boundaries (Two-Stage Map-Reduce)</strong>
                <div className="row-gap">
                  <span className="pill pill-primary">
                    {bundle.application_summary.domain_map.service_count} Services
                  </span>
                  <span className="pill">
                    Noise Filtered: {bundle.application_summary.domain_map.noise_files_filtered}
                  </span>
                  <span className="pill pill-ok">
                    Compressed:{" "}
                    {Math.round(bundle.application_summary.domain_map.compression_ratio * 100)}%
                  </span>
                </div>
              </div>
              <div className="overflow-auto">
                <table className="striped" style={{ marginBottom: 0 }}>
                  <thead>
                    <tr>
                      <th>Service / Domain</th>
                      <th>Business Problem</th>
                      <th>Public APIs &amp; Events</th>
                      <th>Owned Data</th>
                    </tr>
                  </thead>
                  <tbody>
                    {bundle.application_summary.domain_map.services.map((svc) => (
                      <tr key={svc.service_id}>
                        <td>
                          <strong>{svc.service_name}</strong>
                          <div>
                            <small className="muted">{svc.technology}</small>
                          </div>
                        </td>
                        <td>{svc.core_business_problem}</td>
                        <td>
                          {[...svc.exposed_apis.slice(0, 3), ...svc.published_events.slice(0, 2)].join(
                            ", "
                          ) || "—"}
                        </td>
                        <td>{svc.owned_data_entities.slice(0, 4).join(", ") || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {bundle.application_summary.domain_map?.dual_lens &&
          bundle.application_summary.domain_map.dual_lens.alignment_matrix.diagnostics.length > 0 ? (
            <div className="provenance-panel" style={{ marginBottom: "0.85rem" }}>
              <div className="row-between" style={{ marginBottom: "0.4rem" }}>
                <strong>Dual-Lens Alignment Matrix (Business vs. Tech)</strong>
                <div className="row-gap">
                  <span className="pill pill-primary">
                    Topology:{" "}
                    {bundle.application_summary.domain_map.dual_lens.tech_lens.topology_style.replace(
                      /_/g,
                      " "
                    )}
                  </span>
                  <span className="pill pill-ok">
                    Alignment:{" "}
                    {Math.round(
                      bundle.application_summary.domain_map.dual_lens.alignment_matrix
                        .alignment_score * 100
                    )}
                    %
                  </span>
                  {bundle.application_summary.domain_map.dual_lens.alignment_matrix
                    .scattered_domains > 0 ? (
                    <span className="pill pill-warn">
                      Scattered:{" "}
                      {
                        bundle.application_summary.domain_map.dual_lens.alignment_matrix
                          .scattered_domains
                      }
                    </span>
                  ) : null}
                  {bundle.application_summary.domain_map.dual_lens.alignment_matrix
                    .leaky_abstraction_count > 0 ? (
                    <span className="pill pill-error">
                      Leaky:{" "}
                      {
                        bundle.application_summary.domain_map.dual_lens.alignment_matrix
                          .leaky_abstraction_count
                      }
                    </span>
                  ) : null}
                </div>
              </div>
              <div className="overflow-auto">
                <table className="striped" style={{ marginBottom: 0 }}>
                  <thead>
                    <tr>
                      <th>Subject</th>
                      <th>Diagnosis</th>
                      <th>Physical Folders</th>
                      <th>Recommendation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {bundle.application_summary.domain_map.dual_lens.alignment_matrix.diagnostics.map(
                      (diag, idx) => (
                        <tr key={`${diag.diagnosis}-${diag.subject}-${idx}`}>
                          <td>
                            <strong>{diag.subject}</strong>
                          </td>
                          <td>
                            <span
                              className={`pill ${
                                diag.severity === "high"
                                  ? "pill-error"
                                  : diag.severity === "warning"
                                    ? "pill-warn"
                                    : "pill-ok"
                              }`}
                            >
                              {diag.diagnosis.replace(/_/g, " ")}
                            </span>
                          </td>
                          <td>{diag.physical_folders.join(", ") || "—"}</td>
                          <td>{diag.recommendation}</td>
                        </tr>
                      )
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {bundle.application_summary.module_summaries.length > 0 ? (
            <div className="overflow-auto">
              <strong>Module &amp; Source Code Breakdown</strong>
              <table className="striped" style={{ marginTop: "0.4rem" }}>
                <thead>
                  <tr>
                    <th>Module</th>
                    <th>Kind</th>
                    <th>Technology</th>
                    <th>What It Does</th>
                  </tr>
                </thead>
                <tbody>
                  {bundle.application_summary.module_summaries.map((mod) => (
                    <tr key={`${mod.kind}-${mod.name}`}>
                      <td>
                        <strong>{mod.name}</strong>
                      </td>
                      <td>
                        <code>{mod.kind}</code>
                      </td>
                      <td>{mod.technology}</td>
                      <td>{mod.role_summary}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </section>
      ) : activeTab === "hierarchy" && bundle ? (
        <ArchitectureHierarchyExplorer
          title={`${run.output_target.toUpperCase()} Architecture`}
          nodes={bundle.graph_nodes}
          edges={bundle.graph_edges}
        />
      ) : activeTab === "diagram" && bundle ? (
        <ArchitectureDiagram
          title={`${run.output_target.toUpperCase()} Visual Architecture`}
          nodes={bundle.graph_nodes}
          edges={bundle.graph_edges}
          diagramConfig={bundle.diagram_config}
          downloadFilename={`${run.project_id}-${run.output_target}.svg`}
        />
      ) : activeTab === "mermaidView" && bundle ? (
        <MermaidView
          title={`${run.output_target.toUpperCase()} Architecture`}
          code={bundle.mermaid_diagram}
          downloadFilename={`${run.project_id}-${run.output_target}-mermaid.svg`}
          onSwitchToCode={() => {
            setIsEditing(false);
            setActiveTab("mermaid");
          }}
        />
      ) : activeTab === "orbis3d" && bundle ? (
        <Orbis3DArchitectureView
          title={`${run.output_target.toUpperCase()} Architecture`}
          nodes={bundle.graph_nodes}
          edges={bundle.graph_edges}
          diagramConfig={bundle.diagram_config}
        />
      ) : activeTab === "mindwalk3d" && bundle ? (
        <Mindwalk3DView
          title={`${run.output_target.toUpperCase()} Architecture`}
          nodes={bundle.graph_nodes}
          edges={bundle.graph_edges}
          processedArtifacts={processedArtifacts}
        />
      ) : activeTab === "treesitter_networkx" && bundle ? (
        <TreeSitterNetworkXView
          title={`${run.output_target.toUpperCase()} Architecture`}
          nodes={bundle.graph_nodes}
          edges={bundle.graph_edges}
          codeGraph={
            (run.summary.networkx_code_graph as Record<string, unknown> | undefined) ?? null
          }
        />
      ) : activeTab === "drift" && bundle?.drift_report ? (
        <ArchitectureDriftPanel report={bundle.drift_report} />
      ) : activeTab === "blueprint" && bundle ? (
        <pre className="code-output">{bundle.markdown_blueprint}</pre>
      ) : activeTab === "mermaid" && bundle ? (
        <pre className="code-output">{bundle.mermaid_diagram}</pre>
      ) : (
        <pre className="code-output">{run.rendered_output}</pre>
      )}
    </article>
  );
};
