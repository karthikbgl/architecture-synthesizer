import React, { useState } from "react";
import type { ApiClient } from "../api/client";
import type {
  ArchitectureDriftReport,
  ArchitectureOntology,
  DiagramStyleConfig,
  DualArmBenchmarkReport,
  OntologyValidationReport,
  ProcessedArtifactSummary,
  RetrievalReport,
} from "../types/api";
import { ArchitectureDiagram } from "./ArchitectureDiagram";
import { ArchitectureDriftPanel } from "./ArchitectureDriftPanel";
import { ArchitectureHierarchyExplorer } from "./ArchitectureHierarchyExplorer";
import { GenerationProgress } from "./GenerationProgress";
import { Mindwalk3DView } from "./Mindwalk3DView";
import { Orbis3DArchitectureView } from "./Orbis3DArchitectureView";
import { TreeSitterNetworkXView } from "./TreeSitterNetworkXView";

interface OntologyEvalPanelProps {
  api: ApiClient;
  projectId: string;
  editable: boolean;
  ontology: ArchitectureOntology | null;
  diagramConfig?: DiagramStyleConfig;
  onOntologyUpdated: (next: ArchitectureOntology) => void;
}

export const OntologyEvalPanel: React.FC<OntologyEvalPanelProps> = ({
  api,
  projectId,
  editable,
  ontology,
  diagramConfig,
  onOntologyUpdated,
}) => {
  const [validation, setValidation] = useState<OntologyValidationReport | null>(null);
  const [dualArm, setDualArm] = useState<DualArmBenchmarkReport | null>(null);
  const [retrieval, setRetrieval] = useState<RetrievalReport | null>(null);
  const [termName, setTermName] = useState("");
  const [termDef, setTermDef] = useState("");
  const [statusMsg, setStatusMsg] = useState<string>("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isBuilding, setIsBuilding] = useState(false);
  const [buildLabel, setBuildLabel] = useState("");
  const [selectedEntityIds, setSelectedEntityIds] = useState<Set<string>>(() => new Set());
  const [isBatchCertifying, setIsBatchCertifying] = useState(false);
  const [viewMode, setViewMode] = useState<
    "hierarchy" | "2d" | "orbis" | "mindwalk" | "treesitter_networkx"
  >("hierarchy");

  const handleBuild = async (engine?: string): Promise<void> => {
    setErrorMsg(null);
    setStatusMsg("");
    setIsBuilding(true);
    setBuildLabel(
      engine === "nvidia_auto_ontology"
        ? "Building ontology with External Auto-Ontology Engine..."
        : "Building ontology with Native Semantic Engine..."
    );
    try {
      const built = await api.buildOntology(projectId, engine);
      onOntologyUpdated(built);
      const val = await api.validateOntology(projectId);
      setValidation(val);
      setStatusMsg(`Ontology v${built.version} built with ${built.engine}.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to build ontology");
    } finally {
      setIsBuilding(false);
      setBuildLabel("");
    }
  };

  const handleDualArm = async (engine?: string): Promise<void> => {
    setErrorMsg(null);
    try {
      const report = await api.runDualArmEval(projectId, engine);
      setDualArm(report);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Dual-arm evaluation failed");
    }
  };

  const handleRetrieval = async (engine?: string): Promise<void> => {
    setErrorMsg(null);
    try {
      const report = await api.runRetrievalEval(projectId, engine);
      setRetrieval(report);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Retrieval evaluation failed");
    }
  };

  const handleAddTerm = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    if (!termName.trim() || !termDef.trim()) return;
    setErrorMsg(null);
    try {
      const updated = await api.addBusinessTerm(projectId, termName, termDef);
      onOntologyUpdated(updated);
      setTermName("");
      setTermDef("");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to add business term");
    }
  };

  const handleBatchCertify = async (entityIds: string[], certified: boolean): Promise<void> => {
    if (entityIds.length === 0) return;
    setErrorMsg(null);
    setIsBatchCertifying(true);
    try {
      const next = await api.certifyEntitiesBatch(projectId, entityIds, certified);
      onOntologyUpdated(next);
      setSelectedEntityIds(new Set());
      setStatusMsg(
        `${certified ? "Certified" : "Uncertified"} ${entityIds.length} entit${entityIds.length === 1 ? "y" : "ies"} (v${next.version}).`
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Batch certification failed");
    } finally {
      setIsBatchCertifying(false);
    }
  };

  return (
    <section>
      <article>
        <header className="row-between">
          <h4 style={{ marginBottom: 0 }}>
            Semantic Architecture Ontology (Discover → Ground → Validate → Learn)
          </h4>
          {editable ? (
            <div className="row-gap">
              <button
                type="button"
                className="btn-compact"
                aria-busy={isBuilding}
                disabled={isBuilding}
                onClick={() => void handleBuild("native_graph")}
              >
                Build (Native)
              </button>
              <button
                type="button"
                className="outline btn-compact"
                disabled={isBuilding}
                onClick={() => void handleBuild("nvidia_auto_ontology")}
              >
                Build (Auto-Ontology)
              </button>
            </div>
          ) : null}
        </header>

        {isBuilding ? <GenerationProgress mode="ontology" label={buildLabel} /> : null}
        {statusMsg ? <p className="notice">{statusMsg}</p> : null}
        {errorMsg ? <p className="error-banner">{errorMsg}</p> : null}

        {ontology ? (
          <div className="metrics-grid">
            <div className="metric-tile">
              <strong>{validation ? validation.entity_count : ontology.entities.length}</strong>
              <small className="muted">Entities ({ontology.engine})</small>
            </div>
            <div className="metric-tile">
              <strong>{validation ? validation.relation_count : ontology.relations.length}</strong>
              <small className="muted">Relations</small>
            </div>
            <div className="metric-tile">
              <strong>{validation ? validation.term_count : ontology.business_terms.length}</strong>
              <small className="muted">Business Terms</small>
            </div>
            <div className="metric-tile">
              <strong>
                {validation
                  ? `${Math.round(validation.certified_ratio * 100)}%`
                  : `v${ontology.version}`}
              </strong>
              <small className="muted">{validation ? "Certified" : "Ontology Version"}</small>
            </div>
          </div>
        ) : null}

        {ontology && ontology.entities.length > 0 ? (
          <>
            <div className="artifact-tab-bar" style={{ marginBottom: "0.75rem" }}>
              <button
                type="button"
                className={
                  viewMode === "hierarchy" ? "btn-compact" : "outline secondary btn-compact"
                }
                onClick={() => setViewMode("hierarchy")}
              >
                Hierarchy Explorer
              </button>
              <button
                type="button"
                className={viewMode === "2d" ? "btn-compact" : "outline secondary btn-compact"}
                onClick={() => setViewMode("2d")}
              >
                2D Layered Diagram
              </button>
              <button
                type="button"
                className={viewMode === "orbis" ? "btn-compact" : "outline secondary btn-compact"}
                onClick={() => setViewMode("orbis")}
              >
                3D Layered View
              </button>
              <button
                type="button"
                className={viewMode === "mindwalk" ? "btn-compact" : "outline secondary btn-compact"}
                onClick={() => setViewMode("mindwalk")}
              >
                3D Code City
              </button>
              <button
                type="button"
                className={
                  viewMode === "treesitter_networkx"
                    ? "btn-compact"
                    : "outline secondary btn-compact"
                }
                onClick={() => setViewMode("treesitter_networkx")}
              >
                Code Graph (Tree-sitter + NetworkX)
              </button>
            </div>
            {viewMode === "hierarchy" ? (
              <ArchitectureHierarchyExplorer
                title={`${ontology.project_name} Ontology`}
                nodes={ontology.entities}
                edges={ontology.relations}
                api={api}
                projectId={projectId}
              />
            ) : viewMode === "orbis" ? (
              <Orbis3DArchitectureView
                title={`${ontology.project_name} Ontology`}
                nodes={ontology.entities}
                edges={ontology.relations}
                diagramConfig={diagramConfig}
              />
            ) : viewMode === "mindwalk" ? (
              <Mindwalk3DView
                title={`${ontology.project_name} Ontology`}
                nodes={ontology.entities}
                edges={ontology.relations}
              />
            ) : viewMode === "treesitter_networkx" ? (
              <TreeSitterNetworkXView
                title={`${ontology.project_name} Ontology`}
                nodes={ontology.entities}
                edges={ontology.relations}
                codeGraph={
                  (ontology.metadata?.networkx_code_graph as Record<string, unknown> | undefined) ??
                  null
                }
              />
            ) : (
              <ArchitectureDiagram
                title={`${ontology.project_name} Ontology Architecture Graph`}
                nodes={ontology.entities}
                edges={ontology.relations}
                diagramConfig={diagramConfig}
                downloadFilename={`${ontology.project_id}-ontology-graph.svg`}
              />
            )}
            {ontology.metadata.drift_report ? (
              <div style={{ marginTop: "0.75rem" }}>
                <ArchitectureDriftPanel
                  report={ontology.metadata.drift_report as ArchitectureDriftReport}
                />
              </div>
            ) : null}
            {editable ? (
              <div
                className="row-between"
                style={{ marginTop: "0.9rem", marginBottom: "0.35rem", flexWrap: "wrap" }}
              >
                <small className="muted">
                  <strong>
                    Entities ({ontology.entities.length}) ·{" "}
                    {ontology.entities.filter((e) => e.certified).length} certified
                  </strong>
                  {selectedEntityIds.size > 0 ? ` · ${selectedEntityIds.size} selected` : ""}
                </small>
                <div className="row-gap" style={{ flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn-compact"
                    disabled={selectedEntityIds.size === 0 || isBatchCertifying}
                    onClick={() =>
                      void handleBatchCertify(Array.from(selectedEntityIds), true)
                    }
                  >
                    Certify Selected ({selectedEntityIds.size})
                  </button>
                  <button
                    type="button"
                    className="outline secondary btn-compact"
                    disabled={selectedEntityIds.size === 0 || isBatchCertifying}
                    onClick={() =>
                      void handleBatchCertify(Array.from(selectedEntityIds), false)
                    }
                  >
                    Uncertify Selected
                  </button>
                  {ontology.entities.some((e) => !e.certified) ? (
                    <button
                      type="button"
                      className="outline btn-compact"
                      disabled={isBatchCertifying}
                      onClick={() =>
                        void handleBatchCertify(
                          ontology.entities.filter((e) => !e.certified).map((e) => e.id),
                          true
                        )
                      }
                    >
                      Certify All Uncertified (
                      {ontology.entities.filter((e) => !e.certified).length})
                    </button>
                  ) : null}
                </div>
              </div>
            ) : null}
            <div className="overflow-auto" style={{ marginTop: editable ? "0.25rem" : "1rem" }}>
              <table className="striped">
                <thead>
                  <tr>
                    {editable ? (
                      <th style={{ width: "2rem" }}>
                        <input
                          type="checkbox"
                          aria-label="Select all entities"
                          style={{ marginBottom: 0 }}
                          checked={
                            ontology.entities.length > 0 &&
                            ontology.entities.every((e) => selectedEntityIds.has(e.id))
                          }
                          onChange={(e) => {
                            if (e.target.checked) {
                              setSelectedEntityIds(new Set(ontology.entities.map((ent) => ent.id)));
                            } else {
                              setSelectedEntityIds(new Set());
                            }
                          }}
                        />
                      </th>
                    ) : null}
                    <th>Entity</th>
                    <th>Kind</th>
                    <th>Technology</th>
                    <th>Description &amp; Source Inputs</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {ontology.entities.map((ent) => {
                    const rels = ontology.relations.filter(
                      (r) => r.source_id === ent.id || r.target_id === ent.id
                    );
                    const isChecked = selectedEntityIds.has(ent.id);
                    return (
                      <tr key={ent.id}>
                        {editable ? (
                          <td>
                            <input
                              type="checkbox"
                              aria-label={`Select ${ent.name}`}
                              style={{ marginBottom: 0 }}
                              checked={isChecked}
                              onChange={() =>
                                setSelectedEntityIds((prev) => {
                                  const next = new Set(prev);
                                  if (next.has(ent.id)) next.delete(ent.id);
                                  else next.add(ent.id);
                                  return next;
                                })
                              }
                            />
                          </td>
                        ) : null}
                        <td>
                          <strong>{ent.name}</strong>
                          <div>
                            <small className="muted">
                              Confidence: {Math.round((ent.confidence ?? 0) * 100)}%
                            </small>
                          </div>
                        </td>
                        <td>
                          <code>{ent.kind}</code>
                        </td>
                        <td>{ent.technology || "—"}</td>
                        <td>
                          <div>{ent.description || "—"}</div>
                          <div className="row-gap" style={{ marginTop: "0.25rem" }}>
                            {(ent.provenance ?? []).length > 0 ? (
                              (ent.provenance ?? []).slice(0, 4).map((src) => (
                                <span key={src} className="provenance-chip">
                                  <code>{src}</code>
                                </span>
                              ))
                            ) : (
                              <small className="muted">Source: ontology</small>
                            )}
                            {rels.length > 0 ? (
                              <small className="muted">· {rels.length} link(s)</small>
                            ) : null}
                          </div>
                        </td>
                        <td>
                          <div className="row-gap">
                            {ent.certified ? (
                              <>
                                <span className="pill pill-ok">Certified</span>
                                {editable ? (
                                  <button
                                    type="button"
                                    className="outline secondary btn-compact"
                                    onClick={async () => {
                                      const next = await api.certifyEntity(projectId, ent.id, false);
                                      onOntologyUpdated(next);
                                    }}
                                  >
                                    Uncertify
                                  </button>
                                ) : null}
                              </>
                            ) : (
                              <>
                                <span className="pill">Discovered</span>
                                {editable ? (
                                  <button
                                    type="button"
                                    className="outline btn-compact"
                                    onClick={async () => {
                                      const next = await api.certifyEntity(projectId, ent.id, true);
                                      onOntologyUpdated(next);
                                    }}
                                  >
                                    Certify
                                  </button>
                                ) : null}
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {Array.isArray(ontology.metadata?.processed_artifacts) &&
            (ontology.metadata.processed_artifacts as ProcessedArtifactSummary[]).length > 0 ? (
              <details className="provenance-panel" style={{ marginTop: "0.75rem" }}>
                <summary style={{ marginBottom: 0 }}>
                  <strong>
                    Inputs Put Into Ontology (
                    {(ontology.metadata.processed_artifacts as ProcessedArtifactSummary[]).length}{" "}
                    items)
                  </strong>
                </summary>
                <div className="provenance-list">
                  {(ontology.metadata.processed_artifacts as ProcessedArtifactSummary[])
                    .slice(0, 50)
                    .map((art, idx) => (
                      <div key={`${art.source_id}-${art.title}-${idx}`} className="provenance-chip">
                        <span className="pill pill-ok">{art.artifact_type}</span>{" "}
                        <code>{art.title}</code>{" "}
                        <small className="muted">
                          ({art.plugin_name} · {art.char_count} chars)
                        </small>
                      </div>
                    ))}
                </div>
              </details>
            ) : null}

            {ontology.business_terms.length > 0 ? (
              <div className="provenance-panel" style={{ marginTop: "0.75rem" }}>
                <strong>Business Terms ({ontology.business_terms.length})</strong>
                <ul style={{ marginBottom: 0, marginTop: "0.35rem" }}>
                  {ontology.business_terms.map((t) => (
                    <li key={t.id}>
                      <strong>{t.term}</strong>
                      {t.certified ? (
                        <>
                          {" "}
                          <span className="pill pill-ok">Certified</span>
                        </>
                      ) : null}
                      : {t.definition}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </>
        ) : (
          <p className="muted">No ontology discovered yet. Attach sources and click Build.</p>
        )}

        {editable ? (
          <form onSubmit={(e) => void handleAddTerm(e)} style={{ marginTop: "1rem" }}>
            <fieldset role="group">
              <input
                placeholder="Certified Business Term"
                value={termName}
                onChange={(e) => setTermName(e.target.value)}
              />
              <input
                placeholder="Canonical business definition"
                value={termDef}
                onChange={(e) => setTermDef(e.target.value)}
              />
              <button type="submit">Add Term</button>
            </fieldset>
          </form>
        ) : null}
      </article>

      <article>
        <header className="row-between">
          <h4 style={{ marginBottom: 0 }}>Ontology Evaluation Benchmarks</h4>
          {editable ? (
            <div className="row-gap">
              <button
                type="button"
                className="btn-compact"
                onClick={() => void handleDualArm("nvidia_auto_ontology_eval")}
              >
                Run Dual-Arm Benchmark
              </button>
              <button
                type="button"
                className="outline btn-compact"
                onClick={() => void handleRetrieval("nvidia_auto_ontology_eval")}
              >
                Run Retrieval Eval
              </button>
            </div>
          ) : null}
        </header>

        {dualArm ? (
          <div className="metrics-grid">
            <div className="metric-tile">
              <strong>{dualArm.control_avg_score}</strong>
              <small className="muted">Control (Raw)</small>
            </div>
            <div className="metric-tile">
              <strong>{dualArm.treatment_avg_score}</strong>
              <small className="muted">Treatment (Ontology)</small>
            </div>
            <div className="metric-tile">
              <strong>
                {dualArm.score_delta >= 0 ? `+${dualArm.score_delta}` : dualArm.score_delta}
              </strong>
              <small className="muted">Ontology Delta</small>
            </div>
          </div>
        ) : null}

        {retrieval ? (
          <div className="metrics-grid">
            <div className="metric-tile">
              <strong>{retrieval.precision_at_k}</strong>
              <small className="muted">Precision@K</small>
            </div>
            <div className="metric-tile">
              <strong>{retrieval.recall_at_k}</strong>
              <small className="muted">Recall@K</small>
            </div>
            <div className="metric-tile">
              <strong>{retrieval.mrr}</strong>
              <small className="muted">MRR</small>
            </div>
          </div>
        ) : null}
      </article>
    </section>
  );
};
