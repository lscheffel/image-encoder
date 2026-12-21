# Mapa Canônico de Documentação e Disposição de Artefatos (`M0`)

> **Última atualização:** `2026-12-20`
> **Objetivo:** Estabelecer uma única árvore navegável identificando quais documentos são canônicos, históricos, congelados, evidência gerada ou exceções conhecidas.

---

## 1. Arquitetura Canônica de Documentação

| Categoria | Documento(s) | Papel / Autoridade |
| :--- | :--- | :--- |
| **Visão geral do projeto** | [`README.md`](../README.md) | Porta de entrada executiva, diagrama Mermaid, requisitos e mapa de diretórios |
| **Guia operacional** | [`USAGE.md`](../USAGE.md) | Referência prática real da CLI `image-encoder` e troubleshooting |
| **Histórico de mudanças** | [`CHANGELOG.md`](../CHANGELOG.md) | Keep a Changelog sincronizado com commits reais |
| **Notas de release** | [`RELEASE-NOTES.md`](../RELEASE-NOTES.md) | Valor entregue, garantias, limitações e `structural_only` |
| **Memória / Estado atual** | [`STATE.md`](../STATE.md) | Baseline `M0`, matriz de marcos/evidências, matriz de ADRs e resumo de débitos |
| **Instruções para agentes** | [`AGENTS.md`](../AGENTS.md), [`GEMINI.md`](../GEMINI.md) | SSOT de invariantes de engenharia, comandos e política linguística |
| **Índice e ADRs** | [`docs/adr/ADR-INDEX.md`](./adr/ADR-INDEX.md), `docs/adr/ADR-*.md` | Autoridade arquitetural e decisões formais |
| **Evidence Records (ER)** | `docs/adr/ADR-002-ER.md`, `003-ER.md`, `005-ER.md`, `007-ER.md` | Certificados gerados algoritmicamente pelo `adr-archive` |
| **Registro de débito técnico** | [`docs/governance/tech-debt-registry.json`](./governance/tech-debt-registry.json) | Fonte única estruturada de débitos (`TD-001`..`TD-011`) |
| **Roadmap reconciliado** | [`docs/PLANO-ACAO-BILATERAL-GARIMPO.md`](./PLANO-ACAO-BILATERAL-GARIMPO.md) | Histórico de fases e direção estratégica |
| **Prontidão do próximo marco** | [`docs/NEXT_MILESTONE_READINESS.md`](./NEXT_MILESTONE_READINESS.md) | Avaliação comparativa e critérios de entrada/saída para `M1` |
| **Auditoria de documentação** | [`docs/DOCUMENTATION_AUDIT_REPORT.md`](./DOCUMENTATION_AUDIT_REPORT.md) | Relatório de conformidade `technical-documentation` (Fase 7) |
| **Protocolo de benchmark** | [`docs/BENCHMARK-PROTOCOL.md`](./BENCHMARK-PROTOCOL.md) | Protocolo pronto para reativação de `ADR-001` |
| **Evidência de calibração** | [`docs/reports/calibration/sdr-calibration-report.md`](./reports/calibration/sdr-calibration-report.md) (`.json`) | Evidência exploratória sintética (Rev. 3) — **não** ativa limiares |

---

## 2. Disposição Completa de Artefatos Existentes

| Artefato / Conjunto | Classificação | Ação em `M0` | Justificativa |
| :--- | :--- | :--- | :--- |
| `README.md` | Canônico (estava defasado — template bootstrap) | **Atualizado** | Substituído por visão geral fiel ao código |
| `AGENTS.md` | Canônico (estava genérico) | **Atualizado** | Enriquecido com invariantes reais, zero-dep e CLI |
| `GEMINI.md` | Canônico (proxy conciso) | **Mantido** | Já aponta corretamente para `AGENTS.md` |
| `CHANGELOG.md`, `USAGE.md`, `RELEASE-NOTES.md`, `STATE.md` | Canônicos (ausentes) | **Criados** | Completa os 6 pilares obrigatórios de `technical-documentation` |
| `docs/adr/frozen/ADR-001.md` | Congelada (`FROZEN`) | **Mantida** (link corrigido) | Gatilhos de descongelamento preservados |
| `docs/adr/archive/ADR-002*.md`, `003*.md`, `005*.md` | Arquivadas (histórico) | **Mantidas intactas** | Evidência histórica preservada; possuem ERs na raiz |
| `docs/adr/ADR-007*.md` | Concluída (`20/20`) | **Arquivada via `spx adr archive`** | Gerado `ADR-007-ER.md`; Decision Set movido para `archive/` |
| `docs/adr/ADR-004.md`, `ADR-006.md` | Fundacionais ativas (`NO_TODO`) | **Mantidas** (links e notas atualizados) | Não possuem TODO próprio; realizadas por `008`/`010` e `007`/`009` |
| `docs/adr/ADR-008*.md` | Ativa (`IN_PROGRESS 33/34`) | **Mantida** | `DEC-014` parcial (`hdr_strict` / limiares abertos) |
| `docs/adr/ADR-009*.md` | Ativa (`25/25`, `READY_TO_GENERATE_ER`) | **Mantida** | Bloqueada por `UNRESOLVED_DEPENDENCY` (`006`/`008`) |
| `docs/adr/ADR-010.md` | Ativa (`CONCLUIDA / NO_TODO`, Rev. 4) | **Mantida intacta** | Garantias normativas preservadas (`structural_only`) |
| `docs/adr/ADR-002-ER.md`, `003-ER.md`, `005-ER.md`, `007-ER.md` | Certificados gerados | **Mantidos intactos** | Invariante proíbe edição manual; links `./ADR-00X.md` (incluindo `ADR-007-ER.md`) registrados em `TD-008` |
| `docs/reports/adr-archive-report-*.md` (21 arquivos anteriores) | Evidência histórica gerada | **Retidos sem exclusão** | Registram histórico de auditoria do Janitor; não são status atual |
| `docs/reports/adr-archive-report-20261220_173447.md` | Saída `--dry-run` **não rastreada** | **Removida apenas localmente** | Nunca foi commitada no Git (`git show --name-status 3158942`: `0` deleções) |
| `docs/reports/calibration/sdr-calibration-report.{json,md}` | Evidência gerada (exploratória) | **Mantidos intactos** | Proveniência da Rev. 3 preservada (`TD-001`, `TD-009`) |
| `inventario-acervo-2026-12-17.ps1`, `converter-lote-resumivel-v2-2026-12-17.ps1` | Históricos / referência experimental | **Mantidos intactos** | Preservam origem empírica do projeto |
| `scripts/benchmark_oracle.py`, `scripts/calibrate_sdr.py`, `scripts/quality_gate.sh` | Ferramental operacional | **Mantidos intactos** | Suportam `ADR-001`, calibração e quality gate |
