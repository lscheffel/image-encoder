---
adr_ref: ADR-009
title: "Plano de Implementação — Handoff com image-rotation"
depends_on: [ADR-002, ADR-003, ADR-006, ADR-008]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008]
---

# ADR-009-PI: Plano de Implementação Incremental

> **Status:** `ACCEPTED` — **Fase 4C `COMPLETE`** (`25/25` no `ADR-009-TODO.md`). A decisão foi promovida de `PROPOSED` para `ACCEPTED` e implementada conforme as etapas abaixo. `DEC-011` e a validação real de HEIC 10-bit HDR / Display P3 permanecem em aberto (`TD-002` `OPEN`, destinados à `M1`, não iniciada). Fase 4D permanece postergada (`TD-006`).

## 1. Estratégia Incremental

### Etapa 1 — Contratos, Dual-Identity & Estados `P-05` (zero-dep)
1. Implementar `src/image_encoder/core/handoff/` (`contracts.py`, `state_machine.py`, `manifest.py`) com `image_encoder_asset_id` e `image_rotation_asset_id` separados (`DEC-016`), `request_id` e `source_blob_sha256` obrigatórios, `OVERWRITE` proibido e crop fora do v1.
2. Garantir *forward-compatibility* (campos desconhecidos preservados) e validação estrita das transições (`pending → dispatched → accepted → processing → returned → verified`, `stale`, `failed`, `cancelled`).
3. Expor descritor de compatibilidade/capacidades (`DEC-015`, `P-03`) reaproveitando `doctor` (sem framework genérico).

### Etapa 2 — Adaptador `application/handoff.py` (`image-encoder`, `P-01`/`P-02`/`P-04`)
1. `dispatch_batch`: cria diretório exclusivo `handoff_dir/<request_id>/`, copia via `transfer.py` (`fsync` + verificação, anti-traversal/symlink/junction) e grava `handoff.json` atômico.
2. `ingest_returns`: exige `result_blob_sha256` para promoção, verifica `source_blob_sha256_echo`, registra novo `Blob` + `Derivation(kind="edited")` e submete ao Quality Gate (`ADR-008`). Reconciliação após resposta perdida sem reenvio cego (`P-05`).

### Etapa 3 — Host Adapter específico no `image-rotation` (Fase 4C posterior, com autorização)
- Implementar adaptador dedicado chamando `image-encoder ... --format json` via `subprocess` (`shell=False`, timeout, cancelamento, `stdout` JSON / `stderr` logs), sem compartilhar SQLite nem acoplar `.venv`.

### Etapa 4 — Validação Multiplataforma
- Executar suíte completa em Windows NTFS e WSL2 (Python `3.12` e `3.14`), `ruff` e `mypy --strict`.
- Validação real com HEIC 10-bit HDR / Display P3 e GPS permanece condicionada ao descongelamento da [ADR-001](./frozen/ADR-001.md).
