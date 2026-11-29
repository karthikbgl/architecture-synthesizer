import React from "react";

interface ApiKeyHelpProps {
  provider?: string;
}

const ENV_BY_PROVIDER: Record<string, { envVar: string; label: string }> = {
  openai: { envVar: "OPENAI_API_KEY", label: "OpenAI" },
  anthropic: { envVar: "ANTHROPIC_API_KEY", label: "Anthropic Claude" },
  gemini: { envVar: "GEMINI_API_KEY", label: "Google Gemini" },
  ollama: { envVar: "OLLAMA_BASE_URL", label: "Ollama (local, no API key needed)" },
};

export const ApiKeyHelp: React.FC<ApiKeyHelpProps> = ({ provider }) => {
  const hint = provider ? ENV_BY_PROVIDER[provider] : undefined;

  return (
    <details style={{ marginTop: "0.45rem" }}>
      <summary>
        <small>How to set API keys (UI or .env)</small>
      </summary>
      <div style={{ marginTop: "0.35rem", fontSize: "0.85rem" }}>
        <p style={{ marginBottom: "0.35rem" }}>
          <strong>Option 1 — In this UI (per project, encrypted at rest):</strong> Enter your key in
          the <code>Api Key</code> field above and save. Keys are encrypted with Fernet (
          <code>ARCHSYNTH_SECRET_ENCRYPTION_KEY</code>) and masked on read.
        </p>
        <p style={{ marginBottom: "0.35rem" }}>
          <strong>Option 2 — Server <code>.env</code> (shared default):</strong> Leave{" "}
          <code>Api Key</code> blank and set{" "}
          {hint ? (
            <>
              <code>{hint.envVar}</code> ({hint.label})
            </>
          ) : (
            <>
              <code>OPENAI_API_KEY</code>, <code>ANTHROPIC_API_KEY</code>, or{" "}
              <code>GEMINI_API_KEY</code>
            </>
          )}{" "}
          in your root <code>.env</code> file, then restart the backend.
        </p>
        <small className="muted">
          No cloud key? Select <strong>Mock</strong> (zero dependencies) or <strong>Ollama</strong>{" "}
          at <code>http://localhost:11434</code>.
        </small>
      </div>
    </details>
  );
};
