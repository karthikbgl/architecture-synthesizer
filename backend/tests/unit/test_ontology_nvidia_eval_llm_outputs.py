"""Unit tests for Ontology, NVIDIA Auto Ontology, NVIDIA Auto Ontology Eval, LLMs, Outputs, and Registry."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from archsynth.domain.errors import PluginError
from archsynth.domain.eval_models import EvalBenchmarkCase, JudgeRow, RetrievalCase
from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    BusinessTerm,
    OntologyEntity,
    OntologyEntityKind,
    OntologyRelation,
    RelationPredicate,
)
from archsynth.plugins.base import PluginCategory
from archsynth.plugins.eval.nvidia_auto_ontology_eval import NvidiaAutoOntologyEvalPlugin
from archsynth.plugins.llm.anthropic import AnthropicLLMProvider
from archsynth.plugins.llm.gemini import GeminiLLMProvider
from archsynth.plugins.llm.mock import MockLLMProvider
from archsynth.plugins.llm.ollama import OllamaLLMProvider
from archsynth.plugins.llm.openai import OpenAILLMProvider
from archsynth.plugins.ontology.native_graph import NativeGraphOntologyPlugin
from archsynth.plugins.ontology.nvidia_auto_ontology import NvidiaAutoOntologyPlugin
from archsynth.plugins.outputs.c4 import C4OutputPlugin
from archsynth.plugins.outputs.calm import CalmOutputPlugin
from archsynth.plugins.outputs.ontology_graph import OntologyGraphOutputPlugin
from archsynth.plugins.outputs.structurizr import StructurizrOutputPlugin
from archsynth.plugins.registry import build_default_registry
from archsynth.utils.http import SafeHttpClient

pytestmark = pytest.mark.unit


def _sample_artifacts() -> list[IngestedArtifact]:
    return [
        IngestedArtifact(
            source_id="s1",
            plugin_name="document",
            artifact_type="document",
            title="Architecture Spec",
            content=(
                "**Gross Revenue**: Total settled transaction revenue.\n"
                "Customer calls Payment API which persists in Ledger Database with JWT and TLS."
            ),
        ),
        IngestedArtifact(
            source_id="s2",
            plugin_name="diagram",
            artifact_type="diagram",
            title="diagram.png",
            content="Payment Architecture",
            mime_type="image/png",
            metadata={"image_base64": "ZmFrZQ=="},
        ),
    ]


def test_ontology_graph_validation_and_query() -> None:
    ont = ArchitectureOntology(project_id="p1", project_name="Demo")
    ont.upsert_entity(OntologyEntity(id="sys-1", name="Demo", kind=OntologyEntityKind.SYSTEM))
    ont.upsert_entity(
        OntologyEntity(id="cont-1", name="API", kind=OntologyEntityKind.CONTAINER, parent_id="sys-1")
    )
    ont.upsert_relation(
        OntologyRelation(id="r1", source_id="cont-1", target_id="sys-1", predicate=RelationPredicate.PART_OF)
    )
    ont.upsert_term(
        BusinessTerm(id="t1", term="API", definition="Public gateway", linked_entity_ids=["cont-1"])
    )
    assert ont.certify_entity("cont-1")
    assert not ont.certify_entity("missing")

    report = ont.validate_graph()
    assert report.is_valid
    assert report.certified_ratio > 0

    q = ont.query("API gateway")
    assert q.answerable
    assert q.matched_entities[0].id == "cont-1"
    assert not ont.query("   ").answerable

    # Introduce broken reference to verify error reporting
    ont.relations.append(OntologyRelation(id="bad", source_id="ghost", target_id="sys-1"))
    bad_report = ont.validate_graph()
    assert not bad_report.is_valid


def test_nvidia_auto_ontology_remote_and_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/readiness"):
            return httpx.Response(200, json={"ready": True, "pgvector": "ok"})
        if path.endswith("/compile"):
            return httpx.Response(200, json={"compiled": True})
        if path.endswith("/terms/search"):
            return httpx.Response(
                200,
                json={
                    "terms": [
                        {
                            "name": "Net Settlement",
                            "definition": "Certified enterprise net settlement amount",
                            "certified": True,
                        }
                    ]
                },
            )
        if path.endswith("/check-answerable"):
            return httpx.Response(200, json={"answerable": True})
        if path.endswith("/questions/ask"):
            return httpx.Response(200, json={"answer": "Payment API settles into Ledger Database."})
        return httpx.Response(500)

    http_client = SafeHttpClient(allow_private=True, transport=httpx.MockTransport(handler))
    plugin = NvidiaAutoOntologyPlugin(http_client=http_client)
    cfg = {"base_url": "http://auto-ontology:8080", "api_token": "nv-secret"}

    readiness = plugin.check_readiness(cfg)
    assert readiness["remote_ready"] is True

    ont = plugin.discover(
        project_id="p1",
        project_name="Payments",
        artifacts=_sample_artifacts(),
        llm_provider=MockLLMProvider(),
        config=cfg,
    )
    assert ont.engine == "nvidia_auto_ontology"
    assert ont.metadata["nvidia_grounding_mode"] == "remote_synced"
    assert any(t.term == "Net Settlement" for t in ont.business_terms)

    q = plugin.query(ont, "How does Payment API settle?", config=cfg)
    assert "NVIDIA Auto Ontology" in q.summary

    # Fallback when remote fails
    failing_http = SafeHttpClient(
        max_retries=0,
        allow_private=True,
        transport=httpx.MockTransport(lambda _r: httpx.Response(500)),
    )
    fallback_plugin = NvidiaAutoOntologyPlugin(http_client=failing_http)
    ont2 = fallback_plugin.discover(
        project_id="p1",
        project_name="Payments",
        artifacts=_sample_artifacts(),
        config={**cfg, "fallback_to_native": True},
    )
    assert ont2.metadata["nvidia_grounding_mode"] == "fallback_native"
    assert fallback_plugin.check_readiness({})["remote_configured"] is False


def test_nvidia_auto_ontology_eval_workflows(tmp_path: Path) -> None:
    native_ont = NativeGraphOntologyPlugin().discover(
        project_id="p1",
        project_name="Payments",
        artifacts=_sample_artifacts(),
        llm_provider=MockLLMProvider(),
    )
    eval_plugin = NvidiaAutoOntologyEvalPlugin()
    llm = MockLLMProvider()

    dual = eval_plugin.run_dual_arm(
        ontology=native_ont,
        raw_context="Unstructured notes without definitions.",
        cases=[
            EvalBenchmarkCase(
                case_id="c1",
                question="What handles Payment API and Gross Revenue?",
                expected_entities=["Payment API"],
                expected_terms=["Gross Revenue"],
                reference_answer="Payment API Gross Revenue",
            )
        ],
        llm_provider=llm,
    )
    assert dual.engine == "nvidia_auto_ontology_eval"
    assert dual.treatment_avg_score >= dual.control_avg_score
    assert dual.score_delta >= 0.0

    ret = eval_plugin.evaluate_retrieval(
        ontology=native_ont,
        cases=[RetrievalCase(query="Payment API", expected_names=["Payment API"], top_k=5)],
    )
    assert ret.recall_at_k == 1.0
    assert ret.mrr > 0.0

    csv_file = tmp_path / "eval.csv"
    csv_file.write_text(
        "case_id,question,expected,predicted,arm\n"
        "1,Get orders,SELECT * FROM orders,SELECT * FROM orders,treatment\n"
        "2,Get revenue,SELECT sum(amount) FROM ledger,SELECT count(*) FROM users,control\n",
        encoding="utf-8",
    )
    judge_rep = eval_plugin.judge_csv_file(csv_file, [tmp_path], llm_provider=llm)
    assert judge_rep.total_rows == 2
    assert judge_rep.scores[0].deterministic_match is True
    assert judge_rep.scores[0].verdict == "pass"

    row_rep = eval_plugin.run_judge(
        [JudgeRow(case_id="j1", question="Q", expected="a b", predicted="a b")],
        llm_provider=llm,
    )
    assert row_rep.pass_rate == 1.0


def test_all_llm_providers_and_outputs_and_registry() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "openai.com" in url:
            return httpx.Response(200, json={"choices": [{"message": {"content": "openai-ok"}}]})
        if "anthropic.com" in url:
            return httpx.Response(200, json={"content": [{"type": "text", "text": "anthropic-ok"}]})
        if "googleapis.com" in url:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "gemini-ok"}]}}]})
        if "ollama" in url or "11434" in url:
            return httpx.Response(200, json={"message": {"content": "ollama-ok"}})
        return httpx.Response(404)

    http = SafeHttpClient(allow_private=True, transport=httpx.MockTransport(handler))
    img = [("image/png", "ZmFrZQ==")]
    assert OpenAILLMProvider(http).complete("hi", "sys", {"api_key": "k"}, img) == "openai-ok"
    assert AnthropicLLMProvider(http).complete("hi", "sys", {"api_key": "k"}, img) == "anthropic-ok"
    assert GeminiLLMProvider(http).complete("hi", "sys", {"api_key": "k"}, img) == "gemini-ok"
    assert OllamaLLMProvider(http).complete("hi", "sys", {}, img) == "ollama-ok"

    with pytest.raises(ValueError, match="OpenAI API key"):
        OpenAILLMProvider(http).complete("hi", config={"api_key": ""})
    with pytest.raises(ValueError, match="Anthropic API key"):
        AnthropicLLMProvider(http).complete("hi", config={"api_key": ""})
    with pytest.raises(ValueError, match="Gemini API key"):
        GeminiLLMProvider(http).complete("hi", config={"api_key": ""})

    ont = NativeGraphOntologyPlugin().discover(
        "p1", "Payments", _sample_artifacts(), llm_provider=MockLLMProvider()
    )
    for plugin in (
        C4OutputPlugin(),
        StructurizrOutputPlugin(),
        CalmOutputPlugin(),
        OntologyGraphOutputPlugin(),
    ):
        payload = plugin.render(ont)
        assert plugin.validate_output(payload) == []

    registry = build_default_registry(load_external_entry_points=False)
    descriptors = registry.list_descriptors()
    assert len(descriptors["sources"]) == 7
    assert len(descriptors["ontology"]) == 2
    assert len(descriptors["eval"]) == 2
    assert len(descriptors["llm"]) == 5
    assert len(descriptors["outputs"]) == 4
    assert len(descriptors["serializers"]) == 2
    with pytest.raises(PluginError):
        registry.get(PluginCategory.SOURCES, "nonexistent")
