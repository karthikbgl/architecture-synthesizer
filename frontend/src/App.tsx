import React, { useEffect, useMemo, useState } from "react";
import { ApiClient, ApiError } from "./api/client";
import { LangfuseDashboard } from "./components/LangfuseDashboard";
import { TemplatesStudio } from "./components/TemplatesStudio";
import { ThemeToggle } from "./components/ThemeToggle";
import { UserPreferencesPanel } from "./components/UserPreferencesPanel";
import { LoginPage } from "./pages/LoginPage";
import { ProjectWorkspacePage } from "./pages/ProjectWorkspacePage";
import type {
  PluginCatalog,
  ProjectConfig,
  ProjectRecord,
  ProjectTemplateRecord,
  TokenResponse,
  UserRecord,
} from "./types/api";
import { canEdit } from "./utils/format";
import {
  clearSession,
  loadSession,
  loadUiState,
  saveSession,
  saveUiState,
} from "./utils/session";

type TopView = "projects" | "templates" | "observability" | "rbac" | "preferences";

const DEFAULT_CONFIG: ProjectConfig = {
  output_target: "calm",
  output_format: "json",
  llm_provider: "mock",
  llm_config: {},
  ontology_engine: "native_graph",
  ontology_config: {},
  eval_engine: "nvidia_auto_ontology_eval",
  eval_config: {},
  template_id: "tpl-enterprise-calm-langgraph",
  telemetry_provider: "langfuse",
  telemetry_config: {},
};

export interface AppProps {
  apiBaseUrl?: string;
  initialAuth?: TokenResponse | null;
}

export const App: React.FC<AppProps> = ({ apiBaseUrl = "", initialAuth = null }) => {
  const initialSession = useMemo(() => initialAuth ?? loadSession(), [initialAuth]);
  const initialUi = useMemo(() => loadUiState(), []);

  const [token, setToken] = useState<string | null>(initialSession?.access_token ?? null);
  const [user, setUser] = useState<UserRecord | null>(initialSession?.user ?? null);
  const [view, setView] = useState<TopView>(initialUi.view);
  const [plugins, setPlugins] = useState<PluginCatalog>({});
  const [projects, setProjects] = useState<ProjectRecord[]>([]);
  const [templates, setTemplates] = useState<ProjectTemplateRecord[]>([]);
  const [activeProject, setActiveProject] = useState<ProjectRecord | null>(null);
  const [restoredProjectId] = useState<string | null>(initialUi.activeProjectId);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newTemplateId, setNewTemplateId] = useState("tpl-enterprise-calm-langgraph");
  const [directoryUsers, setDirectoryUsers] = useState<UserRecord[]>([]);

  useEffect(() => {
    const prefs = user?.preferences;
    if (!prefs) return;
    document.documentElement.dataset.density = prefs.ui_density;
    if (prefs.theme === "dark" || prefs.theme === "light") {
      document.documentElement.dataset.theme = prefs.theme;
    }
  }, [user?.preferences]);

  const api = useMemo(() => new ApiClient(apiBaseUrl, () => token), [apiBaseUrl, token]);
  const selectedTemplate = useMemo(
    () => templates.find((t) => t.id === newTemplateId) ?? templates[0] ?? null,
    [templates, newTemplateId]
  );

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    void Promise.all([api.me(), api.listPlugins(), api.listProjects(), api.listTemplates()])
      .then(([verifiedUser, cat, projs, tpls]) => {
        if (cancelled) return;
        if (verifiedUser && verifiedUser.id) {
          setUser(verifiedUser);
          saveSession({ access_token: token, user: verifiedUser });
        }
        setPlugins(cat);
        setProjects(projs);
        setTemplates(tpls);
        if (restoredProjectId) {
          const matched = projs.find((p) => p.id === restoredProjectId);
          if (matched) {
            setActiveProject((curr) => curr ?? matched);
          }
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearSession();
          setToken(null);
          setUser(null);
          setActiveProject(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [api, token, restoredProjectId]);

  useEffect(() => {
    if (!token) return;
    saveUiState({ view, activeProjectId: activeProject?.id ?? null });
  }, [token, view, activeProject]);

  if (!token || !user) {
    return (
      <LoginPage
        api={api}
        onAuthenticated={(auth) => {
          saveSession({ access_token: auth.access_token, user: auth.user });
          setToken(auth.access_token);
          setUser(auth.user);
        }}
      />
    );
  }

  const editable = canEdit(user.role);
  const isSuperAdmin = user.role === "admin";

  const handleCreateProject = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    if (!newName.trim()) return;
    const created = selectedTemplate
      ? await api.spinOffProject(selectedTemplate.id, {
          name: newName.trim(),
          description: newDesc.trim() || undefined,
        })
      : await api.createProject(newName.trim(), newDesc.trim(), DEFAULT_CONFIG);
    setProjects((prev) => [created, ...prev]);
    setNewName("");
    setNewDesc("");
  };

  return (
    <>
      <header className="container app-header">
        <nav>
          <ul>
            <li>
              <span className="brand">ArchSynth</span>
            </li>
            <li>
              <button
                type="button"
                className={
                  view === "projects" && !activeProject
                    ? "btn-compact"
                    : "outline secondary btn-compact"
                }
                onClick={() => {
                  setActiveProject(null);
                  setView("projects");
                }}
              >
                Projects
              </button>
            </li>
            <li>
              <button
                type="button"
                className={
                  view === "templates" && !activeProject
                    ? "btn-compact"
                    : "outline secondary btn-compact"
                }
                onClick={() => {
                  setActiveProject(null);
                  setView("templates");
                }}
              >
                Templates
              </button>
            </li>
            <li>
              <button
                type="button"
                className={
                  view === "observability" && !activeProject
                    ? "btn-compact"
                    : "outline secondary btn-compact"
                }
                onClick={() => {
                  setActiveProject(null);
                  setView("observability");
                }}
              >
                Observability
              </button>
            </li>
            <li>
              <button
                type="button"
                className={
                  view === "preferences" && !activeProject
                    ? "btn-compact"
                    : "outline secondary btn-compact"
                }
                onClick={() => {
                  setActiveProject(null);
                  setView("preferences");
                }}
              >
                Preferences
              </button>
            </li>
            {isSuperAdmin ? (
              <li>
                <button
                  type="button"
                  className={
                    view === "rbac" && !activeProject
                      ? "btn-compact"
                      : "outline secondary btn-compact"
                  }
                  onClick={() => {
                    setActiveProject(null);
                    setView("rbac");
                    void api.listUsers().then(setDirectoryUsers).catch(() => {});
                  }}
                >
                  Super Admin
                </button>
              </li>
            ) : null}
          </ul>
          <ul>
            <li>
              <ThemeToggle />
            </li>
            <li>
              <span className="pill pill-primary">
                {user.role === "admin" ? "Super User" : user.role}
              </span>
            </li>
            <li>
              <small className="muted">{user.email}</small>
            </li>
            <li>
              <button
                type="button"
                className="outline secondary btn-compact"
                onClick={() => {
                  clearSession();
                  setToken(null);
                  setUser(null);
                  setActiveProject(null);
                }}
              >
                Sign Out
              </button>
            </li>
          </ul>
        </nav>
      </header>

      <main className={activeProject ? "container-fluid workspace-container" : "container"}>
        {activeProject ? (
          <ProjectWorkspacePage
            api={api}
            project={activeProject}
            plugins={plugins}
            templates={templates}
            editable={editable}
            isSuperAdmin={isSuperAdmin}
            userPreferences={user.preferences}
            onProjectUpdated={(updated) => {
              setActiveProject(updated);
              setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
            }}
            onBack={() => setActiveProject(null)}
          />
        ) : view === "templates" ? (
          <TemplatesStudio
            api={api}
            plugins={plugins}
            templates={templates}
            editable={editable}
            canAuthor={isSuperAdmin}
            onTemplatesChange={setTemplates}
            onProjectSpunOff={(created) => {
              setProjects((prev) => [created, ...prev]);
              setActiveProject(created);
              setView("projects");
            }}
          />
        ) : view === "preferences" ? (
          <UserPreferencesPanel
            api={api}
            user={user}
            onUpdated={(updatedUser) => {
              setUser(updatedUser);
              if (token) {
                saveSession({ access_token: token, user: updatedUser });
              }
            }}
          />
        ) : view === "rbac" && user.role === "admin" ? (
          <article>
            <header className="row-between">
              <div>
                <h2 style={{ marginBottom: 0 }}>Super User RBAC &amp; Enterprise Directories</h2>
                <small className="muted">
                  Manage local and directory-provisioned users (LDAP / Active Directory / OIDC / BYO).
                </small>
              </div>
              <button
                type="button"
                className="outline secondary btn-compact"
                onClick={() => void api.listUsers().then(setDirectoryUsers).catch(() => {})}
              >
                Refresh Users
              </button>
            </header>
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Role</th>
                </tr>
              </thead>
              <tbody>
                {directoryUsers.map((u) => (
                  <tr key={u.id}>
                    <td>{u.full_name}</td>
                    <td>{u.email}</td>
                    <td>
                      <select
                        aria-label={`Role for ${u.email}`}
                        value={u.role}
                        onChange={(e) => {
                          const nextRole = e.target.value as UserRecord["role"];
                          void api.updateUserRole(u.id, nextRole).then((updated) => {
                            setDirectoryUsers((prev) =>
                              prev.map((row) => (row.id === updated.id ? updated : row))
                            );
                          });
                        }}
                      >
                        <option value="admin">Super User (admin)</option>
                        <option value="architect">Architect</option>
                        <option value="viewer">Viewer</option>
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </article>
        ) : view === "observability" ? (
          <LangfuseDashboard api={api} />
        ) : (
          <section className={editable ? "onboarding-split" : "onboarding-split-single"}>
            {editable ? (
              <article className="onboarding-form-card">
                <header>
                  <h3 style={{ marginBottom: "0.2rem" }}>New Project</h3>
                  <small className="muted">
                    Select a template configured by Super Admin. All LLM, guardrail, and artifact
                    settings are inherited automatically.
                  </small>
                </header>
                <form onSubmit={(e) => void handleCreateProject(e)}>
                  <input
                    placeholder="Project name"
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    required
                  />
                  <input
                    placeholder="Short description"
                    value={newDesc}
                    onChange={(e) => setNewDesc(e.target.value)}
                  />
                  <label>
                    Project Template
                    <select
                      aria-label="Project Template"
                      value={selectedTemplate?.id ?? ""}
                      onChange={(e) => setNewTemplateId(e.target.value)}
                    >
                      {templates.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  {selectedTemplate ? (
                    <small className="muted" style={{ display: "block", marginBottom: "0.85rem" }}>
                      {selectedTemplate.default_config.output_target.toUpperCase()} ·{" "}
                      {selectedTemplate.default_config.output_format.toUpperCase()} · LLM:{" "}
                      {selectedTemplate.default_config.llm_provider}
                    </small>
                  ) : null}
                  <button type="submit">Create Project</button>
                </form>
              </article>
            ) : null}

            <article>
              <header>
                <h3 style={{ marginBottom: 0 }}>Projects ({projects.length})</h3>
              </header>
              {projects.length === 0 ? (
                <p className="muted">
                  No projects yet. Complete the top-to-bottom onboarding form on the left or spin
                  one off from Templates.
                </p>
              ) : (
                projects.map((p) => (
                  <div key={p.id} className="row-between list-row">
                    <div>
                      <strong>{p.name}</strong>
                      <p className="muted" style={{ marginBottom: 0 }}>
                        {p.description || "No description"} ·{" "}
                        {p.config.output_target.toUpperCase()} /{" "}
                        {p.config.output_format.toUpperCase()} · LLM: {p.config.llm_provider}
                      </p>
                    </div>
                    <div className="row-gap">
                      <button
                        type="button"
                        className="btn-compact"
                        onClick={() => setActiveProject(p)}
                      >
                        Open Workspace
                      </button>
                      {user.role === "admin" ? (
                        <button
                          type="button"
                          className="outline secondary btn-compact"
                          aria-label={`Delete ${p.name}`}
                          onClick={() => {
                            void api.deleteProject(p.id).then(() => {
                              setProjects((prev) => prev.filter((item) => item.id !== p.id));
                            });
                          }}
                        >
                          Delete
                        </button>
                      ) : null}
                    </div>
                  </div>
                ))
              )}
            </article>
          </section>
        )}
      </main>
    </>
  );
};
