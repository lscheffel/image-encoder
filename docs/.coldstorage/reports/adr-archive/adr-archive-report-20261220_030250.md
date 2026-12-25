# ADR Archive Janitor Report (20261220_030250)

## 1. Ações Requeridas (Anomalias Detectadas)

- UNRESOLVED_DEPENDENCY: ADR-008 depende de ADR-004 que ainda não possui ER consolidado.
- UNRESOLVED_DEPENDENCY: ADR-008 depende de ADR-007 que ainda não possui ER consolidado.
- UNRESOLVED_DEPENDENCY: ADR-009 depende de ADR-006 que ainda não possui ER consolidado.
- UNRESOLVED_DEPENDENCY: ADR-009 depende de ADR-008 que ainda não possui ER consolidado.

## 2. Débitos Técnicos Registrados (tech-debt-registry.json)

Nenhum registro estruturado em `docs/governance/tech-debt-registry.json`.


## 3. Débitos Técnicos Consolidados dos TODOs

> Tarefas pendentes extraídas dos TODOs (desduplicadas por similaridade, excluindo rascunhos e congeladas).

- **ADR-007**: **T1 — Contratos da camada `application` (`DEC-001`, `DEC-003`, `DEC-005`):**
- **ADR-007**: Criar `src/image_encoder/application/contracts.py` (`ExitCode`, `CommandResult`, `CommandError`, `ProgressCallback`).
- **ADR-007**: **T2 — Serviços de Aplicação (`DEC-001`, `DEC-004`, `DEC-007`):**
- **ADR-007**: `doctor.py` (diagnóstico de runtime, binários externos, pHash opcional e catálogo opcional).
- **ADR-007**: `catalog.py` (`scan`, `status`, `reconcile` com `--dry-run`).
- **ADR-007**: `ingest.py` (`run`, `resume` para `IN → WORK → OUT` com `--dry-run`).
- **ADR-007**: `dedup.py` (`exact`, `cross-format`, `perceptual` com limiares explícitos e `--dry-run`).
- **ADR-007**: `archive.py` (`plan`, `create`, `verify` sem SQLite, `reconcile` com `--dry-run`).
- **ADR-007**: `ledger.py` (`verify`, `export`, `rebuild` com `--dry-run`).
- **ADR-007**: **T3 — Camada CLI `argparse` zero-dep (`DEC-002`, `DEC-006`):**
- **ADR-007**: Criar `src/image_encoder/cli/render.py` (`stdout` JSON/text, `stderr` progresso/erros).
- **ADR-007**: Criar `src/image_encoder/cli/main.py` expondo toda a árvore de comandos.
- **ADR-007**: Registrar `[project.scripts] image-encoder = "image_encoder.cli.main:main"` em `pyproject.toml`.
- **ADR-007**: **T4 — Guardrail de fronteira arquitetural (`DEC-001`, `DEC-009`):**
- **ADR-007**: Teste AST garantindo que `src/image_encoder/cli/` não importa `sqlite3` nem `LedgerRepository`.
- **ADR-007**: **T5 — Testes end-to-end da CLI (POSIX + Windows NTFS):**
- **ADR-007**: `doctor` em JSON e text.
- **ADR-007**: Fluxo completo: `ingest run` → `catalog status` → `dedup exact/cross-format/perceptual` → `archive plan/create/verify (sem SQLite)` → `ledger export/verify/rebuild`.
- **ADR-007**: Cobertura de `--dry-run` (zero side-effects), códigos de saída (`0`, `1`, `2`, `3`, `4`) e `stderr` isolado do `stdout` JSON.
- **ADR-007**: Verificação em **Python 3.12 e 3.14** (WSL2 e Windows NTFS), `ruff` e `mypy --strict`.
- **ADR-008**: **T1 — Modelos & Protocolos puros (`core/quality_gate/`, zero-dep):**
- **ADR-008**: `contracts.py` (`QualityGateRequest`, `MediaInspectionFact`, `GateEvaluationRecord`, `original_validity`, `profile_fingerprint_sha256`, 4 estados `pass | fail | unknown | not_applicable`).
- **ADR-008**: `profiles.py` (4 perfis versionados/imutáveis com cálculo SHA-256 canônico do documento do perfil, `R-01`).
- **ADR-008**: `rules.py` (11 regras base, matriz completa `obrigatoriedade × resultado` rejeitando contradições `Corr. C`, equivalência semântica de orientação, validade independente da origem `R-03`, métricas perceptuais complementares `R-04` e agregação determinística).
- **ADR-008**: **T2 — Persistência `v4`, Journal Segmentado & Manifesto `1.1` (`Q1`, `Q2`, `Corr. B`, `Corr. D`):**
- **ADR-008**: Migração `v4` com reconstrução controlada de `assets` (`PRAGMA foreign_keys = OFF` fora da transação, `BEGIN IMMEDIATE`, `assets_new`, cópia, swap, `PRAGMA foreign_key_check`, `COMMIT`, `foreign_keys = ON`) preservando dados, as 6 FKs `ON DELETE RESTRICT` e rollback integral.
- **ADR-008**: Teste específico da migração `v3 → v4` com **registros reais populados nas 6 tabelas dependentes** (`asset_components`, `derivations`, `archive_entries`, `ingest_operations`, `asset_dedup_metadata`, `dedup_candidates`) — nunca apenas banco vazio — verificando preservação de dados, índices/constraints, `PRAGMA foreign_key_check`, rollback em falha induzida, restauração de `PRAGMA foreign_keys = ON` no caminho normal e excepcional e novo valor `'review_required'`.
- **ADR-008**: Journal segmentado append-only (`evaluations-<seq>.jsonl` em diretório independente da vida do SQLite, JSON canônico com `record_sha256` excluindo o próprio campo + `fsync`) **antes** da projeção no SQLite, verificando igualdade em conflito de `evaluation_id` (`ManifestIntegrityError` em divergência — nunca `ON CONFLICT DO NOTHING` cego), isolamento de linha final truncada + abertura de `<seq+1>`, erro explícito em corrupção intermediária, reconstrução lendo **selados + ativos** e proibição de descartar segmentos não selados.
- **ADR-008**: Separar `evaluate(request) -> GateEvaluationRecord` de `project_evaluation(evaluation_id, projection_context) -> ProjectionResult` (registro `gate_projection` no journal referenciando `evaluation_id`; nunca por mais recente cega e nunca gravando `copied_original`).
- **ADR-008**: Atualização de `export_vault_manifest` / `rebuild_from_manifests` para `schema: "1.1"` mantendo leitura retrocompatível de `"1.0"`.
- **ADR-008**: **T3 — Camada `application` & CLI (`DEC-010`):**
- **ADR-008**: `application/quality_gate.py` (`evaluate`, `history`, `list_profiles`).
- **ADR-008**: Integração fina na CLI após aprovação da `ADR-007`.
- **ADR-008**: **T4 — Testes dos 12 cenários obrigatórios (Python 3.12 e 3.14, WSL2 e Windows NTFS):**
- **ADR-008**: Cenário 1: JPEG derivado íntegro e menor (`passed` + `beneficial`).
- **ADR-008**: Cenário 2: Derivado maior porém íntegro (`passed` + `worse`).
- **ADR-008**: Cenário 3: HEIC HDR com perda de profundidade de cor (`rejected`).
- **ADR-008**: Cenário 4: Display P3 → sRGB indevido (`rejected`).
- **ADR-008**: Cenário 5: GPS ausente quando obrigatório (`rejected`).
- **ADR-008**: Cenário 6: `EXIF:Orientation` normalizada corretamente (`passed`).
- **ADR-008**: Cenário 7: `Live Photo` sem `MOV` (`rejected`).
- **ADR-008**: Cenário 8: `Motion Photo` achatada (`rejected`).
- **ADR-008**: Cenário 9: GIF/WebP animado reduzido a 1 frame (`rejected`).
- **ADR-008**: Cenário 10: Propriedade não suportada pelo adaptador (`review_required`).
- **ADR-008**: Cenário 11: Original ou candidato corrompido (`rejected`).
- **ADR-008**: Cenário 12: Reavaliação com perfil diferente preserva histórico anterior.
- **ADR-008**: Guardrail: zero mutação em originais, Blobs, Locations ou proveniência.
- **ADR-009**: **T0 — Adjudicação bilateral da `ADR-009`:**
- **ADR-009**: Confirmar aprovação `PROPOSED → ACCEPTED`.
- **ADR-009**: Confirmar modelo inicial de execução do plugin (**B** CLI JSON out-of-process vs **C** API/IPC futura).
- **ADR-009**: Confirmar se haverá adaptador nativo no repositório `image-rotation` ou apenas adaptador externo no `image-encoder` no v1.
- **ADR-009**: **T1 — Modelos, validação de schema & descritor de plugin (`handoff.json` `1.0`):**
- **ADR-009**: `HandoffManifest`, `HandoffItem` (`image_encoder_asset_id` + `image_rotation_asset_id` separados), `HandoffReturn`, `HandoffState` em `core/handoff/` (zero deps).
- **ADR-009**: Descritor conceitual do plugin (`plugin_id`, `plugin_version`, `core_compatibility_range`, `host_compatibility_range`) reutilizando `doctor` para *capability discovery*.
- **ADR-009**: Serialização preservando campos desconhecidos (*forward-compatible*).
- **ADR-009**: Transições de estado válidas e rejeição de transições ilegais (`stale` não sobrescreve derivação recente).
- **ADR-009**: **T2 — Adaptador de aplicação (`application/handoff.py`):**
- **ADR-009**: `dispatch_batch()` copiando via `transfer.py` (`fsync` + verificação) e gravando `handoff.json` atômico.
- **ADR-009**: `ingest_returns()` verificando `source_blob_sha256_echo`, criando novo `Blob` + `Derivation(kind="edited")`, preservando `fallback_reason`.
- **ADR-009**: Submissão automática opcional do retorno ao Quality Gate (`ADR-008`) com `external_evidence`.
- **ADR-009**: **T3 — Testes (Python 3.12 e 3.14, WSL2 e Windows NTFS):**
- **ADR-009**: Round-trip completo simulando saída com sufixo `-rotated` / `-edited`.
- **ADR-009**: Reexecução idempotente (`request_id` + mesmo `result_blob_sha256`).
- **ADR-009**: Divergência de `result_blob_sha256` ou `source_blob_sha256_echo` → erro explícito.
- **ADR-009**: Retorno de solicitação `stale` não contamina derivação mais recente.
- **ADR-009**: `fallback_reason = PROCESSING_RECIPE_V2_PIXEL_REENCODE` repassado ao Quality Gate.
- **ADR-009**: Zero alteração em originais.
