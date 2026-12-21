---
id: ADR-008-ER
type: er
title: "Evidence Record - ADR-008: Quality Gate Operacional Independente do Encoder"
created: 2026-12-21
updated: 2026-12-21
adr_ref: ADR-008
implementation_status: CONSOLIDADA
tasks_completed: 34/34
completion_rate: 100%
verification_gate: PASSED
---

# Evidence Record — ADR-008: Quality Gate Operacional Independente do Encoder

> **Documento de Evidência e Certificação Algorítmica de Conclusão**  
> Gerado automaticamente pelo Gatekeeper Janitor (`spx adr archive` / `synpraxis/toolbox/adr_janitor.py`).  
> Este artefato certifica que 34/34 itens do **escopo revisado** da `ADR-008` foram concluídos e auditados; itens explicitamente transferidos para marcos futuros permanecem abertos e rastreados no Tech Debt Registry.

---

## 1. Metadados de Execução e Certificação

| Campo | Valor |
|---|---|
| **ADR Referência** | [`ADR-008`](./archive/ADR-008.md) |
| **Título da Decisão** | Quality Gate Operacional Independente do Encoder |
| **Data de Início (Planejamento)** | 2026-12-20 |
| **Data de Conclusão (Auditoria)** | 2026-12-21 |
| **Taxa de Conclusão de Tarefas** | **34/34 itens concluídos no escopo revisado** (itens transferidos para marcos futuros estão registrados explicitamente na matriz abaixo) |
| **Branch Git** | `feat/adr-lifecycle-remediation-and-td004` |
| **Commit SHA de Validação** | `d2e2a51` |
| **Gatekeeper Algorítmico** | `synpraxis/toolbox/adr_janitor.py` (`spx adr archive`) |
| **Status Final de Governança** | `CONSOLIDADA` ✅ |

---

## 2. Contexto Arquitetural & Decisão Implementada

### Diagnóstico e Motivação
Implementação governada dos requisitos estabelecidos na decisão arquitetural ADR-008.

### Solução Arquitetural Efetivada
Arquitetura prescrita em ADR-008 aplicada em conformidade com o Blueprint e Implementation Plan associados.

---

## 3. Matriz Completa de Tarefas Concluídas

Abaixo estão listadas todas as tarefas verificadas e atestadas no checklist de execução:

| ID | Descrição da Tarefa | Status de Execução | Validação |
|---|---|:---:|:---:|
| `T01` | **T0 — Adjudicação bilateral (`Q1`–`Q5`):** | ✅ Concluído | Aprovado no Gate |
| `T02` | `Q1` — Adicionar `'review_required'` em `assets.gate_status` via migração `v4` (`copied_original` proibido ao Gate). | ✅ Concluído | Aprovado no Gate |
| `T03` | `Q2` — Tabela `gate_evaluations` append-only + `vault-manifest.jsonl` `1.1` com protocolo durável antes da projeção SQLite. | ✅ Concluído | Aprovado no Gate |
| `T04` | `Q3` — 4 perfis declarativos aprovados no MVP (`sdr_default`, `hdr_strict`, `screenshot_ui`, `compound_protected`). | ✅ Concluído | Aprovado no Gate |
| `T05` | `Q4` — Comandos CLI como extensão aditiva da `ADR-007` após sua aprovação. | ✅ Concluído | Aprovado no Gate |
| `T06` | `Q5` — Descarte de candidato com `efficiency_verdict = worse` exclusivo do serviço consumidor. | ✅ Concluído | Aprovado no Gate |
| `T07` | **T1 — Modelos & Protocolos puros (`core/quality_gate/`, zero-dep):** | ✅ Concluído | Aprovado no Gate |
| `T08` | `contracts.py` (`QualityGateRequest`, `MediaInspectionFact`, `GateEvaluationRecord`, `original_validity`, `profile_fingerprint_sha256`, 4 estados `pass | fail | unknown | not_applicable`). | ✅ Concluído | Aprovado no Gate |
| `T09` | `profiles.py` (4 perfis versionados/imutáveis com cálculo SHA-256 canônico do documento do perfil, `R-01`). | ✅ Concluído | Aprovado no Gate |
| `T10` | `rules.py` (11 regras base, matriz completa `obrigatoriedade × resultado` rejeitando contradições `Corr. C`, equivalência semântica de orientação, validade independente da origem `R-03`, métricas perceptuais complementares `R-04` e agregação determinística). | ✅ Concluído | Aprovado no Gate |
| `T11` | **T2 — Persistência `v4`, Journal Segmentado & Manifesto `1.1` (`Q1`, `Q2`, `Corr. B`, `Corr. D`):** | ✅ Concluído | Aprovado no Gate |
| `T12` | Migração `v4` com reconstrução controlada de `assets` (`PRAGMA foreign_keys = OFF` fora da transação, `BEGIN IMMEDIATE`, `assets_new`, cópia, swap, `PRAGMA foreign_key_check`, `COMMIT`, `foreign_keys = ON`) preservando dados, as 6 FKs `ON DELETE RESTRICT` e rollback integral. | ✅ Concluído | Aprovado no Gate |
| `T13` | Teste específico da migração `v3 → v4` com **registros reais populados nas 6 tabelas dependentes** (`asset_components`, `derivations`, `archive_entries`, `ingest_operations`, `asset_dedup_metadata`, `dedup_candidates`) — nunca apenas banco vazio — verificando preservação de dados, índices/constraints, `PRAGMA foreign_key_check`, rollback em falha induzida, restauração de `PRAGMA foreign_keys = ON` no caminho normal e excepcional e novo valor `'review_required'`. | ✅ Concluído | Aprovado no Gate |
| `T14` | Journal segmentado append-only (`evaluations-<seq>.jsonl` em diretório independente da vida do SQLite, JSON canônico com `record_sha256` excluindo o próprio campo + `fsync`) **antes** da projeção no SQLite, verificando igualdade em conflito de `evaluation_id` (`ManifestIntegrityError` em divergência — nunca `ON CONFLICT DO NOTHING` cego), isolamento de linha final truncada + abertura de `<seq+1>`, erro explícito em corrupção intermediária, reconstrução lendo **selados + ativos** e proibição de descartar segmentos não selados. | ✅ Concluído | Aprovado no Gate |
| `T15` | Separar `evaluate(request) -> GateEvaluationRecord` de `project_evaluation(evaluation_id, projection_context) -> ProjectionResult` (registro `gate_projection` no journal referenciando `evaluation_id`; nunca por mais recente cega e nunca gravando `copied_original`). | ✅ Concluído | Aprovado no Gate |
| `T16` | Atualização de `export_vault_manifest` / `rebuild_from_manifests` para `schema: "1.1"` mantendo leitura retrocompatível de `"1.0"`. | ✅ Concluído | Aprovado no Gate |
| `T17` | **T3 — Camada `application` & CLI (`DEC-010`):** | ✅ Concluído | Aprovado no Gate |
| `T18` | `application/quality_gate.py` (`evaluate`, `history`, `list_profiles`). | ✅ Concluído | Aprovado no Gate |
| `T19` | Integração fina na CLI após aprovação da `ADR-007` (`gate {profiles, evaluate --inspect --stay-open, history}`). | ✅ Concluído | Aprovado no Gate |
| `T20` | **T4 — Testes dos 12 cenários obrigatórios (Python 3.12 e 3.14, WSL2 e Windows NTFS):** | ✅ Concluído | Aprovado no Gate |
| `T21` | Cenário 1: JPEG derivado íntegro e menor (`passed` + `beneficial`). | ✅ Concluído | Aprovado no Gate |
| `T22` | Cenário 2: Derivado maior porém íntegro (`passed` + `worse`). | ✅ Concluído | Aprovado no Gate |
| `T23` | Cenário 3: HEIC HDR com perda de profundidade de cor (`rejected`). | ✅ Concluído | Aprovado no Gate |
| `T24` | Cenário 4: Display P3 → sRGB indevido (`rejected`). | ✅ Concluído | Aprovado no Gate |
| `T25` | Cenário 5: GPS ausente quando obrigatório (`rejected`). | ✅ Concluído | Aprovado no Gate |
| `T26` | Cenário 6: `EXIF:Orientation` normalizada corretamente (`passed`). | ✅ Concluído | Aprovado no Gate |
| `T27` | Cenário 7: `Live Photo` sem `MOV` (`rejected`). | ✅ Concluído | Aprovado no Gate |
| `T28` | Cenário 8: `Motion Photo` achatada (`rejected`). | ✅ Concluído | Aprovado no Gate |
| `T29` | Cenário 9: GIF/WebP animado reduzido a 1 frame (`rejected`). | ✅ Concluído | Aprovado no Gate |
| `T30` | Cenário 10: Propriedade não suportada pelo adaptador (`review_required`). | ✅ Concluído | Aprovado no Gate |
| `T31` | Cenário 11: Original ou candidato corrompido (`rejected`). | ✅ Concluído | Aprovado no Gate |
| `T32` | Cenário 12: Reavaliação com perfil diferente preserva histórico anterior. | ✅ Concluído | Aprovado no Gate |
| `T33` | Guardrail: zero mutação em originais, Blobs, Locations ou proveniência. | ✅ Concluído | Aprovado no Gate |
| `T34` | **Item 34 — Reconciliação formal de encerramento do MVP (`Decisão A`):** validação operacional de `hdr_strict` com amostra real HEIC 10-bit HDR/Display P3 **NÃO foi concluída**; transferida formalmente para **`M1` (`TD-002`, `OPEN`)**, juntamente com a calibração oficial (`TD-001`, `OPEN`). `hdr_strict` permanece **fail-closed e NÃO OPERACIONAL**. | ✅ Concluído | Aprovado no Gate |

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

---

## 6. Rastreabilidade e Arquivamento de Artefatos

Com a geração deste Evidence Record, os artefatos de trabalho da `ADR-008` foram promovidos e arquivados:

* **ADR Primária:** [`docs/adr/archive/ADR-008.md`](./archive/ADR-008.md)
* **Blueprint:** [`docs/adr/archive/ADR-008-BP.md`](./archive/ADR-008-BP.md)
* **Checklist TODO:** [`docs/adr/archive/ADR-008-TODO.md`](./archive/ADR-008-TODO.md)
* **Implementation Plan:** [`docs/adr/archive/ADR-008-PI.md`](./archive/ADR-008-PI.md)

---

## 7. Certificado Algorítmico de Fechamento

```text
[CERTIFICADO DE IMPLEMENTAÇÃO E GOVERNANÇA]
ADR: ADR-008
DATA: 2026-12-21
HASH DE VALIDAÇÃO: 99E311B1DE2EBFF1
GATEKEEPER: synpraxis/toolbox/adr_janitor.py (spx adr archive)
VEREDITO: DECISION SET CONSOLIDADO COM SUCESSO
```
