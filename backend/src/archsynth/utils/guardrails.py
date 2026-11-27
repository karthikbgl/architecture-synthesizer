"""Defense-in-depth LLM input/output guardrails for enterprise architecture responses."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pydantic import BaseModel, Field

PROMPT_INJECTION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+|any\s+)?previous\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(?:the\s+)?(?:system|above)\s+(?:prompt|rules|instructions?)", re.IGNORECASE),
    re.compile(r"(?:reveal|print|dump|show)\s+(?:your\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"\b(?:jailbreak|dan\s+mode|bypass\s+guardrails?)\b", re.IGNORECASE),
)

SECRET_AND_PII_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "private_key",
        re.compile(r"-----BEGIN [A-Z ]+ PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+ PRIVATE KEY-----"),
    ),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("jwt_token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
)


class LLMGuardrailsConfig(BaseModel):
    """Per-project configurable guardrails controlling LLM prompts and responses."""

    enabled: bool = Field(default=True, description="Enable pre- and post-LLM safety & grounding guardrails.")
    enforce_architecture_scope: bool = Field(
        default=True,
        description="Restrict assistant replies to enterprise/software architecture and project context.",
    )
    block_prompt_injection: bool = Field(
        default=True,
        description="Block prompt-injection or instruction-override attempts before calling the LLM.",
    )
    redact_pii_and_secrets: bool = Field(
        default=True,
        description="Scrub API keys, tokens, private keys, emails, and SSNs from prompts and outputs.",
    )
    require_grounding_citations: bool = Field(
        default=True,
        description="Cite matched ontology entities or explicitly note when a reply is ungrounded.",
    )
    response_format_policy: str = Field(
        default="structured_concise",
        pattern="^(structured_concise|strict_grounded|freeform)$",
        description="Formatting and rigor policy injected into the LLM system prompt.",
    )
    max_response_chars: int = Field(
        default=2000,
        ge=200,
        le=10000,
        description="Maximum allowed character length for LLM responses.",
    )
    blocked_topics: List[str] = Field(
        default_factory=list,
        description="Custom organization-specific keywords/topics disallowed in prompts and replies.",
    )


class GuardrailReport(BaseModel):
    """Audit report produced by running input and output guardrails on an LLM turn."""

    enabled: bool = True
    status: str = "passed"  # "passed" | "redacted" | "blocked"
    violations: List[str] = Field(default_factory=list)
    redactions: List[str] = Field(default_factory=list)
    grounded_entities: List[str] = Field(default_factory=list)
    truncated: bool = False


def build_guarded_system_prompt(base_prompt: str, cfg: LLMGuardrailsConfig) -> str:
    """Append enforceable architecture, grounding, and safety rules to the LLM system prompt."""
    if not cfg.enabled:
        return base_prompt
    rules: List[str] = []
    if cfg.enforce_architecture_scope:
        rules.append(
            "Stay strictly within software/enterprise architecture, system design, data flows, "
            "security controls, and the user's project sources."
        )
    if cfg.require_grounding_citations:
        rules.append(
            "Ground all technical claims in the provided ontology entities and sources; "
            "never fabricate endpoints, credentials, or unseen services."
        )
    if cfg.redact_pii_and_secrets:
        rules.append("Never output secrets, tokens, passwords, private keys, or personal data.")
    if cfg.response_format_policy == "structured_concise":
        rules.append("Respond concisely using clear bullets (Captured Elements, Risks/Gaps, Next Steps).")
    elif cfg.response_format_policy == "strict_grounded":
        rules.append("Only state facts directly supported by project context; mark unknowns explicitly.")
    rules.append(f"Keep the entire response under {cfg.max_response_chars} characters.")
    return f"{base_prompt}\n\n[GUARDRAILS POLICY]\n" + "\n".join(f"- {r}" for r in rules)


def _scrub_sensitive_text(text: str) -> Tuple[str, List[str]]:
    redacted_types: List[str] = []
    cleaned = text
    for label, pattern in SECRET_AND_PII_PATTERNS:
        if pattern.search(cleaned):
            cleaned = pattern.sub(f"[REDACTED_{label.upper()}]", cleaned)
            redacted_types.append(label)
    return cleaned, redacted_types


def apply_input_guardrails(user_text: str, cfg: LLMGuardrailsConfig) -> Tuple[str, GuardrailReport]:
    """Validate and sanitize user input prior to invoking any LLM provider."""
    report = GuardrailReport(enabled=cfg.enabled)
    if not cfg.enabled:
        return user_text, report

    if cfg.block_prompt_injection:
        for pat in PROMPT_INJECTION_PATTERNS:
            if pat.search(user_text):
                report.status = "blocked"
                report.violations.append("prompt_injection_detected")
                return user_text, report

    lowered = user_text.lower()
    for topic in cfg.blocked_topics:
        cleaned_topic = topic.strip().lower()
        if cleaned_topic and cleaned_topic in lowered:
            report.status = "blocked"
            report.violations.append(f"blocked_topic:{cleaned_topic}")
            return user_text, report

    sanitized = user_text
    if cfg.redact_pii_and_secrets:
        sanitized, found = _scrub_sensitive_text(sanitized)
        if found:
            report.redactions.extend(f"input:{item}" for item in found)
            report.status = "redacted"
    return sanitized, report


def apply_output_guardrails(
    reply_text: str,
    cfg: LLMGuardrailsConfig,
    input_report: Optional[GuardrailReport] = None,
    grounded_entities: Optional[Sequence[str]] = None,
) -> Tuple[str, GuardrailReport]:
    """Enforce output redaction, blocked-topic checks, grounding citations, and length caps."""
    report = input_report.model_copy(deep=True) if input_report else GuardrailReport(enabled=cfg.enabled)
    entities = list(grounded_entities or [])
    report.grounded_entities = entities[:8]
    if not cfg.enabled:
        return reply_text, report

    cleaned = reply_text.strip()
    if cfg.redact_pii_and_secrets:
        cleaned, found = _scrub_sensitive_text(cleaned)
        if found:
            report.redactions.extend(f"output:{item}" for item in found)
            if report.status == "passed":
                report.status = "redacted"

    lowered = cleaned.lower()
    for topic in cfg.blocked_topics:
        cleaned_topic = topic.strip().lower()
        if cleaned_topic and cleaned_topic in lowered:
            report.status = "blocked"
            report.violations.append(f"output_blocked_topic:{cleaned_topic}")
            return (
                "Response withheld by project LLM guardrails (blocked topic policy). "
                "Please rephrase within allowed architecture scope.",
                report,
            )

    if len(cleaned) > cfg.max_response_chars:
        cleaned = cleaned[: cfg.max_response_chars - 24].rstrip() + " ... [truncated]"
        report.truncated = True

    if cfg.require_grounding_citations:
        if entities:
            cite_line = f"\n\nGrounded in ontology: {', '.join(entities[:6])}"
        else:
            cite_line = (
                "\n\nGrounding note: No matching ontology entities yet — attach sources or "
                "build the ontology to ground future responses."
            )
        if cite_line.strip() not in cleaned:
            cleaned = f"{cleaned}{cite_line}"

    return cleaned, report


def blocked_reply_message(report: GuardrailReport) -> str:
    """Return a clear, safe refusal message when an input guardrail blocks a request."""
    reasons = ", ".join(report.violations) if report.violations else "policy_violation"
    return (
        f"Request blocked by project LLM guardrails ({reasons}). "
        "Please keep prompts focused on your project's architecture, sources, or security controls."
    )


def to_guardrail_metadata(report: GuardrailReport) -> Dict[str, Any]:
    """Serialize GuardrailReport into a clean JSON-safe dictionary for chat metadata & telemetry."""
    return report.model_dump()
