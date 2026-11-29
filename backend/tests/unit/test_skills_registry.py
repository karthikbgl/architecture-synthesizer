"""Unit tests for Declarative Skill Registry, Stage-0 triggering, Map-Reduce injection, and benchmarks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

from archsynth.domain.errors import ValidationError
from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    OntologyEntity,
    OntologyEntityKind,
    RelationPredicate,
)
from archsynth.domain.skills import SkillContext, SkillTriggers, evaluate_triggers
from archsynth.plugins.base import LLMProviderPlugin, PluginCategory
from archsynth.plugins.eval.nvidia_auto_ontology_eval import (
    NvidiaAutoOntologyEvalPlugin,
    SkillBenchmarkCase,
)
from archsynth.plugins.ontology.native_graph import NativeGraphOntologyPlugin
from archsynth.plugins.registry import build_default_registry
from archsynth.skills.engine import evidence_is_grounded, render_skill_prompt, select_skills
from archsynth.skills.loader import discover_skill_plugins, load_builtin_skills, parse_skill_markdown
from archsynth.utils.map_reduce_pipeline import run_two_stage_map_reduce


class _RecordingSkillLLM(LLMProviderPlugin):
    """Test double that records prompts and returns skill detections ONLY when skill prompts are injected."""

    name = "recording_skill_llm"
    display_name = "Recording Skill LLM"
    description = "Deterministic test double for Skill Registry Map-Reduce testing."

    def __init__(self, include_hallucinated: bool = False) -> None:
        self.calls: List[Tuple[str, str]] = []
        self.include_hallucinated = include_hallucinated

    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        config: Optional[Dict[str, Any]] = None,
        images_base64: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        self.calls.append((system_prompt, prompt))
        if "single microservice boundary" in prompt:
            is_orders = "orders/adapters/stripe_adapter.py" in prompt
            payload: Dict[str, Any] = {
                "core_business_problem": (
                    "Processes customer orders and charges cards."
                    if is_orders
                    else "Consumes order events and emits invoices."
                ),
                "exposed_apis": ["POST /orders"] if is_orders else [],
                "published_events": ["order.created"] if is_orders else [],
                "consumed_apis": [],
                "subscribed_events": [] if is_orders else ["order.created"],
                "owned_data_entities": ["Order"] if is_orders else ["Invoice"],
            }
            if "id: tech-stack-runtime" in prompt:
                payload["runtime"] = "Python 3.11"
                payload["framework"] = "FastAPI"
                payload["datastores"] = ["PostgreSQL"]
                payload["messaging"] = ["Kafka"]
            if "id: business-domain-ddd" in prompt and is_orders:
                payload["bounded_context"] = "Order Management"
                payload["subdomain_type"] = "core"
                payload["aggregates"] = ["Order"]
                payload["ubiquitous_terms"] = ["Order", "Charge"]
            if "id: adapter-and-integration-patterns" in prompt and is_orders:
                adapters: List[Dict[str, Any]] = [
                    {
                        "type": "outbound",
                        "pattern": "Anti-Corruption Layer",
                        "port_name": "PaymentGateway",
                        "implementation": "StripePaymentAdapter",
                        "external_dependency": "Stripe",
                        "evidence_file": "orders/adapters/stripe_adapter.py:12",
                    }
                ]
                if self.include_hallucinated:
                    adapters.append(
                        {
                            "type": "outbound",
                            "pattern": "Gateway Client",
                            "port_name": "GhostPort",
                            "implementation": "GhostAdapter",
                            "external_dependency": "GhostAPI",
                            "evidence_file": "nonexistent/file.py:99",
                        }
                    )
                payload["adapters"] = adapters
            return json.dumps(payload)

        # Stage-2 Reduce response
        reduce_payload: Dict[str, Any] = {
            "system_purpose": "Event-driven order & billing platform.",
            "entities": [],
            "relations": [],
            "business_terms": [],
        }
        if "id: system-design-patterns" in prompt:
            patterns: List[Dict[str, Any]] = [
                {
                    "pattern_name": "Pub/Sub",
                    "participants": ["orders", "billing"],
                    "evidence_refs": ["orders/adapters/stripe_adapter.py:12", "billing/consumer.py:5"],
                    "rationale": "Orders publishes order.created consumed by billing.",
                }
            ]
            if self.include_hallucinated:
                patterns.append(
                    {
                        "pattern_name": "CQRS",
                        "participants": ["orders"],
                        "evidence_refs": ["missing/cqrs.py:1"],
                        "rationale": "Hallucinated claim without read file.",
                    }
                )
            reduce_payload["patterns"] = patterns
        return json.dumps(reduce_payload)


def _sample_repo_artifacts() -> List[IngestedArtifact]:
    return [
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="orders/pyproject.toml",
            content='[project]\nname = "orders"\ndependencies = ["fastapi", "stripe", "kafka-python"]\n',
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="orders/domain/models.py",
            content=(
                "from pydantic import BaseModel\n\n"
                "class Order(BaseModel):\n"
                "    id: str\n"
                "    amount_cents: int\n"
            ),
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="orders/adapters/stripe_adapter.py",
            content=(
                "import stripe\n"
                "from kafka import KafkaProducer\n\n"
                "class StripePaymentAdapter:\n"
                "    def charge(self, amount: int) -> str:\n"
                "        return 'ok'\n"
            ),
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="orders/api.py",
            content=(
                "from fastapi import FastAPI\n"
                "app = FastAPI()\n\n"
                "@app.post('/orders')\n"
                "def create_order() -> dict:\n"
                "    return {'id': 1}\n"
            ),
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="billing/pyproject.toml",
            content='[project]\nname = "billing"\ndependencies = ["fastapi", "kafka-python"]\n',
        ),
        IngestedArtifact(
            source_id="src-1",
            plugin_name="local_folder",
            artifact_type="code",
            title="billing/consumer.py",
            content=("from kafka import KafkaConsumer\n\ndef consume_order_created() -> None:\n    pass\n"),
        ),
    ]


def test_builtin_skills_load_and_register_in_default_registry() -> None:
    builtins = load_builtin_skills()
    ids = {s.name for s in builtins}
    assert ids == {
        "tech-stack-runtime",
        "business-domain-ddd",
        "adapter-and-integration-patterns",
        "system-design-patterns",
    }

    registry = build_default_registry(load_external_entry_points=False, custom_skill_dirs=[])
    assert len(registry.list_skills()) == 4
    descriptors = registry.list_descriptors()
    assert PluginCategory.SKILLS.value in descriptors
    assert len(descriptors[PluginCategory.SKILLS.value]) == 4


def test_parse_skill_markdown_validation_and_custom_override(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="YAML frontmatter"):
        parse_skill_markdown("# Missing frontmatter")

    with pytest.raises(ValidationError, match="mapping"):
        parse_skill_markdown("---\n- not-a-dict\n---\nBody")

    custom_dir = tmp_path / ".archsynth" / "skills"
    custom_dir.mkdir(parents=True)
    (custom_dir / "override.md").write_text(
        "---\n"
        "id: adapter-and-integration-patterns\n"
        "name: Custom Adapter Detector\n"
        "category: adapters\n"
        "phase: map\n"
        "priority: 99\n"
        "description: Custom override skill.\n"
        "triggers:\n"
        "  any_imports: [stripe]\n"
        "---\n"
        "Detect custom Stripe adapters.\n",
        encoding="utf-8",
    )
    discovered = discover_skill_plugins([custom_dir])
    by_id = {p.name: p for p in discovered}
    assert by_id["adapter-and-integration-patterns"].display_name == "Custom Adapter Detector"
    assert by_id["adapter-and-integration-patterns"].spec.priority == 99


def test_stage0_deterministic_triggering_and_zero_token_skip() -> None:
    builtins = load_builtin_skills()
    empty_ctx = SkillContext(paths=["notes.txt"], imports=set(), technologies=set(), text="hello world")
    matched_empty = select_skills(builtins, empty_ctx, phase="map")
    assert matched_empty == []
    assert render_skill_prompt(matched_empty) == ""

    rich_ctx = SkillContext(
        paths=["orders/pyproject.toml", "orders/adapters/stripe_adapter.py"],
        imports={"stripe", "fastapi"},
        technologies={"Python"},
        text="class StripePaymentAdapter: pass",
    )
    matched = select_skills(builtins, rich_ctx, phase="map")
    matched_ids = [p.name for p, _ in matched]
    assert "tech-stack-runtime" in matched_ids
    assert "adapter-and-integration-patterns" in matched_ids
    assert "system-design-patterns" not in matched_ids  # reduce-only skill

    # Direct evaluate_triggers check for regex & files
    trig = SkillTriggers(any_files=["Dockerfile"], any_regex=[r"SagaOrchestrator"])
    assert evaluate_triggers("test-skill", trig, SkillContext(paths=["svc/Dockerfile"])).matched is True
    assert evaluate_triggers("test-skill", trig, SkillContext(text="class SagaOrchestrator:")).matched is True
    assert (
        evaluate_triggers("test-skill", trig, SkillContext(paths=["README.md"], text="plain")).matched
        is False
    )


def test_map_reduce_injects_skills_and_rejects_ungrounded_claims() -> None:
    artifacts = _sample_repo_artifacts()
    llm = _RecordingSkillLLM(include_hallucinated=True)
    ontology = ArchitectureOntology(project_id="proj-1", project_name="Commerce")
    root_id = "sys-commerce"
    ontology.upsert_entity(OntologyEntity(id=root_id, name="Commerce", kind=OntologyEntityKind.SYSTEM))

    domain_map = run_two_stage_map_reduce(
        project_name="Commerce",
        artifacts=artifacts,
        ontology=ontology,
        root_system_id=root_id,
        llm_provider=llm,
        skills=load_builtin_skills(),
    )

    skill_stats = domain_map["skills"]
    assert "tech-stack-runtime" in skill_stats["active_map_skills"]
    assert "business-domain-ddd" in skill_stats["active_map_skills"]
    assert "adapter-and-integration-patterns" in skill_stats["active_map_skills"]
    assert "system-design-patterns" in skill_stats["active_reduce_skills"]
    assert skill_stats["grounded_detections"] >= 10
    # Both hallucinated claims (GhostAdapter + CQRS with missing files) MUST be rejected
    assert skill_stats["rejected_detections"] == 2
    assert "adapter:anti-corruption layer" in skill_stats["labels"]
    assert "pattern:pub/sub" in skill_stats["labels"]
    assert "domain:order management" in skill_stats["labels"]

    entity_names = {e.name for e in ontology.entities}
    assert "StripePaymentAdapter" in entity_names
    assert "GhostAdapter" not in entity_names
    assert "Pub/Sub" in entity_names
    assert "CQRS" not in entity_names

    # Participant INTERACTS_WITH edges grounded from Stage-2 Pub/Sub participants
    interacts_edges = [r for r in ontology.relations if r.predicate == RelationPredicate.INTERACTS_WITH]
    assert len(interacts_edges) >= 2

    # Ubiquitous terms grounded from business-domain-ddd skill
    term_names = {t.term for t in ontology.business_terms}
    assert {"Order", "Charge"}.issubset(term_names)

    # Verify evidence_is_grounded helper directly
    assert evidence_is_grounded("orders/adapters/stripe_adapter.py:12", {"orders/adapters/stripe_adapter.py"})
    assert evidence_is_grounded("missing/file.py:1", {"orders/adapters/stripe_adapter.py"}) is None


def test_disabled_skills_prevents_injection_in_native_graph_plugin() -> None:
    plugin = NativeGraphOntologyPlugin(skills=load_builtin_skills())
    llm = _RecordingSkillLLM()
    ontology = plugin.discover(
        project_id="proj-disabled",
        project_name="Commerce",
        artifacts=_sample_repo_artifacts(),
        llm_provider=llm,
        config={
            "enable_llm_enrichment": True,
            "use_boundary_map_reduce": True,
            "disabled_skills": ["adapter-and-integration-patterns", "system-design-patterns"],
        },
    )
    skills_meta = ontology.metadata["domain_map"]["skills"]
    assert "adapter-and-integration-patterns" not in skills_meta["active_map_skills"]
    assert "system-design-patterns" not in skills_meta["active_reduce_skills"]
    assert "tech-stack-runtime" in skills_meta["active_map_skills"]


def test_nvidia_eval_skill_pack_benchmark_measures_lift() -> None:
    evaluator = NvidiaAutoOntologyEvalPlugin()
    llm = _RecordingSkillLLM()
    cases = [
        SkillBenchmarkCase(
            case_id="commerce-1",
            project_name="Commerce",
            artifacts=_sample_repo_artifacts(),
            expected_labels=[
                "tech:python 3.11",
                "tech:fastapi",
                "tech:postgresql",
                "tech:kafka",
                "domain:order management",
                "aggregate:order",
                "adapter:anti-corruption layer",
                "pattern:pub/sub",
            ],
        )
    ]
    report = evaluator.evaluate_skill_pack(cases=cases, llm_provider=llm)
    assert report.cases_evaluated == 1
    assert report.control_macro_f1 == 0.0
    assert report.treatment_macro_f1 == 1.0
    assert report.f1_lift == 1.0
    assert report.results[0].treatment.recall == 1.0
    assert report.results[0].treatment.precision == 1.0
