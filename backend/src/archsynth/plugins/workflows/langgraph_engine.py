"""LangGraph StateGraph template workflow orchestrator plugin."""

from __future__ import annotations

import importlib.util
import time
import uuid
from typing import Any, Callable, Dict, List, Set

from pydantic import BaseModel, Field

from archsynth.domain.templates import ProjectTemplateRecord, SpanRecord
from archsynth.plugins.base import WorkflowTemplatePlugin


class LangGraphConfig(BaseModel):
    """Configuration for LangGraph state-graph template execution."""

    max_steps: int = Field(default=15, ge=1, le=50, description="Cycle-protection step bound")


def detect_langgraph_sdk() -> bool:
    """Return True if the optional `langgraph` library is installed."""
    return importlib.util.find_spec("langgraph") is not None


class LangGraphWorkflowPlugin(WorkflowTemplatePlugin):
    """Executes configurable LangGraph StateGraph project templates with span telemetry."""

    name = "langgraph"
    display_name = "LangGraph StateGraph"
    description = (
        "Executes stateful directed-graph templates with conditional validation routing "
        "and per-node Langfuse span telemetry (auto-detects installed langgraph SDK)."
    )
    config_model = LangGraphConfig

    def execute_template(
        self,
        template: Any,
        state: Dict[str, Any],
        handlers: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]],
    ) -> Dict[str, Any]:
        if not isinstance(template, ProjectTemplateRecord):
            raise TypeError("Expected ProjectTemplateRecord")

        nodes_by_id = {node.id: node for node in template.workflow_nodes}
        spans: List[SpanRecord] = []
        executed_nodes: List[str] = []
        visited_guard: Set[str] = set()

        current_id = template.workflow_nodes[0].id if template.workflow_nodes else None
        steps = 0
        while current_id is not None and steps < 15:
            steps += 1
            node = nodes_by_id.get(current_id)
            if node is None:
                break
            handler = handlers.get(node.stage)
            start = time.perf_counter()
            if handler is not None:
                state = handler(state)
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            executed_nodes.append(node.id)
            spans.append(
                SpanRecord(
                    id=f"spn-{uuid.uuid4().hex[:10]}",
                    name=f"langgraph:{node.id}({node.stage})",
                    span_type="span",
                    latency_ms=elapsed_ms,
                    metadata={"orchestrator": "langgraph", "stage": node.stage},
                )
            )
            has_errors = bool(state.get("validation_errors"))
            if has_errors and node.on_validation_error and node.on_validation_error not in visited_guard:
                visited_guard.add(node.on_validation_error)
                current_id = node.on_validation_error
            else:
                current_id = node.next_node

        state["workflow_spans"] = spans
        state["workflow_trace_meta"] = {
            "orchestrator": self.name,
            "sdk_installed": detect_langgraph_sdk(),
            "executed_nodes": executed_nodes,
        }
        return state
