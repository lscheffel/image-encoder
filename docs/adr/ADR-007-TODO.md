---
adr_ref: ADR-007
title: "TODO — Application Services e CLI Operacional"
depends_on: [ADR-002, ADR-003, ADR-005]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008]
---

# ADR-007-TODO: Checklist de Implementação

> **Status:** `ACCEPTED` — **Fase 4A concluída e validada** em WSL2 e Windows NTFS (Python `3.12` e `3.14`). Nenhum ER gerado automaticamente.

- [x] **T1 — Contratos da camada `application` (`DEC-001`, `DEC-003`, `DEC-005`):**
  - [x] Criar `src/image_encoder/application/contracts.py` (`ExitCode`, `CommandResult`, `CommandError`, `ProgressCallback`).
- [x] **T2 — Serviços de Aplicação (`DEC-001`, `DEC-004`, `DEC-007`):**
  - [x] `doctor.py` (diagnóstico de runtime, binários externos, pHash opcional e catálogo opcional).
  - [x] `catalog.py` (`scan`, `status`, `reconcile` com `--dry-run`).
  - [x] `ingest.py` (`run`, `resume` para `IN → WORK → OUT` com `--dry-run`).
  - [x] `dedup.py` (`exact`, `cross-format`, `perceptual` com limiares explícitos e `--dry-run`).
  - [x] `archive.py` (`plan`, `create`, `verify` sem SQLite, `reconcile` com `--dry-run`).
  - [x] `ledger.py` (`verify`, `export`, `rebuild` com `--dry-run`).
- [x] **T3 — Camada CLI `argparse` zero-dep (`DEC-002`, `DEC-006`):**
  - [x] Criar `src/image_encoder/cli/render.py` (`stdout` JSON/text, `stderr` progresso/erros).
  - [x] Criar `src/image_encoder/cli/main.py` expondo toda a árvore de comandos.
  - [x] Registrar `[project.scripts] image-encoder = "image_encoder.cli.main:main"` em `pyproject.toml`.
- [x] **T4 — Guardrail de fronteira arquitetural (`DEC-001`, `DEC-009`):**
  - [x] Teste AST garantindo que `src/image_encoder/cli/` não importa `sqlite3` nem `LedgerRepository`.
- [x] **T5 — Testes end-to-end da CLI (POSIX + Windows NTFS):**
  - [x] `doctor` em JSON e text.
  - [x] Fluxo completo: `ingest run` → `catalog status` → `dedup exact/cross-format/perceptual` → `archive plan/create/verify (sem SQLite)` → `ledger export/verify/rebuild`.
  - [x] Cobertura de `--dry-run` (zero side-effects), códigos de saída (`0`, `1`, `2`, `3`, `4`) e `stderr` isolado do `stdout` JSON.
  - [x] Verificação em **Python 3.12 e 3.14** (WSL2 e Windows NTFS), `ruff` e `mypy --strict`.
