import { describe, expect, it, vi } from "vitest";
import {
  buildSchemaDefaults,
  canEdit,
  copyTextToClipboard,
  formatApplicationSummaryMarkdown,
  isSensitiveField,
  resolveFieldType,
  triggerFileDownload,
} from "../utils/format";

describe("format utilities", () => {
  it("enforces RBAC edit permissions", () => {
    expect(canEdit("admin")).toBe(true);
    expect(canEdit("architect")).toBe(true);
    expect(canEdit("viewer")).toBe(false);
    expect(canEdit(undefined)).toBe(false);
  });

  it("detects sensitive secret field names", () => {
    expect(isSensitiveField("api_token")).toBe(true);
    expect(isSensitiveField("password")).toBe(true);
    expect(isSensitiveField("api_key")).toBe(true);
    expect(isSensitiveField("branch")).toBe(false);
  });

  it("resolves schema field types including anyOf nullable union", () => {
    expect(resolveFieldType({ type: "integer" })).toBe("integer");
    expect(resolveFieldType({ anyOf: [{ type: "string" }, { type: "null" }] })).toBe("string");
    expect(resolveFieldType({})).toBe("string");
  });

  it("builds schema defaults safely", () => {
    expect(buildSchemaDefaults(undefined)).toEqual({});
    expect(
      buildSchemaDefaults({
        branch: { type: "string", default: "main" },
        flag: { type: "boolean" },
        tags: { type: "array" },
        opt: { type: "string" },
      })
    ).toEqual({ branch: "main", flag: false, tags: [] });
  });

  it("triggers browser file download cleanly", () => {
    const createUrl = vi.fn(() => "blob:mock");
    const revokeUrl = vi.fn();
    vi.stubGlobal("URL", { createObjectURL: createUrl, revokeObjectURL: revokeUrl });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    triggerFileDownload("arch.yaml", "name: test", "application/yaml");
    expect(createUrl).toHaveBeenCalledOnce();
    expect(clickSpy).toHaveBeenCalledOnce();
    expect(revokeUrl).toHaveBeenCalledWith("blob:mock");

    clickSpy.mockRestore();
    vi.unstubAllGlobals();
  });

  it("copies text via Clipboard API and falls back cleanly when unavailable", async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    await expect(copyTextToClipboard("hello spec")).resolves.toBe(true);
    expect(writeText).toHaveBeenCalledWith("hello spec");

    // Fallback path when Clipboard API throws
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: vi.fn(async () => { throw new Error("denied"); }) },
      configurable: true,
    });
    const execMock = vi.fn(() => true);
    document.execCommand = execMock;
    await expect(copyTextToClipboard("fallback text")).resolves.toBe(true);
    expect(execMock).toHaveBeenCalledWith("copy");

    const md = formatApplicationSummaryMarkdown({
      project_name: "Payments",
      primary_purpose: "Processes payments",
      executive_summary: "Handles card and bank payments.",
      tech_stack: ["FastAPI", "Postgres"],
      capabilities: ["REST API"],
      key_workflows: ["Customer uses API"],
      security_and_compliance: ["PCI-DSS"],
      module_summaries: [],
      lens_title: "Security Architect",
      lens_insights: ["Controls mapped: PCI-DSS."],
    });
    expect(md).toContain("# What Payments Does");
    expect(md).toContain("## Security Architect Lens Insights");
    expect(md).toContain("PCI-DSS");
  });
});
