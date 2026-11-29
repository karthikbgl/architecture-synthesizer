import React, { useEffect, useState } from "react";

interface GenerationProgressProps {
  mode: "synthesis" | "ontology";
  label?: string;
}

const STAGES: Record<"synthesis" | "ontology", string[]> = {
  synthesis: [
    "Reading attached sources & repositories",
    "Discovering & grounding semantic ontology",
    "Rendering Visual SVG Diagram, Blueprint & Mermaid",
    "Validating schema conformance & logging telemetry trace",
  ],
  ontology: [
    "Reading code, documentation & diagrams from sources",
    "Extracting components, APIs, data stores & controls",
    "Grounding business glossary & validating ontology graph",
  ],
};

export const GenerationProgress: React.FC<GenerationProgressProps> = ({ mode, label }) => {
  const stages = STAGES[mode];
  const [activeIdx, setActiveIdx] = useState(0);
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    const stageTimer = window.setInterval(() => {
      setActiveIdx((prev) => (prev < stages.length - 1 ? prev + 1 : prev));
    }, 1200);
    const clockTimer = window.setInterval(() => {
      setElapsed((prev) => prev + 1);
    }, 1000);
    return () => {
      window.clearInterval(stageTimer);
      window.clearInterval(clockTimer);
    };
  }, [stages.length]);

  return (
    <article className="generating-card" role="status" aria-live="polite">
      <div className="row-between" style={{ marginBottom: "0.45rem" }}>
        <strong aria-busy="true">{label || "Generating architecture artifacts..."}</strong>
        <span className="pill pill-primary">{elapsed}s</span>
      </div>
      <progress />
      <ul className="generation-stages">
        {stages.map((stage, idx) => {
          const stateClass =
            idx < activeIdx
              ? "stage-done"
              : idx === activeIdx
                ? "stage-active"
                : "stage-pending";
          const marker = idx < activeIdx ? "✓" : idx === activeIdx ? "●" : "○";
          return (
            <li key={stage} className={stateClass}>
              <span>{marker}</span> {stage}
            </li>
          );
        })}
      </ul>
    </article>
  );
};
