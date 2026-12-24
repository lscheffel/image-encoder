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
