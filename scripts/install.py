#!/usr/bin/env python3
"""Cross-platform local installer for ArchSynth (Windows, macOS, Linux).

Usage:
  python scripts/install.py
  python scripts/install.py --pip-index-url https://artifactory.example.com/api/pypi/simple
  python scripts/install.py --skip-frontend
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
FRONTEND_DIR = ROOT_DIR / "frontend"
VENV_DIR = BACKEND_DIR / ".venv"


def _venv_bin(name: str) -> Path:
    if os.name == "nt":
        for suffix in (".exe", ".cmd", ""):
            candidate = VENV_DIR / "Scripts" / f"{name}{suffix}"
            if candidate.exists():
                return candidate
        return VENV_DIR / "Scripts" / f"{name}.exe"
    return VENV_DIR / "bin" / name


def _run(cmd: list[str], cwd: Path = ROOT_DIR) -> None:
    print(f"==> {' '.join(cmd)}")
    subprocess.run(cmd, cwd=str(cwd), check=True)


def _find_npm() -> str:
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm") or shutil.which("npm")
    if not npm:
        raise SystemExit("Error: npm was not found on PATH. Install Node.js 20+ from https://nodejs.org/.")
    return npm


def main() -> int:
    parser = argparse.ArgumentParser(description="Install ArchSynth locally on Windows, macOS, or Linux.")
    parser.add_argument(
        "--pip-index-url",
        default=os.environ.get("PIP_INDEX_URL", "https://pypi.org/simple"),
        help="PyPI index URL (defaults to PIP_INDEX_URL env or public PyPI).",
    )
    parser.add_argument(
        "--pip-trusted-host",
        default=os.environ.get("PIP_TRUSTED_HOST", ""),
        help="Optional trusted host for internal/self-signed PyPI proxies.",
    )
    parser.add_argument("--skip-frontend", action="store_true", help="Skip frontend npm install.")
    parser.add_argument("--skip-migrate", action="store_true", help="Skip database migration.")
    args = parser.parse_args()

    if sys.version_info < (3, 9):
        raise SystemExit(f"Error: Python 3.9+ required, found {sys.version.split()[0]}.")

    # 1. Copy .env.example -> .env if missing
    env_file = ROOT_DIR / ".env"
    env_example = ROOT_DIR / ".env.example"
    if not env_file.exists() and env_example.exists():
        shutil.copyfile(env_example, env_file)
        print(f"Created {env_file.name} from {env_example.name}")

    # 2. Create backend virtual environment
    if not VENV_DIR.exists():
        _run([sys.executable, "-m", "venv", str(VENV_DIR)])

    pip_flags = ["--index-url", args.pip_index_url]
    if args.pip_trusted_host:
        pip_flags.extend(["--trusted-host", args.pip_trusted_host])

    venv_python = str(_venv_bin("python"))
    _run([venv_python, "-m", "pip", "install", *pip_flags, "--upgrade", "pip", "setuptools", "wheel"])
    _run([venv_python, "-m", "pip", "install", *pip_flags, "-e", f"{BACKEND_DIR}[dev]"])

    # 3. Initialize local SQLite database
    if not args.skip_migrate:
        archsynth_bin = str(_venv_bin("archsynth"))
        _run([archsynth_bin, "admin", "migrate"], cwd=ROOT_DIR)

    # 4. Install frontend dependencies
    if not args.skip_frontend:
        npm = _find_npm()
        _run([npm, "install"], cwd=FRONTEND_DIR)

    # 5. Activate version-controlled Git pre-commit hooks if inside a git repo
    if (ROOT_DIR / ".git").exists() and shutil.which("git"):
        _run(["git", "config", "core.hooksPath", ".githooks"], cwd=ROOT_DIR)

    print("\nArchSynth local installation complete!")
    if os.name == "nt":
        print("Next steps (Windows PowerShell):")
        print("  .\\scripts\\dev.ps1")
        print("  # Or separately:")
        print("  backend\\.venv\\Scripts\\uvicorn.exe archsynth.main:app --reload --port 8000")
        print("  cd frontend; npm run dev")
    else:
        print("Next steps (macOS / Linux):")
        print("  make dev-backend   # Terminal 1 (http://127.0.0.1:8000)")
        print("  make dev-frontend  # Terminal 2 (http://localhost:5173)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
