---
name: precommit-ci-gatekeeper
description: >-
  Pre-commit CI Gatekeeper agent for Architecture Synthesizer. Run before any
  commit, push, or task completion to verify 100% parity with GitHub Actions
  (Ruff, Mypy on local + Python 3.12, Bandit SAST, Pytest >=90% coverage,
  pip-audit, ESLint, TypeScript, Vitest coverage, Vite build, npm audit, and
  Docs-as-Code drift check) and fix root causes directly in source code.
---

# Pre-Commit CI Gatekeeper

Use this skill whenever preparing changes for commit/push or when asked to run
pre-commit verification.

## Procedure

1. **Run the unified gatekeeper script**:
   ```bash
   ./scripts/precommit_gate.sh --all
   ```
   (If network access is restricted in the sandbox, run `./scripts/precommit_gate.sh`
   first for all offline checks, then run `npm audit --audit-level=high` and
   `pip-audit` separately with network access.)

2. **Fix root causes in source code — never tactical suppressions**:
   - **Bandit / Ruff SAST**: Prefer typed enums/models (e.g., `AuthScheme.BEARER`,
     reusing `TokenResponse`) and proper APIs over adding `# nosec` or `# noqa`.
   - **Mypy Python 3.12 parity**: Never hardcode `python_version = "3.9"` in
     `backend/pyproject.toml` `[tool.mypy]`. Always verify BOTH `mypy src` and
     `mypy --python-version 3.12 src`.
   - **Dependency & SCA CVEs (`pip-audit` / `npm audit`)**: Check upper bounds in
     `backend/pyproject.toml` and `frontend/package.json` that pin transitive
     dependencies to vulnerable versions; upgrade cleanly and verify runtime
     API compatibility (e.g. Click 8.2+ `CliRunner()`, Schemathesis 4.x
     `openapi.from_asgi` / `op.Case()` / `case.call()`).
   - **Coverage thresholds (`>=90%` backend, `>=90/80/90/90%` frontend)**:
     Add meaningful unit tests covering uncovered error/edge branches rather than
     lowering thresholds.
   - **Docs-as-Code drift**: If `scripts/docs_build.py --check` fails, run
     `backend/.venv/bin/python scripts/docs_build.py` to recompile `README.md`,
     `readme.html`, and `docs/archify-system-architecture.svg` from
     `.archify/snapshots/`.

3. **Verify Git hook installation**:
   Confirm `git config --get core.hooksPath` returns `.githooks` so every
   subsequent `git commit` runs `.githooks/pre-commit` automatically.

4. **Re-run until exit code 0**:
   Never report success until every gate exits `0`.
