---
bilateral:
  schema: "1.1"
  protocol_version: "2.3.0"
  mode: "AUTO"
  role: "CONSOLIDATOR"
artifact: plano-acao-bilateral-garimpo
object: "Gestor local do ciclo de vida de acervos multimidia (image-encoder)"
date: "2026-12-20"
status: "baseline-consolidada-aguardando-evidencia-externa"
evidence_basis:
  - "inventario-acervo-2026-12-17.ps1 (baseline experimental)"
  - "converter-lote-resumivel-v2-2026-12-17.ps1 (baseline experimental)"
  - "Garimpo Rodadas 1, 2 e 3 + Revisoes Bilaterais (REEVALUATOR / TAKER / REEVALUATOR)"
---

# Plano de Ação — Gestor Local de Acervos Multimídia (`image-encoder`)

> **Tese arquitetural:** O projeto não é um conversor de imagens com funcionalidades extras, mas um **sistema local de gestão do ciclo de vida de acervos multimídia**, no qual conversão e dimensionamento em lote são operações subordinadas a identidade, proveniência, evidência e reversibilidade.

---

## 1. Baseline Consolidada (Garimpo R1–R3 + Bilateral `T-01`..`T-08`)

### 1.1 Os 7 Invariantes de Domínio

1. **Imutabilidade do `Blob`:** Um `Blob` identificado por `SHA-256` nunca é sobrescrito; toda edição ou otimização gera novo `Blob` ligado por aresta de derivação (DAG).
2. **Identidade independente de caminho:** `Location` persiste `(volume_guid, relative_path)`; letras de unidade Windows (`E:\`, `G:\`) são aliases mutáveis de exibição.
3. **Promoção só com evidência:** Nenhum arquivo sai de `staging` ou entra em `eligible_for_purge` sem `SHA-256` gravado e `Hard Gate` aprovado.
4. **Proteção de compostos e dinâmicos:** `Live Photos` (Apple `HEIC`+`MOV`), `Motion Photos` (Android, vídeo embutido via XMP/trailer) e imagens animadas não são achatadas nem separadas automaticamente.
5. **Reversibilidade / isolamento de falha:** A falha ou rejeição de um derivado *nunca* apaga o `Original` nem interrompe o restante do lote.
6. **Autoridade única de estado:** `SQLite (WAL)` atua como superfície transacional ativa durante lotes (segura para workers paralelos e crash-recovery); `vault-manifest.jsonl` imutável (append-only, checksumado) sela lotes arquivados para portabilidade e reconstrução.
7. **Atomicidade intra-volume:** O arquivo `.partial` final é gravado no mesmo volume de destino antes do `rename` atômico.

### 1.2 Modelo Conceitual Mínimo

- **Entidades:** `Blob` (`sha256`, `size`, `media_info`) · `Asset` (`asset_id`, `kind`, `components[]`) · `Derivation` (`parent_blob`, `child_blob`, `kind: edited|optimized`, `recipe`, `gate_result`) · `Location` (`volume_guid`, `relative_path`, `mtime`, `last_seen_at`, `status`).
- **Estados ortogonais (6 dimensões):** `ingest_status` · `dedup_status` · `edit_status` · `encode_status` · `gate_status` · `retention_status`.
- **Quality Gate em 2 camadas:**
  - *Hard Gates (bloqueantes):* decodificação íntegra, dimensões/proporção esperadas, orientação, data de captura/GPS (se existiam), HDR/10-bit/ICC/Display P3 (se presentes), preservação de `Motion Photo` e animações multi-frame.
  - *Soft Metrics (telemetria/custo-benefício):* economia mínima %, bits-per-pixel (BPP), score perceptual.
- **Topologias configuráveis (todos os caminhos são variáveis definidas pelo usuário):**
  - Nenhum caminho (`G:\`, `E:\`, `staging`) é *hardcoded*; o perfil de execução define `in_dir`, `work_dir` *(opcional)*, `out_dir` e `archive_export_dir` *(opcional)*.
  - Modos suportados:
    - **`in → work → out`:** com *staging* intermediário (recomendado para unidades sincronizadas como Google Drive).
    - **`in → out`:** direto, sem área de *staging* separada.
    - **`work → out`:** retoma/exporta a partir de *staging* já materializado.
    - **`in → in` (sobrescrita *in-place*):** **opt-in explícito com travas de segurança** — exige `Hard Gate` aprovado, escrita `.partial` + `rename` atômico no mesmo volume e confirmação/recibo de backup prévio (ou aceite explícito de irreversibilidade).
- **Camadas de armazenamento & `external_cold_archive` real (`T-02` resolvido):**
  - `local_vault` (opcional): retenção operacional local antes da purga.
  - `external_cold_archive` (fluxo real do operador): **empacotamento fragmentado (sharded ZIPs)** — ex.: lotes de **300 MB** (`STORE` / baixa compressão para não desperdiçar CPU em mídia já comprimida) enviados para nuvem fria (**TeraBox**), acompanhados de índice que mapeia cada `asset_id` / `blob_sha256` ao nome exato do shard (`originals-...-part-XXX.zip`) e ao `archive_sha256`.
  - Fluxo real consolidado: `Celular → Google Drive (G:\) → Drive local (E:\) → Shards ZIP (TeraBox) → Conversão/Quality Gate → Revisão → Purga local dos originais (ficam apenas derivados locais + originais em shards no TeraBox)`.

### 1.3 Candidatos a Decisão (`C1`–`C5`)

| ID | Decisão candidata | Escopo | Reversibilidade | Status |
| :--- | :--- | :---: | :---: | :--- |
| **C1** | Modelo `Blob + Asset + Derivation (DAG) + Location (volume_guid)` com 6 estados ortogonais | ADR | Baixa | Aprovado conceitualmente |
| **C2** | Hierarquia de persistência: `SQLite (WAL)` ativo + `vault-manifest.jsonl` selado por lote | ADR | Média | Aprovado conceitualmente |
| **C3** | Quality Gate em 2 camadas (Hard Gates + Soft Metrics configuráveis por perfil) | ADR | Alta | Aprovado conceitualmente |
| **C4** | Topologia parametrizável (`in-work-out`, `in-out`, `work-out`, `in-in` protegido) + `local_vault` opcional + exportação em **shards ZIP (ex.: 300 MB)** para `external_cold_archive` (TeraBox) | ADR | Média | **`T-02` resolvido** — pronto para ADR |
| **C5** | Core headless Windows nativo + API local + Web UI enxuta + handoff desacoplado para `image-rotation` | ADR | Média | **`T-07` resolvido**: `handoff.json` viável via `asset_id` (UUIDv7) + `content_sha256` + `fallback_reason` |

---

## 2. Roadmap Acionável por Fases

### Fase 0 — Fechamento de Pontos Cegos (Concluída; amostra real congelada em `ADR-001`)

- [x] **Inspecionar `/home/loupan/projetosVS/image-rotation` (somente leitura):** `T-07` resolvido (ver Seção 2.1 abaixo).
- [x] **Confirmar topologia física de backup:** `T-02` resolvido — **sharded ZIPs (~300 MB) em TeraBox** + purga local dos originais após revisão, com caminhos variáveis e modos `in-work-out`, `in-out`, `work-out` e `in-in` (sobrescrita protegida).
- [x] **Amostra real dos 6 casos-oráculo:** **`FROZEN` em [ADR-001](./adr/frozen/ADR-001.md)** (originais já estão nos ZIPs do TeraBox; reabrir apenas no próximo lote natural ou se um shard for baixado).

### 2.1 Achados Reais de `image-rotation` (`T-07` Resolvido)

- **Stack existente:** Python 3.12+ (`uv`), FastAPI, React 19, SQLite (`WAL + FULL`), `pillow-heif`, `opencv-python-headless`, `opencolorio`, `ruff`, `mypy --strict`, `pytest`.
- **Identidade já alinhada (`src/image_rotation/core/asset_identity.py`, `ADR-043`):** já usa **RFC 9562 UUIDv7 (`asset_id`)**, `partial_sha256`, `content_sha256`, `derived_from_asset_id` e máquina de reconciliação de 5 estados (`reconcile_root_snapshot`).
- **Metadados (`src/image_rotation/core/asset_metadata.py`):** estritamente `DB_ONLY` (tags/favoritos ficam em `journal.db`; nunca altera EXIF/IPTC/XMP em disco).
- **Preservação de EXIF / ICC / XMP / HDR:**
  - *JPEG rotação pura ($D_4$):* lossless via `jpegtran -copy all -perfect` ou `EXIF_METADATA_ONLY` (APP1 36B); preserva EXIF, ICC e XMP.
  - *Filtros / Vision FX / `ProcessingRecipe v2`:* converte para **sRGB** e substitui ICC pelo perfil sRGB (`DEC-118`), emitindo `fallback_reason` explícito (`PROCESSING_RECIPE_V2_PIXEL_REENCODE`, `FILTER_PIXEL_REENCODE`, `VISION_FX_PIXEL_REENCODE`).
  - *PNG / WebP / TIFF / HEIF / AVIF (`pillow_adapters.py`):* suportados via Pillow + `pillow-heif`; HEIF/AVIF re-encodam lossy (salvo `quality=-1`).
  - *Não-destrutivo:* gera sufixos `{stem}-{action}{ext}` (`-rotated`, `-filtered`, `-fx`, `-edited`, `-converted`).
- **Implicação para o contrato de handoff (`C5`):** **`handoff.json` versionado (`9D`) é diretamente viável** reaproveitando `asset_id`, `content_sha256`, `derived_from_asset_id` e `fallback_reason` (sem acoplar bancos SQLite diretamente).

### Fase 1 — Contratos & Formalização Arquitetural (Concluída)

- [x] Redigir ADRs `C1`–`C5` em `docs/adr/` (`ADR-002` a `ADR-006`) e atualizar [ADR-INDEX.md](./adr/ADR-INDEX.md).
- [x] Especificar esquema mínimo do `SQLite (WAL)` e formatos `vault-manifest.jsonl` / `archive-manifest.jsonl` ([ADR-003](./adr/archive/ADR-003.md) · [ER](./adr/ADR-003-ER.md)).
- [x] Especificar contrato de handoff v1 (`handoff.json`) com `image-rotation` ([ADR-006](./adr/ADR-006.md)).
- [x] Formalizar Quality Gate em 2 camadas e topologias configuráveis + shards ZIP ([ADR-004](./adr/ADR-004.md), [ADR-005](./adr/archive/ADR-005.md) · [ER](./adr/ADR-005-ER.md)).

### Fase 2 — Benchmark Empírico de Stack (`FROZEN` — [ADR-001](./adr/frozen/ADR-001.md))

- [~] Harness pronto em [benchmark_oracle.py](../scripts/benchmark_oracle.py) e [BENCHMARK-PROTOCOL.md](./BENCHMARK-PROTOCOL.md); execução real **congelada** por falta de amostra original local.
- [x] Stack provisória adotada para destravar o MVP: **Python 3.12+ (`uv`)**, alinhada ao `image-rotation` (sujeita a revisão se `ADR-001` for descongelada).

### Fase 3 — MVP do Core Headless (**CONCLUÍDA E VALIDADA EM WINDOWS NTFS**)

- [x] **3A — Fundação do Core e Ledger:** `pyproject.toml` (zero deps runtime), `generate_uuidv7()` encapsulado (`P3-01`), `partial_sha256` (filtro) vs `content_sha256` (identidade), `SQLite (WAL+FULL+FK)`, migração `v1`, backup online (corrigido fechamento explícito do handle `dst_conn` para evitar `WinError 32` no Windows NTFS) e `vault-manifest.jsonl`/`archive-manifest.jsonl` selados com reconstrução (`P3-02`, `P3-03`).
- [x] **3B — Ingestão Defensiva e Reconciliação (`IN → WORK → OUT`):** identidade persistente de volumes (`P3B-01`), cópia defensiva com `fsync` + pré/pós-stat (`P3B-02`), retomada idempotente nos 5 pontos de interrupção (`P3B-03`), reconciliação sem falsas certezas (`P3B-04`) e proteção contra conflitos/alteração na leitura (`P3B-05`).
- [x] **3C — Deduplicação em 3 Níveis (zero ações destrutivas):** L1 exata (`SHA-256`), L2 *cross-format* explicável, L3 perceptual opcional por pares (sem transitividade ingênua), preservação de decisões humanas e proteção de `Live Photo` incompleta (`P3C-01`..`P3C-05`).
- [x] **3D — Arquivamento e Sharding ZIP (`STORE`, ZIP64):** layout content-addressed (`archive-manifest.json` + `blobs/<sha[:2]>/<sha>`), verificação integral SHA-256 independente do SQLite, `os.fsync()` em `.zip.partial` e `.receipt.json.partial`, promoção atômica sem sobrescrita (`os.link()` → `os.rename()` no Windows → fail-closed em POSIX sem `os.link()`), e reconciliação pós-falha (`P3D-01`..`P3D-05`).
- [x] **Fechamento formal da Fase 3 (Windows NTFS real em `E:\`):** `33/33` verdes em **Windows Python `3.12.10` (`4.15s`)**, **Windows Python `3.14.6` (`5.97s`)**, **WSL2 Python `3.12.13` / `3.14.6`**, `ruff` e `mypy --strict`.

### Fase 4 — Superfície Operacional (`4A`, `4B`, `4C` concluídas; `4D` não iniciada)

- [x] **4A (Spec) — `ADR-007` (Quadra SOTA, `ACCEPTED`):** [ADR-007.md](./adr/ADR-007.md), [ADR-007-BP.md](./adr/ADR-007-BP.md), [ADR-007-TODO.md](./adr/ADR-007-TODO.md), [ADR-007-PI.md](./adr/ADR-007-PI.md) (`DCI = 6`, zero deps runtime).
- [x] **4A (Impl) — Application Services + CLI operacional (`image-encoder`).**
- [x] **4B (Spec) — `ADR-008` (Quadra SOTA, `ACCEPTED`):** [ADR-008.md](./adr/ADR-008.md), [ADR-008-BP.md](./adr/ADR-008-BP.md), [ADR-008-TODO.md](./adr/ADR-008-TODO.md), [ADR-008-PI.md](./adr/ADR-008-PI.md) (Quality Gate operacional independente do encoder, `DCI = 6`, zero deps runtime).
- [x] **4B (Impl) — Quality Gate operacional (`ADR-008` + `ADR-004`):** `src/image_encoder/core/quality_gate/` + migração `v4` + journal segmentado (`evaluations-<seq>.jsonl`) + manifesto `1.1` + `application/quality_gate.py` + CLI `gate {profiles,evaluate,history}` (`44/44` em Windows NTFS e WSL2 Python `3.12` e `3.14`, zero deps runtime).
- [x] **4B.5 — Adaptadores reais de inspeção (`providers/`):** `ExifToolInspector` (`13.51`, single + `-stay_open`), `FFprobeInspector`, `FFmpegDecodeInspector` e `CompositeMediaInspector` (sem precedência silenciosa; amostra real HEIC HDR/10-bit ainda pendente de `ADR-001`).
- [x] **4B.6 — Integração CLI operacional (`--inspect`, `--stay-open`):** `doctor` expõe `inspection_providers`; `gate evaluate --inspect [--stay-open]` conectado ponta a ponta (`50/50` no Windows NTFS `3.12`/`3.14` com binários reais; `48 passed, 2 skipped` no WSL2; `exiftool 5x`: `one_shot=3.322s` vs `stay_open_with_restart=1.578s`).
- [x] **4C (Spec) — `ADR-009` (Quadra SOTA, `ACCEPTED`):** [ADR-009.md](./adr/ADR-009.md), [ADR-009-BP.md](./adr/ADR-009-BP.md), [ADR-009-TODO.md](./adr/ADR-009-TODO.md), [ADR-009-PI.md](./adr/ADR-009-PI.md) (contrato `handoff.json` `1.0` + Dual Deployment Modelo B, `DCI = 6`, zero deps runtime).
- [x] **4C (Impl) — Ciclo bilateral integrado `image-rotation ↔ image-encoder` (`ADR-009`) — `COMPLETE`:** `UI (App.tsx → InspectorContent → ImageEncoderPanel) → API autenticada (/status, /handoff, /reconcile, /cancel) → FileExecutionCoordinator → ImageEncoderHostAdapter (allowlist env + Popen tree-kill) → CLI JSON`. E2E bilateral real aprovado em **WSL2 (`13/13`)** e **Windows nativo `3.12.10` NTFS (`13/13`, incluindo `CREATE_NEW_PROCESS_GROUP`/`taskkill /T /F`)**, `ruff` + `mypy` + `tsc --noEmit` limpos; `image-encoder` standalone validado em WSL2 (`54/56`) e Windows NTFS (`55/56` em `3.12` e `3.14`).
- [ ] **4D — API local (`ADR-010`):** **postergada** (modelo B CLI JSON atende à integração atual sem gargalo comprovado).

### Fase 5A — Motor de Conversão em Lote Declarativo & No-Worse-Off (`COMPLETE — APROVADA`)

- [x] **`ADR-010` (Revisão 4, `ACCEPTED`):** [ADR-010.md](./adr/ADR-010.md) (`assurance_scope="structural_only"`, opt-in explícito `uncalibrated_perceptual_opt_in`).
- [x] **Core (`core/encoder/`):** contratos puros, perfis (`sdr_default`, `screenshot_ui`, `hdr_strict` fail-closed), `plan_fingerprint_sha256` (`jcs-subset-v1`), validação de nomes Windows, colisões NFC/`casefold()`/`asset_id`, journal encadeado (`encode-journal-<seq>.jsonl`) com quarentena de cauda truncada e lock atômico `O_EXCL`.
- [x] **Adaptadores (`adapters/`):** `FfmpegEncoderAdapter` (`libaom-av1`), `ExifToolMetadataApplier` e `process_utils.py` (`shell=False`, allowlist env, `executable_sha256`, timeout + `killpg`/`taskkill /T /F`).
- [x] **Application & CLI (`application/encode.py`, `encode {plan, run, resume}`):** pipeline completo, `promotion_intent` não cancelável, promoção intra/inter-volume, `copied_original` sem duplicação de `Blob`/`Derivation` (registrando `relative_path` real de `final_path`), reconciliação e Ledger idempotente.
- [x] **Validação final:** WSL2 `3.12.13` / `3.14.6` (**`64 passed`, zero skips**, `ffmpeg 7.1.6`, `ffprobe 7.1.6`, `exiftool 13.25`), Windows NTFS `3.12` / `3.14` (**`63 passed, 1 skip` de symlink**, binários reais), round-trip multi-formato (`JPEG`/`PNG`/`TIFF`/`BMP` → AVIF + `existing.avif` → `copied_original`), `ledger verify/export/rebuild` e `catalog status` aprovados, originais intactos byte a byte, `ruff` e `mypy --strict` limpos (`51` arquivos).

---

## 3. Pontos em Aberto e Riscos Monitorados

| ID | Descrição | Critério de fechamento |
| :--- | :--- | :--- |
| **T-07** | Efeito real do `image-rotation` sobre EXIF/GPS/ICC/HDR e viabilidade de `handoff.json` | **Resolvido** — inspeção somente leitura concluída (ver Seção 2.1) |
| **T-02** | Existência e capacidade de segundo volume físico para `external_cold_archive` | **Resolvido** — shards ZIP (~300 MB) em TeraBox + índice de localização por shard antes da purga local |
| **R1-10D** | Escolha definitiva de linguagem/stack do core | **`FROZEN` ([ADR-001](./adr/frozen/ADR-001.md))** — **Python 3.12+ (`uv`)** adotado provisoriamente; benchmark nos 6 casos-oráculo adiado |
| **Blind Spot** | Comportamento exato de arquivos *online-only* (placeholders) do Google Drive Desktop em `G:\` | Teste controlado em subpasta pequena |
