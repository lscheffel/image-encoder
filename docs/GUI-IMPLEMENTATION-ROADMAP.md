# GUI — Roadmap Faseado de Implementação (`GUI-1` a `GUI-7`)

- **Base:** [`GUI-ARCHITECTURE-ADJUDICATION.md`](./GUI-ARCHITECTURE-ADJUDICATION.md) · [`GUI-MVP-SCOPE.md`](./GUI-MVP-SCOPE.md) · [`ADR-011`](./adr/ADR-011.md) · [`APPLICATION-CONTRACTS-GUI.md`](./APPLICATION-CONTRACTS-GUI.md)
- **Status:** `GUI-1`..`GUI-7.1` implementadas e adjudicadas; `GUI-7.2`..`GUI-7.5` encerradas como reconciliação documental; `GUI-MVP` encerrada como marco funcional (`v0.2.0`, `release/gui-mvp`). **`ADR-011` permanece `ACCEPTED — NOT ARCHIVED` (`16/19`, `EM_ANDAMENTO / IN_PROGRESS`; `ProgressCallback` e `CancellationToken` `OPEN`, sem ER gerado).** Validação Win32 via mocks determinísticos em Linux/WSL2; sem Chrome/Playwright E2E.

---

## 1. Grafo de Dependências (Backend ↔ Frontend)

```mermaid
flowchart TD
    G0["GUI-0: Adjudicação\n+ Aprovação ADR-011 / DEC-012 / TD-006"] --> G2["GUI-2: Contratos application/\n(Progress, CancellationToken, Paginação)"]
    G0 --> G1["GUI-1: API Loopback & Segurança\n(FastAPI/Uvicorn [web], PathGuard, serve)"]
    G2 --> G1
    G0 --> G3["GUI-3: Shell React 19 + Vite\n(AppShell 5 slots, OKLCH, Temas, Rotas)"]
    G1 --> G4["GUI-4: Workspaces Acervo & Sistema\n(doctor, catalog status/assets, profiles)"]
    G3 --> G4
    G1 --> G5["GUI-5: Workspace Operações\n(SSE ao vivo, Cancelamento cooperativo)"]
    G2 --> G5
    G3 --> G5
    G1 --> G6["GUI-6: Workspace Inspeção\n(review_queue, DAG derivações, handoff)"]
    G3 --> G6
    G4 --> G7["GUI-7: Integração, Empacotamento\ne Hardening Operacional"]
    G5 --> G7
    G6 --> G7
```

---

## 2. Sequência de Fases e Critérios de Aceitação

| Fase | Escopo | Depende de | Entregáveis Principais | Critério de Aceitação Verificável |
| :--- | :--- | :--- | :--- | :--- |
| **`GUI-1`** | Fundação API Loopback e Segurança | `GUI-0` (`ADR-011` `ACCEPTED`, `DEC-012`, `TD-006`) | Extra opcional `[web]` (`FastAPI + Uvicorn`), `src/image_encoder/api/{app,security,path_guard,jobs}.py`, CLI `image-encoder serve` | `dependencies = []` no core; bind `127.0.0.1:0`; bloqueio DNS rebinding/CSRF/traversal/symlink; shutdown aguarda `promotion_intent`; testes negativos passando |
| **`GUI-2`** | Contratos de Aplicação | `GUI-0` (pode preceder ou correr em paralelo a `GUI-1` com revisão independente) | `ProgressEvent` estendido + `ProgressCallback`, `CancellationToken` em `execute_encode`/lotes, `list_assets`, `list_derivations`, `list_review_queue` | 1 evento terminal por operação; `determinate=False` sem total; recusa/adiamento pós-`promotion_intent`; cursor keyset com `invalid_cursor` e `per_page_read_snapshot` |
| **`GUI-3`** | Shell Frontend, Rotas e Design System | `GUI-0` | `frontend/` (React 19 + Vite 6 + TS + Tailwind v4), `AppShell` 5 slots, `ActivityRail`, `GlobalHeader`, `CommandPalette`, tokens OKLCH (`darkroom`, `midnight`, `light`) | Build `tsc --noEmit && vite build` limpo; navegação por teclado acessível; zero dependência runtime acoplada ao `image-rotation` |
| **`GUI-4`** | Workspaces **Acervo** e **Sistema** | `GUI-1`, `GUI-3` | Integração real com `/system/doctor`, `/catalog/status`, `/catalog/assets`, `/inspection/profiles` | Exibe `assurance_scope="structural_only"`, `parameters_calibrated=false` e estados `operational` / `uncalibrated` / `non_operational` / `blocked` sem falsos verdes |
| **`GUI-5`** | Workspace **Operações** (SSE + Cancelamento) | `GUI-1`, `GUI-2`, `GUI-3` | Disparo de `scan`/`ingest`/`dedup`/`encode`/`archive`, stream SSE de `ProgressEvent`, botão de cancelamento cooperativo | SSE autentica via cookie `HttpOnly` (sem token em URL); cancelamento pré/pós-`promotion_intent` exibe estado efetivo correto |
| **`GUI-6`** | Workspace **Inspeção** | `GUI-1`, `GUI-2`, `GUI-3` | Fila `review_required`, `warnings[]`, visualização básica de derivações (DAG) e status de `handoff` | `review_required` e `warnings[]` destacados explicitamente; nunca repassa tokens ao `image-rotation` |
| **`GUI-7`** | Integração, Empacotamento e Hardening | `GUI-4`, `GUI-5`, `GUI-6` | Serviço de assets estáticos same-origin por `image-encoder serve --static-dir`, allowlist explícita SPA, URL routing/History/`popstate`, testes HTTP/subprocesso E2E reais e reconciliação documental | Zero servidores órfãos; `ruff`, `mypy --strict`, `pytest`, `vitest` e `vite build` verdes; docs reconciliadas (`ADR-011` permanece `ACCEPTED — NOT ARCHIVED`; arquivamento é decisão bilateral separada) |

---

## 3. Estado Atual e Próximo Gate

`GUI-1`..`GUI-7.1` estão **implementadas e adjudicadas**, `GUI-7.2`..`GUI-7.5` encerraram a reconciliação documental e `GUI-MVP` foi encerrada como marco funcional na release `v0.2.0` (`release/gui-mvp`).

`ADR-011` permanece explicitamente **`ACCEPTED — NOT ARCHIVED` (`16/19`, `EM_ANDAMENTO / IN_PROGRESS`)** porque o *Zero-Unchecked Invariant* não foi satisfeito (`ProgressCallback` e `CancellationToken` nos demais serviços seguem `OPEN` em `docs/adr/ADR-011-TODO.md`). Nenhum `ADR-011-ER.md` foi gerado.

Próximo ciclo autorizado após release `v0.2.0`:
- Branch `feat/gui-ux-dashboard-polish` (somente auditoria visual/UX e proposta para adjudicação bilateral antes de qualquer implementação).

---

## 4. Invariantes Transversais

- `dependencies = []` obrigatório em `pyproject.toml` (`FastAPI + Uvicorn` apenas em `[project.optional-dependencies].web`).
- `src/image_encoder/core/` livre de HTTP, `subprocess` e dependências externas.
- `src/image_encoder/cli/` livre de `sqlite3` e `LedgerRepository`.
- Nenhuma calibração oficial, alteração de `CICP_policy` (`RETAIN_SPLIT`) ou operacionalização HDR implícita.
