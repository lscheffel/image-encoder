# Release Notes — `v0.2.0` (Standalone GUI MVP)

- **Data:** `2026-12-25`
- **Branch de release:** `release/gui-mvp` (base funcional: `70122c8913033ff81076969ab0d2cfa6c03d6f21`; exclui os 9 commits `docs/skills/bilateral-auto/` preservados em `feat/gui-mvp` @ `199a556`)
- **Escopo entregue:** baseline `0.1.0` (`M0`) + preservação ICC seletiva SDR (`avifenc`) + **Standalone GUI MVP (`GUI-1`..`GUI-7.1` implementadas e adjudicadas; `GUI-7.2`..`GUI-7.5` reconciliação documental encerrada; `GUI-MVP` marco funcional encerrado)**.

---

## Destaques da Release `v0.2.0`

1. **API Loopback & Segurança (`GUI-1` / `GUI-1.1`):** extra opcional `[web]` (`FastAPI + Uvicorn`, mantendo `dependencies = []` no core), `LoopbackSecurityMiddleware`, cookie `HttpOnly; SameSite=Strict`, CSRF em memória JS, `bootstrap-info` same-origin, `PathGuard`, `JobRegistry` com `PromotionGuard` atômico e shutdown gracioso via `image-encoder serve`.
2. **Contratos de Aplicação (`GUI-2`..`GUI-2.2`):** `ProgressEvent`, `CancellationToken` cooperativo em `execute_encode` e paginação keyset read-only (`list_assets`, `list_derivations`, `list_review_queue`).
3. **Shell React 19 & Workspaces (`GUI-3`..`GUI-6`):** `AppShell` com temas `darkroom`/`midnight`/`light`, `CommandPalette`, orquestração `make dev` (`scripts/dev_stack.py` + `scripts/dev_config.py`), workspaces **Acervo** (raízes em memória + `DirectoryPicker`), **Sistema** (`doctor`/perfis), **Operações** (SSE ao vivo com `Last-Event-ID` replay, cancelamento cooperativo orientado a capacidades e recuperação de sessão expirada) e **Inspeção** (fila `review_required`, derivações paginadas e handoff explícito).
4. **Serving Estático Same-Origin & Hardening (`GUI-7` / `GUI-7.1`):** `image-encoder serve --static-dir frontend/dist` com allowlist explícita SPA (`/`, `/acervo`, `/operacoes`, `/inspecao`, `/sistema`), sincronização URL/History/`popstate` e testes HTTP/subprocesso E2E reais (`tests/test_gui7_standalone_e2e.py`).

---

## Governança, Débitos Abertos & Limitações Conhecidas

- **`ADR-011` permanece `ACCEPTED — NOT ARCHIVED` (`16/19`, `EM_ANDAMENTO / IN_PROGRESS`):** o gatekeeper oficial (`spx adr archive --dry-run --workspace .`) identificou 3 itens abertos em `ADR-011-TODO.md` (*Zero-Unchecked Invariant* não satisfeito). **Nenhum `ADR-011-ER.md` foi gerado.** Itens técnicos abertos:
  - **`ProgressCallback` (`OPEN`):** conectar aos serviços longos restantes (`ingest`, `dedup`, `archive`, `catalog`) e `cli/main.py` (`stderr`).
  - **`CancellationToken` (`OPEN`):** estender aos serviços de lote restantes (`ingest`, `dedup`, `archive`).
- **Escopo de garantia:** `assurance_scope="structural_only"`, `parameters_calibrated=False`, `min_savings_pct=None` (sem calibração oficial SDR; `TD-001` e `TD-009` `OPEN`).
- **HDR:** `hdr_strict.operational=False` (sem operacionalização HDR; `TD-002` e `ADR-009/DEC-011` `OPEN`).
- **GUI Standalone:** catálogo SQLite dev fixo via `scripts/dev_config.py` (sem multi-catálogo), raízes da GUI em memória, `TD-006` permanece `IN_PROGRESS` (Standalone MVP).
- **Evidências de teste e limites reais:**
  - Backend: `ruff check`, `mypy --strict` (60 arquivos) e `pytest -q` (`206/206`, `1 StarletteDeprecationWarning`).
  - Frontend: `npm ci` (0 vulnerabilidades; aviso `npm warn install-scripts esbuild@0.25.12`), `tsc --noEmit`, `vite build` e `vitest` (`24/24` em 5 arquivos; stderr `ECONNREFUSED 127.0.0.1:3000` em `App.test.tsx`).
  - **Não executados:** testes E2E em navegador gráfico (Chrome/Chromium/Playwright) e validação nativa em host Windows (Win32 Job Object / `STARTUPINFOEXW` coberto via mocks determinísticos em Linux/WSL2).
- **Escopo excluído:** os 9 commits de evolução `BILATERAL AUTO 4.0.1` (`docs/skills/bilateral-auto/`, `a5196e1..52d3346`) e os artefatos de auditoria `--dry-run` (`199a556`) **não** fazem parte desta release.

---

# Release Notes — `v0.1.0` (Baseline Consolidada `M0`)

- **Data:** `2026-12-20`
- **Branch de consolidação:** `feat/phase5b-ffmpeg-perceptual-calibration` (HEAD funcional `025e0134709e27b8843eb0a28b821a3e3c5a45b6`)
- **Escopo atual (`Unreleased` em `feat/gui-mvp`):** baseline `0.1.0` (`M0`) + Standalone GUI MVP (`GUI-1`..`GUI-6` aprovadas; `GUI-7`/`GUI-7.1` aguardando adjudicação final). **Nenhuma nova versão foi lançada nem mesclada em `main`.**
- **Limitações atuais da GUI Standalone:** sem seletor de catálogo/multi-catálogo (catálogo SQLite dev fixo via `scripts/dev_config.py`), raízes da GUI em memória, `FastAPI + Uvicorn` apenas no extra `[web]`, validação Win32 (`Job Object`/`STARTUPINFOEXW`) feita via mocks em Linux/WSL2, sem Chrome/Playwright E2E, `ADR-011` permanece `ACCEPTED — NOT ARCHIVED`.

---

## Destaques da Baseline

1. **Gestão de ciclo de vida local-first (zero deps Python em runtime):** identidade imutável (`Blob` / `Asset` / `Derivation` / `Location`), SQLite WAL `v4`, manifestos selados (`vault-manifest.jsonl` `1.1` e `archive-manifest.jsonl`) e reconstrução integral do catálogo.
2. **Ingestão defensiva e *Cold Archive* verificável:** fluxo `IN → WORK → OUT` com estabilidade `size/mtime` + `SHA-256`, deduplicação L1/L2/L3 não-destrutiva e empacotamento em shards ZIP (`STORE`, ZIP64) verificáveis sem SQLite.
3. **Quality Gate independente (`ADR-008`):** 4 perfis declarativos (`sdr_default`, `screenshot_ui`, `hdr_strict`, `compound_protected`), inspeção real via `ExifTool`, `FFprobe` e `FFmpegDecode`, journal segmentado e separação rígida entre *Hard Gates* e *Soft Metrics*.
4. **Integração bilateral `image-rotation ↔ image-encoder` (`ADR-009`):** contrato `handoff.json` `1.0` via CLI JSON out-of-process (Modelo B), sem acoplamento de bancos SQLite.
5. **Conversão em lote declarativa *No-Worse-Off* (`ADR-010` Rev. 4):** planos imutáveis com `plan_fingerprint_sha256`, journal encadeado, `promotion_intent` não cancelável e lock atômico resistente a reuso de PID.
6. **Infraestrutura perceptual fail-closed (Fase 5B Rev. 1–4):** métricas `FFmpeg` (`SSIM`, `PSNR`, `XPSNR`), normalização explícita `yuv444p` full-range `bt709`, validação de domínio de cor e **perfis ICC via `exiftool`** com rejeição fail-closed quando ausente ou incompatível.

---

## Breaking Changes

Nenhum — esta é a primeira consolidação de baseline (`0.1.0`) antes de merge em `main`.

---

## Limitações Conhecidas & Garantias Não Assumidas

- **Escopo de garantia:** `assurance_scope="structural_only"` em todas as operações.
- **Perfis oficiais não calibrados:** `parameters_calibrated=False` e `min_savings_pct=None` em `sdr_default` e `screenshot_ui`.
- **`hdr_strict` bloqueado:** aguarda amostra real HEIC 10-bit HDR / Display P3 (`ADR-001 FROZEN`, `TD-002`).
- **Relatório de calibração (`docs/reports/calibration/`):** baseado em corpus **sintético exploratório** (`exploratory-sdr-8280d67014aea511`), **não** autoriza ativação de limiares oficiais.
- **Saída AVIF atual sem tags explícitas de cor (`TD-004`):** `FfmpegEncoderAdapter` emite AVIF `yuv420p` sem `-colorspace`, fazendo o validador fail-closed rejeitar comparação perceptual automática sobre essa saída (sem falhar *Hard Gates*).
- **Fase 4D (API local / Web UI):** explicitamente postergada (`TD-006`).
- **Upload TeraBox:** manual (`TD-010`).

---

## Métricas de Governança (`M0`)

- **ADRs totais:** `10` (`ADR-001` `FROZEN`, `ADR-002`/`003`/`004`/`005`/`006`/`007`/`008`/`010` `ARCHIVED_OK` com ERs legítimos, `ADR-009` `CONCLUIDA 25/25` mantida aberta até reconciliação de `DEC-011`).
- **Débitos registrados em `tech-debt-registry.json`:** `11` (`5 OPEN`, `1 RESOLVED` [`TD-004`], `2 DEFERRED`, `3 ACCEPTED_RISK`).
- **Suíte de testes:** `11` arquivos em `tests/` cobrindo Fases 3A–5B Rev. 4. Consulte [STATE.md](./STATE.md) para a separação exata entre execuções reproduzidas e resultados históricos reportados.
