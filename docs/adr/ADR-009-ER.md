---
id: ADR-009-ER
type: er
title: "Evidence Record - ADR-009: Contrato de Handoff e Integração Desacoplada com image-rotation"
created: 2026-12-21
updated: 2026-12-21
adr_ref: ADR-009
implementation_status: CONSOLIDADA
tasks_completed: 25/25
completion_rate: 100%
verification_gate: PASSED
---

# Evidence Record — ADR-009: Contrato de Handoff e Integração Desacoplada com image-rotation

> **Documento de Evidência e Certificação Algorítmica de Conclusão**  
> Gerado automaticamente pelo Gatekeeper Janitor (`spx adr archive` / `synpraxis/toolbox/adr_janitor.py`).  
> Este artefato constitui a prova imutável e verificável de que o Decision Set da `ADR-009` foi 100% implementado e auditado.

---

## 1. Metadados de Execução e Certificação

| Campo | Valor |
|---|---|
| **ADR Referência** | [`ADR-009`](./archive/ADR-009.md) |
| **Título da Decisão** | Contrato de Handoff e Integração Desacoplada com image-rotation |
| **Data de Início (Planejamento)** | 2026-12-20 |
| **Data de Conclusão (Auditoria)** | 2026-12-21 |
| **Taxa de Conclusão de Tarefas** | **100%** (25/25 tarefas concluídas) |
| **Branch Git** | `docs/adr-009-lifecycle-closure` |
| **Commit SHA de Validação** | `651ae27` |
| **Gatekeeper Algorítmico** | `synpraxis/toolbox/adr_janitor.py` (`spx adr archive`) |
| **Status Final de Governança** | `CONSOLIDADA` ✅ |

---

## 2. Contexto Arquitetural & Decisão Implementada

### Diagnóstico e Motivação
Implementação governada dos requisitos estabelecidos na decisão arquitetural ADR-009.

### Solução Arquitetural Efetivada
Arquitetura prescrita em ADR-009 aplicada em conformidade com o Blueprint e Implementation Plan associados.

---

## 3. Matriz Completa de Tarefas Concluídas

Abaixo estão listadas todas as tarefas verificadas e atestadas no checklist de execução:

| ID | Descrição da Tarefa | Status de Execução | Validação |
|---|---|:---:|:---:|
| `T01` | **T0 — Decisões arquiteturais adjudicadas (`DEC-013`..`DEC-016`):** | ✅ Concluído | Aprovado no Gate |
| `T02` | `DEC-013` — Dual Deployment (Standalone + Plugin/Extension). | ✅ Concluído | Aprovado no Gate |
| `T03` | `DEC-014` — Modelo B (CLI JSON out-of-process como fronteira inicial). | ✅ Concluído | Aprovado no Gate |
| `T04` | `DEC-015` — Adaptador host específico no `image-rotation` (sem framework genérico). | ✅ Concluído | Aprovado no Gate |
| `T05` | `DEC-016` — Identidades independentes (`image_encoder_asset_id` ≠ `image_rotation_asset_id`). | ✅ Concluído | Aprovado no Gate |
| `T06` | **T0.1 — Promoção formal:** promovida `PROPOSED → ACCEPTED` e implementação da Fase 4C iniciada. | ✅ Concluído | Aprovado no Gate |
| `T07` | **T1 — Modelos, validação de schema & `P-01`..`P-05` (`handoff.json` `1.0`):** | ✅ Concluído | Aprovado no Gate |
| `T08` | `HandoffManifest`, `HandoffReturn`, `HandoffState`, `compute_request_fingerprint()` e `ensure_confined_path()` em `src/image_encoder/core/handoff/contracts.py` (zero deps). | ✅ Concluído | Aprovado no Gate |
| `T09` | Descoberta de versão/capacidades via `doctor --format json` no Host Adapter (`image_rotation/platform/image_encoder_adapter.py`). | ✅ Concluído | Aprovado no Gate |
| `T10` | Diretório exclusivo por solicitação (`handoff_root/<request_id>/`), `OVERWRITE` proibido e validação anti-traversal/symlink/junction (`P-04`). | ✅ Concluído | Aprovado no Gate |
| `T11` | Estados `pending → dispatched → accepted → processing → returned → verified` (+ `stale`, `failed`, `cancelled`) e proteção contra reconciliação de estados terminais (`P-05`). | ✅ Concluído | Aprovado no Gate |
| `T12` | **T2 — Adaptadores de aplicação e host:** | ✅ Concluído | Aprovado no Gate |
| `T13` | `src/image_encoder/application/handoff.py` (`create_handoff`, `dispatch_handoff`, `get_handoff_status`, `cancel_handoff`, `reconcile_handoff_return`). | ✅ Concluído | Aprovado no Gate |
| `T14` | CLI `image-encoder handoff {create, dispatch, status, reconcile, cancel}` em `src/image_encoder/cli/main.py`. | ✅ Concluído | Aprovado no Gate |
| `T15` | Host Adapter Modelo B em `image-rotation/src/image_rotation/platform/image_encoder_adapter.py` (`shell=False`, sem credenciais, degradação limpa). | ✅ Concluído | Aprovado no Gate |
| `T16` | Submissão automática do retorno ao Quality Gate (`ADR-008`) com `fallback_reason` em `external_evidence`. | ✅ Concluído | Aprovado no Gate |
| `T17` | **Direção arquitetural atualizada (Host-Initiated):** dispatch HTTP reverso (`image-encoder → image-rotation`) **abandonado**; toda execução é iniciada pela rota autenticada do host (`UI → API autenticada → FileExecutionCoordinator → ImageEncoderHostAdapter → CLI JSON`) com **allowlist explícita de ambiente** (`ALLOWED_ENV_KEYS_POSIX`/`WINDOWS`) e terminação de árvore de processos (`Popen` + `killpg`/`taskkill`). | ✅ Concluído | Aprovado no Gate |
| `T18` | Rota autenticada completa (`/status`, `/files/{file_id}/handoff`, `/handoffs/{request_id}`, `/handoffs/{request_id}/cancel`, `/handoffs/{request_id}/reconcile`) em `image-rotation/src/image_rotation/api/routes/image_encoder.py`, registro de derivação via `AssetIdentityService.materialize_for_file(..., derived_from_asset_id=...)` em `journal.db` próprio do host, e painel contextual `ImageEncoderPanel.tsx` efetivamente conectado nos dois pontos de montagem de `InspectorContent` em `App.tsx`. | ✅ Concluído | Aprovado no Gate |
| `T19` | E2E bilateral real validado em **WSL2 (`13/13`)** e **Windows nativo `3.12.10` NTFS (`13/13`: 3/3 E2E + 9/9 adapter incluindo `CREATE_NEW_PROCESS_GROUP`/`taskkill /T /F` + 1/1 DAG)**. Auth real, CLI real, bad-hash reject, reconcile, Quality Gate real do lado A, derivação no host, original intacto, zero vazamento de canário, cancelamento real e rejeição de retorno tardio. | ✅ Concluído | Aprovado no Gate |
| `T20` | **T3 — Testes (Python 3.12 e 3.14, WSL2 e Windows NTFS):** | ✅ Concluído | Aprovado no Gate |
| `T21` | Round-trip completo (`create → dispatch → reconcile`), idempotência e divergência de fingerprint. | ✅ Concluído | Aprovado no Gate |
| `T22` | Divergência de `source_blob_sha256_echo` e `verified_result_conflict` → erro explícito. | ✅ Concluído | Aprovado no Gate |
| `T23` | Retorno de solicitação `stale` nunca promove derivação; `cancelled`/`failed` bloqueiam reconciliação. | ✅ Concluído | Aprovado no Gate |
| `T24` | `fallback_reason = FILTER_PIXEL_REENCODE` repassado ao Quality Gate. | ✅ Concluído | Aprovado no Gate |
| `T25` | Host Adapter: executável ausente, versão incompatível, JSON inválido, timeout, Unicode/`shell=False`, bloqueio HTTP reverso e recusa de argumentos com credenciais. | ✅ Concluído | Aprovado no Gate |

---

## 4. Verificação de Integridade e Validações Realizadas

| Dimensão de Validação | Método de Verificação | Veredito |
|---|---|:---:|
| **Conformidade de Escopo (DAG)** | Inspeção estrita contra TODO / PI | **PASSOU** ✅ |
| **Isolamento de Escopo** | Scope Isolation / Offloading para Registry | **PASSOU** ✅ |
| **Sincronização Documental** | Atualização de referências e status | **PASSOU** ✅ |
| **Rastreabilidade de Artefatos** | Decision Set completo (ADR, BP, TODO, PI) | **PASSOU** ✅ |

---

## 5. Gestão de Débitos Técnicos (Tech Debt Registry)

### Débitos Mitigados por esta ADR

- Nenhum débito pré-existente foi explicitamente vinculado a esta ADR.

### Débitos Incidentais Descarregados Durante a Execução

| ID Débito | Severidade | Domínio | Descrição |
|---|---|---|---|
| `TD-002` | high | hdr-validation | O perfil hdr_strict permanece não operacional e bloqueado (fail-closed) por ausência de amostra real HEIC 10-bit HDR/Display P3 para validação ponta a ponta no encoder, ExifTool, FFprobe e Quality Gate. |
| `TD-006` | low | api-ui | A API HTTP local e interface Web enxuta para revisão visual A/B, fila de duplicatas e Purge Queue permanecem postergadas. A fronteira inicial é CLI JSON (Modelo B). |

---

## 6. Rastreabilidade e Arquivamento de Artefatos

Com a geração deste Evidence Record, os artefatos de trabalho da `ADR-009` foram promovidos e arquivados:

* **ADR Primária:** [`docs/adr/archive/ADR-009.md`](./archive/ADR-009.md)
* **Blueprint:** [`docs/adr/archive/ADR-009-BP.md`](./archive/ADR-009-BP.md)
* **Checklist TODO:** [`docs/adr/archive/ADR-009-TODO.md`](./archive/ADR-009-TODO.md)
* **Implementation Plan:** [`docs/adr/archive/ADR-009-PI.md`](./archive/ADR-009-PI.md)

---

## 7. Certificado Algorítmico de Fechamento

```text
[CERTIFICADO DE IMPLEMENTAÇÃO E GOVERNANÇA]
ADR: ADR-009
DATA: 2026-12-21
HASH DE VALIDAÇÃO: CD0E3D214250E8DB
GATEKEEPER: synpraxis/toolbox/adr_janitor.py (spx adr archive)
VEREDITO: DECISION SET CONSOLIDADO COM SUCESSO
```
