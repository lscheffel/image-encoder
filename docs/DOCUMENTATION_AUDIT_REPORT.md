# Relatório de Auditoria Documental (`M0 Rev. 2` + Adendos `Rev. 3–4` — `technical-documentation` v2.1.0)

- **Data:** `2026-12-21`
- **Branch:** `feat/phase5b-ffmpeg-perceptual-calibration`
- **Commit `M0` inicial:** `3158942d65b588f43fc6c59ca558c8f989b6aa0a`
- **Baseline funcional:** `025e0134709e27b8843eb0a28b821a3e3c5a45b6`
- **Proveniência de versões (`adr-archive`):**
  - Documentação da skill (`SKILL.md`): **`v3.1.0`**.
  - Template embutido no certificado gerado pelo Gatekeeper `spx adr archive` / `audit.py`: **`v2.1.0`** (`GATEKEEPER: adr-archive / audit.py v2.1.0`, observado em `ADR-007-ER.md`). Camadas distintas — nenhuma foi normalizada silenciosamente.

---

## 1. Auditoria dos 6 Pilares Canônicos

| Pilar | Arquivo | Ação em `M0` | Estado em `M0 Rev. 4` |
| :---: | :--- | :---: | :--- |
| 1 | `README.md` | **UPDATE** | Completo (arquitetura Mermaid, mapa, requisitos, `structural_only`) |
| 2 | `CHANGELOG.md` | **CREATE** | Keep a Changelog sincronizado com commits reais |
| 3 | `USAGE.md` | **CREATE** | Comandos reais extraídos de `src/image_encoder/cli/main.py` |
| 4 | `RELEASE-NOTES.md` | **CREATE** | Atualizado para `11` débitos (`TD-001`..`TD-011`) e `ADR-009` `CONCLUIDA` |
| 5 | `STATE.md` | **CREATE** | Atualizado com status reconciliados, política de ownership e `TD-008`/`TD-009`/`TD-011` |
| 6 | `AGENTS.md` / `GEMINI.md` | **UPDATE / MAINTAIN** | `AGENTS.md` enriquecido com invariantes reais; `GEMINI.md` conciso |

**Score de Conformidade dos 6 Pilares:** `6 / 6 (100%)`

---

## 2. Correções Factuais de `M0` (baseadas em `git show --name-status 3158942`)

- **Contagem exata de `3158942`:** `10` adicionados (`A`), `8` modificados (`M`), `4` renomeados/arquivados (`R`), `0` deletados (`D`) — total **`22`** arquivos. (O handoff inicial de `M0` informou erroneamente "6 updated" embora listasse 8 caminhos `M` contando `ADR-001.md`.)
- **Relatório transitório `docs/reports/adr-archive-report-20261220_173447.md`:** foi gerado localmente pelo `--dry-run` no preflight de `M0` e removido **enquanto ainda não rastreado** (`untracked`). Não houve deleção no Git em `3158942`.

---

## 3. Governança de ADRs e Janitor (`adr-archive`)

- **`ADR-007`:** arquivada oficialmente via `spx adr archive ADR-007` (`ADR-007-ER.md` gerado; 4 artefatos movidos para `docs/adr/archive/`).
- **`ADR-004` e `ADR-006`:** front matter reconciliado (`REALIZADA_VIA_ADR-008_ADR-010` e `REALIZADA_VIA_ADR-007_ADR-009`, `has_todo: false`). Permanecem ativas como decisões fundacionais (`NO_TODO`); nenhum ER forjado.
- **`ADR-008`:** front matter reconciliado para `IN_PROGRESS` (`33/34`); texto obsoleto de §6/§7 ("`PROPOSED` / zero código") substituído pelo estado real. `DEC-014` permanece parcialmente aberto (`hdr_strict` e calibração perceptual).
- **`ADR-009`:** front matter reconciliado para `CONCLUIDA` (`25/25`, Fase 4C `COMPLETE`); texto obsoleto de §6/§7 e título de `ADR-009-TODO.md` ("Pendente Aprovação") corrigidos. Arquivamento bloqueado legitimamente por `UNRESOLVED_DEPENDENCY` (`ADR-006` e `ADR-008`). `DEC-011` permanece aberto.
- **`ADR-010`:** `ACCEPTED` Rev. 4, `CONCLUIDA` (`NO_TODO`), intacta.

---

## 4. Auditoria Separada de Links Relativos Internos

- **Documentos ativos / canônicos / congelados:** **`0` links quebrados** (corrigidos `ADR-001`, `ADR-004`, `ADR-006`, `ADR-008`).
- **Evidence Records (`*-ER.md`) gerados algoritmicamente:** **`10` links quebrados** — incluindo **`docs/adr/ADR-007-ER.md -> ./ADR-007.md`** (além de `ADR-002-ER.md`, `003-ER.md`, `005-ER.md`). Não editados manualmente (invariante `adr-archive §2.2`); defeito do template registrado em **`TD-008` (`ACCEPTED_RISK`)**.
- **Documentos históricos em `docs/adr/archive/`:** **`12` links históricos** (`6` slugs antigos em `002`/`003`/`005` + `6` caminhos relativos pré-movimentação em `archive/ADR-007.md`) preservados sem alteração.

---

## 5. Registro de Débito Técnico (`docs/governance/tech-debt-registry.json`)

- **Total:** `11` itens (`6 OPEN`, `2 DEFERRED`, `3 ACCEPTED_RISK`, `0 RESOLVED`).
- **Ownership policy:** adicionada em nível de projeto (`project-maintainers`, atribuição explícita obrigatória ao entrar em `IN_PROGRESS`; zero nomes pessoais inventados). Em **`TD-008`**, `project-maintainers` coordena o acompanhamento; `SynPraxis adr-archive` está registrado como dependência externa com **responsável upstream não confirmado**.
- **`TD-009` desmembrado:** `TD-009` (`git_dirty=True` na proveniência do relatório Rev. 3) e `TD-011` (ausência de CI em `.github/workflows/`).
- **`TD-008` expandido:** inclui explicitamente `docs/adr/ADR-007-ER.md`.
- **Campos do relatório gerado pelo Janitor (`M0 Rev. 3`):**
  - `Domínio: None` ocorría porque o registro canônico usava `category` em vez do campo `domain` esperado pelo template externo `adr-archive`. O campo `domain` foi adicionado a todos os 11 itens.
  - `Mitigação: N/A` é emitido pelo template externo quando não há ADR de mitigação vinculada (`mitigated_by` / `mitigation_adr`). Mantido honestamente sem fabricar mitigações inexistentes.
  - **Portabilidade de caminho absoluto:** a linha `READY_TO_GENERATE_ER: ADR-009 (Path: /home/loupan/...)` é gerada pelo template externo do `spx adr archive` com o path absoluto do host executor; relatórios brutos gerados **não** são editados manualmente.

---

## 6. Integridade de Código, Schema e Dependências

- Zero alterações em `src/`, `tests/`, `scripts/`, `pyproject.toml`, `image-rotation` ou schema SQLite (`v4`).
- `assurance_scope="structural_only"`, `parameters_calibrated=False` e `min_savings_pct=None` preservados integralmente.

---

## 7. Adendo — Revisões Finais `M0 Rev. 3` e `M0 Rev. 4`

- **`M0 Rev. 3` (`4055363`):** eliminadas referências residuais obsoletas a estados antigos de `ADR-004`/`006`/`007` em `ADR-008.md` e `ADR-009.md`; ajustado owner de `TD-008` para `project-maintainers` com `upstream_dependency` externa não confirmada; adicionado campo `domain` aos 11 débitos (eliminando `Domínio: None` no relatório do Janitor).
- **`M0 Rev. 4`:** contextualizado como diagnóstico histórico o trecho inicial de `ADR-008.md` §1; removido path absoluto local (`/home/loupan/...`) de `ADR-009.md` §1 em favor do identificador lógico portátil `image-rotation`; atualizadas referências de revisão para `M0 Rev. 4` em `ADR-008.md`, `ADR-009.md`, `STATE.md` (data `2026-12-21`) e neste relatório.
