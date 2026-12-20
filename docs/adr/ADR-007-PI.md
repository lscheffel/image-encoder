---
adr_ref: ADR-007
title: "Plano de Implementação — Application Services e CLI Operacional"
depends_on: [ADR-002, ADR-003, ADR-005]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008]
---

# ADR-007-PI: Plano de Implementação Incremental

## 1. Estratégia de Entrega

Implementação incremental em 4 passos verificáveis, mantendo **zero dependências de runtime** (`DEC-006`) e **zero alterações destrutivas em originais**.

### Etapa 1 — Contratos & `doctor` + `ledger`
1. Criar `src/image_encoder/application/contracts.py`.
2. Criar `src/image_encoder/application/doctor.py` e `ledger.py`.
3. Validar que `ledger verify/export/rebuild` preservam 100% da reconstrução sem SQLite anterior.

### Etapa 2 — `catalog`, `ingest` e `dedup`
1. Criar `src/image_encoder/application/catalog.py`, `ingest.py` e `dedup.py`.
2. Garantir `--dry-run` real (validação + contagem prevista sem escrever no disco/banco).
3. Propagar exceções de domínio para `ExitCode` determinísticos (`1`, `3`, `4`).

### Etapa 3 — `archive` & Entrypoint CLI (`argparse`)
1. Criar `src/image_encoder/application/archive.py` (`plan`, `create`, `verify` sem exigir `--catalog`, `reconcile`).
2. Criar `src/image_encoder/cli/render.py` e `src/image_encoder/cli/main.py`.
3. Registrar `[project.scripts]` em `pyproject.toml` e reinstalar editável via `uv pip install -e ".[dev]"`.

### Etapa 4 — Verificação & Gate de Fechamento
1. Escrever `tests/test_phase4a_cli.py` incluindo:
   - teste AST de fronteira (`cli/` não importa `sqlite3` nem `LedgerRepository`);
   - teste de pipeline completo via subprocesso `image-encoder ... --format json` validando `json.loads(stdout)`;
   - teste de `--dry-run` em comandos mutáveis;
   - teste de `archive verify` sem catálogo SQLite;
   - teste de códigos de saída (`0`, `2`, `3`, `4`).
2. Executar matriz de verificação:
   - WSL2 Python `3.14` e `3.12` (`pytest`);
   - Windows NTFS (`E:\`) Python `3.12` e `3.14` (`pytest`);
   - `ruff check src/ tests/` e `mypy src/` (`strict`).

## 2. Riscos & Mitigações

| Risco | Mitigação |
| :--- | :--- |
| Vazamento de lógica de negócio para `cli/main.py` | Teste AST obrigatório em `test_phase4a_cli.py` (`T4`). |
| Corrupção de `stdout` JSON por logs/progresso | Progresso e erros sempre direcionados a `stderr`. |
| Handle SQLite aberto bloqueando arquivos no Windows (`WinError 32`) | Uso estrito de `with CatalogDatabase(...) as db:` em todos os serviços de aplicação. |
| `--dry-run` criando pastas/arquivos acidentalmente | Verificar em teste que `tmp_path` permanece sem arquivos novos após execução `--dry-run`. |
