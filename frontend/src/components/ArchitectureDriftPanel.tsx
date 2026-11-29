import React, { useMemo, useState } from "react";
import type { ArchitectureDriftReport, DriftStatus } from "../types/api";

interface ArchitectureDriftPanelProps {
  report: ArchitectureDriftReport;
  onSelectEntity?: (entityId: string) => void;
}

const STATUS_META: Record<DriftStatus, { label: string; pillClass: string }> = {
  confirmed: { label: "Confirmed", pillClass: "pill pill-ok" },
  undocumented_reality: { label: "Shadow Architecture", pillClass: "pill pill-primary" },
  documentation_drift: { label: "Doc Drift (Stale)", pillClass: "pill pill-warn" },
  unverified: { label: "Unverified", pillClass: "pill" },
};

export const ArchitectureDriftPanel: React.FC<ArchitectureDriftPanelProps> = ({
  report,
  onSelectEntity,
}) => {
  const [filter, setFilter] = useState<"all" | DriftStatus>("all");

  const visibleFindings = useMemo(
    () =>
      filter === "all" ? report.findings : report.findings.filter((f) => f.status === filter),
    [report.findings, filter]
  );

  return (
    <section aria-label="Architecture Drift and Evidence Reconciliation" className="provenance-panel">
      <div className="row-between" style={{ marginBottom: "0.55rem", flexWrap: "wrap" }}>
        <div>
          <strong style={{ fontSize: "0.94rem" }}>
            Bidirectional Doc ↔ Code Reconciliation &amp; Drift
          </strong>
          <small className="muted" style={{ display: "block" }}>
            Compares deterministic code/dependency ground truth against documentation &amp; ADRs.
          </small>
        </div>
        <span className="pill">Drift Score: {Math.round(report.drift_score * 100)}%</span>
      </div>

      <div className="metrics-grid" style={{ marginBottom: "0.65rem" }}>
        <div className="metric-tile">
          <strong>{report.confirmed_count}</strong>
          <small className="muted">Confirmed (Code + Docs)</small>
        </div>
        <div className="metric-tile">
          <strong>{report.undocumented_reality_count}</strong>
          <small className="muted">Shadow Reality (Code Only)</small>
        </div>
        <div className="metric-tile">
          <strong>{report.documentation_drift_count}</strong>
          <small className="muted">Doc Drift (Docs Only)</small>
        </div>
      </div>

      <div className="artifact-tab-bar" style={{ marginBottom: "0.55rem" }}>
        <button
          type="button"
          className={filter === "all" ? "" : "outline secondary"}
          onClick={() => setFilter("all")}
        >
          All ({report.findings.length})
        </button>
        <button
          type="button"
          className={filter === "documentation_drift" ? "" : "outline secondary"}
          onClick={() => setFilter("documentation_drift")}
        >
          Doc Drift ({report.documentation_drift_count})
        </button>
        <button
          type="button"
          className={filter === "undocumented_reality" ? "" : "outline secondary"}
          onClick={() => setFilter("undocumented_reality")}
        >
          Shadow Reality ({report.undocumented_reality_count})
        </button>
        <button
          type="button"
          className={filter === "confirmed" ? "" : "outline secondary"}
          onClick={() => setFilter("confirmed")}
        >
          Confirmed ({report.confirmed_count})
        </button>
      </div>

      {visibleFindings.length === 0 ? (
        <small className="muted">No findings in this category.</small>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
          {visibleFindings.slice(0, 40).map((item) => {
            const meta = STATUS_META[item.status] ?? STATUS_META.unverified;
            return (
              <div
                key={`${item.entity_id}-${item.status}`}
                style={{
                  border: "1px solid var(--pico-muted-border-color)",
                  borderRadius: "8px",
                  padding: "0.5rem 0.65rem",
                  background: "var(--pico-card-background-color)",
                }}
              >
                <div className="row-between" style={{ marginBottom: "0.2rem" }}>
                  <div className="row-gap">
                    {onSelectEntity ? (
                      <button
                        type="button"
                        className="hierarchy-tree-label"
                        style={{ padding: 0, fontWeight: 700 }}
                        onClick={() => onSelectEntity(item.entity_id)}
                      >
                        {item.entity_name}
                      </button>
                    ) : (
                      <strong>{item.entity_name}</strong>
                    )}
                    <small className="muted">({item.kind})</small>
                  </div>
                  <span className={meta.pillClass}>{meta.label}</span>
                </div>
                <small className="muted" style={{ display: "block", marginBottom: "0.25rem" }}>
                  {item.summary}
                </small>
                <div className="row-gap" style={{ flexWrap: "wrap" }}>
                  {item.code_evidence.map((ev) => (
                    <span key={`c-${ev}`} className="pill">
                      code: {ev}
                    </span>
                  ))}
                  {item.doc_evidence.map((ev) => (
                    <span key={`d-${ev}`} className="pill">
                      doc: {ev}
                    </span>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
};
