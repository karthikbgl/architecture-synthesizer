"""GitLab REST API v4 source code repository connector."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from urllib.parse import quote

from pydantic import BaseModel, Field, model_validator

from archsynth.domain.models import IngestedArtifact
from archsynth.plugins.base import SourcePlugin
from archsynth.plugins.sources.github import INTERESTING_SUFFIXES
from archsynth.utils.http import SafeHttpClient, parse_git_repo_url


class GitLabSourceConfig(BaseModel):
    """Configuration for ingesting a GitLab project via REST API v4."""

    project_path: str = Field(
        ...,
        min_length=1,
        description="GitLab namespace/project, project ID, or full GitLab URL",
    )
    branch: str = Field(default="main", description="Branch name")
    api_base_url: str = Field(default="https://gitlab.com/api/v4", description="GitLab API base URL")
    access_token: Optional[str] = Field(default=None, description="Private access token (encrypted)")
    max_files: int = Field(
        default=0,
        ge=0,
        le=50000,
        description="Maximum files to read (0 = read entire repository).",
    )

    @model_validator(mode="after")
    def normalize_project_path(self) -> GitLabSourceConfig:
        """Accept full GitLab URLs as well as namespace/project or numeric project IDs."""
        if not self.api_base_url.strip():
            self.api_base_url = "https://gitlab.com/api/v4"
        if not self.branch.strip():
            self.branch = "main"

        ns, repo_name, detected_branch = parse_git_repo_url(self.project_path)
        if ns:
            self.project_path = f"{ns}/{repo_name}"
        elif self.project_path.startswith(("http://", "https://")):
            self.project_path = repo_name
        if detected_branch and self.branch == "main":
            self.branch = detected_branch
        return self


class GitLabSourcePlugin(SourcePlugin):
    """Fetches repository tree and raw files from GitLab."""

    name = "gitlab"
    display_name = "GitLab Repository"
    description = "Reads source files and architecture specs from GitLab via REST API v4."
    config_model = GitLabSourceConfig

    def ingest(
        self,
        source_id: str,
        config: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> List[IngestedArtifact]:
        parsed = GitLabSourceConfig.model_validate(config)
        http_client: SafeHttpClient = (context or {}).get("http_client") or SafeHttpClient()
        headers: Dict[str, str] = {"User-Agent": "archsynth/0.1"}
        if parsed.access_token:
            headers["PRIVATE-TOKEN"] = parsed.access_token

        base = parsed.api_base_url.rstrip("/")
        encoded_proj = quote(parsed.project_path, safe="")
        tree_url = f"{base}/projects/{encoded_proj}/repository/tree"
        limit = parsed.max_files if parsed.max_files > 0 else 50000
        entries: List[Dict[str, Any]] = []
        page = 1
        while len(entries) < limit and page <= 100:
            batch = http_client.get_json(
                tree_url,
                headers=headers,
                params={"ref": parsed.branch, "recursive": "true", "per_page": "100", "page": str(page)},
            )
            if not isinstance(batch, list) or not batch:
                break
            entries.extend(batch)
            if len(batch) < 100:
                break
            page += 1

        artifacts: List[IngestedArtifact] = []
        for entry in entries:
            if len(artifacts) >= limit:
                break
            if entry.get("type") != "blob":
                continue
            file_path = str(entry.get("path", ""))
            if not file_path.endswith(INTERESTING_SUFFIXES):
                continue
            encoded_file = quote(file_path, safe="")
            raw_url = f"{base}/projects/{encoded_proj}/repository/files/{encoded_file}/raw"
            response = http_client.request("GET", raw_url, headers=headers, params={"ref": parsed.branch})
            artifacts.append(
                IngestedArtifact(
                    source_id=source_id,
                    plugin_name=self.name,
                    artifact_type="document" if file_path.endswith(".md") else "code",
                    title=file_path,
                    content=response.text,
                    location=f"gitlab://{parsed.project_path}/{file_path}",
                    metadata={"project": parsed.project_path, "branch": parsed.branch},
                )
            )
        return artifacts
