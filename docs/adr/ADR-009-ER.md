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
verification_gate_scope: lifecycle_and_structural_only
---

# Evidence Record — ADR-009: Contrato de Handoff e Integração Desacoplada com image-rotation

> **Documento de Evidência de Lifecycle e Arquivamento**  
> Gerado automaticamente pelo Gatekeeper Janitor (`spx adr archive` / `synpraxis/toolbox/adr_janitor.py`).  
> Este artefato registra que **25/25 (100%)** tarefas estão marcadas como concluídas no TODO da `ADR-009` e que o gate estrutural/lifecycle de arquivamento foi aprovado. Não comprova, por si só, execução ou auditoria técnica integral dos testes individuais.  
> **Escopo de `verification_gate: PASSED`:** aprovação exclusiva do gate estrutural/lifecycle de arquivamento (consistência de TODO/ER, dependências e evidências declaradas). O Janitor **não executa** testes técnicos individuais de cada tarefa.

---

## 1. Metadados de Execução e Certificação

| Campo | Valor |
|---|---|
| **ADR Referência** | [`ADR-009`](./archive/ADR-009.md) |
| **Título da Decisão** | Contrato de Handoff e Integração Desacoplada com image-rotation |
| **Data de Início (Planejamento)** | 2026-12-20 |
| **Data de Geração do Evidence Record** | 2026-12-21 |
| **Tarefas registradas no TODO** | **25/25 (100% marcadas como concluídas)** |
| **Branch Git** | `docs/adr-009-rev6-transactional-rollback` |
| **HEAD-base (no momento da geração)** | `67d9e67` |
| **Working tree (no momento da geração)** | `clean` |
| **Commit de arquivamento** | definido após o commit deste snapshot (não autorreferenciável na geração) |
| **Gatekeeper Algorítmico** | `synpraxis/toolbox/adr_janitor.py` (`spx adr archive`) |
| **Escopo do Gate** | `lifecycle_and_structural_only` (não executa testes técnicos individuais) |
| **Status Final de Governança** | `CONSOLIDADA` ✅ |

---

## 2. Contexto Arquitetural & Decisão (Síntese Declarativa)

### Diagnóstico e Motivação
Referência declarativa ao contexto registrado em `ADR-009` (sem verificação técnica independente pelo Janitor).

### Síntese Declarativa da Decisão
Referência declarativa aos documentos da `ADR-009` (sem verificação técnica independente da implementação pelo Janitor).

---

## 3. Matriz de Tarefas Registradas no TODO

Abaixo estão listadas as tarefas marcadas como concluídas no checklist. A coluna **Classificação de Referência Técnica** distingue: (1) referência técnica identificável (não verificada materialmente pelo Janitor), (2) menção textual a teste/validação sem referência identificável e (3) declaração no TODO sem referência técnica. O Janitor valida apenas a consistência estrutural/lifecycle — **não executa** os testes técnicos individuais:

| ID | Descrição da Tarefa | Conclusão Registrada | Classificação de Referência Técnica | Validação pelo Janitor |
|---|---|:---:|---|:---:|
| `T01` | **T0 — Decisões arquiteturais adjudicadas (`DEC-013`..`DEC-016`):** | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T02` | `DEC-013` — Dual Deployment (Standalone + Plugin/Extension). | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T03` | `DEC-014` — Modelo B (CLI JSON out-of-process como fronteira inicial). | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T04` | `DEC-015` — Adaptador host específico no `image-rotation` (sem framework genérico). | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T05` | `DEC-016` — Identidades independentes (`image_encoder_asset_id` ≠ `image_rotation_asset_id`). | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T06` | **T0.1 — Promoção formal:** promovida `PROPOSED → ACCEPTED` e implementação da Fase 4C iniciada. | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T07` | **T1 — Modelos, validação de schema & `P-01`..`P-05` (`handoff.json` `1.0`):** | ✅ Marcada no TODO | Referência técnica identificável (não verificada pelo Janitor) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T08` | `HandoffManifest`, `HandoffReturn`, `HandoffState`, `compute_request_fingerprint()` e `ensure_confined_path()` em `src/image_encoder/core/handoff/contracts.py` (zero deps). | ✅ Marcada no TODO | Referência técnica identificável (não verificada pelo Janitor) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T09` | Descoberta de versão/capacidades via `doctor --format json` no Host Adapter (`image_rotation/platform/image_encoder_adapter.py`). | ✅ Marcada no TODO | Referência técnica identificável (não verificada pelo Janitor) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T10` | Diretório exclusivo por solicitação (`handoff_root/<request_id>/`), `OVERWRITE` proibido e validação anti-traversal/symlink/junction (`P-04`). | ✅ Marcada no TODO | Menção textual a teste/validação (sem referência identificável) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T11` | Estados `pending → dispatched → accepted → processing → returned → verified` (+ `stale`, `failed`, `cancelled`) e proteção contra reconciliação de estados terminais (`P-05`). | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T12` | **T2 — Adaptadores de aplicação e host:** | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T13` | `src/image_encoder/application/handoff.py` (`create_handoff`, `dispatch_handoff`, `get_handoff_status`, `cancel_handoff`, `reconcile_handoff_return`). | ✅ Marcada no TODO | Referência técnica identificável (não verificada pelo Janitor) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T14` | CLI `image-encoder handoff {create, dispatch, status, reconcile, cancel}` em `src/image_encoder/cli/main.py`. | ✅ Marcada no TODO | Referência técnica identificável (não verificada pelo Janitor) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T15` | Host Adapter Modelo B em `image-rotation/src/image_rotation/platform/image_encoder_adapter.py` (`shell=False`, sem credenciais, degradação limpa). | ✅ Marcada no TODO | Referência técnica identificável (não verificada pelo Janitor) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T16` | Submissão automática do retorno ao Quality Gate (`ADR-008`) com `fallback_reason` em `external_evidence`. | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T17` | **Direção arquitetural atualizada (Host-Initiated):** dispatch HTTP reverso (`image-encoder → image-rotation`) **abandonado**; toda execução é iniciada pela rota autenticada do host (`UI → API autenticada → FileExecutionCoordinator → ImageEncoderHostAdapter → CLI JSON`) com **allowlist explícita de ambiente** (`ALLOWED_ENV_KEYS_POSIX`/`WINDOWS`) e terminação de árvore de processos (`Popen` + `killpg`/`taskkill`). | ✅ Marcada no TODO | Menção textual a teste/validação (sem referência identificável) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T18` | Rota autenticada completa (`/status`, `/files/{file_id}/handoff`, `/handoffs/{request_id}`, `/handoffs/{request_id}/cancel`, `/handoffs/{request_id}/reconcile`) em `image-rotation/src/image_rotation/api/routes/image_encoder.py`, registro de derivação via `AssetIdentityService.materialize_for_file(..., derived_from_asset_id=...)` em `journal.db` próprio do host, e painel contextual `ImageEncoderPanel.tsx` efetivamente conectado nos dois pontos de montagem de `InspectorContent` em `App.tsx`. | ✅ Marcada no TODO | Referência técnica identificável (não verificada pelo Janitor) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T19` | E2E bilateral real validado em **WSL2 (`13/13`)** e **Windows nativo `3.12.10` NTFS (`13/13`: 3/3 E2E + 9/9 adapter incluindo `CREATE_NEW_PROCESS_GROUP`/`taskkill /T /F` + 1/1 DAG)**. Auth real, CLI real, bad-hash reject, reconcile, Quality Gate real do lado A, derivação no host, original intacto, zero vazamento de canário, cancelamento real e rejeição de retorno tardio. | ✅ Marcada no TODO | Menção textual a teste/validação (sem referência identificável) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T20` | **T3 — Testes (Python 3.12 e 3.14, WSL2 e Windows NTFS):** | ✅ Marcada no TODO | Menção textual a teste/validação (sem referência identificável) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T21` | Round-trip completo (`create → dispatch → reconcile`), idempotência e divergência de fingerprint. | ✅ Marcada no TODO | Menção textual a teste/validação (sem referência identificável) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T22` | Divergência de `source_blob_sha256_echo` e `verified_result_conflict` → erro explícito. | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T23` | Retorno de solicitação `stale` nunca promove derivação; `cancelled`/`failed` bloqueiam reconciliação. | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T24` | `fallback_reason = FILTER_PIXEL_REENCODE` repassado ao Quality Gate. | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |
| `T25` | Host Adapter: executável ausente, versão incompatível, JSON inválido, timeout, Unicode/`shell=False`, bloqueio HTTP reverso e recusa de argumentos com credenciais. | ✅ Marcada no TODO | Declaração no TODO (sem referência técnica) | Estrutural/lifecycle (testes não executados pelo Janitor) |

---

## 4. Verificação de Integridade e Validações Realizadas

| Dimensão de Validação | Mecanismo Efetivamente Executado | Resultado |
|---|---|:---:|
| **Conclusão do checklist TODO** | `parse_todo()` (25/25 marcadas como concluídas) | **VERIFICADO (estrutural)** ✅ |
| **Existência física de referências nos itens do TODO** | Não executada pelo gerador de ER | ℹ️ Não verificado pelo Janitor |
| **Ciclos e dependências** | Executado no `spx adr archive --dry-run` (fora desta função) | ℹ️ Declarado/externo |
| **Isolamento de escopo / offloading para Registry** | Sem verificação automática pelo gerador de ER | ℹ️ Não verificado pelo Janitor |
| **Sincronização documental** | Sem verificação automática pelo gerador de ER | ℹ️ Não verificado pelo Janitor |
| **Rastreabilidade de artefatos do Decision Set** | `os.path.exists()` + verificação de diretório (4 em `archive/`, 0 na raiz de `docs/adr/`, 0 externo(s), 0 ausente(s) (total: 4)) | **VERIFICADO (localização)** ✅ |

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

## 6. Rastreabilidade e Localização dos Artefatos

A geração deste Evidence Record não executa movimentação física nem arquivamento automático. Localização efetiva identificada no momento da geração:

* **ADR Primária:** [`docs/adr/archive/ADR-009.md`](./archive/ADR-009.md) — localizado em `archive/`
* **Blueprint:** [`docs/adr/archive/ADR-009-BP.md`](./archive/ADR-009-BP.md) — localizado em `archive/`
* **Checklist TODO:** [`docs/adr/archive/ADR-009-TODO.md`](./archive/ADR-009-TODO.md) — localizado em `archive/`
* **Implementation Plan:** [`docs/adr/archive/ADR-009-PI.md`](./archive/ADR-009-PI.md) — localizado em `archive/`

---

## 7. Certificado Algorítmico de Fechamento

```text
[CERTIFICADO DE FECHAMENTO DE LIFECYCLE E GOVERNANÇA]
ADR: ADR-009
DATA: 2026-12-21
HASH DE VALIDAÇÃO: 884E79AA5F36742C
GATEKEEPER: synpraxis/toolbox/adr_janitor.py (spx adr archive)
VEREDITO: GATE ESTRUTURAL/LIFECYCLE APROVADO
```
