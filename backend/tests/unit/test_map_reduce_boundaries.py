"""Unit tests for noise filtering, AST interface extraction, boundary clustering, and 2-stage Map-Reduce."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import OntologyEntityKind
from archsynth.plugins.base import LLMProviderPlugin
from archsynth.plugins.ontology.native_graph import NativeGraphOntologyPlugin
from archsynth.utils.artifacts import build_architecture_artifacts
from archsynth.utils.boundary_extractor import (
    classify_artifact_role,
    extract_structural_digest,
    is_noise_code_path,
)
from archsynth.utils.domain_clustering import cluster_repository_boundaries
from archsynth.utils.extract_interfaces import (
    extract_file_interface,
    extract_multilang_interface_source,
    extract_python_interface_source,
    extract_repo_interfaces,
)

pytestmark = pytest.mark.unit


class _SpyMapReduceLLM(LLMProviderPlugin):
    """Records Stage-1 (Map) and Stage-2 (Reduce) prompts and returns strict JSON."""

    name = "spy_llm"
    display_name = "Spy Map-Reduce LLM"
    description = "Test double capturing Stage-1 and Stage-2 prompts."

    def __init__(self) -> None:
        self.calls: List[Tuple[str, str, Optional[Dict[str, Any]]]] = []

    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        config: Optional[Dict[str, Any]] = None,
        images_base64: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        self.calls.append((system_prompt, prompt, config))
        if "ONE bounded microservice" in system_prompt:
            if "Orders" in prompt:
                return json.dumps(
                    {
                        "core_business_problem": "Manages customer checkout orders and order lifecycle.",
                        "exposed_apis": ["POST /api/v1/orders"],
                        "published_events": ["order.created"],
                        "consumed_apis": ["gRPC ChargeCard"],
                        "subscribed_events": [],
                        "owned_data_entities": ["orders_ledger"],
                    }
                )
            return json.dumps(
                {
                    "core_business_problem": "Processes card settlements and invoicing.",
                    "exposed_apis": ["gRPC ChargeCard"],
                    "published_events": ["payment.settled"],
                    "consumed_apis": [],
                    "subscribed_events": ["order.created"],
                    "owned_data_entities": ["invoices"],
                }
            )
        # Stage 2 Reduce response
        return json.dumps(
            {
                "system_purpose": "Event-driven e-commerce order and billing platform.",
                "entities": [
                    {
                        "name": "Retail Shopper",
                        "kind": "actor",
                        "description": "End customer placing orders.",
                        "technology": "Web / Mobile",
                    }
                ],
                "relations": [
                    {
                        "source": "Retail Shopper",
                        "target": "Orders",
                        "predicate": "uses",
                        "description": "Places orders",
                        "protocol": "HTTPS",
                    }
                ],
                "business_terms": [
                    {"term": "Order Settlement", "definition": "Finalized payment capture for an order."}
                ],
            }
        )


def _multi_service_repo_artifacts() -> List[IngestedArtifact]:
    return [
        # Non-code business anchors (Pillar 4)
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="document",
            title="README.md",
            content="# Commerce Platform\nCloud-native checkout and billing platform for retail merchants.",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="document",
            title="docs/adr/0001-event-driven.md",
            content="# ADR 0001: Event Driven Settlement\nServices communicate asynchronously over Kafka.",
        ),
        # Noise files that MUST be filtered out before LLM ingestion (Pillar 1)
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/orders/utils/string_helpers.py",
            content="def SECRET_NOISE_BODY_TOKEN(): return 'should_never_reach_llm'\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/orders/tests/test_orders.py",
            content="def test_order_creation(): assert True\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/orders/migrations/001_init.py",
            content="def upgrade(): pass\n",
        ),
        # Service 1: Orders (Deployment boundary: pyproject.toml + Dockerfile)
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/orders/pyproject.toml",
            content='[project]\nname = "orders-service"\ndescription = "Handles customer orders"\n'
            'dependencies = ["fastapi"]\n',
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/orders/Dockerfile",
            content="FROM python:3.12-slim\nCMD ['uvicorn', 'main:app']\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/orders/routes.py",
            content=(
                '"""Orders public HTTP entry points."""\n'
                "import billing\n"
                "from orders import models\n\n"
                "class OrderController:\n"
                '    """Handles order creation requests."""\n'
                "    @router.post('/api/v1/orders')\n"
                "    def create_order(self, cart_id: str) -> dict:\n"
                "        LOW_LEVEL_BODY_DETAIL = 'internal_loop_not_for_llm'\n"
                "        publish('order.created')\n"
                "        return {'ok': True}\n"
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/orders/models.py",
            content="class OrderRecord:\n    __tablename__ = 'orders_ledger'\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/orders/openapi.yaml",
            content=(
                "openapi: 3.1.0\ninfo:\n  title: Orders API\n  description: Order submission API\n"
                "paths:\n  /api/v1/orders:\n    post:\n      summary: Create order\n"
            ),
        ),
        # Service 2: Billing (Deployment boundary: go.mod + gRPC .proto + SQL + AsyncAPI)
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/billing/go.mod",
            content="module github.com/acme/billing\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/billing/billing.proto",
            content=(
                "syntax = 'proto3';\nservice BillingService {\n  rpc ChargeCard (Req) returns (Res);\n}\n"
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/billing/schema.sql",
            content="CREATE TABLE invoices (id INT PRIMARY KEY, total NUMERIC);\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/billing/asyncapi.yaml",
            content="asyncapi: 2.6.0\nchannels:\n  order.created:\n    subscribe: {}\n",
        ),
        # Infra & GraphQL / Terraform / K8s manifests
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="docker-compose.yml",
            content=(
                "services:\n"
                "  orders:\n    image: acme/orders\n    depends_on:\n      - billing\n"
                "  postgres:\n    image: postgres:16\n"
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="infra/main.tf",
            content=(
                'resource "aws_rds_cluster" "ledger_db" {}\nresource "aws_sqs_queue" "settlement_queue" {}\n'
            ),
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/billing/schema.graphql",
            content="type Query {\n  invoice(id: ID!): Invoice\n}\n",
        ),
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="services/billing/k8s/deployment.yaml",
            content="apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: billing-worker\n",
        ),
    ]


def test_noise_filtering_and_ast_structural_extraction() -> None:
    assert is_noise_code_path("src/utils/format.py")
    assert is_noise_code_path("services/orders/helpers/dates.ts")
    assert is_noise_code_path("services/orders/common/constants.py")
    assert is_noise_code_path("services/orders/tests/test_api.py")
    assert is_noise_code_path("services/orders/migrations/0002_alter.py")
    assert not is_noise_code_path("services/orders/routes.py")

    assert classify_artifact_role("README.md", "document") == "anchor_doc"
    assert classify_artifact_role("docs/adr/0001-db.md", "document") == "anchor_doc"
    assert classify_artifact_role("api/openapi.yaml", "code") == "api_contract"
    assert classify_artifact_role("proto/billing.proto", "code") == "api_contract"
    assert classify_artifact_role("infra/main.tf", "code") == "infra_manifest"
    assert classify_artifact_role("services/orders/utils/x.py", "code") == "noise"

    # AST strips function bodies while retaining signatures, docstrings, routes, events, and tables
    py_art = IngestedArtifact(
        source_id="s1",
        plugin_name="github",
        artifact_type="code",
        title="services/orders/routes.py",
        content=(
            '"""Public checkout routes."""\n'
            "import billing\n"
            "class CheckoutAPI:\n"
            "    @router.post('/checkout')\n"
            "    def submit(self, order_id: str) -> dict:\n"
            "        SECRET_BODY_LINE = 'must_not_appear'\n"
            "        publish('checkout.submitted')\n"
            "        return {}\n"
        ),
    )
    digest = extract_structural_digest(py_art)
    rendered = digest.to_compressed_prompt()
    assert "POST /checkout" in rendered
    assert "checkout.submitted" in rendered
    assert "class CheckoutAPI" in rendered
    assert "SECRET_BODY_LINE" not in rendered
    assert "must_not_appear" not in rendered

    # TS/JS, Go, Java, Prisma digests
    ts_digest = extract_structural_digest(
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="web/api/client.ts",
            content=(
                "import axios from 'axios';\n"
                "export async function fetchOrders() { return fetch('/api/orders'); }\n"
            ),
        )
    )
    assert "/api/orders" in ts_digest.consumed_apis
    assert "function fetchOrders" in ts_digest.signatures

    prisma_digest = extract_structural_digest(
        IngestedArtifact(
            source_id="s1",
            plugin_name="github",
            artifact_type="code",
            title="db/schema.prisma",
            content="model CustomerAccount {\n  id Int @id\n}\n",
        )
    )
    assert "CustomerAccount" in prisma_digest.owned_tables


def test_programmatic_boundary_clustering_and_two_stage_map_reduce() -> None:
    artifacts = _multi_service_repo_artifacts()
    bmap = cluster_repository_boundaries("Commerce Platform", artifacts)

    # Noise files filtered out before clustering
    assert bmap.noise_files_filtered == 3
    svc_names = {s.service_name for s in bmap.services}
    assert "Orders" in svc_names
    assert "Billing" in svc_names
    assert bmap.data_ownership_map.get("orders_ledger") == "Orders"
    assert bmap.data_ownership_map.get("invoices") == "Billing"

    # Orders depends on Billing via static import & docker-compose
    orders_pkt = next(s for s in bmap.services if s.service_name == "Orders")
    assert "Billing" in orders_pkt.depends_on_services

    # Execute full NativeGraphOntologyPlugin with Two-Stage Map-Reduce enabled
    spy_llm = _SpyMapReduceLLM()
    ont = NativeGraphOntologyPlugin().discover(
        project_id="p-commerce",
        project_name="Commerce Platform",
        artifacts=artifacts,
        llm_provider=spy_llm,
        llm_config={"model": "primary-reasoner", "stage1_model": "fast-mini"},
    )

    # Verify Stage 1 (Map) used fast-mini & NEVER saw raw function bodies or utility noise
    stage1_calls = [c for c in spy_llm.calls if "ONE bounded microservice" in c[0]]
    stage2_calls = [c for c in spy_llm.calls if "Stage-1 per-service JSON summaries" in c[0]]
    assert len(stage1_calls) >= 2
    assert len(stage2_calls) == 1
    assert all((c[2] or {}).get("model") == "fast-mini" for c in stage1_calls)
    assert (stage2_calls[0][2] or {}).get("model") == "primary-reasoner"

    all_llm_prompts = "\n".join(c[1] for c in spy_llm.calls)
    assert "SECRET_NOISE_BODY_TOKEN" not in all_llm_prompts
    assert "LOW_LEVEL_BODY_DETAIL" not in all_llm_prompts
    # Stage 2 prompt contains ONLY Stage-1 JSON + business anchors (not raw code)
    assert '"core_business_problem"' in stage2_calls[0][1]
    assert "Cloud-native checkout and billing platform" in stage2_calls[0][1]

    # Verify clean domain-level ontology entities & relationships
    entity_names = {e.name for e in ont.entities}
    assert "Orders" in entity_names
    assert "Billing" in entity_names
    assert "Retail Shopper" in entity_names
    assert "orders_ledger" in entity_names
    assert "invoices" in entity_names
    assert not any("string_helpers" in n for n in entity_names)
    assert not any("test_orders" in n for n in entity_names)
    assert any(e.kind == OntologyEntityKind.CONTAINER and e.name == "Orders" for e in ont.entities)

    # Verify domain_map metadata & Markdown Blueprint + App Summary integration
    domain_map = ont.metadata["domain_map"]
    assert domain_map["pipeline"] == "two_stage_map_reduce"
    assert domain_map["noise_files_filtered"] == 3
    bundle = build_architecture_artifacts(ont)
    assert "Structural Boundaries & Bounded Services" in bundle["markdown_blueprint"]
    assert bundle["application_summary"]["domain_map"]["service_count"] >= 2

    # Also verify modular-monolith folder clustering (single root pyproject.toml, no sub-service markers)
    mono_artifacts = [
        IngestedArtifact(
            source_id="m1",
            plugin_name="local_folder",
            artifact_type="code",
            title="pyproject.toml",
            content='[project]\nname = "mono"\n',
        ),
        IngestedArtifact(
            source_id="m1",
            plugin_name="local_folder",
            artifact_type="code",
            title="src/payments/controller.py",
            content="@router.post('/pay')\ndef pay(): pass\n",
        ),
        IngestedArtifact(
            source_id="m1",
            plugin_name="local_folder",
            artifact_type="code",
            title="src/catalog/controller.py",
            content="@router.get('/items')\ndef items(): pass\n",
        ),
    ]
    mono_map = cluster_repository_boundaries("Monolith", mono_artifacts)
    mono_names = {s.service_name for s in mono_map.services}
    assert "Payments" in mono_names
    assert "Catalog" in mono_names


def test_ast_interface_extractor_python_and_multilang(tmp_path: Path) -> None:
    sample_py = (
        "from fastapi import APIRouter, Depends\n"
        "from .models import OrderCreate, OrderResponse\n"
        "from .service import OrderProcessor\n\n"
        'router = APIRouter(prefix="/orders", tags=["Orders"])\n\n'
        '@router.post("/", response_model=OrderResponse)\n'
        "async def create_order(payload: OrderCreate, user_id: str = Depends(get_user)):\n"
        '    """Creates a new customer order and triggers inventory reservation."""\n'
        "    processor = OrderProcessor()\n"
        "    validated = await processor.validate_stock(payload.items)\n"
        "    if not validated:\n"
        '        raise ValueError("Out of stock")\n'
        "    return await processor.save_to_db(payload, user_id)\n\n"
        "class OrderModel:\n"
        '    """Canonical order entity."""\n'
        '    __tablename__ = "orders"\n'
        "    order_id: int\n"
        "    def cancel(self, reason: str) -> bool:\n"
        "        internal_cancel_flag = True\n"
        "        return internal_cancel_flag\n"
    )
    stub = extract_python_interface_source(sample_py, filename="orders/api.py")
    assert "from fastapi import APIRouter, Depends" in stub
    assert "@router.post('/', response_model=OrderResponse)" in stub
    assert "async def create_order(payload: OrderCreate, user_id: str=Depends(get_user)):" in stub
    assert "Creates a new customer order and triggers inventory reservation." in stub
    assert "..." in stub
    assert "validate_stock" not in stub
    assert "Out of stock" not in stub
    assert "order_id: int" in stub
    assert "internal_cancel_flag" not in stub
    assert extract_python_interface_source("def broken(:\n") == ""

    # Multi-language brace-balanced interface stubs (TS, Go, Java)
    ts_src = (
        "import { Order } from './models';\n"
        "export class OrderService {\n"
        "  export async function createOrder(id: string): Promise<Order> {\n"
        "    const secretInternal = 42;\n"
        "    return { id };\n"
        "  }\n"
        "}\n"
    )
    ts_stub = extract_multilang_interface_source(ts_src, ".ts")
    assert "import { Order }" in ts_stub
    assert "export async function createOrder" in ts_stub
    assert "{ ... }" in ts_stub
    assert "secretInternal" not in ts_stub

    go_src = (
        'package orders\nimport "net/http"\nfunc HandleOrder(w http.ResponseWriter) {\n  secret := 1\n}\n'
    )
    go_stub = extract_multilang_interface_source(go_src, ".go")
    assert "func HandleOrder" in go_stub
    assert "secret" not in go_stub

    # Repo walker prunes tests/, migrations/, utils/, helpers/, venv/
    (tmp_path / "orders").mkdir()
    (tmp_path / "orders" / "api.py").write_text(sample_py, encoding="utf-8")
    (tmp_path / "orders" / "client.ts").write_text(ts_src, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_orders.py").write_text("def test_ignored(): pass\n", encoding="utf-8")
    (tmp_path / "utils").mkdir()
    (tmp_path / "utils" / "helper.py").write_text("def helper_ignored(): pass\n", encoding="utf-8")

    repo_stubs = extract_repo_interfaces(str(tmp_path))
    assert "# === FILE: orders/api.py ===" in repo_stubs
    assert "# === FILE: orders/client.ts ===" in repo_stubs
    assert "test_ignored" not in repo_stubs
    assert "helper_ignored" not in repo_stubs
    assert extract_file_interface(tmp_path / "missing.py") == ""


def test_dev_home_root_and_zip_repo_upload(tmp_path: Path) -> None:
    import io
    import zipfile

    from archsynth.config import Settings
    from archsynth.container import build_container
    from archsynth.domain.errors import ValidationError
    from archsynth.domain.models import Role

    dev_settings = Settings(
        env="development",
        database_url=f"sqlite:///{tmp_path / 'dev.db'}",
        upload_dir=str(tmp_path / "uploads"),
        artifact_store_dir=str(tmp_path / "store"),
    )
    roots = dev_settings.resolved_allowed_roots()
    assert Path.home().resolve() in roots
    assert (tmp_path / "uploads").resolve() in roots

    container = build_container(dev_settings)
    user = container.auth.register("dev@arch.io", "Dev", "Password123!", Role.ARCHITECT)
    proj = container.projects.create_project(user, "Local Zip Repo")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("myrepo/README.md", "# My Local Repo\nOrder platform.")
        zf.writestr("myrepo/orders/api.py", "@router.get('/orders')\ndef list_orders(): return []\n")
        zf.writestr("../escape.txt", "should be ignored by zip-slip guard")
        zf.writestr("myrepo/.git/HEAD", "ref: refs/heads/main")

    src = container.uploads.save_uploaded_file(user, proj.id, "myrepo.zip", buf.getvalue(), "My Repo")
    assert src.plugin_name == "local_folder"
    assert src.label == "My Repo"
    collected = container.ingestion.collect_artifacts(user, proj.id)
    titles = {a.title for a in collected}
    assert any(t.endswith("orders/api.py") for t in titles)
    assert not any("escape.txt" in t for t in titles)

    with pytest.raises(ValidationError, match="Invalid zip archive"):
        container.uploads.save_uploaded_file(user, proj.id, "bad.zip", b"not-a-zip")
