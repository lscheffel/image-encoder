# ADR Archive Janitor Report (20261220_021840)

## 1. Ações Requeridas (Anomalias Detectadas)

- UNRESOLVED_DEPENDENCY: ADR-008 depende de ADR-004 que ainda não possui ER consolidado.
- UNRESOLVED_DEPENDENCY: ADR-008 depende de ADR-007 que ainda não possui ER consolidado.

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
- **ADR-008**: **T0 — Pré-requisitos de adjudicação:**
- **ADR-008**: Resolver `Q1` (`assets.gate_status` vs `'review_required'`).
- **ADR-008**: Resolver `Q2` (migração `v4` `gate_evaluations` + `vault-manifest.jsonl` `1.1`).
- **ADR-008**: Resolver `Q3` (conjunto inicial de perfis declarativos do MVP).
- **ADR-008**: Resolver `Q4` (extensão CLI `gate` na `ADR-007`).
- **ADR-008**: Resolver `Q5` (onde vive a política de descarte quando `efficiency_verdict = worse`).
- **ADR-008**: **T1 — Modelos & Protocolos puros (`core/quality_gate/`, zero-dep):**
- **ADR-008**: `contracts.py` (`QualityGateRequest`, `MediaInspectionFact`, `GateEvaluationRecord`, `HardGateResult`, `SoftMetrics`, `MediaInspector`, `PerceptualMetricProvider`).
- **ADR-008**: `profiles.py` (schema declarativo versionado: `required | optional | not_applicable`).
- **ADR-008**: `rules.py` (11 regras base + equivalência semântica de orientação + agregação determinística `passed | rejected | review_required` e `efficiency_verdict`).
- **ADR-008**: **T2 — Persistência & Manifesto (`DEC-009`):**
- **ADR-008**: Migração `v4` (`gate_evaluations` append-only).
- **ADR-008**: Atualização de `export_vault_manifest` / `rebuild_from_manifests` para `schema: "1.1"` mantendo leitura de `"1.0"`.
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
