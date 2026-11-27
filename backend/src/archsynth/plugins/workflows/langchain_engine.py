"""LangChain sequential prompt/runnable chain template orchestrator plugin."""

from __future__ import annotations

import importlib.util
import time
import uuid
from typing import Any, Callable, Dict, List

from pydantic import BaseModel, Field

from archsynth.domain.templates import ProjectTemplateRecord, SpanRecord
from archsynth.plugins.base import WorkflowTemplatePlugin


class LangChainConfig(BaseModel):
    """Configuration for LangChain sequential runnable chain execution."""

    verbose_spans: bool = Field(default=True, description="Capture per-step Langfuse spans.")


def detect_langchain_sdk() -> bool:
    """Return True if optional `langchain_core` is installed."""
    return importlib.util.find_spec("langchain_core") is not None


class LangChainWorkflowPlugin(WorkflowTemplatePlugin):
    """Executes configurable LangChain sequential prompt-chain templates with span telemetry."""

    name = "langchain"
    display_name = "LangChain Runnable Chain"
    description = (
        "Executes sequential LCEL-style prompt and synthesis chains with variable interpolation "
        "and per-step Langfuse tracing (auto-detects installed langchain-core SDK)."
    )
    config_model = LangChainConfig

    def execute_template(
        self,
        template: Any,
        state: Dict[str, Any],
        handlers: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]],
    ) -> Dict[str, Any]:
        if not isinstance(template, ProjectTemplateRecord):
            raise TypeError("Expected ProjectTemplateRecord")

        spans: List[SpanRecord] = []
        executed_nodes: List[str] = []

        for node in template.workflow_nodes:
            handler = handlers.get(node.stage)
            start = time.perf_counter()
            if node.prompt_template:
                rendered_prompt = node.prompt_template.format(
                    project_name=state.get("project_name", ""),
                    output_target=state.get("output_target", ""),
                )
                state["rendered_prompt"] = rendered_prompt
            if handler is not None:
                state = handler(state)
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            executed_nodes.append(node.id)
            spans.append(
                SpanRecord(
                    id=f"spn-{uuid.uuid4().hex[:10]}",
                    name=f"langchain:{node.id}({node.stage})",
                    span_type="span",
                    latency_ms=elapsed_ms,
                    metadata={"orchestrator": "langchain", "stage": node.stage},
                )
            )

        state["workflow_spans"] = spans
        state["workflow_trace_meta"] = {
            "orchestrator": self.name,
            "sdk_installed": detect_langchain_sdk(),
            "executed_nodes": executed_nodes,
        }
        return state
