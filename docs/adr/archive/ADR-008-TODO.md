---
adr_ref: ADR-008
title: "TODO — Quality Gate Operacional Independente do Encoder"
depends_on: [ADR-002, ADR-003, ADR-004, ADR-007]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008, DEC-009, DEC-010, DEC-011]
---

# ADR-008-TODO: Checklist de Implementação

> **Status:** `ACCEPTED` — **Fases 4B, 4B.5 e 4B.6 concluídas e validadas** em WSL2 e Windows NTFS (Python `3.12` e `3.14`). `hdr_strict` permanece não operacional até validação com amostra real HEIC 10-bit HDR (`ADR-001`).

- [x] **T0 — Adjudicação bilateral (`Q1`–`Q5`):**
  - [x] `Q1` — Adicionar `'review_required'` em `assets.gate_status` via migração `v4` (`copied_original` proibido ao Gate).
  - [x] `Q2` — Tabela `gate_evaluations` append-only + `vault-manifest.jsonl` `1.1` com protocolo durável antes da projeção SQLite.
  - [x] `Q3` — 4 perfis declarativos aprovados no MVP (`sdr_default`, `hdr_strict`, `screenshot_ui`, `compound_protected`).
  - [x] `Q4` — Comandos CLI como extensão aditiva da `ADR-007` após sua aprovação.
  - [x] `Q5` — Descarte de candidato com `efficiency_verdict = worse` exclusivo do serviço consumidor.
- [x] **T1 — Modelos & Protocolos puros (`core/quality_gate/`, zero-dep):**
  - [x] `contracts.py` (`QualityGateRequest`, `MediaInspectionFact`, `GateEvaluationRecord`, `original_validity`, `profile_fingerprint_sha256`, 4 estados `pass | fail | unknown | not_applicable`).
  - [x] `profiles.py` (4 perfis versionados/imutáveis com cálculo SHA-256 canônico do documento do perfil, `R-01`).
  - [x] `rules.py` (11 regras base, matriz completa `obrigatoriedade × resultado` rejeitando contradições `Corr. C`, equivalência semântica de orientação, validade independente da origem `R-03`, métricas perceptuais complementares `R-04` e agregação determinística).
- [x] **T2 — Persistência `v4`, Journal Segmentado & Manifesto `1.1` (`Q1`, `Q2`, `Corr. B`, `Corr. D`):**
  - [x] Migração `v4` com reconstrução controlada de `assets` (`PRAGMA foreign_keys = OFF` fora da transação, `BEGIN IMMEDIATE`, `assets_new`, cópia, swap, `PRAGMA foreign_key_check`, `COMMIT`, `foreign_keys = ON`) preservando dados, as 6 FKs `ON DELETE RESTRICT` e rollback integral.
  - [x] Teste específico da migração `v3 → v4` com **registros reais populados nas 6 tabelas dependentes** (`asset_components`, `derivations`, `archive_entries`, `ingest_operations`, `asset_dedup_metadata`, `dedup_candidates`) — nunca apenas banco vazio — verificando preservação de dados, índices/constraints, `PRAGMA foreign_key_check`, rollback em falha induzida, restauração de `PRAGMA foreign_keys = ON` no caminho normal e excepcional e novo valor `'review_required'`.
  - [x] Journal segmentado append-only (`evaluations-<seq>.jsonl` em diretório independente da vida do SQLite, JSON canônico com `record_sha256` excluindo o próprio campo + `fsync`) **antes** da projeção no SQLite, verificando igualdade em conflito de `evaluation_id` (`ManifestIntegrityError` em divergência — nunca `ON CONFLICT DO NOTHING` cego), isolamento de linha final truncada + abertura de `<seq+1>`, erro explícito em corrupção intermediária, reconstrução lendo **selados + ativos** e proibição de descartar segmentos não selados.
  - [x] Separar `evaluate(request) -> GateEvaluationRecord` de `project_evaluation(evaluation_id, projection_context) -> ProjectionResult` (registro `gate_projection` no journal referenciando `evaluation_id`; nunca por mais recente cega e nunca gravando `copied_original`).
  - [x] Atualização de `export_vault_manifest` / `rebuild_from_manifests` para `schema: "1.1"` mantendo leitura retrocompatível de `"1.0"`.
- [x] **T3 — Camada `application` & CLI (`DEC-010`):**
  - [x] `application/quality_gate.py` (`evaluate`, `history`, `list_profiles`).
  - [x] Integração fina na CLI após aprovação da `ADR-007` (`gate {profiles, evaluate --inspect --stay-open, history}`).
- [x] **T4 — Testes dos 12 cenários obrigatórios (Python 3.12 e 3.14, WSL2 e Windows NTFS):**
  - [x] Cenário 1: JPEG derivado íntegro e menor (`passed` + `beneficial`).
  - [x] Cenário 2: Derivado maior porém íntegro (`passed` + `worse`).
  - [x] Cenário 3: HEIC HDR com perda de profundidade de cor (`rejected`).
  - [x] Cenário 4: Display P3 → sRGB indevido (`rejected`).
  - [x] Cenário 5: GPS ausente quando obrigatório (`rejected`).
  - [x] Cenário 6: `EXIF:Orientation` normalizada corretamente (`passed`).
  - [x] Cenário 7: `Live Photo` sem `MOV` (`rejected`).
  - [x] Cenário 8: `Motion Photo` achatada (`rejected`).
  - [x] Cenário 9: GIF/WebP animado reduzido a 1 frame (`rejected`).
  - [x] Cenário 10: Propriedade não suportada pelo adaptador (`review_required`).
  - [x] Cenário 11: Original ou candidato corrompido (`rejected`).
  - [x] Cenário 12: Reavaliação com perfil diferente preserva histórico anterior.
  - [x] Guardrail: zero mutação em originais, Blobs, Locations ou proveniência.
- [x] **Item 34 — Reconciliação formal de encerramento do MVP (`Decisão A`):** validação operacional de `hdr_strict` com amostra real HEIC 10-bit HDR/Display P3 **NÃO foi concluída**; transferida formalmente para **`M1` (`TD-002`, `OPEN`)**, juntamente com a calibração oficial (`TD-001`, `OPEN`). `hdr_strict` permanece **fail-closed e NÃO OPERACIONAL**.
