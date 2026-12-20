---
adr_ref: ADR-008
title: "Plano de Implementação — Quality Gate Operacional"
depends_on: [ADR-002, ADR-003, ADR-004, ADR-007]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008, DEC-009, DEC-010, DEC-011]
---

# ADR-008-PI: Plano de Implementação Incremental

> **Pré-condição:** `Q1`–`Q5` e `R-01`–`R-04` incorporados. `ADR-008` permanece `PROPOSED` — nenhuma etapa de código deve iniciar antes da promoção formal para `ACCEPTED`.

## 1. Estratégia Incremental

### Etapa 1 — Núcleo puro de avaliação (zero-dep)
1. Implementar `contracts.py`, `profiles.py` (4 perfis com `profile_fingerprint_sha256` canônico, `R-01`) e `rules.py` (4 estados `pass | fail | unknown | not_applicable`, validade independente da origem `R-03` e métricas perceptuais estritamente complementares `R-04`) em `src/image_encoder/core/quality_gate/`.
2. Usar `FakeMediaInspector` exclusivamente em testes unitários para cobrir os 12 cenários obrigatórios **sem** introduzir dependências externas (`Pillow`, `FFmpeg`, `ExifTool`, etc.).
3. Garantir agregação determinística separando `integrity_verdict`, `efficiency_verdict` e decisão operacional do consumidor (`Q5`).

### Etapa 2 — Persistência `v4`, Journal Segmentado & Manifesto `1.1`
1. Adicionar migração `v4` reconstruindo `assets` com segurança no SQLite (`PRAGMA foreign_keys = OFF` fora da transação, `BEGIN IMMEDIATE`, `PRAGMA foreign_key_check` antes de `COMMIT`, `foreign_keys = ON` no `finally`) para incluir `'review_required'`, preservando as 6 FKs `ON DELETE RESTRICT` e criando `gate_evaluations` append-only (`Corr. D`).
2. Implementar journal segmentado (`evaluations-<seq>.jsonl`, JSON canônico + `record_sha256` por linha + `fsync`) **antes** da projeção idempotente no SQLite, incluindo detecção/quarentena de linha final truncada e reconciliação pós-falha sem descartar segmentos não selados (`Corr. B`).
3. Aplicar regra de projeção explícita em `assets.gate_status` (`Corr. A` — sem "mais recente cega" e sem `copied_original`).
4. Atualizar exportação e reconstrução de `vault-manifest.jsonl` para `schema: "1.1"` mantendo leitura retrocompatível de `"1.0"`.
5. Validar em **Python 3.12 e 3.14** (WSL2 e Windows NTFS): migração `v3 → v4` + rollback, linha truncada no journal, queda entre journal e SQLite, matriz de contradições (`Corr. C`) e reconstrução completa sem SQLite anterior.

### Etapa 3 — Serviço `application/quality_gate.py` & CLI
1. Expor `evaluate`, `history` e `list_profiles` na camada `application` (`ADR-007`).
2. Integrar subcomando `gate` na CLI (apenas se aprovado em `Q4`) sem lógica de negócio na camada de terminal.

### Etapa 4 — Adaptadores concretos (fora do escopo inicial)
- Escolha e validação de adaptadores reais (`exiftool`, `ffprobe`, `pillow-heif`, etc.) ficam condicionadas a ADR/tarefa própria e, para calibração de limiares perceptuais, ao descongelamento da [ADR-001](./frozen/ADR-001.md).

## 2. Riscos e Mitigações

| Risco | Mitigação |
| :--- | :--- |
| Acoplamento acidental a um encoder ou lib gráfica | Protocolos `MediaInspector`/`PerceptualMetricProvider` + testes com zero runtime deps. |
| Aprovação silenciosa quando adaptador não inspeciona HDR/GPS | Regra explícita *fail-closed*: propriedade `unknown` obrigatória força `review_required`. |
| Sobrescrita de histórico ao mudar perfil | Tabela `gate_evaluations` append-only indexada por `evaluation_id` UUIDv7. |
| Confundir perda de eficiência com corrupção | Campos separados: `integrity_verdict` vs `efficiency_verdict`. |
