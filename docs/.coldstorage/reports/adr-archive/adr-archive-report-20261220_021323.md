# ADR Archive Janitor Report (20261220_021323)

## 1. Ações Requeridas (Anomalias Detectadas)

- UNRESOLVED_DEPENDENCY: ADR-007 depende de ADR-002 que ainda não possui ER consolidado.
- UNRESOLVED_DEPENDENCY: ADR-007 depende de ADR-003 que ainda não possui ER consolidado.
- UNRESOLVED_DEPENDENCY: ADR-007 depende de ADR-005 que ainda não possui ER consolidado.

## 2. Débitos Técnicos Registrados (tech-debt-registry.json)

Nenhum registro estruturado em `docs/governance/tech-debt-registry.json`.


## 3. Débitos Técnicos Consolidados dos TODOs

> Tarefas pendentes extraídas dos TODOs (desduplicadas por similaridade, excluindo rascunhos e congeladas).

- **ADR-007**: **T1 — Contratos da camada `application` (`DEC-001`, `DEC-003`, `DEC-005`):**
- **ADR-007**: Criar `src/image_encoder/application/contracts.py` (`ExitCode`, `CommandResult`, `CommandError`, `ProgressCallback`).
- **ADR-007**: **T2 — Serviços de Aplicação (`DEC-001`, `DEC-004`, `DEC-007`):**
- **ADR-007**: `doctor.py` (diagnóstico de runtime, binários externos, pHash opcional e catálogo opcional).
- **ADR-007**: `catalog.py` (`scan`, `status`, `reconcile` com `--dry-run`).
- **ADR-007**: `ingest.py` (`run`, `resume` para `IN → WORK → OUT` com `--dry-run`).
- **ADR-007**: `dedup.py` (`exact`, `cross-format`, `perceptual` com limiares explícitos e `--dry-run`).
- **ADR-007**: `archive.py` (`plan`, `create`, `verify` sem SQLite, `reconcile` com `--dry-run`).
- **ADR-007**: `ledger.py` (`verify`, `export`, `rebuild` com `--dry-run`).
- **ADR-007**: **T3 — Camada CLI `argparse` zero-dep (`DEC-002`, `DEC-006`):**
- **ADR-007**: Criar `src/image_encoder/cli/render.py` (`stdout` JSON/text, `stderr` progresso/erros).
- **ADR-007**: Criar `src/image_encoder/cli/main.py` expondo toda a árvore de comandos.
- **ADR-007**: Registrar `[project.scripts] image-encoder = "image_encoder.cli.main:main"` em `pyproject.toml`.
- **ADR-007**: **T4 — Guardrail de fronteira arquitetural (`DEC-001`, `DEC-009`):**
- **ADR-007**: Teste AST garantindo que `src/image_encoder/cli/` não importa `sqlite3` nem `LedgerRepository`.
- **ADR-007**: **T5 — Testes end-to-end da CLI (POSIX + Windows NTFS):**
- **ADR-007**: `doctor` em JSON e text.
- **ADR-007**: Fluxo completo: `ingest run` → `catalog status` → `dedup exact/cross-format/perceptual` → `archive plan/create/verify (sem SQLite)` → `ledger export/verify/rebuild`.
- **ADR-007**: Cobertura de `--dry-run` (zero side-effects), códigos de saída (`0`, `1`, `2`, `3`, `4`) e `stderr` isolado do `stdout` JSON.
- **ADR-007**: Verificação em **Python 3.12 e 3.14** (WSL2 e Windows NTFS), `ruff` e `mypy --strict`.
