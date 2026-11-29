.PHONY: install install-backend install-frontend test-backend test-frontend lint sast sca secrets fuzz dast-zap docs docs-check dev-backend dev-frontend

ifeq ($(OS),Windows_NT)
  SYS_PYTHON ?= python
  VENV_BIN := backend/.venv/Scripts
else
  SYS_PYTHON ?= python3
  VENV_BIN := backend/.venv/bin
endif

PYTHON ?= $(VENV_BIN)/python
PIP ?= $(VENV_BIN)/pip
UVICORN ?= $(VENV_BIN)/uvicorn
PYTEST ?= $(VENV_BIN)/pytest
RUFF ?= $(VENV_BIN)/ruff
MYPY ?= $(VENV_BIN)/mypy
BANDIT ?= $(VENV_BIN)/bandit
PIP_AUDIT ?= $(VENV_BIN)/pip-audit
DETECT_SECRETS ?= $(VENV_BIN)/detect-secrets

PIP_INDEX_URL ?= https://pypi.org/simple
PIP_TRUSTED_HOST ?=
PIP_FLAGS = --index-url $(PIP_INDEX_URL)$(if $(PIP_TRUSTED_HOST), --trusted-host $(PIP_TRUSTED_HOST),)

install: install-backend install-frontend

install-backend:
	$(SYS_PYTHON) -m venv backend/.venv
	$(PIP) install $(PIP_FLAGS) --upgrade pip setuptools wheel
	$(PIP) install $(PIP_FLAGS) -e "backend[dev]"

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
	cd backend && ../$(UVICORN) archsynth.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev
