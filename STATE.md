# STATE — Memória Persistente do Projeto (`image-encoder`)

> **Última consolidação (`v0.2.0` — `release/gui-mvp`):** `2026-12-25`
> **Branch de release:** `release/gui-mvp` (criada de `70122c8913033ff81076969ab0d2cfa6c03d6f21`; exclui os 9 commits `docs/skills/bilateral-auto/` preservados em `feat/gui-mvp` @ `199a556`)
> **Base `main` pré-merge (inclui preservação ICC `9f3179e`):** `9f3179e739e7c3e9273f03c186a8a1e7ebc3fc91`
> **Escopo de garantia vigente:** `structural_only` (`parameters_calibrated=False`, `min_savings_pct=None`, `hdr_strict.operational=False`; `GUI-1`..`GUI-7.1` implementadas e adjudicadas; `GUI-7.2`..`GUI-7.5` reconciliação documental encerrada; `GUI-MVP` marco funcional encerrado; **`ADR-011` permanece `ACCEPTED — NOT ARCHIVED` (`16/19`, `EM_ANDAMENTO / IN_PROGRESS`)** com `ProgressCallback` e `CancellationToken` `OPEN`, sem ER gerado)

---

## 1. Matriz de Marcos e Evidências

> **Distinção rigorosa de evidência:** resultados marcados como **Histórico reportado** vêm de execuções anteriores registradas nos handoffs/ADRs; resultados marcados como **Reproduzido nesta sessão** foram executados diretamente neste ciclo.

| Fase | Escopo | Especificação | Implementação principal | Testes / Evidência | Cobertura de plataforma | Status | Confiança |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| **Fase 0** | Descoberta de domínio e casos-oráculo | `PLANO-ACAO-BILATERAL-GARIMPO.md` | — (análise e scripts legados `.ps1`) | Inspeção `image-rotation` (`T-07`) e TeraBox (`T-02`) | N/A | **COMPLETE** | Verificado |
| **Fase 1** | Formalização arquitetural (`C1`–`C5`) | `ADR-002`..`ADR-006` | — | Quadras / ADRs revisadas | N/A | **COMPLETE** | Verificado |
| **Fase 2** | Benchmark nos 6 casos-oráculo | `ADR-001` (`FROZEN`) | `scripts/benchmark_oracle.py`, `docs/BENCHMARK-PROTOCOL.md` | Smoke sintético (`8 files`, `295.24 MB/s`) | WSL2 | **DEFERRED (`FROZEN`)** | Verificado |
| **Fase 3A–3D** | Core, Ledger SQLite WAL, ingestão, dedup L1–L3, shards ZIP | `ADR-002`, `ADR-003`, `ADR-005` (`ER`s emitidos) | `core/{identity,models,ingest,reconcile,dedup,archiver,transfer,volume}.py`, `persistence/` | `tests/test_phase3{a,b,c,d}_*.py` | WSL2 & Win NTFS `3.12`/`3.14` (`33/33`) | **COMPLETE** | Histórico reportado + suíte reexecutada em `025e013` |
| **Fase 4A** | Application Services e CLI operacional | `ADR-007` (`ARCHIVED_OK`, `ADR-007-ER.md`) | `application/{contracts,doctor,catalog,ingest,dedup,archive,ledger}.py`, `cli/` | `tests/test_phase4a_cli.py` | WSL2 & Win NTFS `3.12`/`3.14` | **COMPLETE** | Reproduzido em WSL2 `3.12` (dentro dos `73 passed` de `025e013`) |
| **Fase 4B / 4B.5 / 4B.6** | Quality Gate + adaptadores reais + CLI `--inspect` | `ADR-004`, `ADR-008` (`34/34` MVP, `DEC-014` parcial) | `core/quality_gate/`, `application/quality_gate.py`, migração `v4` | `tests/test_phase4b*.py` | WSL2 & Win NTFS `3.12`/`3.14` | **COMPLETE (MVP encerrado; HDR real pendente em `TD-002`)** | Reproduzido em WSL2 `3.12` (`025e013`) |
| **Fase 4C** | Integração bilateral `image-rotation ↔ image-encoder` | `ADR-006`, `ADR-009` (`25/25`, aguardando deps) | `core/handoff/`, `application/handoff.py`, `cli/main.py` | `tests/test_phase4c_handoff.py` | WSL2 (`13/13` E2E) & Win NTFS (`13/13` E2E) | **COMPLETE** | Histórico reportado (E2E) + unitários em `025e013` |
| **Fase 4D** | API HTTP loopback / Web UI (Standalone GUI MVP) | `ADR-006` / `ADR-009` / `ADR-011` (`DEC-012`: `FastAPI + Uvicorn` em `[web]`) | `src/image_encoder/api/`, `frontend/`, `scripts/dev_stack.py` | `tests/test_gui*.py` (incl. `test_gui7_standalone_e2e.py`) e `vitest` (`24/24`) | Linux/WSL2 (Win32 via mocks; sem Chrome/Playwright E2E) | **COMPLETE (Standalone MVP; `ADR-011` `16/19` aberta)** | `GUI-1..GUI-7.1` implementadas e adjudicadas (`GUI-MVP` encerrada); `TD-006` `IN_PROGRESS`; `ProgressCallback` e `CancellationToken` `OPEN` nos serviços restantes |
| **Fase 5A** | Motor de conversão declarativo e *No-Worse-Off* | `ADR-010` Rev. 5 (`CONCLUIDA`; `TD-004` `RESOLVED`) | `core/encoder/`, `adapters/{ffmpeg_encoder,exiftool_applier,process_utils}.py`, `application/encode.py` | `tests/test_phase5a_encode.py`, `tests/test_td004_color_tags.py` | WSL2 (`3.12.13`) & Win NTFS (`3.12.10`, `4/4` em `TD-004`) | **COMPLETE** | Reproduzido em WSL2 `3.12.13` e Win NTFS `3.12.10` |
| **Fase 5B Rev. 1–4** | Infra perceptual `FFmpeg` + domínio de cor/ICC fail-closed + calibração exploratória | Complemento à `ADR-010` (sem alterar perfis oficiais) | `adapters/ffmpeg_perceptual.py`, `scripts/calibrate_sdr.py`, `docs/reports/calibration/` | `tests/test_phase5b_perceptual.py` | Rev. 3: WSL2 `3.14` (`71/71`) & Win NTFS `3.12`/`3.14` (`70/71`, 1 skip); Rev. 4: WSL2 `3.12` (`73/73`) | **COMPLETE** | Reproduzido em `025e013` (WSL2 `3.12`) |

---

## 2. Matriz Consolidada de ADRs

| ADR | Título | Status | Impl. | Arquivada / ER | Dependências | Situação `M0` |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| `ADR-001` | Congelamento do Benchmark nos 6 Casos-Oráculo | `FROZEN` | `FROZEN` | `frozen/` | — | `FROZEN_OK` (links corrigidos) |
| `ADR-002` | Identidade, Proveniência (DAG) e Estados Ortogonais | `ACCEPTED` | `CONSOLIDADA` | `archive/` + `ADR-002-ER.md` | — | `ARCHIVED_OK` |
| `ADR-003` | Persistência SQLite (WAL) + Manifestos Selados | `ACCEPTED` | `CONSOLIDADA` | `archive/` + `ADR-003-ER.md` | `ADR-002` | `ARCHIVED_OK` |
| `ADR-004` | Quality Gate em Duas Camadas | `ACCEPTED` | `CONSOLIDADA` | **`archive/` + `ADR-004-ER.md` (fundacional)** | `ADR-002` | **`ARCHIVED_OK`** (`realized_via: 008, 010`) |
| `ADR-005` | Topologias Configuráveis, Staging e Shards ZIP | `ACCEPTED` | `CONSOLIDADA` | `archive/` + `ADR-005-ER.md` | `ADR-002`, `ADR-003` | `ARCHIVED_OK` |
| `ADR-006` | Core Headless e Contrato `image-rotation` | `ACCEPTED` | `CONSOLIDADA` | **`archive/` + `ADR-006-ER.md` (fundacional)** | `ADR-002`, `ADR-003` | **`ARCHIVED_OK`** (`realized_via: 007, 009`; 4D originalmente `DEFERRED` sob `ADR-006`, Standalone GUI MVP entregue posteriormente via `ADR-011`) |
| `ADR-007` | Application Services e CLI Operacional | `ACCEPTED` | `CONSOLIDADA` | `archive/` + `ADR-007-ER.md` | `ADR-002`, `ADR-003`, `ADR-005` | `ARCHIVED_OK` |
| `ADR-008` | Quality Gate Operacional Independente (MVP) | `ACCEPTED` | `CONSOLIDADA` (`34/34` MVP) | **`archive/` + `ADR-008-ER.md`** | `ADR-002`, `003`, `004`, `007` | **`ARCHIVED_OK`** (`hdr_strict` fail-closed; `TD-001`/`TD-002` `OPEN` em `M1`) |
| `ADR-009` | Handoff e Integração `image-rotation` | `ACCEPTED` | `CONSOLIDADA` (`25/25`, 4C `COMPLETE`) | **`archive/` + `ADR-009-ER.md`** | `ADR-002`, `003`, `006`, `008` | **`ARCHIVED_OK`** (`DEC-011` permanece `PENDING`/`OPEN` em `M1-B`) |
| `ADR-010` | Conversão Declarativa e *No-Worse-Off* (Rev. 5) | `ACCEPTED` | `CONSOLIDADA` | **`archive/` + `ADR-010-ER.md` (fundacional)** | `ADR-002`, `003`, `004`, `007`, `008` | **`ARCHIVED_OK`** (`TD-004` `RESOLVED`; perfis não calibrados) |
| `ADR-011` | API HTTP Loopback Mínima para GUI Web Standalone | **`ACCEPTED`** | `GUI-1..GUI-7.1` implementadas e adjudicadas (`GUI-MVP` encerrada); **NÃO arquivada** (`16/19`) | `ADR-011.md` / `BP` / `TODO` / `PI` (sem ER) | `ADR-002, 003, 006, 007, 008, 009` | **`ACCEPTED — NOT ARCHIVED`** (`ProgressCallback` e `CancellationToken` `OPEN`; `DEC-012`: `FastAPI + Uvicorn` em `[web]`) |

> **Esclarecimento crítico sobre `DEC-014`:** existem dois `DEC-014` distintos em ledgers locais diferentes:
> - **`ADR-008/DEC-014`:** limiares perceptuais, tolerâncias `ΔE` e adaptadores de inspeção — **parcialmente resolvido** (adaptadores em 4B.5/4B.6 e infra perceptual em 5B), **limiares e validação real `hdr_strict` permanecem abertos**.
> - **`ADR-009/DEC-014`:** Modelo B (CLI JSON out-of-process) — **`CONFIRMED` e concluído** na Fase 4C.

---

## 3. Resumo do Registro de Débito Técnico

Fonte canônica: [`docs/governance/tech-debt-registry.json`](./docs/governance/tech-debt-registry.json) (`11` itens: `5 OPEN`, `1 IN_PROGRESS`, `1 RESOLVED`, `1 DEFERRED`, `3 ACCEPTED_RISK`). Política de ownership: `project-maintainers` (atribuição explícita exigida ao promover para `IN_PROGRESS`, sem nomes pessoais inventados).

| ID | Prioridade | Status | Categoria | Resumo | Marco alvo |
| :--- | :---: | :---: | :--- | :--- | :--- |
| `TD-001` | `P1` | `OPEN` | `known_limitation` | Falta corpus real para calibração oficial de perfis SDR | `M1` |
| `TD-002` | `P1` | `OPEN` | `unverified_behavior` | Validação real HEIC 10-bit HDR / Display P3 (`hdr_strict`) | `M1` |
| `TD-005` | `P2` | `OPEN` | `unverified_behavior` | Placeholders online-only do Google Drive (`G:\`) não testados | `M2` |
| `TD-009` | `P3` | `OPEN` | `unverified_behavior` | Relatório exploratório Rev. 3 gerado com `git_dirty=True` | `M1` |
| `TD-011` | `P3` | `OPEN` | `future_enhancement` | Ausência de workflow de CI automatizado (`.github/workflows/`) | `M2` |
| `TD-004` | `P2` | `RESOLVED` | `known_limitation` | `FfmpegEncoderAdapter` agora emite tags explícitas de cor (`ADR-010` Rev. 5) | Resolvido |
| `TD-003` | `P2` | `ACCEPTED_RISK` | `known_limitation` | Limitações de SSIM/PSNR/XPSNR e exigência de ExifTool (fail-closed) | — |
| `TD-007` | `P2` | `ACCEPTED_RISK` | `known_limitation` | Durabilidade de diretório Windows NTFS vs POSIX `fsync(dir)` | — |
| `TD-008` | `P3` | `ACCEPTED_RISK` | `known_limitation` | Links quebrados em ERs gerados (`002`/`003`/`005`/`007`) e arquivo histórico | — |
| `TD-006` | `P3` | **`IN_PROGRESS`** | `deferred_capability` | API loopback + Web UI (**escopo exclusivo: Standalone MVP**, sem A/B visual e sem *Purge Queue*) | `GUI-MVP` |
| `TD-010` | `P3` | `DEFERRED` | `future_enhancement` | Automação de upload/verificação direta no TeraBox | — |

---

## 4. Próximo Passo Recomendado

Ver [`docs/.coldstorage/planning/gui-pre-mvp/GUI-IMPLEMENTATION-ROADMAP.md`](./docs/.coldstorage/planning/gui-pre-mvp/GUI-IMPLEMENTATION-ROADMAP.md), [`docs/.coldstorage/planning/gui-pre-mvp/GUI-ARCHITECTURE-ADJUDICATION.md`](./docs/.coldstorage/planning/gui-pre-mvp/GUI-ARCHITECTURE-ADJUDICATION.md) e [`docs/reports/corpus/M1-A-3C-CORPUS-DISPOSITION.md`](./docs/reports/corpus/M1-A-3C-CORPUS-DISPOSITION.md). **`ADR-011`** e **`DEC-012`** estão `ACCEPTED` (**`ADR-011` permanece `ACCEPTED — NOT ARCHIVED`**, `16/19`, `EM_ANDAMENTO / IN_PROGRESS`; *Zero-Unchecked Invariant* não satisfeito — `ProgressCallback` e `CancellationToken` seguem `OPEN` nos serviços restantes e nenhum `ADR-011-ER.md` foi gerado). **`TD-006`** está `IN_PROGRESS` (Standalone MVP). `GUI-1`..`GUI-7.1` estão implementadas e adjudicadas; `GUI-7.2`..`GUI-7.5` encerram a reconciliação documental; `GUI-MVP` está encerrada como marco funcional na release `v0.2.0` (`release/gui-mvp`). O polimento UX de `feat/gui-ux-dashboard-polish` já foi executado no commit `70ff815` (seguido de `681a5b8` e `eff2bc7`), e a reconciliação documental foi aplicada em `d43f989` (PR #3); **a conclusão do escopo UX não equivale à conclusão integral da `ADR-011`**. Os 9 commits de evolução `BILATERAL AUTO 4.0.1` (`docs/skills/bilateral-auto/`) e os artefatos de auditoria `--dry-run` (`docs/adr/ADR-INDEX.md`, `docs/reports/adr-archive-report-20261225_015652.md`) permanecem preservados em `feat/gui-mvp` @ `199a556`. Validação Win32 Job Object / `STARTUPINFOEXW` foi executada via mocks determinísticos em Linux/WSL2 (sem host Windows nativo) e sem Chrome/Playwright E2E. `TD-001`, `TD-002` e `ADR-009/DEC-011` permanecem `OPEN`. Nenhum próximo marco ou prioridade além da adjudicação pendente do PR #3 foi formalmente definido.
