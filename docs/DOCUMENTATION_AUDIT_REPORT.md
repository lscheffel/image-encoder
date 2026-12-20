# Relatório de Auditoria Documental (`M0` — `technical-documentation` v2.1.0)

- **Data:** `2026-12-20`
- **Branch:** `feat/phase5b-ffmpeg-perceptual-calibration`
- **Baseline funcional:** `025e0134709e27b8843eb0a28b821a3e3c5a45b6`
- **Metodologia:** `technical-documentation` v2.1.0 + `adr-archive` v3.1.0 (`spx adr archive`)

---

## 1. Auditoria dos 6 Pilares Canônicos

| Pilar | Arquivo | Estado anterior | Ação em `M0` | Estado final |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `README.md` | Template bootstrap (916 B) | **UPDATE** | Completo (arquitetura Mermaid, mapa, requisitos, escopo `structural_only`) |
| 2 | `CHANGELOG.md` | Ausente | **CREATE** | Keep a Changelog sincronizado com `git log` (Fases 3A–5B Rev. 4 + `M0`) |
| 3 | `USAGE.md` | Ausente | **CREATE** | Comandos reais extraídos diretamente de `src/image_encoder/cli/main.py` |
| 4 | `RELEASE-NOTES.md` | Ausente | **CREATE** | Destaques `0.1.0`, limitações e garantias não assumidas |
| 5 | `STATE.md` | Ausente | **CREATE** | Matriz de marcos/evidências, matriz de ADRs e resumo de `tech-debt-registry.json` |
| 6 | `AGENTS.md` / `GEMINI.md` | `AGENTS.md` genérico / `GEMINI.md` proxy OK | **UPDATE / MAINTAIN** | `AGENTS.md` enriquecido com invariantes reais; `GEMINI.md` mantido conciso |

**Score de Conformidade dos 6 Pilares:** `6 / 6 (100%)`

---

## 2. Governança de ADRs e Janitor (`adr-archive`)

- **Arquivamento executado em `M0`:** `ADR-007` arquivada via `spx adr archive ADR-007` (gerou `docs/adr/ADR-007-ER.md` algoritmicamente; 4 artefatos movidos para `docs/adr/archive/`).
- **Exceções legítimas documentadas (não mascaradas):**
  - `ADR-004` e `ADR-006`: decisões fundacionais sem checklist `*-TODO.md` (`NO_TODO`). Não foram forjados ERs.
  - `ADR-008`: `IN_PROGRESS` (`33/34`) — `DEC-014` parcial (limiares perceptuais e validação real de `hdr_strict` abertos por dependência de `ADR-001 FROZEN`).
  - `ADR-009`: `25/25` (`READY_TO_GENERATE_ER`), porém bloqueada no Janitor por `UNRESOLVED_DEPENDENCY` (`ADR-006` e `ADR-008` sem ER).
  - `ADR-010`: `ACCEPTED` Rev. 4, `CONCLUIDA` (`NO_TODO`). Não foi forjado ER.
  - `ADR-002-ER.md`, `ADR-003-ER.md`, `ADR-005-ER.md`: contêm links legados para `./ADR-00X.md` e `./archive/ADR-00X-{BP,PI}.md`; registrados como **`TD-008` (`ACCEPTED_RISK`)** porque o invariante `adr-archive §2.2` proíbe edição manual de `*-ER.md`.

---

## 3. Auditoria de Links Relativos Internos

- **Antes de `M0`:** `27` links relativos quebrados encontrados (em `ADR-001`, `ADR-004`, `ADR-006`, `ADR-002/003/005-ER.md` e `archive/ADR-002/003/005.md`).
- **Corrigidos em `M0`:** todos os links quebrados em **documentos ativos/congelados** (`docs/adr/frozen/ADR-001.md`, `docs/adr/ADR-004.md`, `docs/adr/ADR-006.md`).
- **Mantidos intactos por invariante de governança:** links históricos em `docs/adr/archive/` e em `*-ER.md` gerados algoritmicamente (`TD-008`).

---

## 4. Integridade de Código, Schema e Dependências

- Nenhum arquivo em `src/`, `tests/`, `scripts/`, `pyproject.toml` ou schema SQLite (`v4`) foi modificado em `M0`.
- `assurance_scope="structural_only"`, `parameters_calibrated=False` e `min_savings_pct=None` preservados integralmente.
