"""Declarative Skill Pack domain models and deterministic (zero-LLM-token) trigger evaluation."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Set

from pydantic import BaseModel, Field

SkillPhase = Literal["map", "reduce", "both"]
GroundingMode = Literal["service_attributes", "entities", "terms"]


class SkillTriggers(BaseModel):
    """Deterministic triggers evaluated against boundary_extractor / extract_interfaces output."""

    any_imports: List[str] = Field(default_factory=list)
    any_paths: List[str] = Field(default_factory=list)
    any_files: List[str] = Field(default_factory=list)
    any_regex: List[str] = Field(default_factory=list)
    any_technologies: List[str] = Field(default_factory=list)

    def is_empty(self) -> bool:
        return not (
            self.any_imports or self.any_paths or self.any_files or self.any_regex or self.any_technologies
        )


class SkillGrounding(BaseModel):
    """Declarative rule mapping one detection output key into typed ontology metadata."""

    key: str
    mode: GroundingMode = "service_attributes"
    kind: str = "component"
    name_field: str = "name"
    label_field: str = ""
    label_prefix: str = ""
    evidence_field: str = "evidence_file"
    participants_field: str = ""


class SkillSpec(BaseModel):
    """Parsed skill pack (YAML frontmatter + Markdown instructions)."""

    id: str
    name: str
    phase: SkillPhase = "map"
    priority: int = 0
    category: str = "general"
    description: str = ""
    triggers: SkillTriggers = Field(default_factory=SkillTriggers)
    output_schema: Dict[str, Any] = Field(default_factory=dict)
    grounding: List[SkillGrounding] = Field(default_factory=list)
    instructions: str = ""
    source: str = "builtin"


@dataclass
class SkillContext:
    """Deterministic facts about a service cluster (map) or the whole repository (reduce)."""

    paths: List[str] = field(default_factory=list)
    imports: Set[str] = field(default_factory=set)
    technologies: Set[str] = field(default_factory=set)
    text: str = ""


@dataclass
class SkillMatch:
    """Outcome of evaluating a skill's triggers against a SkillContext."""

    skill_id: str
    matched: bool
    evidence: List[str] = field(default_factory=list)
    evidence_files: List[str] = field(default_factory=list)


def glob_match(pattern: str, path: str) -> bool:
    """Match a path against a `**`/`*`/`?` glob pattern (case-insensitive, POSIX separators)."""
    out: List[str] = []
    idx = 0
    while idx < len(pattern):
        if pattern.startswith("**/", idx):
            out.append("(?:.*/)?")
            idx += 3
        elif pattern.startswith("**", idx):
            out.append(".*")
            idx += 2
        elif pattern[idx] == "*":
            out.append("[^/]*")
            idx += 1
        elif pattern[idx] == "?":
            out.append("[^/]")
            idx += 1
        else:
            out.append(re.escape(pattern[idx]))
            idx += 1
    return re.fullmatch("".join(out), path, flags=re.IGNORECASE) is not None


def _import_matches(imported: str, trigger: str) -> bool:
    imp = imported.lower()
    trig = trigger.lower()
    return imp == trig or imp.startswith(f"{trig}.") or trig.startswith(f"{imp}.")


def _match_imports(triggers: SkillTriggers, ctx: SkillContext) -> List[str]:
    hits: List[str] = []
    for trig in triggers.any_imports:
        if any(_import_matches(imp, trig) for imp in ctx.imports):
            hits.append(f"import:{trig}")
    return hits


def _match_paths(triggers: SkillTriggers, ctx: SkillContext) -> List[str]:
    hits: List[str] = []
    for pattern in triggers.any_paths:
        matched = [p for p in ctx.paths if glob_match(pattern, p)]
        if matched:
            hits.append(f"path:{pattern}")
            hits.extend(f"file:{p}" for p in matched[:5])
    return hits


def _match_files(triggers: SkillTriggers, ctx: SkillContext) -> List[str]:
    wanted = {name.lower() for name in triggers.any_files}
    hits: List[str] = []
    for path in ctx.paths:
        if posixpath.basename(path).lower() in wanted:
            hits.append(f"file:{path}")
    return hits[:5]


def _match_regex(triggers: SkillTriggers, ctx: SkillContext) -> List[str]:
    hits: List[str] = []
    for raw in triggers.any_regex:
        try:
            compiled = re.compile(raw, flags=re.IGNORECASE | re.MULTILINE)
        except re.error:
            continue
        if compiled.search(ctx.text):
            hits.append(f"regex:{raw}")
    return hits


def _match_technologies(triggers: SkillTriggers, ctx: SkillContext) -> List[str]:
    lowered = {t.lower() for t in ctx.technologies}
    hits: List[str] = []
    for tech in triggers.any_technologies:
        needle = tech.lower()
        if any(needle in have for have in lowered):
            hits.append(f"tech:{tech}")
    return hits


def evaluate_triggers(skill_id: str, triggers: SkillTriggers, ctx: SkillContext) -> SkillMatch:
    """Stage 0: evaluate deterministic triggers. Empty triggers mean an always-on cross-cutting skill."""
    if triggers.is_empty():
        return SkillMatch(skill_id=skill_id, matched=True, evidence=["always-on"])
    evidence: List[str] = []
    evidence.extend(_match_imports(triggers, ctx))
    evidence.extend(_match_paths(triggers, ctx))
    evidence.extend(_match_files(triggers, ctx))
    evidence.extend(_match_regex(triggers, ctx))
    evidence.extend(_match_technologies(triggers, ctx))
    files = sorted({e[5:] for e in evidence if e.startswith("file:")})
    return SkillMatch(skill_id=skill_id, matched=bool(evidence), evidence=evidence, evidence_files=files)
