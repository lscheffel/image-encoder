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

## Fase 1 — Contratos Base em `application/` (`APPLICATION-CONTRACTS-GUI.md` — `GUI-2` / `GUI-2.1`)
- [x] Evoluir `ProgressEvent` com campos opcionais retrocompatíveis (`operation_id`, `stage`, `state`, `determinate`, `warnings_count`) e conectar `ProgressCallback` em `execute_encode` (`GUI-2` / `GUI-2.1`).
- [ ] Conectar `ProgressCallback` nos demais serviços longos (`ingest`, `dedup`, `archive`, `catalog`) e no `cli/main.py` (`stderr`).
- [x] Adicionar `CancellationToken` cooperativo em `execute_encode`, checando fronteira pré-item, pós-encode e imediatamente antes de `promotion_intent` (recusa/adiamento pós-`promotion_intent` preservados).
- [ ] Estender `CancellationToken` aos demais serviços de lote (`ingest`, `dedup`, `archive`) quando necessário para `GUI-5`.
- [x] Implementar consultas paginadas read-only (`list_assets`, `list_derivations`, `list_review_queue`) com cursor keyset opaco e `snapshot_ts` (`per_page_read_snapshot`).

## Fase 2 — Camada `src/image_encoder/api/` e Segurança Loopback (`GUI-1` — concluída)
- [x] Criar `LoopbackSecurityMiddleware` (bind `127.0.0.1`, `bootstrap_nonce` máx. 5 falhas, cookie `HttpOnly; SameSite=Strict`, `X-Session-Token`, checagem de `Host`/`Origin`, TTL 24h/4h).
- [x] Criar `PathGuard` validando raízes permitidas (`--root`), `validate_safe_rel_path`, symlinks e nomes reservados Windows.
- [x] Criar `JobRegistry` em memória com fila de `ProgressEvent` (SSE autenticado por cookie + `Host`/`Origin`, **encerrando streams abertos quando o TTL absoluto ou ocioso expirar**) e `CancellationToken`.

## Fase 3 — Rotas MVP e Entrypoint CLI (`GUI-1` / `GUI-1.1` / `GUI-7` — concluída)
- [x] Expor rotas `system/doctor`, `catalog/{status,assets,derivations}`, `inspection/{review-queue,profiles}`, `operations/{kind,events,cancel}` e `handoff`.
- [x] Implementar entrega same-origin `GET /api/v1/session/bootstrap-info` (`Sec-Fetch-Site: same-origin`, `Cache-Control: no-store`, zero nonce em URL/stdout/logs).
- [x] Integrar `PromotionGuard` atômico entre `JobRegistry`, `execute_encode` (incluindo recuperação de `promotion_intent`) e shutdown gracioso.
- [x] Expor capacidades reais (`cancellable`, `progress_granularity`) e rejeitar cancelamento em operações não canceláveis (`409 cancellation_not_supported`).
- [x] Adicionar subcomando `image-encoder serve` com shutdown gracioso (aguarda `promotion_intent`, zero servidores órfãos).
- [x] Garantir preservação integral de `warnings`, `errors`, `assurance_scope="structural_only"` e `parameters_calibrated`.

## Fase 4 — Verificação e Encerramento
- [x] Executar bateria consolidada (`ruff`, `mypy --strict`, `pytest`, incluindo testes de segurança loopback, PathGuard, SSE, cancelamento pós-`promotion_intent` e serving estático `--static-dir`).
- [x] Reconciliar documentação canônica (`README.md`, `USAGE.md`, `CHANGELOG.md`, `RELEASE-NOTES.md`, `STATE.md`, `docs/DOCUMENTATION_MAP.md`, `docs/NEXT_MILESTONE_READINESS.md`, `docs/GUI-IMPLEMENTATION-ROADMAP.md`).
- [ ] Encerrar e arquivar via `spx adr archive ADR-011 --workspace .` (aguarda decisão sobre os 2 itens abertos da Fase 1 e adjudicação independente; proibido gerar `ADR-011-ER.md` manualmente).
