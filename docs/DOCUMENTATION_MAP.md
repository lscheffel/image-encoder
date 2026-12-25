# Mapa Canônico de Documentação (`image-encoder`)

> **Última atualização:** `2026-12-25` (reconciliação documental `BILAT-20261225-001-R2`)
> **Objetivo:** Fornecer uma única árvore navegável e autoritativa separando documentação **viva/canônica** de **cold storage histórico**, com ponteiros explícitos de governança (`ADR-011`, `tech-debt-registry.json`, ERs e scripts legados).

---

## 1. Visão Geral da Árvore Documental

```text
/
├── README.md                                  # Porta de entrada executiva (vivo)
├── AGENTS.md                                  # SSOT de invariantes para agentes (vivo)
├── GEMINI.md                                  # Proxy de runtime para agentes (vivo)
├── CHANGELOG.md                               # Histórico de mudanças — Keep a Changelog (vivo)
├── RELEASE-NOTES.md                           # Notas de release v0.2.0 + histórico v0.1.0 (vivo)
├── STATE.md                                   # Memória persistente e estado atual (vivo)
├── USAGE.md                                   # Guia operacional da CLI (vivo)
├── scripts/
│   ├── benchmark_oracle.py                    # Ferramental operacional (ADR-001 FROZEN)
│   ├── calibrate_sdr.py                       # Sweep exploratório SDR
│   ├── dev_config.py / dev_stack.py           # Orquestração dev GUI
│   ├── eval_corpus_sdr.py                     # Avaliação de corpus SDR
│   ├── bootstrap.py / quality_gate.sh         # Bootstrap e quality gate
│   └── legacy/                                # Scripts PowerShell históricos (não-runtime)
│       ├── converter-lote-resumivel-v2-2026-12-17.ps1
│       └── inventario-acervo-2026-12-17.ps1
└── docs/
    ├── DOCUMENTATION_MAP.md                   # Este mapa canônico
    ├── DOCUMENTATION_AUDIT_REPORT.md          # Relatório de conformidade technical-documentation
    ├── adr/                                   # Autoridade arquitetural (ADRs, índice, ERs, archive/, frozen/)
    ├── governance/                            # Registro estruturado de débito técnico
    │   └── tech-debt-registry.json
    ├── specifications/                        # Contratos técnicos ativos
    │   └── APPLICATION-CONTRACTS-GUI.md
    ├── reference/                             # Protocolos e referências técnicas
    │   └── BENCHMARK-PROTOCOL.md
    ├── plans/                                 # Roadmaps e planos ativos
    │   ├── M1-CORPUS-GUI-ROADMAP.md
    │   └── corpus/
    │       └── CORPUS-ACQUISITION-PLAN.md
    ├── reports/                               # Relatórios vivos e evidências atuais
    │   ├── calibration/                       # Evidência exploratória Rev. 3 (JSON + MD)
    │   └── corpus/
    │       ├── M1-A-3C-CORPUS-DISPOSITION.md
    │       └── M1-A-SDR-EXPLORATORY-FINDINGS.md
    ├── skills/                                # Skills locais (bilateral-auto — intocado)
    │   └── bilateral-auto/
    └── .coldstorage/                          # Arquivo histórico (NÃO é decisão ativa)
        ├── README.md
        ├── planning/
        │   ├── gui-pre-mvp/                   # 4 documentos pré-MVP da GUI
        │   ├── m1/                            # NEXT_MILESTONE_READINESS.md
        │   └── bilateral/                     # PLANO-ACAO-BILATERAL-GARIMPO.md
        ├── reports/
        │   └── adr-archive/                   # 34 relatórios adr-archive-report-*.md preservados
        └── legacy/                            # Reservado
```

---

## 2. Documentação Viva / Canônica

| Documento | Caminho | Autoridade / Papel | Classificação | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Visão Geral** | [`README.md`](../README.md) | Porta de entrada, arquitetura, requisitos e mapa do repo | Canônico (raiz) | `LIVE` |
| **Guia Operacional** | [`USAGE.md`](../USAGE.md) | Referência prática da CLI `image-encoder` e troubleshooting | Canônico (raiz) | `LIVE` |
| **Changelog** | [`CHANGELOG.md`](../CHANGELOG.md) | Histórico cronológico Keep a Changelog | Canônico (raiz) | `LIVE` |
| **SSOT de Agentes** | [`AGENTS.md`](../AGENTS.md) | Invariantes de engenharia, comandos e cadência de validação | Canônico (raiz) | `LIVE` |
| **Proxy Gemini** | [`GEMINI.md`](../GEMINI.md) | Diretrizes de runtime ancoradas em `AGENTS.md` | Canônico (raiz) | `LIVE` |
| **Estado Atual** | [`STATE.md`](../STATE.md) | Memória persistente, matriz de marcos/ADRs e débito técnico | Canônico (raiz) | `LIVE` |
| **Débito Técnico** | [`docs/governance/tech-debt-registry.json`](./governance/tech-debt-registry.json) | Fonte única estruturada de débitos (`TD-001`..`TD-011`) | Governança (SSOT) | `LIVE` |
| **Release Notes v0.2.0** | [`RELEASE-NOTES.md`](../RELEASE-NOTES.md) | Notas da release `v0.2.0` (Standalone GUI MVP) + histórico `v0.1.0` | Canônico (raiz) | `LIVE` |
| **Índice de ADRs** | [`docs/adr/ADR-INDEX.md`](./adr/ADR-INDEX.md) | Índice oficial e status de todas as ADRs | Arquitetura (SSOT) | `LIVE` |
| **ADR-011 (Ativa)** | [`docs/adr/ADR-011.md`](./adr/ADR-011.md) (`BP`, `TODO`, `PI`) | API HTTP Loopback para GUI Web Standalone | Arquitetura | **`ACCEPTED — NOT ARCHIVED`** (`16/19`) |
| **Contratos GUI** | [`docs/specifications/APPLICATION-CONTRACTS-GUI.md`](./specifications/APPLICATION-CONTRACTS-GUI.md) | Especificação de `ProgressEvent`, `CancellationToken` e paginação read-only | Especificação | `LIVE` |
| **Protocolo de Benchmark** | [`docs/reference/BENCHMARK-PROTOCOL.md`](./reference/BENCHMARK-PROTOCOL.md) | Protocolo pronto para eventual reativação de `ADR-001` | Referência | `LIVE` |
| **Roadmap M1 + Corpus + GUI** | [`docs/plans/M1-CORPUS-GUI-ROADMAP.md`](./plans/M1-CORPUS-GUI-ROADMAP.md) | Roadmap consolidado para adjudicação `M1` | Planejamento | `LIVE` |
| **Aquisição de Corpus** | [`docs/plans/corpus/CORPUS-ACQUISITION-PLAN.md`](./plans/corpus/CORPUS-ACQUISITION-PLAN.md) | Matriz de licenças e plano de aquisição do corpus | Planejamento | `LIVE` |
| **Auditoria de Docs** | [`docs/DOCUMENTATION_AUDIT_REPORT.md`](./DOCUMENTATION_AUDIT_REPORT.md) | Relatório de conformidade `technical-documentation` (Fase 7) | Relatório | `LIVE` |
| **Disposição Corpus M1-A** | [`docs/reports/corpus/M1-A-3C-CORPUS-DISPOSITION.md`](./reports/corpus/M1-A-3C-CORPUS-DISPOSITION.md) | Disposição técnica do corpus `M1-A-3C` | Evidência viva | `LIVE` |
| **Achados SDR M1-A** | [`docs/reports/corpus/M1-A-SDR-EXPLORATORY-FINDINGS.md`](./reports/corpus/M1-A-SDR-EXPLORATORY-FINDINGS.md) | Achados exploratórios SDR (não calibram perfis oficiais) | Evidência viva | `LIVE` |
| **Calibração Exploratória** | [`docs/reports/calibration/sdr-calibration-report.md`](./reports/calibration/sdr-calibration-report.md) (`.json`) | Evidência exploratória sintética Rev. 3 (`TD-001`, `TD-009`) | Evidência gerada | `LIVE` |
| **Skill Bilateral Auto** | [`docs/skills/bilateral-auto/SKILL.md`](./skills/bilateral-auto/SKILL.md) | Protocolo de colaboração bilateral `2.5.1` | Skill local | `LIVE` (intocado) |

---

## 3. Ponteiros Críticos de Governança

### 3.1 `ADR-011` — Invariante de Não-Arquivamento
- **`docs/adr/ADR-011.md`** (junto com `ADR-011-BP.md`, `ADR-011-PI.md`, `ADR-011-TODO.md`) permanece **`ACCEPTED — NOT ARCHIVED`** (`16/19`, `EM_ANDAMENTO / IN_PROGRESS`).
- Os itens de **`ProgressCallback`** e **`CancellationToken`** nos serviços restantes (`ingest`, `dedup`, `archive`, `catalog`) permanecem **`OPEN`**.
- **Nenhum `ADR-011-ER.md` foi gerado.** Evidence Records (`*-ER.md`) são gerados exclusivamente pelo ADR Janitor (`spx adr archive`).

### 3.2 `docs/governance/tech-debt-registry.json`
- Fonte única estruturada de débito técnico (`TD-001`..`TD-011`), mantida **intacta** nesta reconciliação.

### 3.3 ADRs Arquivadas, Congeladas e ERs
- **`docs/adr/frozen/ADR-001.md`:** `FROZEN` (intacta).
- **`docs/adr/archive/ADR-002*.md` .. `ADR-010.md`:** Decision Sets arquivados pelo ADR Janitor (intactos).
- **`docs/adr/ADR-002-ER.md` .. `ADR-010-ER.md`:** certificados algorítmicos gerados pelo ADR Janitor (**proibida edição manual**). Eventuais links legados internos `./ADR-00X.md` nesses ERs são exceção conhecida e aceita em `TD-008`.

---

## 4. Cold Storage Histórico (`docs/.coldstorage/`)

> Consulte [`docs/.coldstorage/README.md`](./.coldstorage/README.md) para a política completa. **Arquivos em `.coldstorage/` não são decisões ativas.**

| Localização em Cold Storage | Artefatos | Classificação | Status |
| :--- | :--- | :--- | :--- |
| `docs/.coldstorage/planning/gui-pre-mvp/` | `GUI-4A-ACERVO-DESIGN.md`, `GUI-ARCHITECTURE-ADJUDICATION.md`, `GUI-IMPLEMENTATION-ROADMAP.md`, `GUI-MVP-SCOPE.md` | Planejamento pré-MVP encerrado | `ARCHIVED_COLD` |
| `docs/.coldstorage/planning/m1/` | `NEXT_MILESTONE_READINESS.md` | Prontidão histórica para `M1` | `ARCHIVED_COLD` |
| `docs/.coldstorage/planning/bilateral/` | `PLANO-ACAO-BILATERAL-GARIMPO.md` | Roadmap histórico de fases anteriores | `ARCHIVED_COLD` |
| `docs/.coldstorage/reports/adr-archive/` | `adr-archive-report-*.md` (**34 arquivos**) | Relatórios históricos gerados pelo ADR Janitor | `ARCHIVED_COLD` |
| `scripts/legacy/` *(fora de `docs/`)* | `converter-lote-resumivel-v2-2026-12-17.ps1`, `inventario-acervo-2026-12-17.ps1` | Scripts PowerShell experimentais históricos | `LEGACY_REF` |

---

## 5. Critérios de Arquivamento e Regras de Atualização

1. **Raiz enxuta (compatível com skills):** manter na raiz do repositório apenas `README.md`, `AGENTS.md`, `GEMINI.md`, `CHANGELOG.md`, `RELEASE-NOTES.md`, `STATE.md` e `USAGE.md` (além de arquivos de configuração/build/código).
2. **Raiz de `docs/` enxuta (compatível com skills):** manter diretamente em `docs/` apenas `DOCUMENTATION_MAP.md` e `DOCUMENTATION_AUDIT_REPORT.md`; todos os demais documentos residem nos subdiretórios temáticos.
3. **Promoção para Cold Storage:** documentos substituídos, planejamentos de fases encerradas ou logs antigos devem ser movidos com `git mv` para a pasta temática em `docs/.coldstorage/` — **nunca deletados**.
4. **Links em documentos vivos vs arquivados:**
   - Todos os documentos **vivos** devem manter links relativos válidos e verificáveis.
   - Documentos em `docs/.coldstorage/`, `docs/adr/archive/`, `docs/adr/frozen/` e `*-ER.md` preservam links históricos originais quando alterá-los comprometeria a proveniência.
5. **Governança ADR:** nunca alterar status de ADR nem gerar `*-ER.md` manualmente. Use `spx adr archive`.
6. **Manutenção deste mapa:** sempre que um documento vivo for criado, movido ou arquivado, atualizar este `docs/DOCUMENTATION_MAP.md` no mesmo commit.
