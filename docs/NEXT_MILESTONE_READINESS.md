# Prontidão para o Próximo Marco (`M1` — Recomendado)

> **Data:** `2026-12-20`
> **Baseline herdada:** `M0 — Canonical State Consolidation` (código funcional em `025e0134709e27b8843eb0a28b821a3e3c5a45b6`)
> **Status:** Documento de preparação — **não** inicia execução do próximo marco.

---

## 1. Avaliação Comparativa de Candidatos

| Candidato | Valor entregue | Desbloqueia | Bloqueios / Pré-requisitos | Recomendação |
| :--- | :--- | :--- | :--- | :---: |
| **A. `M1 — Real-Corpus Calibration, Color Tagging & HDR Validation`** | Calibração real de `sdr_default`/`screenshot_ui`, emissão de tags `-colorspace`/`-color_range` no encoder (`TD-004`) e validação real de `hdr_strict` (`TD-002`) | `TD-001`, `TD-002`, `TD-004`, `ADR-008/DEC-014`, `ADR-009/DEC-011`, encerramento de `ADR-008` e `ADR-009` | Amostra real representativa (ou 1 shard ZIP baixado do TeraBox) | **Recomendado como `M1`** |
| **B. `M2 — Operational Hardening & CI`** | Teste controlado em `G:\` (placeholders online-only, `TD-005`), reexecução limpa de calibração (`TD-009`) e CI automatizado | `TD-005`, `TD-009` | Acesso a pasta controlada em `G:\` | Secundário (`M2`) |
| **C. Fase 4D (API local / Web UI)** | Interface visual para duplicatas e `Purge Queue` | `TD-006` | Demanda comprovada fora do `image-rotation` | **Manter postergado** |

---

## 2. Ficha do Marco Recomendado: `M1 — Real-Corpus Calibration, Color Tagging & HDR Validation`

1. **Baseline canônica atual:** Fases 3A–5B Rev. 4 concluídas, `ADR-007` arquivada (`ER`), `M0` consolidado, `assurance_scope="structural_only"`.
2. **Capacidades concluídas herdadas:** Ledger SQLite `v4`, ingestão defensiva, dedup L1–L3, shards ZIP `STORE`, CLI operacional, Quality Gate + adaptadores reais, handoff bilateral `image-rotation` (Modelo B), motor declarativo `encode` *No-Worse-Off* e provedor perceptual fail-closed (`FFmpeg` + ICC via `ExifTool`).
3. **Restrições arquiteturais vigentes:** zero deps Python obrigatórias, `shell=False`, *Core* isolado de subprocess/I/O externo, originais imutáveis, sem acoplamento SQLite com `image-rotation`.
4. **Débito técnico alvo:** `TD-001`, `TD-002`, `TD-004` (e opcionalmente `TD-009`).
5. **Dependências / Evidência externa exigida:**
   - Amostra real representativa (fotos, screenshots UI, texturas, baixa luz, **HEIC 10-bit HDR / Display P3**, Live/Motion Photo);
   - Decisão formal de revisão da `ADR-010` caso `FfmpegEncoderAdapter` passe a emitir `-colorspace`/`-color_range` explícitos.
6. **Escopo explicitamente incluído:**
   - Descongelar `ADR-001` sobre a amostra real;
   - Revisar `FfmpegEncoderAdapter` (emissão de tags SDR explícitas) em ADR/revisão controlada;
   - Executar sweep calibratório em corpus real e avaliar ativação de limiares via nova decisão arquitetural;
   - Validar `hdr_strict` ponta a ponta e fechar `ADR-008/DEC-014` e `ADR-009/DEC-011`.
7. **Escopo explicitamente excluído:**
   - Fase 4D (API local / Web UI);
   - Automação de upload TeraBox (`TD-010`);
   - Mudanças de schema SQLite não motivadas por ADR;
   - Novas dependências Python obrigatórias.
8. **Critérios de entrada:**
   - `M0` revisado e aprovado pelo arquiteto bilateral;
   - Amostra real disponível localmente (fora de `G:\` ativo);
   - `ffmpeg`, `ffprobe` e `exiftool` disponíveis nos ambientes alvo (WSL2 e Windows NTFS).
9. **Critérios de saída:**
   - `sdr_default` e `screenshot_ui` com decisão formal documentada (calibrados com evidência ou mantidos não calibrados com justificativa);
   - `hdr_strict` validado com amostra real HEIC 10-bit HDR (ou bloqueio formal atualizado);
   - `FfmpegEncoderAdapter` emitindo tags de cor compatíveis com validação perceptual fail-closed (eliminando `TD-004`);
   - Testes verdes em WSL2 e Windows NTFS (`ruff`, `mypy --strict`, `pytest`).
