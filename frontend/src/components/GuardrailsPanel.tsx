import React from "react";
import type { LLMGuardrailsConfig } from "../types/api";

export const DEFAULT_GUARDRAILS: LLMGuardrailsConfig = {
  enabled: true,
  enable_ingestion_gate: true,
  enforce_architecture_scope: true,
  block_prompt_injection: true,
  redact_pii_and_secrets: true,
  enable_context_gate: true,
  context_confidence_threshold: 0.35,
  max_context_chars: 6000,
  require_grounding_citations: true,
  fallback_on_output_fail: true,
  response_format_policy: "structured_concise",
  max_response_chars: 2000,
  blocked_topics: [],
};

interface GuardrailsPanelProps {
  value?: LLMGuardrailsConfig;
  onChange: (next: LLMGuardrailsConfig) => void;
  disabled?: boolean;
}

export const GuardrailsPanel: React.FC<GuardrailsPanelProps> = ({
  value,
  onChange,
  disabled = false,
}) => {
  const cfg: LLMGuardrailsConfig = { ...DEFAULT_GUARDRAILS, ...(value ?? {}) };

  const patch = (partial: Partial<LLMGuardrailsConfig>): void => {
    onChange({ ...cfg, ...partial });
  };

  return (
    <div className="guardrails-box">
      <div className="grid">
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={cfg.enabled}
            onChange={(e) => patch({ enabled: e.target.checked })}
            disabled={disabled}
          />
          Enable LLM Guardrails
        </label>
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={cfg.block_prompt_injection}
            onChange={(e) => patch({ block_prompt_injection: e.target.checked })}
            disabled={disabled || !cfg.enabled}
          />
          Block Prompt Injection
        </label>
      </div>

      <div className="grid">
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={cfg.redact_pii_and_secrets}
            onChange={(e) => patch({ redact_pii_and_secrets: e.target.checked })}
            disabled={disabled || !cfg.enabled}
          />
          Redact PII &amp; Secrets
        </label>
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={cfg.enforce_architecture_scope}
            onChange={(e) => patch({ enforce_architecture_scope: e.target.checked })}
            disabled={disabled || !cfg.enabled}
          />
          Enforce Architecture Scope
        </label>
      </div>

      <div className="grid">
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={cfg.enable_ingestion_gate ?? true}
            onChange={(e) => patch({ enable_ingestion_gate: e.target.checked })}
            disabled={disabled || !cfg.enabled}
          />
          Gate 1: Ingestion Scrubbing &amp; RBAC
        </label>
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={cfg.enable_context_gate ?? true}
            onChange={(e) => patch({ enable_context_gate: e.target.checked })}
            disabled={disabled || !cfg.enabled}
          />
          Gate 3: Context Isolation &amp; Sanitizer
        </label>
      </div>

      <label>
        <input
          type="checkbox"
          role="switch"
          checked={cfg.require_grounding_citations}
          onChange={(e) => patch({ require_grounding_citations: e.target.checked })}
          disabled={disabled || !cfg.enabled}
        />
        Require Ontology Grounding Citations
      </label>

      <div className="grid">
        <label>
          Response Policy
          <select
            aria-label="Response Policy"
            value={cfg.response_format_policy}
            onChange={(e) =>
              patch({
                response_format_policy: e.target.value as LLMGuardrailsConfig["response_format_policy"],
              })
            }
            disabled={disabled || !cfg.enabled}
          >
            <option value="structured_concise">Structured &amp; Concise</option>
            <option value="strict_grounded">Strict Grounded Only</option>
            <option value="freeform">Freeform</option>
          </select>
        </label>
        <label>
          Max Response Length (chars)
          <input
            type="number"
            min={200}
            max={10000}
            aria-label="Max Response Length"
            value={cfg.max_response_chars}
            onChange={(e) => patch({ max_response_chars: Number(e.target.value) || 2000 })}
            disabled={disabled || !cfg.enabled}
          />
        </label>
      </div>

      <label>
        Blocked Topics (comma-separated)
        <input
          type="text"
          aria-label="Blocked Topics"
          placeholder="e.g. payroll, internal-codename"
          value={cfg.blocked_topics.join(", ")}
          onChange={(e) =>
            patch({
              blocked_topics: e.target.value
                .split(",")
                .map((s) => s.trim())
                .filter(Boolean),
            })
          }
          disabled={disabled || !cfg.enabled}
        />
      </label>
    </div>
  );
};
