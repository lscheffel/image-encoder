---
adr_ref: ADR-009
title: "TODO — Contrato de Handoff e Integração com image-rotation"
depends_on: [ADR-002, ADR-003, ADR-006, ADR-008]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008]
---

# ADR-009-TODO: Checklist de Implementação

> **Status:** `ACCEPTED` — **Fase 4C `COMPLETE — APROVADA`** (validada em WSL2 e Windows nativo `3.12.10` NTFS; checklist `25/25`). Dependências `ADR-006` e `ADR-008` arquivadas com ERs validados (`ADR-006-ER.md` `5/5`, `ADR-008-ER.md` `34/34` no escopo revisado do MVP). Bloqueio histórico `UNRESOLVED_DEPENDENCY` superado; apta à geração do ER e arquivamento formal. `DEC-011` permanece `OPEN`, `TD-002` permanece `OPEN` (HDR real não validado; destinado à `M1`, não iniciada) e Fase 4D permanece postergada (`TD-006`).

- [x] **T0 — Decisões arquiteturais adjudicadas (`DEC-013`..`DEC-016`):**
  - [x] `DEC-013` — Dual Deployment (Standalone + Plugin/Extension).
  - [x] `DEC-014` — Modelo B (CLI JSON out-of-process como fronteira inicial).
  - [x] `DEC-015` — Adaptador host específico no `image-rotation` (sem framework genérico).
  - [x] `DEC-016` — Identidades independentes (`image_encoder_asset_id` ≠ `image_rotation_asset_id`).
- [x] **T0.1 — Promoção formal:** promovida `PROPOSED → ACCEPTED` e implementação da Fase 4C iniciada.
- [x] **T1 — Modelos, validação de schema & `P-01`..`P-05` (`handoff.json` `1.0`):**
  - [x] `HandoffManifest`, `HandoffReturn`, `HandoffState`, `compute_request_fingerprint()` e `ensure_confined_path()` em `src/image_encoder/core/handoff/contracts.py` (zero deps).
  - [x] Descoberta de versão/capacidades via `doctor --format json` no Host Adapter (`image_rotation/platform/image_encoder_adapter.py`).
  - [x] Diretório exclusivo por solicitação (`handoff_root/<request_id>/`), `OVERWRITE` proibido e validação anti-traversal/symlink/junction (`P-04`).
  - [x] Estados `pending → dispatched → accepted → processing → returned → verified` (+ `stale`, `failed`, `cancelled`) e proteção contra reconciliação de estados terminais (`P-05`).
- [x] **T2 — Adaptadores de aplicação e host:**
  - [x] `src/image_encoder/application/handoff.py` (`create_handoff`, `dispatch_handoff`, `get_handoff_status`, `cancel_handoff`, `reconcile_handoff_return`).
  - [x] CLI `image-encoder handoff {create, dispatch, status, reconcile, cancel}` em `src/image_encoder/cli/main.py`.
  - [x] Host Adapter Modelo B em `image-rotation/src/image_rotation/platform/image_encoder_adapter.py` (`shell=False`, sem credenciais, degradação limpa).
  - [x] Submissão automática do retorno ao Quality Gate (`ADR-008`) com `fallback_reason` em `external_evidence`.
  - [x] **Direção arquitetural atualizada (Host-Initiated):** dispatch HTTP reverso (`image-encoder → image-rotation`) **abandonado**; toda execução é iniciada pela rota autenticada do host (`UI → API autenticada → FileExecutionCoordinator → ImageEncoderHostAdapter → CLI JSON`) com **allowlist explícita de ambiente** (`ALLOWED_ENV_KEYS_POSIX`/`WINDOWS`) e terminação de árvore de processos (`Popen` + `killpg`/`taskkill`).
  - [x] Rota autenticada completa (`/status`, `/files/{file_id}/handoff`, `/handoffs/{request_id}`, `/handoffs/{request_id}/cancel`, `/handoffs/{request_id}/reconcile`) em `image-rotation/src/image_rotation/api/routes/image_encoder.py`, registro de derivação via `AssetIdentityService.materialize_for_file(..., derived_from_asset_id=...)` em `journal.db` próprio do host, e painel contextual `ImageEncoderPanel.tsx` efetivamente conectado nos dois pontos de montagem de `InspectorContent` em `App.tsx`.
  - [x] E2E bilateral real validado em **WSL2 (`13/13`)** e **Windows nativo `3.12.10` NTFS (`13/13`: 3/3 E2E + 9/9 adapter incluindo `CREATE_NEW_PROCESS_GROUP`/`taskkill /T /F` + 1/1 DAG)**. Auth real, CLI real, bad-hash reject, reconcile, Quality Gate real do lado A, derivação no host, original intacto, zero vazamento de canário, cancelamento real e rejeição de retorno tardio.
- [x] **T3 — Testes (Python 3.12 e 3.14, WSL2 e Windows NTFS):**
  - [x] Round-trip completo (`create → dispatch → reconcile`), idempotência e divergência de fingerprint.
  - [x] Divergência de `source_blob_sha256_echo` e `verified_result_conflict` → erro explícito.
  - [x] Retorno de solicitação `stale` nunca promove derivação; `cancelled`/`failed` bloqueiam reconciliação.
  - [x] `fallback_reason = FILTER_PIXEL_REENCODE` repassado ao Quality Gate.
  - [x] Host Adapter: executável ausente, versão incompatível, JSON inválido, timeout, Unicode/`shell=False`, bloqueio HTTP reverso e recusa de argumentos com credenciais.
