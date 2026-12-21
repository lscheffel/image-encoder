# Changelog

Todas as mudanças notáveis deste projeto são documentadas neste arquivo, seguindo o padrão [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e [Semantic Versioning](https://semver.org/lang/pt-BR/).

---

## [Unreleased] — Milestone `M0` (Consolidação Canônica)

### Added
- `M0 Rev. 2`: reconciliado front matter e seções obsoletas de `ADR-004`, `ADR-006`, `ADR-008`, `ADR-009` e `ADR-009-TODO.md`; expandido `TD-008` com `ADR-007-ER.md`; desmembrado `TD-009` em `TD-009` (proveniência `git_dirty=True`) e `TD-011` (CI ausente); adicionada política de ownership em `tech-debt-registry.json`; corrigidas contagens e proveniência de versão (`adr-archive` skill `v3.1.0` vs template ER `v2.1.0`) em `DOCUMENTATION_AUDIT_REPORT.md`.
- Registro estruturado de débito técnico em `docs/governance/tech-debt-registry.json` (`TD-001`..`TD-011`).
- Documentação canônica completa dos 6 pilares: `CHANGELOG.md`, `USAGE.md`, `RELEASE-NOTES.md`, `STATE.md`, e atualização de `README.md` e `AGENTS.md`.
- Mapa de documentação e disposição de artefatos (`docs/DOCUMENTATION_MAP.md`), relatório de auditoria (`docs/DOCUMENTATION_AUDIT_REPORT.md`) e avaliação de prontidão do próximo marco (`docs/NEXT_MILESTONE_READINESS.md`).
- `ADR-007-ER.md` gerado algoritmicamente via `spx adr archive ADR-007` (com `ADR-007` e seu Decision Set arquivados em `docs/adr/archive/`).

### Changed
- Corrigidos links relativos quebrados em `docs/adr/frozen/ADR-001.md`, `docs/adr/ADR-004.md` e `docs/adr/ADR-006.md`.
- Reconciliado `docs/PLANO-ACAO-BILATERAL-GARIMPO.md` com o estado efetivo das Fases 5A, 5B (Rev. 1–4) e `M0`.
- Esclarecida a distinção entre `ADR-008/DEC-014` (limiares perceptuais e `hdr_strict`, ainda aberto) e `ADR-009/DEC-014` (Modelo B CLI JSON, concluído).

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
