import type { UserRecord } from "../types/api";

export interface StoredSession {
  access_token: string;
  user: UserRecord;
}

export interface StoredUiState {
  view: "projects" | "templates" | "observability" | "rbac" | "preferences" | "tutorial";
  activeProjectId: string | null;
}

const SESSION_KEY = "archsynth.session";
const UI_STATE_KEY = "archsynth.ui";

export function loadSession(): StoredSession | null {
  try {
    const raw = window.localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredSession>;
    if (
      typeof parsed.access_token === "string" &&
      parsed.access_token.length > 0 &&
      parsed.user &&
      typeof parsed.user.id === "string" &&
      typeof parsed.user.email === "string"
    ) {
      return { access_token: parsed.access_token, user: parsed.user };
    }
  } catch {
    // Ignore storage read/parse errors
  }
  return null;
}

export function saveSession(session: StoredSession): void {
  try {
    window.localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  } catch {
    // Ignore storage write errors
  }
}

export function clearSession(): void {
  try {
    window.localStorage.removeItem(SESSION_KEY);
    window.sessionStorage.removeItem(UI_STATE_KEY);
  } catch {
    // Ignore storage errors
  }
}

export function loadUiState(): StoredUiState {
  try {
    const raw = window.sessionStorage.getItem(UI_STATE_KEY);
    if (!raw) return { view: "projects", activeProjectId: null };
    const parsed = JSON.parse(raw) as Partial<StoredUiState>;
    const view =
      parsed.view === "templates" ||
      parsed.view === "observability" ||
      parsed.view === "rbac" ||
      parsed.view === "preferences" ||
      parsed.view === "tutorial"
        ? parsed.view
        : "projects";
    const activeProjectId =
      typeof parsed.activeProjectId === "string" ? parsed.activeProjectId : null;
    return { view, activeProjectId };
  } catch {
    return { view: "projects", activeProjectId: null };
  }
}

export function saveUiState(state: StoredUiState): void {
  try {
    window.sessionStorage.setItem(UI_STATE_KEY, JSON.stringify(state));
  } catch {
    // Ignore storage write errors
  }
}
