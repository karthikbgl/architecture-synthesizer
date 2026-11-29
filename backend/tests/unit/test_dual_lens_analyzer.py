"""Unit tests for the 3-pass Dual-Lens Architecture Analyzer (Tech Lens, Business Domain Lens, Alignment)."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import ArchitectureOntology, OntologyEntity, OntologyEntityKind
from archsynth.plugins.base import LLMProviderPlugin
from archsynth.utils.dual_lens_analyzer import (
    classify_directory_topology,
    clean_domain_term,
    run_dual_lens_analysis,
)
from archsynth.utils.map_reduce_pipeline import run_two_stage_map_reduce


class _DualLensTestLLM(LLMProviderPlugin):
    """Deterministic test double returning Dual-Lens JSON synthesis."""

    name = "dual_lens_llm"
    display_name = "Dual Lens Test LLM"
    description = "Test double for Dual-Lens LLM refinement."

    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        config: Optional[Dict[str, Any]] = None,
        images_base64: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        if "Dual-Lens Business Domain" in prompt:
            return json.dumps(
                {
                    "business_domains": [
                        {
                            "domain_name": "Billing & Invoicing",
                            "business_problem": "Generates and reconciles customer invoices.",
                            "primary_actor": "Finance Operator",
                            "core_nouns": ["Invoice", "Ledger"],
                            "physical_folders": ["controllers", "services", "repositories"],
                        },
                        {
                            "domain_name": "Fulfillment & Shipping",
                            "business_problem": "Dispatches customer shipments.",
                            "primary_actor": "Warehouse Operator",
                            "core_nouns": ["Shipment"],
                            "physical_folders": ["shipping"],
                        },
                    ],
                    "tech_architecture_summary": "Layered monolith with scattered billing domain.",
                    "alignment_notes": ["Consolidate Billing & Invoicing into a vertical slice."],
                }
            )
        return json.dumps({"system_purpose": "Commerce platform", "entities": [], "relations": []})


def _layered_monolith_artifacts() -> List[IngestedArtifact]:
    """A layered monolith where Invoice is scattered across 3 folders + leaky domain import + God Object."""
    god_methods = "\n".join(f"    def op_{i}(self) -> None:\n        pass\n" for i in range(11))
    return [
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="src/controllers/invoice_controller.py",
            content=(
                "from fastapi import APIRouter\n\n"
                "class InvoiceController:\n"
                '    """Handles HTTP invoice endpoints."""\n'
                "    def create_invoice(self) -> dict:\n"
                "        return {}\n"
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="src/services/invoice_service.py",
            content=(
                "from fastapi import Request\n\n"
                "class InvoiceService:\n"
                '    """Reconciles and approves customer invoices."""\n'
                "    def approve(self) -> None:\n"
                "        pass\n"
                "    def reconcile(self) -> None:\n"
                "        pass\n\n"
                "class ShipmentService:\n"
                "    def dispatch(self) -> None:\n"
                "        pass\n\n"
                "class CustomerService:\n"
                "    def onboard(self) -> None:\n"
                "        pass\n\n"
                "class CoreGodService:\n"
                f"{god_methods}"
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="src/repositories/invoice_repository.py",
            content=(
                "class InvoiceRepository:\n"
                "    def get_by_id(self, id: str) -> dict:\n"
                "        return {}\n"
                "    def save(self, row: dict) -> None:\n"
                "        pass\n"
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="local_folder",
            artifact_type="code",
            title="src/models/invoice_dto.py",
            content=("import psycopg2\n\nclass InvoiceDTO:\n    invoice_id: str\n    amount_cents: int\n"),
        ),
    ]


def test_clean_domain_term_and_topology_classification() -> None:
    assert clean_domain_term("InvoiceRepository") == "Invoice"
    assert clean_domain_term("PaymentGatewayAdapter") == "Payment Gateway"
    assert clean_domain_term("OrderFulfillmentService") == "Order Fulfillment"
    assert clean_domain_term("UserDTO") == "User"

    assert classify_directory_topology(["controllers", "services", "repositories"], 1) == "layered_technical"
    assert classify_directory_topology(["domain", "application", "adapters"], 1) == "hexagonal_clean"
    assert classify_directory_topology(["orders", "billing", "shipping"], 1) == "vertical_slice_domain"
    assert classify_directory_topology(["orders", "billing"], 2) == "microservices"


def test_dual_lens_detects_scattered_overloaded_anemic_god_and_leaky() -> None:
    result = run_dual_lens_analysis(_layered_monolith_artifacts(), deployment_boundaries=1)

    # Pass 1: Tech Lens
    assert result.tech_lens.topology_style == "layered_technical"
    assert "InvoiceDTO" in result.tech_lens.anemic_models
    assert "CoreGodService" in result.tech_lens.god_objects
    assert len(result.tech_lens.leaky_abstractions) >= 2  # InvoiceService (fastapi) + InvoiceDTO (psycopg2)
    assert "Persistence / Data Modeling" in result.tech_lens.dominant_patterns
    assert "Interface / Transport" in result.tech_lens.dominant_patterns

    # Pass 2: Business Domain Lens (folder-agnostic!)
    domain_names = {d.domain_name for d in result.business_domain_lens.domains}
    assert "Invoice Domain" in domain_names
    assert "Shipment Domain" in domain_names
    assert "Customer Domain" in domain_names

    # Pass 3: Cross-Lens Reconciliation
    matrix = result.alignment_matrix
    assert matrix.scattered_domains >= 1  # Invoice spans controllers, services, repositories, models
    assert matrix.overloaded_services >= 1  # services/ hosts Invoice, Shipment, Customer, Core God
    assert matrix.leaky_abstraction_count >= 2
    assert matrix.alignment_score < 1.0
    diag_types = {d.diagnosis for d in matrix.diagnostics}
    assert {"scattered_domain", "overloaded_service", "leaky_abstraction"}.issubset(diag_types)


def test_dual_lens_llm_refinement_and_map_reduce_integration() -> None:
    artifacts = _layered_monolith_artifacts()
    llm = _DualLensTestLLM()
    ontology = ArchitectureOntology(project_id="p-dual", project_name="LayeredCommerce")
    root_id = "sys-layeredcommerce"
    ontology.upsert_entity(OntologyEntity(id=root_id, name="LayeredCommerce", kind=OntologyEntityKind.SYSTEM))

    domain_map = run_two_stage_map_reduce(
        project_name="LayeredCommerce",
        artifacts=artifacts,
        ontology=ontology,
        root_system_id=root_id,
        llm_provider=llm,
    )

    assert "dual_lens" in domain_map
    dual = domain_map["dual_lens"]
    assert dual["tech_lens"]["topology_style"] == "layered_technical"
    refined_names = [d["domain_name"] for d in dual["business_domain_lens"]["domains"]]
    assert "Billing & Invoicing" in refined_names
    assert "Fulfillment & Shipping" in refined_names
    assert dual["alignment_matrix"]["scattered_domains"] == 1
    assert dual["alignment_matrix"]["aligned_count"] == 1
    assert (
        "Consolidate Billing & Invoicing into a vertical slice." in dual["alignment_matrix"]["summary_notes"]
    )

    # Grounded business domains added as BusinessTerm entries
    term_names = {t.term for t in ontology.business_terms}
    assert "Billing & Invoicing" in term_names
