---
adr_ref: ADR-011
title: "PI — Plano de Implementação (Skill implementation)"
status: ACCEPTED
implementation_authorized: true
depends_on: [ADR-002, ADR-003, ADR-006, ADR-007, ADR-008, ADR-009]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008, DEC-009, DEC-010, DEC-011, DEC-012]
---

# ADR-011 Implementation Plan (Plano de Implementação — Em Andamento)

> **Uso da skill `implementation` v2.3.0:** plano vivo de execução da `ADR-011` (`ACCEPTED`). `GUI-2` / `GUI-2.1` / `GUI-2.2`, `GUI-1` / `GUI-1.1` estão **aprovadas** (`BILAT-20261224-034`). **`GUI-3`** (shell React 19 + Vite 6 + TS + Tailwind v4 + tokens OKLCH + `CommandPalette` + cliente API tipado) está implementada e aguarda adjudicação independente antes de iniciar `GUI-4`..`GUI-7`. `ADR-011` permanece **não arquivada** até o completion gate de `GUI-7`.

## 1. Execution Contract (Pré-requisitos para Início Futuro)

| Campo | Estado atual | Exigido para iniciar |
| :--- | :--- | :--- |
| **ADR / BP / TODO / PI** | `ADR-011` (`ACCEPTED`) + `DEC-012` (`ACCEPTED`: `FastAPI + Uvicorn` em `[web]`) | Satisfeito (`BILAT-20261224-024`) |
| **`depends_on` (ERs consolidados)** | `ADR-002, 003, 006, 007, 008, 009` — todos `ARCHIVED_OK` com `*-ER.md` | Satisfeito |
| **Tech Debt** | `TD-006` = `IN_PROGRESS` (Standalone MVP only) | Satisfeito |
| **Branch** | `feat/gui-mvp` (criada de `feat/m1-corpus-acquisition` @ `611864d`) | Satisfeito |
| **Working tree** | Limpa antes de iniciar `GUI-2` | Satisfeito |

## 2. DAG e Sequência de Implementação

```mermaid
flowchart TD
    T1["T1: ProgressEvent / ProgressCallback\n(application/contracts.py + serviços + CLI stderr)"] --> T4["T4: JobRegistry + SSE + Cancel\n(src/image_encoder/api/)"]
    T2["T2: CancellationToken cooperativo\n(application/encode.py respeitando promotion_intent)"] --> T4
    T3["T3: Consultas paginadas read-only\n(catalog.py + quality_gate.py)"] --> T5["T5: Rotas HTTP MVP\n(doctor, catalog, inspection, operations, handoff)"]
    T0["T0: LoopbackSecurityMiddleware + PathGuard"] --> T5
    T4 --> T5
    T5 --> T6["T6: Subcomando CLI `image-encoder serve`\n(shutdown gracioso)"]
    T6 --> T7["T7: Bateria consolidada\n(ruff + mypy --strict + pytest)"]
    T7 --> T8["T8: Completion Gate\n(6 pilares + spx adr archive ADR-011)"]
```

## 3. Fronteiras e Arquivos Potencialmente Envolvidos

| Camada | Arquivos | Regra de Isolamento |
| :--- | :--- | :--- |
| **`application/`** | `contracts.py`, `catalog.py`, `quality_gate.py`, `encode.py`, `ingest.py`, `dedup.py`, `archive.py` | Contratos puros independentes de HTTP/UI |
| **`api/` (novo)** | `src/image_encoder/api/{__init__,app,security,path_guard,jobs}.py` | Extra opcional `[web]` se `DEC-012` escolher FastAPI; nunca importado por `core/` |
| **`cli/`** | `src/image_encoder/cli/main.py`, `render.py` | Continua sem importar `sqlite3` ou `LedgerRepository`; `stderr` para progresso |
| **`tests/` (novo)** | `tests/test_app_contracts_gui.py`, `tests/test_loopback_api_security.py`, `tests/test_loopback_api_e2e.py` | Zero mocks permissivos em segurança/cancelamento |

## 4. Critérios de Aceitação e Estratégia de Testes

1. **Progresso:** callback recebe `operation_id`, `stage`, `state`, `determinate` (`False` quando `total is None`) e exatamente 1 evento terminal; exceção no callback não aborta o lote.
2. **Cancelamento:** antes de `promotion_intent` retorna `ExitCode.INTERRUPTED` e limpa staging parcial; após `promotion_intent` conclui a promoção atômica e reporta o resultado real (**nunca** `INTERRUPTED` quando a promoção concluiu).
3. **Paginação:** cursor keyset com desempate único, `query_fingerprint_sha256` validado (`invalid_cursor` em divergência/corrupção) e `consistency="per_page_read_snapshot"` (transação de leitura independente por página).
4. **Segurança loopback:** bind `0.0.0.0`/`::` rejeitado; proteção contra **DNS rebinding** (`Host` exato `127.0.0.1:<port>` / `localhost:<port>`); `Origin` estrito em mutações/SSE; `bootstrap_nonce` de uso único (`hmac.compare_digest`); cookie `HttpOnly; SameSite=Strict` + `X-Session-Token` anti-CSRF; `PathGuard` bloqueando traversal/symlink/nome reservado Windows.
5. **Isolamento:** `image-encoder` mantém `dependencies = []` no core (`FastAPI + Uvicorn` apenas no extra opcional `[web]` se aprovado em `DEC-012`); `core/` continua sem `subprocess`/HTTP/deps externas; `image-rotation` (`ImageEncoderHostAdapter`) não é afetado.
6. **Cadência de validação (`AGENTS.md` §4):** rodar `ruff`, `mypy --strict` e `pytest` consolidados ao final de cada unidade coerente (não após cada arquivo editado).

## 5. Riscos de Regressão e Mitigação

| Risco | Severidade | Mitigação |
| :--- | :---: | :--- |
| Cancelamento durante promoção corromper destino/journal | **Critical** | Testar explicitamente recusa pós-`promotion_intent` usando a FSM já existente em `core/encoder/contracts.py:92-104` |
| Vazamento de credenciais ou acesso LAN | **Critical** | Bind estrito `127.0.0.1`, cookie `HttpOnly; SameSite=Strict`, `X-Session-Token`, testes negativos obrigatórios |
| Quebra de retrocompatibilidade do envelope CLI JSON `1.0` | **High** | Todos os novos campos em `ProgressEvent` com defaults; `CommandResult.to_dict()` intacto |
| Servidor loopback órfão após encerramento | **Medium** | `SIGINT`/`SIGTERM` com shutdown gracioso e teste E2E de liberação de porta |
| *Scope creep* para refatorar acoplamento pré-existente em `core/` | **Medium** | Regra `implementation` (*Scope Isolation*): registrar dívida via `audit.py --register-debt`, não refatorar fora do escopo |

## 6. Critérios de Encerramento (Completion Gate da `implementation`)

1. Todos os testes pertinentes (`ruff`, `mypy --strict`, `pytest`) passando.
2. Reconciliação dos 6 pilares (`README.md`, `CHANGELOG.md`, `USAGE.md`, `RELEASE-NOTES.md`, `STATE.md`, `AGENTS.md`/`GEMINI.md`).
3. Todos os itens de `ADR-011-TODO.md` marcados `- [x]`.
4. Arquivamento algorítmico via `spx adr archive ADR-011 --workspace .` (proibido criar/editar `*-ER.md` manualmente).
