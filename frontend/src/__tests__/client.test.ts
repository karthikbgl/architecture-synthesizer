import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiError } from "../api/client";

describe("ApiClient", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("injects Bearer JWT and parses JSON responses", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ id: "u1" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const client = new ApiClient("http://localhost:8000/", () => "jwt-token");
    const me = await client.me();
    expect(me).toEqual({ id: "u1" });
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect((init.headers as Headers).get("Authorization")).toBe("Bearer jwt-token");
  });

  it("handles 204 No Content and API errors cleanly", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "Forbidden" }), { status: 403 }))
      .mockResolvedValueOnce(new Response("bad gateway", { status: 502 }));
    vi.stubGlobal("fetch", fetchMock);

    const client = new ApiClient("", () => null);
    await expect(client.deleteSource("p1", "s1")).resolves.toBeUndefined();
    await expect(client.listProjects()).rejects.toMatchObject({
      name: "ApiError",
      message: "Forbidden",
      status: 403,
    });
    await expect(client.listPlugins()).rejects.toBeInstanceOf(ApiError);
  });

  it("exercises auth, upload, ontology, eval, and synthesis endpoints", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const client = new ApiClient("", () => "tok");

    await client.register("a@b.com", "Alice", "Password123!", "architect");
    await client.login("a@b.com", "Password123!");
    await client.createProject("P", "D", {
      output_target: "calm",
      output_format: "json",
      llm_provider: "mock",
      llm_config: {},
      ontology_engine: "native_graph",
      ontology_config: {},
      eval_engine: "native_eval",
      eval_config: {},
    });
    await client.updateProject("p1", {
      output_target: "c4",
      output_format: "yaml",
      llm_provider: "mock",
      llm_config: {},
      ontology_engine: "native_graph",
      ontology_config: {},
      eval_engine: "native_eval",
      eval_config: {},
    });
    await client.listSources("p1");
    await client.getSystemSettings();
    await client.updateSystemSettings({ local_mode: false, require_llm_connectivity_check: true });
    await client.testLlmConnection("mock", {});
    await client.adminUpdateUser("u1", { email: "new@test.io", is_active: false });
    await client.adminDeleteUser("u1");
    await client.attachSource("p1", "local_folder", "repo", { path: "." });
    await client.updateSource("p1", "s1", { label: "repo2", config: { path: "." } });
    await client.uploadSourceFile("p1", new File(["hi"], "arch.md"), "cap");
    await client.listChat("p1");
    await client.sendChat("p1", "hello");
    await client.getOntology("p1");
    await client.buildOntology("p1", "nvidia_auto_ontology");
    await client.validateOntology("p1");
    await client.certifyEntity("p1", "ent-1");
    await client.certifyEntitiesBatch("p1", ["ent-1", "ent-2"], true);
    await client.addBusinessTerm("p1", "Order", "Customer order");
    await client.nvidiaReadiness("p1");
    await client.getEntityCfg("p1", "ent-1");
    await client.deepDiveEntity("p1", "ent-1");
    await client.runDualArmEval("p1", "nvidia_auto_ontology_eval");
    await client.runRetrievalEval("p1", "nvidia_auto_ontology_eval");
    await client.synthesize("p1", "calm", "yaml");
    await client.classifyLenses("p1");
    await client.synthesizeAllLenses("p1");
    await client.listRuns("p1");
    await client.listTemplates();
    await client.createTemplate({
      name: "T",
      description: "D",
      orchestrator: "langgraph",
      default_config: {
        output_target: "calm",
        output_format: "yaml",
        llm_provider: "mock",
        llm_config: {},
        ontology_engine: "native_graph",
        ontology_config: {},
        eval_engine: "native_eval",
        eval_config: {},
      },
    });
    await client.spinOffProject("tpl-1", { name: "Spun" });
    await client.deleteTemplate("tpl-1");
    await client.getObservabilityDashboard("p1");
    await client.listTraces("p1");

    expect(fetchMock).toHaveBeenCalledTimes(36);
  });
});
