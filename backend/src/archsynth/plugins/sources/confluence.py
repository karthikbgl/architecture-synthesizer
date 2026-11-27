"""Confluence Cloud/Server wiki connector with HTML-to-text normalization."""

from __future__ import annotations

import base64
import html
import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.plugins.base import SourcePlugin
from archsynth.utils.http import SafeHttpClient

TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\n{3,}")


def strip_confluence_html(raw_html: str) -> str:
    """Convert Confluence storage XHTML into clean plain text while preserving structure."""
    with_breaks = re.sub(r"</(p|div|h[1-6]|li|tr|br)>", "\n", raw_html, flags=re.IGNORECASE)
    stripped = TAG_RE.sub(" ", with_breaks)
    unescaped = html.unescape(stripped)
    lines = [line.strip() for line in unescaped.splitlines() if line.strip()]
    return WHITESPACE_RE.sub("\n\n", "\n".join(lines))


class ConfluenceSourceConfig(BaseModel):
    """Configuration for ingesting pages from Confluence Wiki."""

    base_url: str = Field(..., description="Confluence site base URL (e.g. https://org.atlassian.net/wiki)")
    space_key: Optional[str] = Field(default=None, description="Confluence space key to scan")
    page_ids: List[str] = Field(default_factory=list, description="Specific Confluence page IDs")
    email: Optional[str] = Field(default=None, description="Account email for Basic auth")
    api_token: Optional[str] = Field(default=None, description="Confluence API token (encrypted)")
    limit: int = Field(default=20, ge=1, le=100)


class ConfluenceSourcePlugin(SourcePlugin):
    """Fetches architecture documentation from Confluence REST API."""

    name = "confluence"
    display_name = "Confluence Wiki"
    description = "Reads architecture pages and runbooks from Confluence Cloud/Server."
    config_model = ConfluenceSourceConfig

    def ingest(
        self,
        source_id: str,
        config: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> List[IngestedArtifact]:
        parsed = ConfluenceSourceConfig.model_validate(config)
        http_client: SafeHttpClient = (context or {}).get("http_client") or SafeHttpClient()
        headers = self._build_headers(parsed)
        base = parsed.base_url.rstrip("/")

        pages: List[Dict[str, Any]] = []
        if parsed.page_ids:
            for page_id in parsed.page_ids[: parsed.limit]:
                url = f"{base}/rest/api/content/{page_id}"
                pages.append(http_client.get_json(url, headers=headers, params={"expand": "body.storage"}))
        elif parsed.space_key:
            url = f"{base}/rest/api/content"
            data = http_client.get_json(
                url,
                headers=headers,
                params={
                    "spaceKey": parsed.space_key,
                    "type": "page",
                    "limit": str(parsed.limit),
                    "expand": "body.storage",
                },
            )
            pages.extend(data.get("results", []))

        artifacts: List[IngestedArtifact] = []
        for page in pages:
            title = str(page.get("title", "Untitled Confluence Page"))
            page_id = str(page.get("id", ""))
            storage_html = page.get("body", {}).get("storage", {}).get("value", "")
            clean_text = strip_confluence_html(str(storage_html))
            artifacts.append(
                IngestedArtifact(
                    source_id=source_id,
                    plugin_name=self.name,
                    artifact_type="wiki",
                    title=title,
                    content=clean_text,
                    location=f"{base}/pages/{page_id}",
                    metadata={"page_id": page_id, "space_key": parsed.space_key},
                )
            )
        return artifacts

    @staticmethod
    def _build_headers(parsed: ConfluenceSourceConfig) -> Dict[str, str]:
        headers: Dict[str, str] = {"Accept": "application/json"}
        if parsed.email and parsed.api_token:
            token = base64.b64encode(f"{parsed.email}:{parsed.api_token}".encode()).decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        elif parsed.api_token:
            headers["Authorization"] = f"Bearer {parsed.api_token}"
        return headers
