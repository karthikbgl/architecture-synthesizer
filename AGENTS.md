# Repository Engineering & Pre-Commit Gatekeeper Rules

Every agent working in this repository **must** uphold full local parity with
`.github/workflows/ci.yml` before completing any code change or commit.

## Mandatory Pre-Commit Gate
Before finishing any code edit (or before any `git commit` / `git push`), run
the pre-commit gatekeeper (or activate the `precommit-ci-gatekeeper` skill):

```bash
./scripts/precommit_gate.sh
```

Use `./scripts/precommit_gate.sh --all` whenever `backend/pyproject.toml`,
`frontend/package.json`, `frontend/package-lock.json`, or `.github/workflows/ci.yml`
changes so `pip-audit` and `npm audit --audit-level=high` are also verified.

## Permanent CI Guardrails (Do Not Regress)
1. **Python 3.9 (local) + Python 3.12 (CI) Compatibility**:
   - Do **not** hardcode `python_version` in `backend/pyproject.toml` `[tool.mypy]`.
   - Always verify both `mypy src` and `mypy --python-version 3.12 src`.
   - Keep CLI tests compatible with Click 8.1 and Click 8.2+ (guard `mix_stderr`
     via `inspect.signature`).
   - Keep OpenAPI fuzzing tests compatible with Schemathesis 3.x and 4.x
     (`openapi.from_asgi`, `op.Case()`, `case.call()`).
2. **Fix SAST Issues at the Source**:
   - Do not silence Bandit/Ruff findings with `# nosec` / `# noqa` when a typed
     enum, schema reuse, or cleaner source structure resolves the finding.
3. **Maintain Coverage Thresholds**:
   - Backend: `>=90%` branch coverage (`pytest`).
   - Frontend: `>=90%` lines/functions/statements, `>=80%` branches (`npm run test:coverage`),
     with `testTimeout: 15000` in `frontend/vite.config.ts`.
4. **Docs-as-Code**:
   - Never hand-edit generated blocks in `README.md`, `readme.html`, or
     `docs/archify-system-architecture.svg`; run `scripts/docs_build.py` and
     verify `scripts/docs_build.py --check` passes.
