import React, { useState } from "react";
import type { ApiClient } from "../api/client";
import { ARCHITECTURE_LENSES } from "./ArchitectureLensPanel";
import type {
  ArchitectureLensId,
  DiagramFramework,
  UserPreferences,
  UserRecord,
  Visualizer3DEngine,
} from "../types/api";

export const DEFAULT_USER_PREFERENCES: UserPreferences = {
  theme: "light",
  ui_density: "comfortable",
  default_lens: "solution_architect",
  default_diagram_framework: "c4",
  default_visualizer_3d: "orbis",
  default_output_target: "calm",
  default_output_format: "json",
  show_chat_dock_by_default: true,
};

interface UserPreferencesPanelProps {
  api: ApiClient;
  user: UserRecord;
  onUpdated: (updatedUser: UserRecord) => void;
}

export const UserPreferencesPanel: React.FC<UserPreferencesPanelProps> = ({
  api,
  user,
  onUpdated,
}) => {
  const [prefs, setPrefs] = useState<UserPreferences>({
    ...DEFAULT_USER_PREFERENCES,
    ...(user.preferences ?? {}),
  });
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSave = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    setSaving(true);
    setNotice(null);
    setError(null);
    try {
      const updated = await api.updatePreferences(prefs);
      onUpdated(updated);
      setNotice("Your personal preferences have been saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save preferences");
    } finally {
      setSaving(false);
    }
  };

  return (
    <article>
      <header className="row-between">
        <div>
          <h2 style={{ marginBottom: "0.2rem" }}>User Preferences ({user.full_name})</h2>
          <small className="muted">
            Personalize your default Architecture Persona, diagram notation, theme, and workspace
            density. Saved per user account ({user.email}).
          </small>
        </div>
        <span className="pill pill-primary">
          {user.role === "admin" ? "Super User" : user.role}
        </span>
      </header>

      {notice ? <div className="notice">{notice}</div> : null}
      {error ? <div className="error-banner">{error}</div> : null}

      <form onSubmit={(e) => void handleSave(e)}>
        <div className="grid">
          <label>
            Theme
            <select
              aria-label="Preferred Theme"
              value={prefs.theme}
              onChange={(e) => setPrefs({ ...prefs, theme: e.target.value as "light" | "dark" })}
            >
              <option value="light">Light</option>
              <option value="dark">Dark</option>
            </select>
          </label>
          <label>
            UI Density
            <select
              aria-label="UI Density"
              value={prefs.ui_density}
              onChange={(e) =>
                setPrefs({ ...prefs, ui_density: e.target.value as "comfortable" | "compact" })
              }
            >
              <option value="comfortable">Comfortable</option>
              <option value="compact">Compact</option>
            </select>
          </label>
        </div>

        <div className="grid">
          <label>
            Default Architecture Persona
            <select
              aria-label="Default Architecture Persona"
              value={prefs.default_lens}
              onChange={(e) =>
                setPrefs({ ...prefs, default_lens: e.target.value as ArchitectureLensId })
              }
            >
              {ARCHITECTURE_LENSES.map((lens) => (
                <option key={lens.id} value={lens.id}>
                  {lens.title} ({lens.diagram_framework.toUpperCase()})
                </option>
              ))}
            </select>
          </label>
          <label>
            Default Diagram Framework
            <select
              aria-label="Default Diagram Framework"
              value={prefs.default_diagram_framework}
              onChange={(e) =>
                setPrefs({
                  ...prefs,
                  default_diagram_framework: e.target.value as DiagramFramework,
                })
              }
            >
              <option value="c4">C4 Model</option>
              <option value="togaf">TOGAF ADM</option>
              <option value="bian">BIAN Banking</option>
              <option value="finos_calm">FINOS CALM</option>
              <option value="archimate">ArchiMate</option>
              <option value="fsi_payments">FSI Payments</option>
            </select>
          </label>
        </div>

        <div className="grid">
          <label>
            Default 3D Visualizer
            <select
              aria-label="Default 3D Visualizer"
              value={prefs.default_visualizer_3d}
              onChange={(e) =>
                setPrefs({ ...prefs, default_visualizer_3d: e.target.value as Visualizer3DEngine })
              }
            >
              <option value="orbis">3D Layered Architecture</option>
              <option value="mindwalk">3D Code City</option>
              <option value="treesitter_networkx">Tree-sitter + NetworkX Code Graph</option>
            </select>
          </label>
          <label>
            Default Output Target
            <select
              aria-label="Default Output Target"
              value={prefs.default_output_target}
              onChange={(e) => setPrefs({ ...prefs, default_output_target: e.target.value })}
            >
              <option value="calm">FINOS CALM</option>
              <option value="c4">C4 Model</option>
              <option value="structurizr">Structurizr</option>
              <option value="ontology_graph">Ontology JSON-LD</option>
            </select>
          </label>
          <label>
            Default Format
            <select
              aria-label="Default Format"
              value={prefs.default_output_format}
              onChange={(e) =>
                setPrefs({
                  ...prefs,
                  default_output_format: e.target.value as "json" | "yaml" | "markdown",
                })
              }
            >
              <option value="json">JSON</option>
              <option value="yaml">YAML</option>
              <option value="markdown">Markdown (.md)</option>
            </select>
          </label>
        </div>

        <label style={{ marginBottom: "1rem" }}>
          <input
            type="checkbox"
            role="switch"
            checked={prefs.show_chat_dock_by_default}
            onChange={(e) => setPrefs({ ...prefs, show_chat_dock_by_default: e.target.checked })}
          />
          Show Right Chat Assistant Dock by default
        </label>

        <button type="submit" className="btn-compact" aria-busy={saving} disabled={saving}>
          Save Preferences
        </button>
      </form>
    </article>
  );
};
