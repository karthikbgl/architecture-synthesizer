import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ApiClient, ApiError } from "./api/client";
import { LangfuseDashboard } from "./components/LangfuseDashboard";
import { LifeOfATokenTutorial } from "./components/LifeOfATokenTutorial";
import { TemplatesStudio } from "./components/TemplatesStudio";
import { ThemeToggle } from "./components/ThemeToggle";
import { UserPreferencesPanel } from "./components/UserPreferencesPanel";
import { LoginPage } from "./pages/LoginPage";
import { ProjectWorkspacePage } from "./pages/ProjectWorkspacePage";
import type {
  ArchitectureLensId,
  PluginCatalog,
  ProjectConfig,
  ProjectRecord,
  ProjectTemplateRecord,
  SystemRuntimeSettings,
  TokenResponse,
  UserRecord,
} from "./types/api";
import { canEdit } from "./utils/format";
import {
  parseRouteHash,
  syncRouteHash,
  type TopView,
  type WorkspaceStep,
} from "./utils/router";
import {
  clearSession,
  loadSession,
  loadUiState,
  saveSession,
  saveUiState,
} from "./utils/session";

const DEFAULT_CONFIG: ProjectConfig = {
  output_target: "calm",
  output_format: "json",
  llm_provider: "mock",
  llm_config: {},
  ontology_engine: "nvidia_auto_ontology",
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
  const initialHashRoute = useMemo(() => parseRouteHash(window.location.hash), []);

  const [token, setToken] = useState<string | null>(initialSession?.access_token ?? null);
  const [user, setUser] = useState<UserRecord | null>(initialSession?.user ?? null);
  const [view, setView] = useState<TopView>(initialHashRoute?.view ?? initialUi.view);
  const [plugins, setPlugins] = useState<PluginCatalog>({});
  const [projects, setProjects] = useState<ProjectRecord[]>([]);
  const [templates, setTemplates] = useState<ProjectTemplateRecord[]>([]);
  const [activeProject, setActiveProject] = useState<ProjectRecord | null>(null);
  const [workspaceStep, setWorkspaceStep] = useState<WorkspaceStep>(
    initialHashRoute?.step ?? "sources"
  );
  const [workspaceLens, setWorkspaceLens] = useState<ArchitectureLensId | undefined>(
    initialHashRoute?.lens
  );
  const [restoredProjectId] = useState<string | null>(
    initialHashRoute?.projectId ?? initialUi.activeProjectId
  );
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newTemplateId, setNewTemplateId] = useState("tpl-enterprise-calm-langgraph");
  const [directoryUsers, setDirectoryUsers] = useState<UserRecord[]>([]);
  const [editingUserId, setEditingUserId] = useState<string | null>(null);
  const [editUserEmail, setEditUserEmail] = useState("");
  const [editUserPassword, setEditUserPassword] = useState("");
  const [adminUserNotice, setAdminUserNotice] = useState<string | null>(null);
  const [adminUserError, setAdminUserError] = useState<string | null>(null);
  const [systemSettings, setSystemSettings] = useState<SystemRuntimeSettings>({
    local_mode: true,
    require_llm_connectivity_check: true,
    default_ontology_engine: "nvidia_auto_ontology",
    ontology_rules: {
      enable_llm_enrichment: true,
      auto_link_terms: true,
      use_map_reduce: true,
      min_confidence: 0.6,
    },
  });

  useEffect(() => {
    const prefs = user?.preferences;
    if (!prefs) return;
    document.documentElement.dataset.density = prefs.ui_density;
    if (prefs.theme === "dark" || prefs.theme === "light") {
      document.documentElement.dataset.theme = prefs.theme;
    }
  }, [user?.preferences]);

  const api = useMemo(() => new ApiClient(apiBaseUrl, () => token), [apiBaseUrl, token]);
  const handleWorkspaceRouteChange = useCallback(
    (nextStep: WorkspaceStep, nextLens: ArchitectureLensId) => {
      setWorkspaceStep(nextStep);
      setWorkspaceLens(nextLens);
    },
    []
  );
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
        void api
          .getSystemSettings()
          .then((sys) => {
            if (!cancelled && typeof sys?.local_mode === "boolean") setSystemSettings(sys);
          })
          .catch(() => {});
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
    syncRouteHash({
      view,
      projectId: activeProject?.id ?? null,
      step: activeProject ? workspaceStep : undefined,
      lens: activeProject && workspaceStep === "synthesize" ? workspaceLens : undefined,
    });
  }, [token, view, activeProject, workspaceStep, workspaceLens]);

  useEffect(() => {
    if (!token) return;
    const applyHash = (): void => {
      const parsed = parseRouteHash(window.location.hash);
      if (!parsed) return;
      setView(parsed.view);
      if (parsed.projectId) {
        const match = projects.find((p) => p.id === parsed.projectId);
        if (match) setActiveProject(match);
        if (parsed.step) setWorkspaceStep(parsed.step);
        if (parsed.lens) setWorkspaceLens(parsed.lens);
      } else {
        setActiveProject(null);
      }
    };
    window.addEventListener("hashchange", applyHash);
    window.addEventListener("popstate", applyHash);
    return () => {
      window.removeEventListener("hashchange", applyHash);
      window.removeEventListener("popstate", applyHash);
    };
  }, [token, projects]);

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
            {isSuperAdmin ? (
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
            ) : null}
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
              <button
                type="button"
                className={
                  view === "tutorial" && !activeProject
                    ? "btn-compact"
                    : "outline secondary btn-compact"
                }
                onClick={() => {
                  setActiveProject(null);
                  setView("tutorial");
                }}
              >
                Tutorial
              </button>
            </li>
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
                  window.history.replaceState(null, "", window.location.pathname);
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
            localMode={systemSettings.local_mode}
            initialStep={workspaceStep}
            initialLens={workspaceLens}
            onRouteChange={handleWorkspaceRouteChange}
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
          <section>
            <article>
              <header className="row-between">
                <div>
                  <h3 style={{ marginBottom: "0.15rem" }}>Super Admin · System Settings</h3>
                  <small className="muted">
                    Toggle Local Mode off to require a valid LLM API key and verified connectivity
                    when saving configurations. Static code/doc parsing always stays available.
                  </small>
                </div>
                <span className={systemSettings.local_mode ? "pill" : "pill pill-primary"}>
                  {systemSettings.local_mode ? "Local Mode: ON" : "Local Mode: OFF · API Key Required"}
                </span>
              </header>
              <label
                style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.85rem" }}
              >
                <input
                  type="checkbox"
                  role="switch"
                  aria-label="Local Mode"
                  checked={systemSettings.local_mode}
                  onChange={(e) => {
                    const next: SystemRuntimeSettings = {
                      ...systemSettings,
                      local_mode: e.target.checked,
                    };
                    setSystemSettings(next);
                    void api.updateSystemSettings(next).then(setSystemSettings).catch(() => {});
                  }}
                />
                <span>
                  Local Mode (allow offline/mock LLM without API key)
                </span>
              </label>

              <hr style={{ margin: "0.75rem 0" }} />

              <div className="grid">
                <label>
                  Default Ontology Engine
                  <select
                    aria-label="Default Ontology Engine"
                    value={systemSettings.default_ontology_engine ?? "nvidia_auto_ontology"}
                    onChange={(e) => {
                      const next: SystemRuntimeSettings = {
                        ...systemSettings,
                        default_ontology_engine: e.target.value as
                          | "nvidia_auto_ontology"
                          | "native_graph",
                      };
                      setSystemSettings(next);
                      void api.updateSystemSettings(next).then(setSystemSettings).catch(() => {});
                    }}
                  >
                    <option value="nvidia_auto_ontology">
                      Auto-Ontology (NVIDIA Blueprint · Default)
                    </option>
                    <option value="native_graph">Native Graph Ontology</option>
                  </select>
                </label>

                <label>
                  Minimum Entity Confidence ({systemSettings.ontology_rules?.min_confidence ?? 0.6})
                  <input
                    type="number"
                    aria-label="Minimum Entity Confidence"
                    min={0}
                    max={1}
                    step={0.1}
                    value={systemSettings.ontology_rules?.min_confidence ?? 0.6}
                    onChange={(e) => {
                      const rules = systemSettings.ontology_rules ?? {
                        enable_llm_enrichment: true,
                        auto_link_terms: true,
                        use_map_reduce: true,
                        min_confidence: 0.6,
                      };
                      const next: SystemRuntimeSettings = {
                        ...systemSettings,
                        ontology_rules: { ...rules, min_confidence: Number(e.target.value) || 0.6 },
                      };
                      setSystemSettings(next);
                      void api.updateSystemSettings(next).then(setSystemSettings).catch(() => {});
                    }}
                  />
                </label>
              </div>

              <div className="row-gap" style={{ marginTop: "0.25rem" }}>
                {(
                  [
                    ["enable_llm_enrichment", "LLM Enrichment"],
                    ["auto_link_terms", "Auto-Link Business Terms"],
                    ["use_map_reduce", "Two-Stage Map-Reduce"],
                  ] as const
                ).map(([ruleKey, label]) => {
                  const rules = systemSettings.ontology_rules ?? {
                    enable_llm_enrichment: true,
                    auto_link_terms: true,
                    use_map_reduce: true,
                    min_confidence: 0.6,
                  };
                  return (
                    <label
                      key={ruleKey}
                      style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem", marginBottom: 0 }}
                    >
                      <input
                        type="checkbox"
                        checked={rules[ruleKey]}
                        onChange={(e) => {
                          const next: SystemRuntimeSettings = {
                            ...systemSettings,
                            ontology_rules: { ...rules, [ruleKey]: e.target.checked },
                          };
                          setSystemSettings(next);
                          void api
                            .updateSystemSettings(next)
                            .then(setSystemSettings)
                            .catch(() => {});
                        }}
                      />
                      {label}
                    </label>
                  );
                })}
              </div>
            </article>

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
            {adminUserNotice ? <div className="notice">{adminUserNotice}</div> : null}
            {adminUserError ? <div className="error-banner">{adminUserError}</div> : null}
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Role</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {directoryUsers.map((u) => {
                  const isSelf = u.id === user.id;
                  const isEditing = editingUserId === u.id;
                  return (
                    <React.Fragment key={u.id}>
                      <tr>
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
                        <td>
                          <button
                            type="button"
                            className={u.is_active ? "outline btn-compact" : "outline secondary btn-compact"}
                            disabled={isSelf}
                            aria-label={`Toggle active status for ${u.email}`}
                            onClick={async () => {
                              setAdminUserError(null);
                              setAdminUserNotice(null);
                              try {
                                const updated = await api.adminUpdateUser(u.id, {
                                  is_active: !u.is_active,
                                });
                                setDirectoryUsers((prev) =>
                                  prev.map((row) => (row.id === updated.id ? updated : row))
                                );
                                setAdminUserNotice(
                                  `${updated.email} marked ${updated.is_active ? "active" : "inactive"}.`
                                );
                              } catch (err) {
                                setAdminUserError(
                                  err instanceof Error ? err.message : "Unable to update status"
                                );
                              }
                            }}
                          >
                            {u.is_active ? "Active" : "Inactive"}
                          </button>
                        </td>
                        <td>
                          <div className="row-gap" style={{ gap: "0.35rem" }}>
                            <button
                              type="button"
                              className="outline secondary btn-compact"
                              aria-label={`Edit profile for ${u.email}`}
                              onClick={() => {
                                setAdminUserError(null);
                                setAdminUserNotice(null);
                                setEditingUserId(isEditing ? null : u.id);
                                setEditUserEmail(u.email);
                                setEditUserPassword("");
                              }}
                            >
                              {isEditing ? "Close" : "Edit"}
                            </button>
                            <button
                              type="button"
                              className="outline secondary btn-compact"
                              disabled={isSelf}
                              aria-label={`Delete profile for ${u.email}`}
                              onClick={async () => {
                                setAdminUserError(null);
                                setAdminUserNotice(null);
                                try {
                                  await api.adminDeleteUser(u.id);
                                  setDirectoryUsers((prev) => prev.filter((row) => row.id !== u.id));
                                  if (editingUserId === u.id) setEditingUserId(null);
                                  setAdminUserNotice(`Deleted profile for ${u.email}.`);
                                } catch (err) {
                                  setAdminUserError(
                                    err instanceof Error ? err.message : "Unable to delete profile"
                                  );
                                }
                              }}
                            >
                              Delete
                            </button>
                          </div>
                        </td>
                      </tr>
                      {isEditing ? (
                        <tr>
                          <td colSpan={5}>
                            <div className="grid" style={{ alignItems: "end", gap: "0.5rem" }}>
                              <label style={{ marginBottom: 0 }}>
                                Email
                                <input
                                  type="email"
                                  aria-label={`Edit email for ${u.email}`}
                                  value={editUserEmail}
                                  onChange={(e) => setEditUserEmail(e.target.value)}
                                />
                              </label>
                              <label style={{ marginBottom: 0 }}>
                                Set / Reset Password (optional, 8+ chars)
                                <input
                                  type="password"
                                  aria-label={`Set password for ${u.email}`}
                                  placeholder="Leave blank to keep current"
                                  value={editUserPassword}
                                  onChange={(e) => setEditUserPassword(e.target.value)}
                                />
                              </label>
                              <div className="row-gap" style={{ gap: "0.35rem" }}>
                                <button
                                  type="button"
                                  className="btn-compact"
                                  onClick={async () => {
                                    setAdminUserError(null);
                                    setAdminUserNotice(null);
                                    try {
                                      const payload: { email?: string; password?: string } = {};
                                      if (editUserEmail.trim() && editUserEmail.trim() !== u.email) {
                                        payload.email = editUserEmail.trim();
                                      }
                                      if (editUserPassword.trim()) {
                                        payload.password = editUserPassword.trim();
                                      }
                                      const updated = await api.adminUpdateUser(u.id, payload);
                                      setDirectoryUsers((prev) =>
                                        prev.map((row) => (row.id === updated.id ? updated : row))
                                      );
                                      setEditingUserId(null);
                                      setEditUserPassword("");
                                      setAdminUserNotice(`Updated profile for ${updated.email}.`);
                                    } catch (err) {
                                      setAdminUserError(
                                        err instanceof Error ? err.message : "Unable to update profile"
                                      );
                                    }
                                  }}
                                >
                                  Save Profile
                                </button>
                                <button
                                  type="button"
                                  className="outline secondary btn-compact"
                                  onClick={() => setEditingUserId(null)}
                                >
                                  Cancel
                                </button>
                              </div>
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </article>
          </section>
        ) : view === "tutorial" ? (
          <LifeOfATokenTutorial onBackToProjects={() => setView("projects")} />
        ) : view === "observability" && isSuperAdmin ? (
          <LangfuseDashboard api={api} projects={projects} />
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
