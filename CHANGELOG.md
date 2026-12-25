# Changelog

Todas as mudanças notáveis deste projeto são documentadas neste arquivo, seguindo o padrão [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e [Semantic Versioning](https://semver.org/lang/pt-BR/).

---

## [0.2.0] — 2026-12-25 — Standalone GUI MVP (`release/gui-mvp`)

### Added
- **GUI Standalone MVP (`ADR-011` / `DEC-012` / `TD-006` `IN_PROGRESS`):**
  - `GUI-1` / `GUI-1.1`: API loopback opcional `[web]` (`FastAPI + Uvicorn`, `dependencies = []` no core), `LoopbackSecurityMiddleware`, cookie `HttpOnly; SameSite=Strict`, CSRF em memória JS, `bootstrap-info` same-origin, `PathGuard`, `JobRegistry` com `PromotionGuard` atômico e shutdown gracioso.
  - `GUI-2` / `GUI-2.1` / `GUI-2.2`: contratos puros em `application/` (`ProgressEvent`, `CancellationToken`, paginação keyset read-only `list_assets`, `list_derivations`, `list_review_queue`).
  - `GUI-3` / `GUI-3.1`: shell React 19 + Vite 6 + TS + Tailwind v4 (`darkroom`/`midnight`/`light`), `CommandPalette`, orquestração `make dev` / `scripts/dev_stack.py` com proxy same-origin Vite e catálogo dev fixo (`scripts/dev_config.py`).
  - `GUI-4`..`GUI-4.4`: gerenciamento de raízes em memória (`PathGuard` + `RootLease` atômico), seletor nativo cross-platform (`DirectoryPicker` com Job Object / `STARTUPINFOEXW` / `PROC_THREAD_ATTRIBUTE_HANDLE_LIST`, testado via mocks em Linux/WSL2) e workspaces `Acervo` e `Sistema`.
  - `GUI-5`: workspace `Operações` com submissão explícita (`scan`/`ingest`/`dedup`/`encode`/`archive`), SSE same-origin com `Last-Event-ID` replay, cancelamento cooperativo orientado a capacidades e invalidação/recuperação de sessão expirada.
  - `GUI-6`: workspace `Inspeção` com fila `review_required` (warnings/reason codes literais), derivações paginadas sem arestas fabricadas e handoff explícito (separação entre prévia `dry_run` e criação efetiva).
  - `GUI-7` / `GUI-7.1` *(implementadas e adjudicadas)*: serving estático de produção same-origin via `image-encoder serve --static-dir frontend/dist` com allowlist explícita de rotas SPA (`/`, `/acervo`, `/operacoes`, `/inspecao`, `/sistema`), sincronização URL/History/`popstate` no frontend e testes HTTP/subprocesso E2E reais (`tests/test_gui7_standalone_e2e.py`).
  - `GUI-7.2`..`GUI-7.5` *(reconciliação documental encerrada)*: alinhamento canônico de `GUI-IMPLEMENTATION-ROADMAP.md`, `NEXT_MILESTONE_READINESS.md`, `DOCUMENTATION_MAP.md`, `STATE.md`, `CHANGELOG.md` e `RELEASE-NOTES.md`.

### Governance & Scope Notes
- **`ADR-011` permanece `ACCEPTED — NOT ARCHIVED` (`16/19`, `EM_ANDAMENTO / IN_PROGRESS`)**: o *Zero-Unchecked Invariant* não foi satisfeito; nenhum `ADR-011-ER.md` foi gerado. Permanecem `OPEN`: (1) `ProgressCallback` em `ingest`/`dedup`/`archive`/`catalog` e `cli/main.py` (`stderr`); (2) `CancellationToken` em `ingest`/`dedup`/`archive`.
- Os 9 commits de evolução `BILATERAL AUTO 4.0.1` (`docs/skills/bilateral-auto/`, `a5196e1..52d3346`) foram excluídos deste release e preservados em `feat/gui-mvp` junto aos artefatos do dry-run (`199a556`).
- Sem calibração oficial SDR (`parameters_calibrated=False`, `min_savings_pct=None`, `assurance_scope="structural_only"`), sem operacionalização HDR (`hdr_strict.operational=False`), sem E2E em navegador gráfico e sem validação nativa em Windows.

### Changed
- **M0 (Consolidação Canônica):** reconciliado front matter de `ADR-004`, `ADR-006`, `ADR-008`, `ADR-009` e `ADR-009-TODO.md`; registro estruturado de débito técnico em `docs/governance/tech-debt-registry.json`; `ADR-007-ER.md` gerado via `spx adr archive ADR-007`.

---

## [0.1.0] — Baseline `feat/phase5b-ffmpeg-perceptual-calibration` (`025e013`)

### Added
- **Fase 5B Rev. 4 (`025e013`):** comportamento estritamente *fail-closed* em `_validate_icc_profiles()` quando `exiftool` está ausente (`status="unavailable_exiftool"`, retorno `{}`, avisos persistidos em `GateEvaluationRecord.warnings` sem falhar *Hard Gates*), mais teste de ausência do `exiftool` e teste real de extração ICC via `exiftool -ICC_Profile -b` com perfis de sistema (`a98.icc`, `esrgb.icc`).
- **Fase 5B Rev. 3 (`c4d743c`):** validação explícita de domínio de cor (`color_space`, `color_primaries`, `color_transfer`, `color_range`) e perfis ICC SHA-256 em `ffmpeg_perceptual.py`; passagem explícita de `in_color_matrix` no filtro `scale`; padrão radial chirp não uniforme em `photo_texture_zoneplate` (`scripts/calibrate_sdr.py`); proveniência completa no relatório de calibração (`git_commit_sha`, `git_dirty`, `script_sha256`, `corpus_id`, versões/SHA-256 de executáveis, rotulagem `encoding_time`); correção de portabilidade Windows (`rgb24` com `color_space=None` tratado como `rgb_identity`).
- **Fase 5B Rev. 2 (`6461142`):** ordem oficial de entradas no filtro `xpsnr` (`[ref][dist]xpsnr`), normalização explícita para `yuv444p` full-range `bt709`, pré-checagem `ffprobe -count_frames` rejeitando mídia animada/multipágina, rejeição HDR/BT.2020, marcadores independentes `psnr_capped`/`xpsnr_capped`, fixação do SHA-256 de `ffprobe` e fronteiras de Pareto 3D.
- **Fase 5B Rev. 1 (`e80022f`):** provedor perceptual `FfmpegPerceptualMetricProvider` (`SSIM`, `PSNR`, `XPSNR` opcional) e script exploratório `scripts/calibrate_sdr.py`.
- **Fase 5A (`7117a96`):** motor declarativo de conversão em lote (`ADR-010` Rev. 4), `core/encoder/` (contratos, perfis não calibrados, `plan_fingerprint_sha256`, journal encadeado `encode-journal-<seq>.jsonl`, lock atômico `O_EXCL`), adaptadores `FfmpegEncoderAdapter` / `ExifToolMetadataApplier` / `process_utils.py`, `application/encode.py` e comandos CLI `encode {plan, run, resume}`.
- **Fases 3A–4C (`01a6e1c`):** fundação `core/` + Ledger SQLite WAL (`v1`→`v4`) + manifestos selados (`vault-manifest.jsonl` `1.0`/`1.1`, `archive-manifest.jsonl`), ingestão defensiva (`IN → WORK → OUT`), reconciliação de `Location`, deduplicação L1/L2/L3 não-destrutiva, empacotamento em shards ZIP (`STORE`, ZIP64), Application Services + CLI `image-encoder` (`ADR-007`), Quality Gate operacional (`ADR-008`) com adaptadores reais (`ExifToolInspector`, `FFprobeInspector`, `FFmpegDecodeInspector`, `CompositeMediaInspector`) e integração bilateral desacoplada com `image-rotation` (`ADR-009`, `handoff.json` `1.0`).
- Scripts legados de referência preservados (`inventario-acervo-2026-12-17.ps1`, `converter-lote-resumivel-v2-2026-12-17.ps1`), harness `scripts/benchmark_oracle.py` e ADRs `ADR-001`..`ADR-010`.

### Fixed
- Compatibilidade cross-platform `rgb24` com `color_space=None` no `ffprobe` do Windows (`c4d743c`).
- Fechamento explícito de handles SQLite no backup online para evitar `WinError 32` no Windows NTFS (Fase 3A).
- Promoção atômica sem sobrescrita no Windows NTFS e isolamento de cauda truncada em journals segmentados (Fases 3D, 4B e 5A).

### Security & Governance
- Execução de binários externos exclusivamente via `shell=False` com allowlist mínima de ambiente e terminação de árvore de processos (`killpg` / `taskkill /T /F`).
- Zero dependências Python obrigatórias em runtime (`dependencies = []`).
- Perfis oficiais mantidos explicitamente em `parameters_calibrated=False`, `min_savings_pct=None` e `assurance_scope="structural_only"`.
