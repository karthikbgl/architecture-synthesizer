#!/usr/bin/env python3
"""Standalone CLI wrapper to extract stripped AST interface stubs for a repository."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_SRC = ROOT / "backend" / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

from archsynth.utils.extract_interfaces import extract_repo_interfaces  # noqa: E402


def main() -> None:
    target_dir = sys.argv[1] if len(sys.argv) > 1 else "."
    print(extract_repo_interfaces(target_dir))


if __name__ == "__main__":
    main()
