.PHONY: install-backend install-frontend test-backend test-frontend lint sast sca secrets fuzz dast-zap docs docs-check dev-backend dev-frontend

PYTHON ?= backend/.venv/bin/python
PYTEST ?= backend/.venv/bin/pytest
RUFF ?= backend/.venv/bin/ruff
MYPY ?= backend/.venv/bin/mypy
BANDIT ?= backend/.venv/bin/bandit
PIP_AUDIT ?= backend/.venv/bin/pip-audit
DETECT_SECRETS ?= backend/.venv/bin/detect-secrets

PIP_INDEX_URL ?= https://pypi.org/simple
PIP_TRUSTED_HOST ?=
PIP_FLAGS = --index-url $(PIP_INDEX_URL)$(if $(PIP_TRUSTED_HOST), --trusted-host $(PIP_TRUSTED_HOST),)

install-backend:
	python3 -m venv backend/.venv
	backend/.venv/bin/pip install $(PIP_FLAGS) --upgrade pip setuptools wheel
	backend/.venv/bin/pip install $(PIP_FLAGS) -e "backend[dev]"

install-frontend:
	cd frontend && npm install

test-backend:
	cd backend && ../$(PYTEST)

test-frontend:
	cd frontend && npm run test:coverage

lint:
	cd backend && ../$(RUFF) check src tests && ../$(RUFF) format --check src tests && ../$(MYPY) src
	cd frontend && npm run lint && npm run typecheck

sast:
	cd backend && ../$(BANDIT) -c pyproject.toml -r src

sca:
	cd backend && ../$(PIP_AUDIT)
	cd frontend && npm audit --audit-level=high

secrets:
	$(DETECT_SECRETS) scan --exclude-files '(package-lock\.json|\.env\.example|backend/\.venv)'

fuzz:
	cd backend && ../$(PYTEST) -m security

dast-zap:
	docker compose --profile dast up --abort-on-container-exit zap-dast

docs:
	$(PYTHON) scripts/docs_build.py

docs-check:
	$(PYTHON) scripts/docs_build.py --check

dev-backend:
	cd backend && ../backend/.venv/bin/uvicorn archsynth.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev
