"""GitHub REST API v3 source code repository connector."""

from __future__ import annotations

import base64
import io
import zipfile
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field, PrivateAttr, model_validator

from archsynth.domain.models import IngestedArtifact
from archsynth.plugins.base import SourcePlugin
from archsynth.utils.http import SafeHttpClient, parse_git_repo_url

PUBLIC_GITHUB_API = "https://api.github.com"
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_FILE_BYTES = 512 * 1024
COMMON_ROOT_FILES = (
    "README.md",
    "readme.md",
    "package.json",
    "pyproject.toml",
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "go.mod",
    "pom.xml",
    "requirements.txt",
)

INTERESTING_SUFFIXES = (
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".java",
    ".go",
    ".sql",
    ".toml",
    ".md",
    ".proto",
    ".graphql",
    ".gql",
    ".tf",
    ".prisma",
    "Dockerfile",
    "package.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "go.mod",
    "Cargo.toml",
    "Chart.yaml",
    "docker-compose.yml",
    "docker-compose.yaml",
    "openapi.yml",
    "openapi.yaml",
    "openapi.json",
    "swagger.yml",
    "swagger.yaml",
    "asyncapi.yml",
    "asyncapi.yaml",
)
IGNORED_PATH_PREFIXES = (
    ".github/",
    ".gitlab/",
    ".circleci/",
    ".vscode/",
    ".idea/",
    "node_modules/",
    "dist/",
    "build/",
)
IGNORED_FILENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    ".pre-commit-config.yaml",
    "dependabot.yml",
}


def _is_architecture_relevant(file_path: str) -> bool:
    """Filter out CI/editor plumbing YAML and lockfiles so only real code/docs are ingested."""
    normalized = file_path.lstrip("/")
    lowered = normalized.lower()
    if any(lowered.startswith(prefix) for prefix in IGNORED_PATH_PREFIXES):
        return False
    basename = lowered.rsplit("/", 1)[-1]
    if basename in IGNORED_FILENAMES:
        return False
    return normalized.endswith(INTERESTING_SUFFIXES) or basename.startswith("docker-compose")


class GitHubSourceConfig(BaseModel):
    """Configuration for ingesting a GitHub repository via REST API."""

    repo: str = Field(
        ...,
        min_length=1,
        description="GitHub repository URL (e.g. 'https://github.com/org/repo') or 'owner/repo'",
    )
    branch: str = Field(
        default="main",
        description="Branch name (auto-detects default branch if not found)",
    )
    api_base_url: str = Field(default="https://api.github.com", description="GitHub API base URL")
    access_token: Optional[str] = Field(default=None, description="Personal access token (encrypted)")
    max_files: int = Field(
        default=0,
        ge=0,
        le=50000,
        description="Maximum files to read (0 = read entire repository).",
    )
    _owner: str = PrivateAttr(default="")

    @property
    def owner(self) -> str:
        """Resolved GitHub organization or username extracted from ``repo``."""
        return self._owner

    @model_validator(mode="before")
    @classmethod
    def merge_legacy_owner(cls, data: Any) -> Any:
        """Accept legacy payloads that pass separate ``owner`` and ``repo`` fields."""
        if not isinstance(data, dict):
            return data
        merged = dict(data)
        legacy_owner = str(merged.pop("owner", "") or "").strip()
        raw_repo = str(merged.get("repo", "") or "").strip()
        if legacy_owner:
            owner_ns, owner_repo, _ = parse_git_repo_url(legacy_owner)
            use_legacy_directly = not raw_repo or (
                bool(owner_ns) and "/" in legacy_owner and raw_repo.startswith(("http://", "https://"))
            )
            if use_legacy_directly:
                merged["repo"] = legacy_owner
            elif "/" not in raw_repo and not raw_repo.startswith(("http://", "https://")):
                resolved_owner = (
                    owner_repo if legacy_owner.startswith(("http://", "https://")) else legacy_owner
                )
                merged["repo"] = f"{resolved_owner}/{raw_repo}"
        return merged

    @model_validator(mode="after")
    def normalize_repo_fields(self) -> GitHubSourceConfig:
        """Parse full GitHub URLs or ``owner/repo`` into resolved owner, repo, and branch."""
        if not self.api_base_url.strip():
            self.api_base_url = "https://api.github.com"
        if not self.branch.strip():
            self.branch = "main"

        repo_ns, repo_name, repo_branch = parse_git_repo_url(self.repo)
        if not repo_ns or not repo_name:
            raise ValueError(
                "Repository must be a GitHub URL (e.g. 'https://github.com/org/repo') or 'owner/repo'."
            )
        self._owner = repo_ns.split("/")[-1]
        self.repo = repo_name
        if repo_branch and self.branch == "main":
            self.branch = repo_branch
        return self


class GitHubSourcePlugin(SourcePlugin):
    """Fetches repository structure and key files from GitHub."""

    name = "github"
    display_name = "GitHub Repository"
    description = "Reads source files, manifests, and READMEs from GitHub via REST API."
    config_model = GitHubSourceConfig

    def ingest(
        self,
        source_id: str,
        config: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> List[IngestedArtifact]:
        parsed = GitHubSourceConfig.model_validate(config)
        http_client: SafeHttpClient = (context or {}).get("http_client") or SafeHttpClient()
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "archsynth/0.1"}
        if parsed.access_token:
            headers["Authorization"] = f"Bearer {parsed.access_token}"

        base = parsed.api_base_url.rstrip("/")
        is_public_github = base.lower() == PUBLIC_GITHUB_API
        branch = parsed.branch
        try:
            tree_data, branch = self._fetch_tree_with_branch_fallback(
                parsed=parsed,
                base=base,
                branch=branch,
                headers=headers,
                http_client=http_client,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (403, 429) and is_public_github:
                return self._ingest_public_fallback(
                    source_id=source_id,
                    parsed=parsed,
                    http_client=http_client,
                    headers=headers,
                    initial_branch=branch,
                    original_exc=exc,
                )
            raise

        candidate_paths = [
            str(entry.get("path", ""))
            for entry in tree_data.get("tree", [])
            if entry.get("type") == "blob" and _is_architecture_relevant(str(entry.get("path", "")))
        ]
        candidate_paths.sort(key=self._file_priority)
        selected_paths = candidate_paths[: parsed.max_files] if parsed.max_files > 0 else candidate_paths

        # For larger public GitHub repos (>15 files), fetch the entire repo in 1 zip request
        # instead of issuing hundreds of sequential per-file HTTP calls.
        if is_public_github and len(selected_paths) > 15:
            zip_arts = self._try_ingest_zip_archive(
                source_id=source_id,
                parsed=parsed,
                http_client=http_client,
                headers=headers,
                branches=[branch],
            )
            if zip_arts:
                return zip_arts

        artifacts: List[IngestedArtifact] = []
        for file_path in selected_paths:
            content, read_method = self._fetch_file_content(
                parsed=parsed,
                base=base,
                branch=branch,
                file_path=file_path,
                headers=headers,
                http_client=http_client,
                is_public_github=is_public_github,
            )
            if content is None:
                continue
            artifacts.append(
                self._build_artifact(source_id, parsed, branch, file_path, content, read_method=read_method)
            )
        return artifacts

    def _fetch_file_content(
        self,
        *,
        parsed: GitHubSourceConfig,
        base: str,
        branch: str,
        file_path: str,
        headers: Dict[str, str],
        http_client: SafeHttpClient,
        is_public_github: bool,
    ) -> tuple[Optional[str], str]:
        # Prefer raw.githubusercontent.com for unauthenticated public GitHub fetches
        # so we don't exhaust the 60 req/hr REST API rate limit.
        if is_public_github and not parsed.access_token:
            raw_content = self._try_fetch_raw(parsed, branch, file_path, http_client)
            if raw_content is not None:
                return raw_content, "github_raw"

        blob_url = f"{base}/repos/{parsed.owner}/{parsed.repo}/contents/{quote(file_path, safe='/')}"
        try:
            blob = http_client.get_json(blob_url, headers=headers, params={"ref": branch})
            return self._decode_blob(blob), "github_rest_api"
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (403, 429) and is_public_github:
                return self._try_fetch_raw(parsed, branch, file_path, http_client), "github_raw"
            raise

    @staticmethod
    def _try_fetch_raw(
        parsed: GitHubSourceConfig,
        branch: str,
        file_path: str,
        http_client: SafeHttpClient,
    ) -> Optional[str]:
        encoded_path = quote(file_path, safe="/")
        raw_url = f"https://raw.githubusercontent.com/{parsed.owner}/{parsed.repo}/{branch}/{encoded_path}"
        try:
            resp = http_client.request("GET", raw_url, headers={"User-Agent": "archsynth/0.1"})
            return resp.text
        except httpx.HTTPError:
            return None

    @staticmethod
    def _fetch_tree_with_branch_fallback(
        *,
        parsed: GitHubSourceConfig,
        base: str,
        branch: str,
        headers: Dict[str, str],
        http_client: SafeHttpClient,
    ) -> tuple[Dict[str, Any], str]:
        tree_url = f"{base}/repos/{parsed.owner}/{parsed.repo}/git/trees/{branch}"
        try:
            return dict(http_client.get_json(tree_url, headers=headers, params={"recursive": "1"})), branch
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            repo_meta = http_client.get_json(f"{base}/repos/{parsed.owner}/{parsed.repo}", headers=headers)
            default_branch = str(repo_meta.get("default_branch") or "")
            if not default_branch or default_branch == branch:
                raise
            fallback_url = f"{base}/repos/{parsed.owner}/{parsed.repo}/git/trees/{default_branch}"
            return (
                dict(http_client.get_json(fallback_url, headers=headers, params={"recursive": "1"})),
                default_branch,
            )

    def _ingest_public_fallback(
        self,
        *,
        source_id: str,
        parsed: GitHubSourceConfig,
        http_client: SafeHttpClient,
        headers: Dict[str, str],
        initial_branch: str,
        original_exc: httpx.HTTPStatusError,
    ) -> List[IngestedArtifact]:
        """Fallback to codeload zip archive, or raw root files if archive is huge/unavailable."""
        branches_to_try = list(dict.fromkeys([initial_branch, "main", "master"]))
        zip_arts = self._try_ingest_zip_archive(
            source_id=source_id,
            parsed=parsed,
            http_client=http_client,
            headers=headers,
            branches=branches_to_try,
        )
        if zip_arts:
            return zip_arts

        # Last-resort zero-API-quota fallback: probe common root architecture/manifest/doc files
        raw_arts = self._try_ingest_common_raw_files(
            source_id=source_id,
            parsed=parsed,
            http_client=http_client,
            branches=branches_to_try,
        )
        if raw_arts:
            return raw_arts
        raise original_exc

    def _try_ingest_zip_archive(
        self,
        *,
        source_id: str,
        parsed: GitHubSourceConfig,
        http_client: SafeHttpClient,
        headers: Dict[str, str],
        branches: List[str],
    ) -> List[IngestedArtifact]:
        """Download public repository zipball via codeload.github.com without REST API quota."""
        zip_headers = {"User-Agent": "archsynth/0.1"}
        if "Authorization" in headers:
            zip_headers["Authorization"] = headers["Authorization"]

        response: Optional[httpx.Response] = None
        resolved_branch = branches[0]
        for candidate_branch in branches:
            zip_url = (
                f"https://codeload.github.com/{parsed.owner}/{parsed.repo}/zip/refs/heads/{candidate_branch}"
            )
            try:
                response = http_client.request("GET", zip_url, headers=zip_headers)
                resolved_branch = candidate_branch
                break
            except httpx.HTTPError:
                continue

        if response is None or len(response.content) > MAX_ARCHIVE_BYTES:
            return []

        artifacts: List[IngestedArtifact] = []
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            candidates: List[tuple[str, zipfile.ZipInfo]] = []
            for info in archive.infolist():
                if info.is_dir() or info.file_size > MAX_ARCHIVE_FILE_BYTES:
                    continue
                parts = info.filename.split("/", 1)
                rel_path = parts[1] if len(parts) == 2 else parts[0]
                if not rel_path or ".." in rel_path.split("/"):
                    continue
                if _is_architecture_relevant(rel_path):
                    candidates.append((rel_path, info))

            candidates.sort(key=lambda item: self._file_priority(item[0]))
            selected = candidates[: parsed.max_files] if parsed.max_files > 0 else candidates
            for rel_path, info in selected:
                content = archive.read(info).decode("utf-8", errors="ignore")
                artifacts.append(
                    self._build_artifact(
                        source_id,
                        parsed,
                        resolved_branch,
                        rel_path,
                        content,
                        read_method="github_zip_archive",
                    )
                )
        return artifacts

    def _try_ingest_common_raw_files(
        self,
        *,
        source_id: str,
        parsed: GitHubSourceConfig,
        http_client: SafeHttpClient,
        branches: List[str],
    ) -> List[IngestedArtifact]:
        for candidate_branch in branches:
            found: List[IngestedArtifact] = []
            for rel_path in COMMON_ROOT_FILES:
                text = self._try_fetch_raw(parsed, candidate_branch, rel_path, http_client)
                if text is not None:
                    found.append(
                        self._build_artifact(
                            source_id,
                            parsed,
                            candidate_branch,
                            rel_path,
                            text,
                            read_method="github_raw",
                        )
                    )
            if found:
                return found[: parsed.max_files] if parsed.max_files > 0 else found
        return []

    def _build_artifact(
        self,
        source_id: str,
        parsed: GitHubSourceConfig,
        branch: str,
        file_path: str,
        content: str,
        read_method: str = "github_rest_api",
    ) -> IngestedArtifact:
        return IngestedArtifact(
            source_id=source_id,
            plugin_name=self.name,
            artifact_type="document" if file_path.endswith(".md") else "code",
            title=file_path,
            content=content,
            location=f"github://{parsed.owner}/{parsed.repo}/{file_path}",
            metadata={
                "repo": f"{parsed.owner}/{parsed.repo}",
                "branch": branch,
                "read_method": read_method,
            },
        )

    @staticmethod
    def _file_priority(file_path: str) -> tuple[int, int, str]:
        lowered = file_path.lower()
        is_translation = 1 if ("translation" in lowered or "/i18n/" in lowered) else 0
        return (is_translation, file_path.count("/"), file_path)

    @staticmethod
    def _decode_blob(blob: Dict[str, Any]) -> str:
        encoded = blob.get("content", "")
        if blob.get("encoding") == "base64" and isinstance(encoded, str):
            return base64.b64decode(encoded).decode("utf-8", errors="ignore")
        return str(encoded)
