# Prontidão para o Próximo Marco (`M1` e Preparação GUI Web)

> **Data:** `2026-12-21`
> **Base `main`:** `ad8a605` (branch de documentação: `docs/m1-corpus-gui-roadmap`)
> **Status:** Documento de preparação — **não** autoriza implementação operacional nem calibração oficial.
> **Especificação detalhada:** [`docs/M1-CORPUS-GUI-ROADMAP.md`](./M1-CORPUS-GUI-ROADMAP.md)

---

## 1. Avaliação Comparativa de Candidatos

| Candidato | Valor entregue | Desbloqueia | Bloqueios / Pré-requisitos | Estado atual |
| :--- | :--- | :--- | :--- | :---: |
| **A. `M1-A` — Calibração SDR em Corpus Real** | Avaliação empírica de `sdr_default` e `screenshot_ui` em árvore limpa (`git_dirty=False`) | `TD-001`, `TD-009` | Corpus real SDR representativo (50–75 imagens) | **Bloqueada (aguarda corpus)** |
| **B. `M1-B` — Validação HDR Real (`hdr_strict`)** | Validação ponta a ponta HEIC 10-bit HDR / Display P3 / GainMap / GPS (incluindo `image-rotation`) | `TD-002`, `ADR-009/DEC-011` | Amostras reais HEIC 10-bit HDR / Display P3 | **Bloqueada (aguarda corpus)** |
| **C. Preparação GUI Web (especificação)** | Alinhamento ao template *Darkroom Studio* (`image-rotation`), contratos mínimos e Dual Deployment | Decisão arquitetural da GUI e reavaliação da 4D | Nenhum bloqueio de corpus | **Especificada (aguarda adjudicação)** |
| **D. Fase 4D (API HTTP local / Web UI)** | API loopback + UI operacional | `TD-006` | Adjudicação formal após escolha da topologia Web | **Postergada (`DEFERRED`)** |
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
4. **Escopo explicitamente excluído desta fase documental:**
   - Calibração oficial SDR sem corpus real;
   - Validação/simulação HDR sem corpus real;
   - Implementação operacional da GUI Web ou API HTTP (Fase 4D);
   - Alteração de invariantes ou fechamento de `DEC-011`, `TD-001`, `TD-002` ou `TD-006`.
5. **Critérios de saída de `M1`:**
   - `M1-A`: relatório de `scripts/calibrate_sdr.py` em corpus real com `git_dirty=False` + adjudicação formal via ADR sobre parâmetros e `min_savings_pct`;
   - `M1-B`: validação ponta a ponta (incluindo `image-rotation`) com amostras reais HDR ou manutenção formal do bloqueio fail-closed.
