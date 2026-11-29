"""Skill pack loader: YAML-frontmatter + Markdown skills from built-in and custom directories."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import yaml

from archsynth.domain.errors import ValidationError
from archsynth.domain.skills import SkillSpec
from archsynth.plugins.base import SkillPlugin

BUILTIN_SKILLS_DIR = Path(__file__).resolve().parent
FRONTMATTER_DELIM = "---"


def parse_skill_markdown(text: str, source: str = "builtin") -> SkillSpec:
    """Parse a `---` YAML frontmatter + Markdown instruction body into a validated SkillSpec."""
    stripped = text.lstrip()
    if not stripped.startswith(FRONTMATTER_DELIM):
        raise ValidationError("Skill pack must start with YAML frontmatter delimited by '---'.")
    parts = stripped.split(FRONTMATTER_DELIM, 2)
    if len(parts) < 3:
        raise ValidationError("Skill pack frontmatter is not terminated by a closing '---'.")
    try:
        meta = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError as exc:
        raise ValidationError(f"Invalid skill frontmatter YAML: {exc}") from exc
    if not isinstance(meta, dict) or not meta.get("id"):
        raise ValidationError("Skill frontmatter must be a mapping containing an 'id'.")
    meta.setdefault("name", str(meta["id"]))
    try:
        return SkillSpec.model_validate({**meta, "instructions": parts[2].strip(), "source": source})
    except Exception as exc:
        raise ValidationError(f"Invalid skill pack {meta.get('id')!r}: {exc}") from exc


def load_skill_dir(directory: Path, source: str) -> List[SkillPlugin]:
    """Load every `*.md` skill pack from a directory (sorted, deterministic)."""
    if not directory.is_dir():
        return []
    plugins: List[SkillPlugin] = []
    for md_path in sorted(directory.glob("*.md")):
        spec = parse_skill_markdown(md_path.read_text(encoding="utf-8"), source=source)
        plugins.append(SkillPlugin(spec))
    return plugins


@lru_cache(maxsize=1)
def _builtin_skill_tuple() -> Tuple[SkillPlugin, ...]:
    return tuple(load_skill_dir(BUILTIN_SKILLS_DIR, source="builtin"))


def load_builtin_skills() -> List[SkillPlugin]:
    """Return the built-in skill packs shipped with ArchSynth."""
    return list(_builtin_skill_tuple())


def discover_skill_plugins(custom_dirs: Optional[Sequence[Path]] = None) -> List[SkillPlugin]:
    """Merge built-in and custom (`.archsynth/skills/*.md`) packs; custom ids override built-ins."""
    merged: Dict[str, SkillPlugin] = {p.name: p for p in load_builtin_skills()}
    for directory in custom_dirs or []:
        for plugin in load_skill_dir(Path(directory).expanduser(), source="custom"):
            merged[plugin.name] = plugin
    return sorted(merged.values(), key=lambda p: (-p.spec.priority, p.name))
