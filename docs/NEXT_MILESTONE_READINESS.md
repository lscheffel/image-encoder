# Prontidão para o Próximo Marco (`M1` e Preparação GUI Web)

> **Data:** `2026-12-24`
> **Base `main`:** `9f3179e` (branch ativa: `feat/gui-mvp` criada de `feat/m1-corpus-acquisition` @ `611864d`)
> **Status:** `GUI-1`..`GUI-6` aprovadas e encerradas; `GUI-7` / `GUI-7.1` (serving estático `--static-dir`, allowlist SPA, URL routing `/`, `/acervo`, `/operacoes`, `/inspecao`, `/sistema`, E2E HTTP real e reconciliação documental) aguardam adjudicação independente final. `ADR-011` permanece `ACCEPTED — NOT ARCHIVED`. Calibração oficial segue não autorizada.
> **Referências atuais:** [`docs/GUI-IMPLEMENTATION-ROADMAP.md`](./GUI-IMPLEMENTATION-ROADMAP.md) · [`docs/GUI-ARCHITECTURE-ADJUDICATION.md`](./GUI-ARCHITECTURE-ADJUDICATION.md) · [`docs/M1-A-3C-CORPUS-DISPOSITION.md`](./M1-A-3C-CORPUS-DISPOSITION.md)

---

## 1. Avaliação Comparativa de Candidatos

| Candidato | Valor entregue | Desbloqueia | Bloqueios / Pré-requisitos | Estado atual |
| :--- | :--- | :--- | :--- | :---: |
| **A. `M1-A` — Calibração SDR em Corpus Real** | Avaliação empírica de `sdr_default` e `screenshot_ui` em árvore limpa (`git_dirty=False`) | `TD-001`, `TD-009` | Fechamento `M1-A.3c` concluído (`21` utilizáveis, `2` excluídos para regressão, `GAP_420_SRGB` residual) | **Não autorizada** |
| **B. `M1-B` — Validação HDR Real (`hdr_strict`)** | Validação ponta a ponta HEIC 10-bit HDR / Display P3 / GainMap / GPS (incluindo `image-rotation`) | `TD-002`, `ADR-009/DEC-011` | Amostras reais HEIC 10-bit HDR / Display P3 | **Bloqueada (aguarda corpus)** |
| **C. Preparação GUI Web (`GUI-0` / `GUI-0.1`)** | Adjudicação `ADR-011`, `DEC-012` e roadmap faseado `GUI-1`..`GUI-7` | Desbloqueia implementação da GUI | Nenhum bloqueio de corpus | **Concluída (`ACCEPTED`)** |
| **D. GUI Web Standalone MVP (`TD-006`)** | `GUI-1`..`GUI-6` aprovadas; `GUI-7` / `GUI-7.1` implementadas (serving `--static-dir`, URL routing, E2E HTTP real e docs reconciliadas) | `TD-006` | Adjudicação independente final de `GUI-7.1` | **`IN_PROGRESS` (aguarda adjudicação final)** |
| **E. `M2` — Operational Hardening & CI** | Teste em `G:\` (`TD-005`) e CI automatizado (`TD-011`) | `TD-005`, `TD-011` | Pasta controlada em `G:\` | Secundário (`M2`) |

> **Correção material aplicada:** `TD-004` (emissão de tags explícitas `-colorspace`/`-color_range` em `FfmpegEncoderAdapter`) já está **`RESOLVED`** (`ADR-010` Rev. 5, `tech-debt-registry.json`) e foi removido do escopo e critérios de saída de `M1`.

---

## 2. Ficha da `M1` (`M1-A` SDR e `M1-B` HDR)

1. **Baseline canônica:** `ADR-001` `FROZEN_OK`; `ADR-002` a `ADR-010` `ARCHIVED_OK`; `TD-004` `RESOLVED`; `assurance_scope="structural_only"`, `parameters_calibrated=False`, `min_savings_pct=None`, `hdr_strict.operational=False`.
2. **Débito técnico alvo:** `TD-001` (`OPEN`, `M1-A`), `TD-002` (`OPEN`, `M1-B`), `TD-009` (`OPEN`, proveniência limpa em `M1-A`) e `ADR-009/DEC-011` (`PENDING`/`OPEN`, `M1-B`).
3. **Pré-requisitos externos exigidos:**
   - **M1-A:** corpus real SDR representativo disponível localmente (fora de `G:\` ativo);
   - **M1-B:** amostras reais HEIC 10-bit HDR (PQ/BT.2020, HLG se suportado), Display P3, GainMap e EXIF/GPS (Display P3 10-bit isolado **não** comprova HDR);
   - `ffmpeg`, `ffprobe` e `exiftool` nos ambientes alvo.
4. **Escopo explicitamente excluído neste estágio:**
   - Calibração oficial SDR sem adjudicação dedicada;
   - Validação/simulação HDR sem corpus real;
   - Alteração de invariantes ou fechamento de `DEC-011`, `TD-001` ou `TD-002`;
   - Autoaprovação ou arquivamento de `ADR-011` (aguarda adjudicação independente final de `GUI-7`/`GUI-7.1`/`GUI-7.2`).
5. **Critérios de saída de `M1`:**
   - `M1-A`: relatório de `scripts/calibrate_sdr.py` em corpus real com `git_dirty=False` + adjudicação formal via ADR sobre parâmetros e `min_savings_pct`;
   - `M1-B`: validação ponta a ponta (incluindo `image-rotation`) com amostras reais HDR ou manutenção formal do bloqueio fail-closed.
