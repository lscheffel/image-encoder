# ==============================================================================
# SOTA-Enterprise Multiplatform Makefile Template (SynPraxis SPX Standard)
# Compatible with Linux, macOS and Native Windows
# ==============================================================================

ifeq ($(OS),Windows_NT)
    VENV_BIN = .venv/Scripts
else
    VENV_BIN = .venv/bin
endif

PYTHON ?= $(shell if [ -f $(VENV_BIN)/python ]; then echo $(VENV_BIN)/python; else which python3 2>/dev/null || echo python3; fi)
PYTEST ?= $(shell if [ -f $(VENV_BIN)/pytest ]; then echo $(VENV_BIN)/pytest; else which pytest 2>/dev/null || echo pytest; fi)
RUFF   ?= $(shell if [ -f $(VENV_BIN)/ruff ]; then echo $(VENV_BIN)/ruff; else which ruff 2>/dev/null || echo ruff; fi)
NPM    ?= $(shell which npm 2>/dev/null || echo npm)

BACKEND_PORT  ?= 8765
FRONTEND_PORT ?= 5173
CATALOG       ?=
ROOT          ?=

.PHONY: help bootstrap dev dev-backend dev-frontend test lint format setup-hooks spx-sync clean

help:
	@echo "Comandos disponíveis no workspace:"
	@echo "  make bootstrap    - Valida o ambiente e dependências locais"
	@echo "  make dev          - Inicia backend loopback e frontend Vite juntos (requer CATALOG e ROOT)"
	@echo "  make dev-backend  - Inicia apenas o backend loopback (127.0.0.1:$(BACKEND_PORT))"
	@echo "  make dev-frontend - Inicia apenas o frontend Vite (127.0.0.1:$(FRONTEND_PORT), proxy /api)"
	@echo "  make test         - Executa suíte automatizada via pytest"
	@echo "  make lint         - Executa verificação estática via ruff"
	@echo "  make format       - Formata o código com ruff format"
	@echo "  make setup-hooks  - Ativa o Quality Gate pré-commit localmente"
	@echo "  make spx-sync     - Sincroniza e reindexa o repositório com SynPraxis RAG"
	@echo "  make clean        - Remove caches, builds e artefatos transitórios"
	@echo ""
	@echo "Variáveis de desenvolvimento:"
	@echo "  CATALOG=<path>        (obrigatório para dev / dev-backend)"
	@echo "  ROOT=<path>           (obrigatório para dev / dev-backend)"
	@echo "  BACKEND_PORT=8765     (porta loopback do backend)"
	@echo "  FRONTEND_PORT=5173    (porta loopback do Vite dev server)"
	@echo "Pré-requisitos: .venv com extra [web] + Node.js/npm + frontend/node_modules"

bootstrap:
	@echo "[+] Verificando ambiente virtual..."
	@if [ -d ".venv" ]; then echo "  [✓] .venv ativo em $(VENV_BIN)"; else echo "  [!] .venv ausente. Execute 'spx workspace init'."; fi

dev:
	@test -n "$(CATALOG)" || (echo "[!] CATALOG é obrigatório. Ex.: make dev CATALOG=/caminho/catalog.sqlite ROOT=/caminho/fotos" && exit 2)
	@test -n "$(ROOT)" || (echo "[!] ROOT é obrigatório. Ex.: make dev CATALOG=/caminho/catalog.sqlite ROOT=/caminho/fotos" && exit 2)
	@command -v "$(NPM)" >/dev/null 2>&1 || (echo "[!] npm não encontrado. Instale Node.js ou informe NPM=/caminho/npm" && exit 2)
	@test -d frontend/node_modules || (echo "[!] frontend/node_modules ausente. Execute: cd frontend && npm install" && exit 2)
	@"$(PYTHON)" scripts/dev_stack.py \
		--python "$(PYTHON)" \
		--npm "$(NPM)" \
		--catalog "$(CATALOG)" \
		--root "$(ROOT)" \
		--backend-port "$(BACKEND_PORT)" \
		--frontend-port "$(FRONTEND_PORT)" \
		--frontend-dir frontend

dev-backend:
	@test -n "$(CATALOG)" || (echo "[!] CATALOG é obrigatório. Ex.: make dev-backend CATALOG=/caminho/catalog.sqlite ROOT=/caminho/fotos" && exit 2)
	@test -n "$(ROOT)" || (echo "[!] ROOT é obrigatório. Ex.: make dev-backend CATALOG=/caminho/catalog.sqlite ROOT=/caminho/fotos" && exit 2)
	@"$(PYTHON)" -m image_encoder.cli.main serve \
		--catalog "$(CATALOG)" \
		--root "$(ROOT)" \
		--host 127.0.0.1 \
		--port "$(BACKEND_PORT)" \
		--dev-origin "http://127.0.0.1:$(FRONTEND_PORT)" \
		--dev-origin "http://localhost:$(FRONTEND_PORT)"

dev-frontend:
	@command -v "$(NPM)" >/dev/null 2>&1 || (echo "[!] npm não encontrado. Instale Node.js ou informe NPM=/caminho/npm" && exit 2)
	@test -d frontend/node_modules || (echo "[!] frontend/node_modules ausente. Execute: cd frontend && npm install" && exit 2)
	@cd frontend && BACKEND_PORT="$(BACKEND_PORT)" FRONTEND_PORT="$(FRONTEND_PORT)" "$(NPM)" run dev

test:
	$(PYTEST) tests/

test-e2e:
	$(PYTEST) tests/ -m e2e

test-all:
	$(PYTEST) tests/ -o addopts=""


lint:
	$(RUFF) check src/ tests/

format:
	$(RUFF) format src/ tests/

setup-hooks:
	@mkdir -p .git/hooks
	@cp scripts/quality_gate.sh .git/hooks/pre-commit
	@chmod +x .git/hooks/pre-commit
	@echo "[+] Pre-commit Quality Gate configurado com sucesso em .git/hooks/pre-commit."

spx-sync:
	spx sync

clean:
	rm -rf .venv __pycache__ .pytest_cache .ruff_cache dist build *.egg-info
	@echo "[+] Workspace limpo de caches e builds."
