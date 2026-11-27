"""Pluggable decoupled project artifact storage backends (Local, Confluence, SharePoint, S3)."""

from __future__ import annotations

import base64
import html
import importlib
import importlib.util
from pathlib import Path
from typing import Any, Dict, List, Optional, Type
from urllib.parse import quote

from pydantic import BaseModel, Field

from archsynth.domain.ontology import slugify_id
from archsynth.plugins.base import ArtifactStoragePlugin
from archsynth.utils.files import ensure_safe_path, sanitize_filename
from archsynth.utils.http import SafeHttpClient


class LocalArtifactStorageConfig(BaseModel):
    """Stores project architecture artifacts locally, decoupled from any source code repository."""

    root_dir: str = Field(
        default="./data/artifact_store",
        description="Dedicated local directory for project artifacts (separate from source repos).",
    )


class LocalArtifactStoragePlugin(ArtifactStoragePlugin):
    """Default local architecture artifact store organized by project, independent of source code."""

    name = "local_storage"
    display_name = "Local Architecture Store (Default)"
    description = (
        "Stores project blueprints, diagrams, and specs locally under a dedicated project hierarchy "
        "decoupled from source repositories."
    )
    config_model: Type[BaseModel] = LocalArtifactStorageConfig

    def publish(
        self,
        project_id: str,
        project_name: str,
        run_id: str,
        files: Dict[str, str],
        config: Optional[Dict[str, Any]] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        cfg = LocalArtifactStorageConfig.model_validate(config or {})
        ctx = context or {}
        default_root = Path(str(ctx.get("artifact_store_dir") or cfg.root_dir)).resolve()
        base_root = Path(cfg.root_dir).resolve()
        allowed_roots: List[Path] = [default_root, base_root, *list(ctx.get("allowed_local_roots") or [])]

        project_slug = slugify_id("prj", project_name)
        safe_run = sanitize_filename(run_id)
        target_dir = (
            base_root
            / "projects"
            / f"{project_slug}-{sanitize_filename(project_id)}"
            / "artifacts"
            / safe_run
        )
        target_dir.mkdir(parents=True, exist_ok=True)
        resolved_dir = ensure_safe_path(target_dir, allowed_roots)

        written: List[str] = []
        for filename, content in files.items():
            safe_name = sanitize_filename(filename)
            out_path = ensure_safe_path(resolved_dir / safe_name, [resolved_dir])
            out_path.write_text(content, encoding="utf-8")
            written.append(safe_name)

        return {
            "provider": self.name,
            "location": str(resolved_dir),
            "uri": f"file://{resolved_dir}",
            "files": sorted(written),
        }


class ConfluenceArtifactStorageConfig(BaseModel):
    """Publishes project architecture artifacts as Confluence pages."""

    base_url: str = Field(
        ..., min_length=8, description="Confluence site URL (e.g. https://org.atlassian.net/wiki)"
    )
    space_key: str = Field(..., min_length=1, description="Target Confluence space key (e.g. ARCH)")
    parent_page_id: Optional[str] = Field(default=None, description="Optional parent page ID")
    email: Optional[str] = Field(default=None, description="Atlassian account email for Basic auth")
    api_token: str = Field(..., min_length=1, description="Confluence API token or PAT (encrypted at rest)")


class ConfluenceArtifactStoragePlugin(ArtifactStoragePlugin):
    """Publishes architecture blueprints, Mermaid diagrams, and specs to Confluence."""

    name = "confluence"
    display_name = "Confluence Wiki"
    description = "Publishes project architecture artifacts as structured Confluence pages."
    config_model: Type[BaseModel] = ConfluenceArtifactStorageConfig

    def publish(
        self,
        project_id: str,
        project_name: str,
        run_id: str,
        files: Dict[str, str],
        config: Optional[Dict[str, Any]] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        cfg = ConfluenceArtifactStorageConfig.model_validate(config or {})
        http_client: SafeHttpClient = (context or {}).get("http_client") or SafeHttpClient()
        headers: Dict[str, str] = {"Accept": "application/json", "Content-Type": "application/json"}
        if cfg.email:
            basic = base64.b64encode(f"{cfg.email}:{cfg.api_token}".encode()).decode("ascii")
            headers["Authorization"] = f"Basic {basic}"
        else:
            headers["Authorization"] = f"Bearer {cfg.api_token}"

        sections = []
        for fname, content in files.items():
            escaped = html.escape(content)
            sections.append(f"<h2>{html.escape(fname)}</h2><pre>{escaped}</pre>")
        body_html = f"<h1>{html.escape(project_name)} — Architecture ({html.escape(run_id)})</h1>" + "".join(
            sections
        )

        payload: Dict[str, Any] = {
            "type": "page",
            "title": f"{project_name} Architecture ({run_id})",
            "space": {"key": cfg.space_key},
            "body": {"storage": {"value": body_html, "representation": "storage"}},
        }
        if cfg.parent_page_id:
            payload["ancestors"] = [{"id": cfg.parent_page_id}]

        url = f"{cfg.base_url.rstrip('/')}/rest/api/content"
        resp = http_client.post_json(url, json_body=payload, headers=headers)
        page_id = str(resp.get("id", run_id)) if isinstance(resp, dict) else run_id
        return {
            "provider": self.name,
            "location": f"{cfg.base_url.rstrip('/')}/spaces/{cfg.space_key}/pages/{page_id}",
            "uri": f"confluence://{cfg.space_key}/{page_id}",
            "files": sorted(files.keys()),
        }


class SharePointArtifactStorageConfig(BaseModel):
    """Publishes project architecture artifacts to a SharePoint Document Library via Microsoft Graph."""

    site_id: str = Field(..., min_length=1, description="SharePoint Site ID (Microsoft Graph)")
    drive_id: str = Field(..., min_length=1, description="Document Library Drive ID")
    folder_path: str = Field(
        default="ArchSynth/Projects",
        description="Target folder path inside the SharePoint document library",
    )
    graph_base_url: str = Field(
        default="https://graph.microsoft.com/v1.0",
        description="Microsoft Graph API base URL",
    )
    access_token: str = Field(..., min_length=1, description="Microsoft Graph OAuth Bearer token (encrypted)")


class SharePointArtifactStoragePlugin(ArtifactStoragePlugin):
    """Uploads project architecture artifacts to Microsoft SharePoint via Graph API."""

    name = "sharepoint"
    display_name = "SharePoint Document Library"
    description = "Stores project architecture artifacts in Microsoft SharePoint via Graph API."
    config_model: Type[BaseModel] = SharePointArtifactStorageConfig

    def publish(
        self,
        project_id: str,
        project_name: str,
        run_id: str,
        files: Dict[str, str],
        config: Optional[Dict[str, Any]] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        cfg = SharePointArtifactStorageConfig.model_validate(config or {})
        http_client: SafeHttpClient = (context or {}).get("http_client") or SafeHttpClient()
        headers = {
            "Authorization": f"Bearer {cfg.access_token}",
            "Content-Type": "text/plain; charset=utf-8",
        }
        project_slug = slugify_id("prj", project_name)
        folder = f"{cfg.folder_path.strip('/')}/{project_slug}/{sanitize_filename(run_id)}"
        base = cfg.graph_base_url.rstrip("/")

        uploaded: List[str] = []
        for fname, content in files.items():
            safe_name = sanitize_filename(fname)
            item_path = quote(f"{folder}/{safe_name}", safe="/")
            put_url = f"{base}/sites/{cfg.site_id}/drives/{cfg.drive_id}/root:/{item_path}:/content"
            http_client.request("PUT", put_url, headers=headers, content=content.encode("utf-8"))
            uploaded.append(safe_name)

        return {
            "provider": self.name,
            "location": f"{cfg.site_id}/{cfg.drive_id}/{folder}",
            "uri": f"sharepoint://{cfg.site_id}/{folder}",
            "files": sorted(uploaded),
        }


class S3ArtifactStorageConfig(BaseModel):
    """Publishes project architecture artifacts to Amazon S3 or S3-compatible object storage."""

    bucket: str = Field(..., min_length=1, description="Target S3 bucket name")
    prefix: str = Field(default="archsynth/projects", description="Key prefix inside the S3 bucket")
    region: str = Field(default="us-east-1", description="AWS region")
    endpoint_url: Optional[str] = Field(
        default=None,
        description="Optional custom S3-compatible endpoint (e.g. MinIO or corporate object store)",
    )
    access_key_id: Optional[str] = Field(default=None, description="AWS Access Key ID (encrypted)")
    secret_access_key: Optional[str] = Field(default=None, description="AWS Secret Access Key (encrypted)")


class S3ArtifactStoragePlugin(ArtifactStoragePlugin):
    """Stores project architecture artifacts in Amazon S3 or S3-compatible object storage."""

    name = "s3"
    display_name = "Amazon S3 / Object Storage"
    description = "Stores project architecture artifacts in S3 or S3-compatible buckets."
    config_model: Type[BaseModel] = S3ArtifactStorageConfig

    def publish(
        self,
        project_id: str,
        project_name: str,
        run_id: str,
        files: Dict[str, str],
        config: Optional[Dict[str, Any]] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        cfg = S3ArtifactStorageConfig.model_validate(config or {})
        project_slug = slugify_id("prj", project_name)
        key_prefix = f"{cfg.prefix.strip('/')}/{project_slug}/{sanitize_filename(run_id)}"
        uploaded: List[str] = []

        if importlib.util.find_spec("boto3") is not None and (context or {}).get("http_client") is None:
            boto3: Any = importlib.import_module("boto3")

            s3_client = boto3.client(
                "s3",
                region_name=cfg.region,
                endpoint_url=cfg.endpoint_url or None,
                aws_access_key_id=cfg.access_key_id or None,
                aws_secret_access_key=cfg.secret_access_key or None,
            )
            for fname, content in files.items():
                safe_name = sanitize_filename(fname)
                s3_client.put_object(
                    Bucket=cfg.bucket,
                    Key=f"{key_prefix}/{safe_name}",
                    Body=content.encode("utf-8"),
                    ContentType="text/plain; charset=utf-8",
                )
                uploaded.append(safe_name)
        else:
            http_client: SafeHttpClient = (context or {}).get("http_client") or SafeHttpClient()
            base_url = (
                cfg.endpoint_url.rstrip("/")
                if cfg.endpoint_url
                else f"https://{cfg.bucket}.s3.{cfg.region}.amazonaws.com"
            )
            for fname, content in files.items():
                safe_name = sanitize_filename(fname)
                obj_url = (
                    f"{base_url}/{cfg.bucket}/{key_prefix}/{safe_name}"
                    if cfg.endpoint_url
                    else f"{base_url}/{key_prefix}/{safe_name}"
                )
                http_client.request(
                    "PUT",
                    obj_url,
                    headers={"Content-Type": "text/plain; charset=utf-8"},
                    content=content.encode("utf-8"),
                )
                uploaded.append(safe_name)

        return {
            "provider": self.name,
            "location": f"s3://{cfg.bucket}/{key_prefix}",
            "uri": f"s3://{cfg.bucket}/{key_prefix}",
            "files": sorted(uploaded),
        }
