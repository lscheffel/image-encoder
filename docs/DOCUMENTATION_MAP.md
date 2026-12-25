# Mapa Canônico de Documentação e Disposição de Artefatos (`M0`)

> **Última atualização:** `2026-12-25`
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
| **Roadmap consolidado M1 + Corpus + GUI Web** | [`docs/M1-CORPUS-GUI-ROADMAP.md`](./M1-CORPUS-GUI-ROADMAP.md) | Especificação para adjudicação bilateral (corpora, fontes, GUI Web standalone/hosted, contratos mínimos e reavaliação 4D) |
| **Plano de aquisição do corpus e licenças** | [`docs/CORPUS-ACQUISITION-PLAN.md`](./CORPUS-ACQUISITION-PLAN.md) | Lista mínima de aquisição, segregação por licença (`CC0`/`Permissiva`/`Freeware`/`CC-BY-SA`/excluídos) e manifesto |
| **Contratos de aplicação (GUI Web)** | [`docs/APPLICATION-CONTRACTS-GUI.md`](./APPLICATION-CONTRACTS-GUI.md) | Especificação técnica de `ProgressEvent`, `CancellationToken` e consultas paginadas read-only |
| **ADR-011 (API Loopback Standalone)** | [`docs/adr/ADR-011.md`](./adr/ADR-011.md) (`BP`, `TODO`, `PI`) | **`ACCEPTED — NOT ARCHIVED`** (`16/19`, `EM_ANDAMENTO / IN_PROGRESS`; `DEC-012`: `FastAPI + Uvicorn` em `[web]`; `TD-006` `IN_PROGRESS` para Standalone MVP; `GUI-1`..`GUI-7.1` implementadas e adjudicadas; `GUI-7.2`..`GUI-7.5` reconciliação documental encerrada; `ProgressCallback` e `CancellationToken` `OPEN`; sem ER gerado) |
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
| `docs/adr/ADR-004-ER.md`, `006-ER.md`, `008-ER.md`, `009-ER.md`, `010-ER.md` | Certificados gerados (`ARCHIVED_OK`) | **Arquivadas via `spx adr archive`** | Decision Sets movidos para `docs/adr/archive/`; ERs na raiz (`ADR-009/DEC-011` segue `PENDING`/`OPEN` em `M1-B`) |
| `docs/adr/ADR-002-ER.md`, `003-ER.md`, `005-ER.md`, `007-ER.md` | Certificados gerados | **Mantidos intactos** | Invariante proíbe edição manual; links `./ADR-00X.md` (incluindo `ADR-007-ER.md`) registrados em `TD-008` |
| `docs/reports/adr-archive-report-*.md` (21 arquivos anteriores) | Evidência histórica gerada | **Retidos sem exclusão** | Registram histórico de auditoria do Janitor; não são status atual |
| `docs/reports/adr-archive-report-20261220_173447.md` | Saída `--dry-run` **não rastreada** | **Removida apenas localmente** | Nunca foi commitada no Git (`git show --name-status 3158942`: `0` deleções) |
| `docs/reports/calibration/sdr-calibration-report.{json,md}` | Evidência gerada (exploratória) | **Mantidos intactos** | Proveniência da Rev. 3 preservada (`TD-001`, `TD-009`) |
| `inventario-acervo-2026-12-17.ps1`, `converter-lote-resumivel-v2-2026-12-17.ps1` | Históricos / referência experimental | **Mantidos intactos** | Preservam origem empírica do projeto |
| `scripts/benchmark_oracle.py`, `scripts/calibrate_sdr.py`, `scripts/quality_gate.sh` | Ferramental operacional | **Mantidos intactos** | Suportam `ADR-001`, calibração e quality gate |
