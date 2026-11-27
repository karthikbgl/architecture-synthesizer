import React, { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { ObservabilityDashboard, TraceRecord } from "../types/api";

interface LangfuseDashboardProps {
  api: ApiClient;
  projectId?: string;
}

export const LangfuseDashboard: React.FC<LangfuseDashboardProps> = ({ api, projectId }) => {
  const [dashboard, setDashboard] = useState<ObservabilityDashboard | null>(null);
  const [selectedTrace, setSelectedTrace] = useState<TraceRecord | null>(null);

  const refresh = async (): Promise<void> => {
    const data = await api.getObservabilityDashboard(projectId);
    setDashboard(data);
    if (data.recent_traces.length > 0) {
      setSelectedTrace(data.recent_traces[0]);
    }
  };

  useEffect(() => {
    void api.getObservabilityDashboard(projectId).then((data) => {
      setDashboard(data);
      setSelectedTrace(data.recent_traces[0] ?? null);
    });
  }, [api, projectId]);

  if (!dashboard) {
    return <p aria-busy="true">Loading Langfuse observability telemetry...</p>;
  }

  return (
    <section>
      <article>
        <header className="row-between">
          <div>
            <h4 style={{ marginBottom: "0.2rem" }}>
              Langfuse Monitoring &amp; LLM Observability Dashboard
            </h4>
            <small className="muted">
              Sink: <strong>{dashboard.telemetry_provider}</strong> · Remote Langfuse:{" "}
              {dashboard.langfuse_configured
                ? "Connected"
                : "Local Store (set LANGFUSE keys to stream)"}
              {dashboard.langfuse_host ? ` · Host: ${dashboard.langfuse_host}` : ""}
            </small>
          </div>
          <div className="row-gap">
            {dashboard.langfuse_host ? (
              <a
                className="pill pill-primary"
                href={dashboard.langfuse_host}
                target="_blank"
                rel="noreferrer"
              >
                Open Langfuse UI ↗
              </a>
            ) : null}
            <button
              type="button"
              className="outline btn-compact"
              onClick={() => void refresh()}
            >
              Refresh Telemetry
            </button>
          </div>
        </header>

        <div className="metrics-grid">
          <div className="metric-tile">
            <strong>{dashboard.total_traces}</strong>
            <small className="muted">Total Traces</small>
          </div>
          <div className="metric-tile">
            <strong>{dashboard.total_generations}</strong>
            <small className="muted">LLM Generations</small>
          </div>
          <div className="metric-tile">
            <strong>{dashboard.total_tokens}</strong>
            <small className="muted">Estimated Tokens</small>
          </div>
          <div className="metric-tile">
            <strong>{dashboard.avg_latency_ms} ms</strong>
            <small className="muted">Avg Latency</small>
          </div>
          <div className="metric-tile">
            <strong>{Math.round(dashboard.error_rate * 100)}%</strong>
            <small className="muted">Error Rate</small>
          </div>
        </div>

        {Object.keys(dashboard.avg_scores).length > 0 ? (
          <div className="row-gap">
            <small className="muted">
              <strong>Avg Eval Scores:</strong>
            </small>
            {Object.entries(dashboard.avg_scores).map(([k, v]) => (
              <span key={k} className="pill pill-ok">
                {k}: {v}
              </span>
            ))}
          </div>
        ) : null}
      </article>

      <article>
        <header>
          <h4 style={{ marginBottom: 0 }}>Recent Traces ({dashboard.recent_traces.length})</h4>
        </header>
        {dashboard.recent_traces.length === 0 ? (
          <p className="muted">
            No traces captured yet. Send a chat message, run an eval, or synthesize a project to
            populate telemetry.
          </p>
        ) : (
          <div className="overflow-auto">
            <table className="striped">
              <thead>
                <tr>
                  <th>Trace</th>
                  <th>Orchestrator</th>
                  <th>LLM</th>
                  <th>Tokens</th>
                  <th>Latency</th>
                  <th>Langfuse</th>
                </tr>
              </thead>
              <tbody>
                {dashboard.recent_traces.map((tr) => (
                  <tr key={tr.id}>
                    <td>
                      <button
                        type="button"
                        className="outline btn-compact"
                        onClick={() => setSelectedTrace(tr)}
                      >
                        {tr.name}
                      </button>
                    </td>
                    <td>{tr.orchestrator || "direct"}</td>
                    <td>{tr.llm_model || tr.llm_provider || "—"}</td>
                    <td>{tr.total_tokens}</td>
                    <td>{tr.latency_ms} ms</td>
                    <td>
                      <span className={tr.langfuse_synced ? "pill pill-ok" : "pill"}>
                        {tr.langfuse_synced ? "Synced" : "Local"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>

      {selectedTrace ? (
        <article>
          <header>
            <h4 style={{ marginBottom: "0.2rem" }}>
              Trace Detail: {selectedTrace.name} ({selectedTrace.id})
            </h4>
            <small className="muted">
              Template: {selectedTrace.template_id || "none"} · Spans:{" "}
              {selectedTrace.spans.length} · Scores: {selectedTrace.scores.length}
            </small>
          </header>
          {selectedTrace.spans.map((sp) => (
            <div key={sp.id} className="row-between list-row">
              <div>
                <strong>{sp.name}</strong> <span className="pill">{sp.span_type}</span>
              </div>
              <small className="muted">
                {sp.latency_ms} ms · {sp.prompt_tokens + sp.completion_tokens} tokens
              </small>
            </div>
          ))}
        </article>
      ) : null}
    </section>
  );
};
