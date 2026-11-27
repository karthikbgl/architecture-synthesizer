import type { ApplicationSummary, JsonSchemaProperty, Role } from "../types/api";

const SENSITIVE_MARKERS = ["token", "secret", "password", "api_key", "key"];

export function canEdit(role: Role | undefined): boolean {
  return role === "admin" || role === "architect";
}

export function isSensitiveField(fieldName: string): boolean {
  const lowered = fieldName.toLowerCase();
  return SENSITIVE_MARKERS.some((marker) => lowered.includes(marker));
}

export function resolveFieldType(prop: JsonSchemaProperty): string {
  if (prop.type) {
    return prop.type;
  }
  if (prop.anyOf) {
    const nonNull = prop.anyOf.find((entry) => entry.type && entry.type !== "null");
    if (nonNull?.type) {
      return nonNull.type;
    }
  }
  return "string";
}

export function buildSchemaDefaults(
  properties: Record<string, JsonSchemaProperty> | undefined
): Record<string, unknown> {
  if (!properties) {
    return {};
  }
  const defaults: Record<string, unknown> = {};
  for (const [key, prop] of Object.entries(properties)) {
    if (prop.default !== undefined && prop.default !== null) {
      defaults[key] = prop.default;
    } else if (resolveFieldType(prop) === "boolean") {
      defaults[key] = false;
    } else if (resolveFieldType(prop) === "array") {
      defaults[key] = [];
    }
  }
  return defaults;
}

export function triggerFileDownload(filename: string, content: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  try {
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fall through to execCommand fallback
  }
  try {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    const ok = typeof document.execCommand === "function" ? document.execCommand("copy") : false;
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

export function formatApplicationSummaryMarkdown(summary: ApplicationSummary): string {
  const lines: string[] = [
    `# What ${summary.project_name} Does`,
    "",
    summary.executive_summary,
    "",
    summary.primary_purpose,
    "",
  ];
  if (summary.lens_title && summary.lens_insights && summary.lens_insights.length > 0) {
    lines.push(`## ${summary.lens_title} Lens Insights`, "");
    summary.lens_insights.forEach((item) => lines.push(`- ${item}`));
    lines.push("");
  }
  if (summary.tech_stack.length > 0) {
    lines.push(`**Tech Stack:** ${summary.tech_stack.join(", ")}`, "");
  }
  if (summary.capabilities.length > 0) {
    lines.push("## Core Capabilities", "");
    summary.capabilities.forEach((c) => lines.push(`- ${c}`));
    lines.push("");
  }
  if (summary.key_workflows.length > 0) {
    lines.push("## Key Application Flows", "");
    summary.key_workflows.forEach((w) => lines.push(`- ${w}`));
    lines.push("");
  }
  if (summary.security_and_compliance.length > 0) {
    lines.push(`**Security & Compliance Controls:** ${summary.security_and_compliance.join(", ")}`, "");
  }
  return lines.join("\n").trim();
}
