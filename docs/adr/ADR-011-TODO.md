---
adr_ref: ADR-011
title: "TODO — API HTTP Loopback Mínima para GUI Web Standalone"
status: ACCEPTED
depends_on: [ADR-002, ADR-003, ADR-006, ADR-007, ADR-008, ADR-009]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008, DEC-009, DEC-010, DEC-011, DEC-012]
---

# ADR-011 TODO — API HTTP Loopback Mínima

> **Status:** `ACCEPTED` (`BILAT-20261224-024`). `TD-006` = `IN_PROGRESS` (escopo exclusivo: Standalone MVP).

## Fase 0 — Adjudicação Prévia (Gatekeeper)
- [x] Aprovar `ADR-011` (`PROPOSED → ACCEPTED`) e decidir `DEC-012` (`FastAPI + Uvicorn` em extra opcional `[web]`, `dependencies = []`).
- [x] Adjudicar formalmente transição de `TD-006` (`DEFERRED → IN_PROGRESS`, escopo Standalone MVP) em `docs/governance/tech-debt-registry.json`.

## Fase 1 — Contratos Base em `application/` (`APPLICATION-CONTRACTS-GUI.md`)
- [ ] Evoluir `ProgressEvent` com campos opcionais retrocompatíveis (`operation_id`, `stage`, `state`, `determinate`, `warnings_count`) e conectar `ProgressCallback` aos serviços longos + `cli/main.py` (`stderr`).
- [ ] Adicionar `CancellationToken` cooperativo em `execute_encode` e serviços de lote, preservando recusa após `promotion_intent`.
- [ ] Implementar consultas paginadas read-only (`list_assets`, `list_derivations`, `list_review_queue`) com cursor keyset opaco e `snapshot_ts`.

## Fase 2 — Camada `src/image_encoder/api/` e Segurança Loopback
- [ ] Criar `LoopbackSecurityMiddleware` (bind `127.0.0.1`, `bootstrap_nonce`, cookie `HttpOnly; SameSite=Strict`, `X-Session-Token`, checagem de `Host`/`Origin`).
- [ ] Criar `PathGuard` validando raízes permitidas, `validate_safe_rel_path`, symlinks e nomes reservados Windows.
- [ ] Criar `JobRegistry` em memória com fila de `ProgressEvent` (SSE) e `CancellationToken`.

## Fase 3 — Rotas MVP e Entrypoint CLI
- [ ] Expor rotas `system/doctor`, `catalog/{status,assets,derivations}`, `inspection/{review-queue,profiles}`, `operations/{kind,events,cancel}` e `handoff`.
- [ ] Adicionar subcomando `image-encoder serve` com shutdown gracioso (aguarda `promotion_intent`, zero servidores órfãos).
- [ ] Garantir preservação integral de `warnings`, `errors`, `assurance_scope="structural_only"` e `parameters_calibrated`.

## Fase 4 — Verificação e Encerramento
- [ ] Executar bateria consolidada (`ruff`, `mypy --strict`, `pytest`, incluindo testes de segurança loopback, PathGuard, SSE e cancelamento pós-`promotion_intent`).
- [ ] Reconciliar documentação canônica (`README.md`, `USAGE.md`, `CHANGELOG.md`, `RELEASE-NOTES.md`, `STATE.md`, `AGENTS.md`).
- [ ] Encerrar e arquivar via `spx adr archive ADR-011 --workspace .` (proibido gerar `ADR-011-ER.md` manualmente).
