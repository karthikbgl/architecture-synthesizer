import React, { useMemo, useState } from "react";
import type { DomainEstimateItem } from "../types/api";

interface DomainMappingViewProps {
  domains: DomainEstimateItem[];
  classifiedBy?: string;
}

const BAITS_FILTERS = ["All", "Business", "Application", "Information", "Technology", "Security"] as const;

export const DomainMappingView: React.FC<DomainMappingViewProps> = ({
  domains,
  classifiedBy,
}) => {
  const [baitsFilter, setBaitsFilter] = useState<string>("All");
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return domains.filter((d) => {
      if (baitsFilter !== "All" && d.baits_domain !== baitsFilter) return false;
      if (!q) return true;
      const blob = [
        d.domain_name,
        d.architectural_style,
        ...d.sub_domains,
        ...(d.services ?? []),
        ...(d.microservices ?? []),
      ]
        .join(" ")
        .toLowerCase();
      return blob.includes(q);
    });
  }, [domains, baitsFilter, query]);

  if (domains.length === 0) return null;

  return (
    <article>
      <header className="row-between" style={{ flexWrap: "wrap", gap: "0.5rem" }}>
        <div>
          <h4 style={{ marginBottom: "0.15rem" }}>
            Domain, Sub-Domain &amp; Microservice Mappings ({filtered.length})
          </h4>
          <small className="muted">
            Structured hierarchy from Business/Technical Domains down to Sub-Domains, Services, and
            Microservices.
          </small>
        </div>
        <span className="pill">
          {classifiedBy?.startsWith("llm:") ? classifiedBy.toUpperCase() : "Static Analysis"}
        </span>
      </header>

      <div
        className="row-between"
        style={{ marginBottom: "0.75rem", flexWrap: "wrap", gap: "0.5rem" }}
      >
        <div role="group" aria-label="Filter mappings by BAITS domain" style={{ marginBottom: 0 }}>
          {BAITS_FILTERS.map((b) => (
            <button
              key={b}
              type="button"
              className={baitsFilter === b ? "btn-compact" : "outline secondary btn-compact"}
              onClick={() => setBaitsFilter(b)}
            >
              {b}
            </button>
          ))}
        </div>
        <input
          type="search"
          aria-label="Filter domain mappings"
          placeholder="Search domain, service, microservice..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          style={{ maxWidth: "260px", marginBottom: 0, padding: "0.35rem 0.6rem" }}
        />
      </div>

      {filtered.length === 0 ? (
        <p className="muted" style={{ marginBottom: 0 }}>
          No domain mappings match the current filter.
        </p>
      ) : (
        <div className="lens-grid">
          {filtered.map((item) => (
            <div key={item.domain_name} className="provenance-panel" style={{ marginBottom: 0 }}>
              <div className="row-between" style={{ marginBottom: "0.35rem", gap: "0.35rem" }}>
                <strong>{item.domain_name}</strong>
                <div className="row-gap" style={{ gap: "0.25rem" }}>
                  <span className="pill pill-primary">{item.baits_domain}</span>
                  <span className="pill">{item.architectural_style}</span>
                </div>
              </div>

              {item.rationale ? (
                <small className="muted" style={{ display: "block", marginBottom: "0.45rem" }}>
                  {item.rationale}
                </small>
              ) : null}

              <div className="grid" style={{ gap: "0.5rem" }}>
                <div>
                  <small className="muted" style={{ display: "block", fontWeight: 600 }}>
                    Sub-Domains
                  </small>
                  <div className="row-gap" style={{ gap: "0.25rem", marginTop: "0.2rem" }}>
                    {item.sub_domains.length > 0 ? (
                      item.sub_domains.map((sd) => (
                        <span key={sd} className="provenance-chip">
                          {sd}
                        </span>
                      ))
                    ) : (
                      <small className="muted">—</small>
                    )}
                  </div>
                </div>

                <div>
                  <small className="muted" style={{ display: "block", fontWeight: 600 }}>
                    Services
                  </small>
                  <div className="row-gap" style={{ gap: "0.25rem", marginTop: "0.2rem" }}>
                    {(item.services ?? []).length > 0 ? (
                      (item.services ?? []).map((svc) => (
                        <span key={svc} className="provenance-chip">
                          {svc}
                        </span>
                      ))
                    ) : (
                      <small className="muted">—</small>
                    )}
                  </div>
                </div>

                <div>
                  <small className="muted" style={{ display: "block", fontWeight: 600 }}>
                    Microservices
                  </small>
                  <div className="row-gap" style={{ gap: "0.25rem", marginTop: "0.2rem" }}>
                    {(item.microservices ?? []).length > 0 ? (
                      (item.microservices ?? []).map((ms) => (
                        <span key={ms} className="pill pill-ok">
                          {ms}
                        </span>
                      ))
                    ) : (
                      <small className="muted">—</small>
                    )}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </article>
  );
};
