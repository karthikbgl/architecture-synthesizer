import type { ArchitectureLensId } from "../types/api";

export type TopView =
  | "projects"
  | "templates"
  | "observability"
  | "rbac"
  | "preferences"
  | "tutorial";

export type WorkspaceStep =
  | "config"
  | "sources"
  | "ontology"
  | "synthesize"
  | "exports"
  | "observability";

export interface AppRoute {
  view: TopView;
  projectId: string | null;
  step?: WorkspaceStep;
  lens?: ArchitectureLensId;
}

const VALID_STEPS: ReadonlySet<string> = new Set([
  "config",
  "sources",
  "ontology",
  "synthesize",
  "exports",
  "observability",
]);

export function parseRouteHash(rawHash: string): AppRoute | null {
  const cleaned = rawHash.replace(/^#\/?/, "").trim();
  if (!cleaned) return null;
  const parts = cleaned.split("/").filter(Boolean);
  const head = parts[0];

  if (head === "templates") return { view: "templates", projectId: null };
  if (head === "observability") return { view: "observability", projectId: null };
  if (head === "preferences") return { view: "preferences", projectId: null };
  if (head === "admin" || head === "rbac") return { view: "rbac", projectId: null };
  if (head === "tutorial") return { view: "tutorial", projectId: null };

  if (head === "projects") {
    if (parts.length === 1) return { view: "projects", projectId: null };
    const projectId = decodeURIComponent(parts[1]);
    const rawStep = parts[2];
    if (rawStep === "lens") {
      return {
        view: "projects",
        projectId,
        step: "synthesize",
        lens: parts[3] ? (decodeURIComponent(parts[3]) as ArchitectureLensId) : undefined,
      };
    }
    const step = rawStep && VALID_STEPS.has(rawStep) ? (rawStep as WorkspaceStep) : "sources";
    return { view: "projects", projectId, step };
  }

  return null;
}

export function buildRouteHash(route: AppRoute): string {
  if (route.projectId) {
    const pid = encodeURIComponent(route.projectId);
    const step = route.step ?? "sources";
    if (step === "synthesize") {
      return route.lens
        ? `#/projects/${pid}/lens/${encodeURIComponent(route.lens)}`
        : `#/projects/${pid}/lens`;
    }
    return `#/projects/${pid}/${step}`;
  }
  if (route.view === "rbac") return "#/admin";
  return `#/${route.view}`;
}

export function syncRouteHash(route: AppRoute): void {
  const target = buildRouteHash(route);
  if (window.location.hash !== target) {
    window.history.pushState(null, "", target);
  }
}
