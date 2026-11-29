#!/usr/bin/env bash
# ArchSynth Pre-Commit CI Gatekeeper
# Mirrors .github/workflows/ci.yml locally so regressions are caught BEFORE git commit / push.
#
# Usage:
#   ./scripts/precommit_gate.sh            # Run all gates (offline-safe; skips network audits unless --audit)
#   ./scripts/precommit_gate.sh --staged   # Run gates relevant to staged git changes (used by .githooks/pre-commit)
#   ./scripts/precommit_gate.sh --all      # Force backend + frontend + docs + network SCA audits (pip-audit, npm audit)

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

MODE="default"
RUN_AUDIT=0

for arg in "$@"; do
  case "$arg" in
    --staged) MODE="staged" ;;
    --all) MODE="all"; RUN_AUDIT=1 ;;
    --audit) RUN_AUDIT=1 ;;
    *)
      echo "Unknown option: $arg" >&2
      echo "Usage: $0 [--staged] [--all] [--audit]" >&2
      exit 2
      ;;
  esac
done

RUN_BACKEND=1
RUN_FRONTEND=1
RUN_DOCS=1

if [[ "$MODE" == "staged" ]]; then
  STAGED_FILES="$(git diff --cached --name-only --diff-filter=ACMR || true)"
  if [[ -z "$STAGED_FILES" ]]; then
    echo "[gatekeeper] No staged files detected; skipping."
    exit 0
  fi
  RUN_BACKEND=0
  RUN_FRONTEND=0
  if echo "$STAGED_FILES" | grep -qE '^(backend/|\.github/workflows/ci\.yml)'; then
    RUN_BACKEND=1
  fi
  if echo "$STAGED_FILES" | grep -qE '^(frontend/|\.github/workflows/ci\.yml)'; then
    RUN_FRONTEND=1
  fi
  if echo "$STAGED_FILES" | grep -qE '(package\.json|package-lock\.json|pyproject\.toml)'; then
    RUN_AUDIT=1
  fi
fi

if [[ -d "$ROOT_DIR/backend/.venv/Scripts" ]]; then
  VENV_BIN="$ROOT_DIR/backend/.venv/Scripts"
else
  VENV_BIN="$ROOT_DIR/backend/.venv/bin"
fi
PYTHON_BIN="$VENV_BIN/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || command -v python)"
fi

CURRENT_STEP="initialization"
trap 'printf "\n\033[1;31m✖ [gatekeeper] Failed during: %s (commit blocked)\033[0m\n" "$CURRENT_STEP" >&2' ERR

step() {
  CURRENT_STEP="$1"
  printf '\n\033[1;34m==> [gatekeeper] %s\033[0m\n' "$1"
}

if [[ "$RUN_BACKEND" -eq 1 ]]; then
  step "Backend: Ruff lint & format check"
  (cd "$ROOT_DIR/backend" && "$VENV_BIN/ruff" check src tests && "$VENV_BIN/ruff" format --check src tests)

  step "Backend: Strict Mypy (active Python + Python 3.12 CI parity)"
  (cd "$ROOT_DIR/backend" && "$VENV_BIN/mypy" src && "$VENV_BIN/mypy" --python-version 3.12 src)

  step "Backend: Bandit SAST"
  (cd "$ROOT_DIR/backend" && "$VENV_BIN/bandit" -c pyproject.toml -r src)

  step "Backend: Pytest unit, integration, security & >=90% branch coverage"
  (cd "$ROOT_DIR/backend" && "$VENV_BIN/pytest" -q)

  if [[ "$RUN_AUDIT" -eq 1 && -x "$VENV_BIN/pip-audit" ]]; then
    step "Backend: pip-audit SCA vulnerability check"
    if "$PYTHON_BIN" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
      (cd "$ROOT_DIR/backend" && "$VENV_BIN/pip-audit")
    else
      if ! (cd "$ROOT_DIR/backend" && "$VENV_BIN/pip-audit"); then
        printf '\033[1;33m⚠ [gatekeeper] Local venv uses EOL Python 3.9; patched wheels require Python 3.10+ (enforced strictly on Python 3.12 in CI). Continuing.\033[0m\n'
      fi
    fi
  fi
fi

if [[ "$RUN_FRONTEND" -eq 1 ]]; then
  step "Frontend: ESLint (--max-warnings=0) & TypeScript strict typecheck"
  (cd "$ROOT_DIR/frontend" && npm run lint && npm run typecheck)

  step "Frontend: Vitest unit & coverage thresholds (>=90/80/90/90%)"
  (cd "$ROOT_DIR/frontend" && npm run test:coverage)

  step "Frontend: Production Vite build"
  (cd "$ROOT_DIR/frontend" && npm run build)

  if [[ "$RUN_AUDIT" -eq 1 ]]; then
    step "Frontend: npm audit (--audit-level=high)"
    (cd "$ROOT_DIR/frontend" && npm audit --audit-level=high)
  fi
fi

if [[ "$RUN_DOCS" -eq 1 && -f "$ROOT_DIR/scripts/docs_build.py" ]]; then
  step "Docs-as-Code: Drift verification (scripts/docs_build.py --check)"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/docs_build.py" --check
fi

printf '\n\033[1;32m✔ [gatekeeper] All pre-commit CI gates passed!\033[0m\n'
