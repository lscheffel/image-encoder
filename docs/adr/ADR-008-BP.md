---
adr_ref: ADR-008
title: "Blueprint — Quality Gate Operacional Independente do Encoder"
depends_on: [ADR-002, ADR-003, ADR-004, ADR-007]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008, DEC-009, DEC-010, DEC-011]
---

# ADR-008-BP: Blueprint — Quality Gate Operacional

## 1. Arquitetura e Fronteiras

```mermaid
flowchart TD
    CLI["cli/ (futuro — ADR-007)"] --> APP["application/quality_gate.py (evaluate, history, profiles)"]
    OPT["Encoder / Ferramenta Externa / image-rotation"] -. "submete par (orig, cand)" .-> APP
    APP --> CORE["core/quality_gate/ (puro, zero-dep)"]
    CORE --> PROFILES["Declarative Profiles (versioned)"]
    CORE --> RULES["Hard Gate Rules + Soft Metric Evaluators"]
    CORE --> INSPECT["Protocol: MediaInspector (opcional)"]
    CORE --> PERC["Protocol: PerceptualMetricProvider (opcional)"]
    APP --> PERS["persistence/ (gate_evaluations v4 + vault-manifest 1.1*)"]
```

`*` *Condicional à adjudicação bilateral de `Q1`/`Q2` na [ADR-008](./ADR-008.md).*

**Invariante de pureza:** `core/quality_gate/` não executa encoders, não escreve arquivos de mídia, não exclui originais e não importa bibliotecas gráficas obrigatórias.

---

## 2. Contrato de Entrada & Saída

### 2.1 `QualityGateRequest`
- `asset_id: str` (UUIDv7)
- `original_blob_sha256: str`
- `candidate_blob_sha256: str`
- `derivation_id: str | None`
- `profile_id: str` e `profile_version: str`
- `original_path: Path | None` / `candidate_path: Path | None` *(somente leitura para adaptadores)*
- `external_evidence: dict[str, Any]` *(ex.: `fallback_reason` vindo de `image-rotation`, `ADR-006`)*

### 2.2 `MediaInspectionFact` (saída de `MediaInspector`)
- `format`, `decode_ok: bool`, `width`, `height`, `effective_orientation`
- `bit_depth`, `is_hdr`, `color_space` / `transfer` / `primaries`, `icc_profile_name`
- `has_exif_datetime_original`, `exif_datetime_original`, `has_gps`, `gps_summary`
- `frame_count`, `is_animated`, `is_motion_photo`, `compound_components_present`
- `inspector_name`, `inspector_version`, `supported_properties: frozenset[str]`
- *(Qualquer propriedade ausente de `supported_properties` é tratada explicitamente como `unknown` → nunca aprovação silenciosa.)*

### 2.3 `GateEvaluationRecord` (saída imutável)
- **`hard_gates[].status`** usa exatamente **4 estados** (`R-02`): `pass | fail | unknown | not_applicable`.
  - `not_applicable` ≠ `unknown`: um JPEG SDR recebe `not_applicable` para HDR; um HEIC HDR sem adaptador capaz de ler profundidade de bits recebe `unknown` (`review_required`).
- **`original_validity`** (`R-03`) é avaliada **independentemente** do candidato: `valid | corrupt | uninspectable`. Origem inválida/não inspecionável exige `review_required` (ou `rejected` por `decode_failed_original`) sem destruir nem alterar o original histórico.
- **`soft_metrics.perceptual`** (`R-04`) é estritamente complementar: pontuação excelente **nunca** compensa perda de GPS, HDR, profundidade de bits, componentes de Live Photo, metadados ou animações.

```json
{
  "evaluation_id": "0195...",
  "asset_id": "0195...",
  "derivation_id": "0195...",
  "original_blob_sha256": "...",
  "candidate_blob_sha256": "...",
  "profile_id": "hdr_strict",
  "profile_version": "1.0",
  "profile_fingerprint_sha256": "...",
  "rules_version": "qg-rules-1.0",
  "original_validity": "valid",
  "adapters_used": [
    { "name": "null-or-external-inspector", "version": "0.0.0", "role": "inspector" }
  ],
  "hard_gates": [
    { "rule": "decode_integrity", "requirement": "required", "status": "pass", "reason_code": null },
    { "rule": "color_profile_preservation", "requirement": "required", "status": "unknown", "reason_code": "inspector_capability_missing" },
    { "rule": "multiframe_animation", "requirement": "not_applicable", "status": "not_applicable", "reason_code": null }
  ],
  "soft_metrics": {
    "original_bytes": 5000000,
    "candidate_bytes": 1200000,
    "savings_bytes": 3800000,
    "savings_pct": 76.0,
    "bpp": null,
    "perceptual": null
  },
  "integrity_verdict": "review_required",
  "efficiency_verdict": "beneficial",
  "reason_codes": ["inspector_capability_missing"],
  "evaluated_at": "2026-12-20T02:20:00+00:00"
}
```

### 2.4 Matriz Completa de Agregação & Regras (`Corr. C`)

Combinações válidas de `requirement` (`required | optional | not_applicable`) × `status` (`pass | fail | unknown | not_applicable`):

| Obrigatoriedade | Resultado | Efeito no veredicto |
| :--- | :--- | :--- |
| `required` | `pass` | Prossegue |
| `required` | `fail` | **`rejected`** |
| `required` | `unknown` | **`review_required`** |
| `optional` | `pass` | Registro informativo (não bloqueante) |
| `optional` | `fail` | Registro não bloqueante |
| `optional` | `unknown` | Registro não bloqueante, com ressalva explícita (`warning`) |
| `not_applicable` | `not_applicable` | Ignorado na agregação |

**Combinações contraditórias → erro explícito (`ProfileOrEvaluationContractError`), nunca interpretação silenciosa:**
- `required` × `not_applicable` → erro (regra obrigatória não pode declarar não aplicabilidade na avaliação sem revisão do perfil).
- `optional` × `not_applicable` → erro.
- `not_applicable` × (`pass` | `fail` | `unknown`) → erro.

**Agregação determinística:**
1. Validar todas as combinações contra a matriz acima (falhar rápido se houver contradição).
2. Se **qualquer** regra `required` tiver `status == "fail"` (ou `original_validity == "corrupt"`) → `integrity_verdict = "rejected"`.
3. Senão, se **qualquer** regra `required` tiver `status == "unknown"` ou `original_validity == "uninspectable"` → `integrity_verdict = "review_required"`.
4. Senão → `integrity_verdict = "passed"`.
5. `efficiency_verdict` é calculado independentemente:
   - `original_bytes`/`candidate_bytes` indisponíveis ou `integrity_verdict == "rejected"` → `"not_evaluated"`;
   - `candidate_bytes < original_bytes` (e `>= min_savings_pct` se definido pelo perfil) → `"beneficial"`;
   - `candidate_bytes == original_bytes` → `"neutral"`;
   - `candidate_bytes > original_bytes` → `"worse"`.

### 2.5 Projeção Operacional Explícita em `assets.gate_status` (`Q1`, `Corr. A`, `Ajuste B`)
Distinção formal entre três conceitos (sem adicionar colunas ou tabelas novas à `ADR-002`):
1. **Resultado histórico:** cada linha imutável em `gate_evaluations` (um `Asset` pode ter *N* avaliações válidas para diferentes candidatos ou perfis).
2. **Decisão vigente (por candidato + perfil):** definida pelo serviço consumidor no contexto da operação ativa.
3. **Projeção operacional (`assets.gate_status`):** separada em **duas operações distintas** (sem booleano genérico `update_asset_projection=True`):
   - `evaluate(request) -> GateEvaluationRecord`: apenas avalia e persiste a avaliação imutável; **nunca** altera `assets.gate_status`.
   - `project_evaluation(evaluation_id, projection_context) -> ProjectionResult`: exige referência explícita ao `evaluation_id`, identifica o `Asset` correspondente, exige autorização explícita do consumidor (`authorized_by`, `active_candidate_blob_sha256`, `applicable_profile_id`, `applicable_profile_version`), **registra a transição de projeção no journal durável** (referenciando `evaluation_id`) e atualiza `assets.gate_status`.
   - **Proibido** selecionar automaticamente a avaliação cronologicamente mais recente.
   - **Proibido** alterar o histórico imutável de `gate_evaluations`.
   - Mapeamento: `passed → approved`, `rejected → gate_rejected`, `review_required → review_required`; `pending` = não avaliado; **`copied_original`** é estritamente proibido ao Quality Gate (exclusivo do consumidor).

**Exemplo ilustrativo — Asset com múltiplas derivações e avaliações:**
- `Asset A` (`live_photo` HDR) possui `orig` (`HEIC 10-bit`), derivação `D1` (`edited`) e derivação `D2` (`optimized AVIF 8-bit`).
- Três avaliações válidas coexistem em `gate_evaluations`:
  1. `E1` (`D1`, perfil `hdr_strict@1.0`) → `passed` (`t = 10:00`)
  2. `E2` (`D2`, perfil `hdr_strict@1.0`) → `rejected` (`bit_depth_or_hdr_loss`, `t = 10:05`)
  3. `E3` (`D2`, perfil `sdr_default@1.0`) → `passed` (`t = 10:06`)
- `evaluate(...)` apenas registra `E1`, `E2` e `E3`. Mesmo sendo `E3` a mais recente cronologicamente, o Quality Gate **não** decide sozinho que `Asset A` está `approved`. Para projetar, o serviço consumidor chama explicitamente `project_evaluation(evaluation_id="E2", projection_context={active_candidate_blob_sha256: D2, applicable_profile_id: "hdr_strict", ...})` → projeta `gate_rejected` e registra a transição no journal.

---

## 3. Matriz Declarativa de Perfis (Estrutura Conceitual)

Cada perfil versionado atribui `required | optional | not_applicable` às 11 regras base:
- `decode_integrity`
- `dimensions_and_aspect`
- `effective_orientation` *(equivalência semântica permitida: `DEC-003`)*
- `exif_datetime_original`
- `gps_metadata`
- `bit_depth`
- `hdr_characteristics`
- `color_profile_icc`
- `live_photo_components`
- `motion_photo_video`
- `multiframe_animation`

*(Valores padrão concretos de `min_savings_pct` e limiares perceptuais não são fixados nesta ADR — dependem de `ADR-001`.)*

---

## 4. Persistência, Migração `v4` e Protocolo Durável (`Q1`, `Q2`, `R-01`)

### 4.1 DDL Proposto (Migração `v4`)
- **Tabela append-only `gate_evaluations`** (autoridade histórica):
```sql
CREATE TABLE IF NOT EXISTS gate_evaluations (
    evaluation_id              TEXT PRIMARY KEY, -- UUIDv7 idempotente
    asset_id                   TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE RESTRICT,
    derivation_id              TEXT REFERENCES derivations(derivation_id) ON DELETE RESTRICT,
    original_blob_sha256       TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
    candidate_blob_sha256      TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
    profile_id                 TEXT NOT NULL,
    profile_version            TEXT NOT NULL,
    profile_fingerprint_sha256 TEXT NOT NULL, -- SHA-256 do documento canonico do perfil (R-01)
    rules_version              TEXT NOT NULL,
    original_validity          TEXT NOT NULL CHECK (
        original_validity IN ('valid', 'corrupt', 'uninspectable')
    ),
    adapters_json              TEXT NOT NULL,
    hard_gates_json            TEXT NOT NULL, -- cada item: pass | fail | unknown | not_applicable
    soft_metrics_json          TEXT NOT NULL,
    integrity_verdict          TEXT NOT NULL CHECK (
        integrity_verdict IN ('passed', 'rejected', 'review_required')
    ),
    efficiency_verdict         TEXT NOT NULL CHECK (
        efficiency_verdict IN ('beneficial', 'neutral', 'worse', 'not_evaluated')
    ),
    reason_codes_json          TEXT NOT NULL,
    evaluated_at               TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gate_evals_asset ON gate_evaluations (asset_id);
CREATE INDEX IF NOT EXISTS idx_gate_evals_pair
    ON gate_evaluations (original_blob_sha256, candidate_blob_sha256);
```
- **Extensão aditiva de `assets.gate_status` (`Q1`, `Corr. D` — verificado no DDL real de `src/image_encoder/persistence/migrations.py`):**
  - Em SQLite não é possível alterar diretamente um `CHECK` constraint.
  - Existem **6 tabelas** referenciando `assets(asset_id)` com `ON DELETE RESTRICT`: `asset_components`, `derivations`, `archive_entries`, `ingest_operations`, `asset_dedup_metadata` e `dedup_candidates(asset_a, asset_b)`.
  - Procedimento seguro obrigatório na migração `v4` (com rollback integral em caso de erro):
    1. Executar `PRAGMA foreign_keys = OFF` **fora** da transação (em SQLite o pragma é *no-op* dentro de transação — exige ajuste no executor de migração apenas quando uma migração declarar `requires_foreign_keys_off = True`).
    2. Abrir `BEGIN IMMEDIATE`.
    3. Criar `assets_new` preservando integralmente colunas, tipos, `NOT NULL` e demais `CHECK`s, ampliando apenas `gate_status CHECK (gate_status IN ('pending', 'approved', 'gate_rejected', 'review_required', 'copied_original'))`.
    4. Copiar todas as linhas: `INSERT INTO assets_new SELECT * FROM assets`.
    5. `DROP TABLE assets` e `ALTER TABLE assets_new RENAME TO assets`. *(Índices existentes residem nas tabelas filhas; não há índices/triggers próprios em `assets` no DDL v1–v3.)*
    6. Criar `gate_evaluations` e índices (`idx_gate_evals_asset`, `idx_gate_evals_pair`).
    7. Registrar `version = 4` em `schema_migrations`.
    8. Executar `PRAGMA foreign_key_check` — se retornar **qualquer** linha, disparar `ROLLBACK` explícito.
    9. Executar `COMMIT`.
    10. Restaurar `PRAGMA foreign_keys = ON` em bloco `finally`.
  - A `ADR-002` arquivada **não** é reescrita.

### 4.2 Protocolo Durável do Journal Segmentado (`Q2`, `Corr. B`)
**Autoridade lógica única:** histórico append-only de avaliações (segmentos ativos + selados em `vault-manifest.jsonl` `schema: "1.1"`). O **SQLite** é apenas projeção operacional reconstruível — nunca três fontes concorrentes.

- **Segmentação & localização durável:** arquivos append-only por lote ou teto de tamanho configurável (`evaluations-<seq>.jsonl`), armazenados em diretório local durável **independente do ciclo de vida do SQLite** (apagar/recriar `catalog.db` **nunca** apaga os segmentos).
- **Formato canônico por linha & cálculo de `record_sha256` (`Ajuste C`):**
  - JSON canônico (`sort_keys=True`, `separators=(",", ":")`, `ensure_ascii=False`, UTF-8) terminado por `\n`.
  - Tipos de registro: `gate_evaluation` (carrega `evaluation_id` UUIDv7 e payload completo incluindo `profile_fingerprint_sha256`) e `gate_projection` (referencia explicitamente o `evaluation_id` de origem e o `projection_context`).
  - **`record_sha256`:** calculado como `SHA-256` sobre os bytes UTF-8 da representação canônica do registro **excluindo o próprio campo `record_sha256`**.
- **Sequência de gravação:**
  1. Serializar linha canônica + `record_sha256` → append em segmento ativo → `flush() + os.fsync()`.
  2. Projetar no SQLite **com verificação explícita de igualdade** (nunca `ON CONFLICT DO NOTHING` cego — ver regra abaixo).
  3. Se o consumidor chamar `project_evaluation(evaluation_id, projection_context)`, gravar primeiro o evento `gate_projection` no segmento ativo (`fsync`) e só então atualizar `assets.gate_status`.
- **Regra estrita de idempotência vs divergência (`Ajuste C`):**
  - Mesmo `evaluation_id` + **mesmo conteúdo/checksum** → reexecução idempotente (no-op seguro).
  - Mesmo `evaluation_id` + **conteúdo ou checksum diferente** → **`ManifestIntegrityError`** explícito. `ON CONFLICT DO NOTHING` **não pode** ocultar divergência de conteúdo.
- **Detecção de linha truncada / corrompida & recuperação após interrupção:**
  - **Última linha truncada/incompleta** (sem `\n` ou JSON/`record_sha256` inválido por queda durante append): **isolar o fragmento truncado** em quarentena, **preservar integralmente o prefixo válido**, **encerrar o segmento corrompido** (proibido continuar dando append após o fragmento) e **abrir novo segmento `<seq+1>`** mantendo sequência e trilha de auditoria.
  - **Corrupção em registro intermediário:** **falhar explicitamente** (`ManifestIntegrityError`); nunca pular silenciosamente registros.
- **Reconstrução completa do SQLite (nunca depende só de segmentos selados):**
  1. Ler todos os segmentos **selados** registrados em `vault-manifest.jsonl` (`schema: "1.1"`, retrocompatível com leitura de `"1.0"`).
  2. Ler todos os segmentos **ativos ainda não selados** (`evaluations-<seq>.jsonl`), validando `record_sha256` de cada linha.
  3. Processar conjuntamente **`gate_evaluation`** e **`gate_projection`** (referenciando `evaluation_id` específico), **deduplicando por `evaluation_id`**.
  4. Reconciliar de forma idempotente no SQLite: mesmo `evaluation_id` + mesmo conteúdo/checksum = no-op; mesmo `evaluation_id` + conteúdo/checksum diferente = **`ManifestIntegrityError`** (nunca `ON CONFLICT DO NOTHING` cego).
- **Fronteiras de falha:**
  - *Falha entre journal e SQLite:* registro íntegro já está no segmento ativo → reconciliação re-projeta no SQLite.
  - *Falha entre SQLite e selamento do manifesto:* segmento ativo ainda não selado **não é descartado** → reconstrução lê do segmento ativo e o selamento posterior pode ser repetido.
- **Limite explícito de garantia:** `record_sha256` protege contra **corrupção acidental** (queda/bit-rot/truncamento); **não** constitui imutabilidade criptográfica contra adulteração maliciosa por agente com acesso de escrita ao disco (sem assinatura digital / âncora externa no v1).

---

## 5. Fronteira com `application` e `cli` (`ADR-007`, `Ajuste A`)

- Serviço proposto: `image_encoder.application.quality_gate` (`evaluate`, `project_evaluation`, `history`, `list_profiles`).
- **Semântica formal de `ok`, `integrity_verdict` e `exit_code` (mesmo envelope JSON da `ADR-007`):**

| Resultado | `ok` | `exit_code` | Observação |
| :--- | :---: | :---: | :--- |
| `passed` | `true` | `0` | Avaliação concluída e aprovada |
| `rejected` | `true` | `1` | Execução bem-sucedida; motivos em `data.reason_codes[]` (**nunca** em `errors[]`) |
| `review_required` | `true` | `1` | Execução bem-sucedida; motivos em `data.reason_codes[]` (**nunca** em `errors[]`) |
| Erro de uso (perfil inválido, args) | `false` | `2` | Detalhe em `errors[]` |
| Falha de integridade operacional (`ManifestIntegrityError`, checksum, divergência de `evaluation_id`) | `false` | `3` | Detalhe em `errors[]` |
| Falha ambiental / volume / adaptador obrigatório indisponível | `false` | `4` | Detalhe em `errors[]` |
| Interrupção (`SIGINT`) | `false` | `130` | Estado preservado para retomada |

- `ok` representa **sucesso da execução**; `integrity_verdict` representa **decisão do Quality Gate**; `exit_code` oferece sinalização adequada para automação de shell. Não há envelope concorrente.
