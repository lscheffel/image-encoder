# Cold Storage (`docs/.coldstorage/`)

> **Status:** Arquivo histórico preservado — **NÃO** é fonte de decisões ativas.
> **Última atualização:** `2026-12-25` (reconciliação documental `BILAT-20261225-001-R2`)

---

## 1. Propósito do Cold Storage

O diretório `docs/.coldstorage/` armazena artefatos históricos superados, planejamentos encerrados e relatórios de auditoria antigos gerados ao longo da evolução do `image-encoder`. Seu objetivo é manter a raiz do repositório e `docs/` enxutas e navegáveis **sem perder proveniência nem evidência histórica**.

---

## 2. Critérios de Inclusão

Um artefato é movido para `docs/.coldstorage/` quando:

1. Foi **substituído ou superado** por um documento canônico vivo mais recente (ou pela conclusão do marco que ele planejava);
2. Registra uma **adjudicação ou planejamento transitório** de fase já encerrada (`gui-pre-mvp/`, `m1/`, `bilateral/`);
3. É um **relatório histórico de execução** (ex.: logs `adr-archive-report-*.md` do ADR Janitor) sem valor operacional direto no dia a dia, mas necessário para auditoria e rastreabilidade.

---

## 3. Diferença entre Documento Obsoleto e Inválido

- **Obsoleto (pertence ao cold storage):** documento que foi **legítimo e verdadeiro** no momento em que foi escrito, mas cujo ciclo de vida terminou ou foi consolidado em documento posterior. Preserva valor histórico e de proveniência.
- **Inválido:** documento com afirmações falsas, dados fabricados ou que nunca refletiu o estado real do repositório. Documentos inválidos não devem ser tratados como evidência; se preservados para auditoria de incidente, devem ser explicitamente rotulados como tal.

---

## 4. Política de Preservação (Nunca Deletar Evidência Histórica)

- **Proibição de exclusão:** nenhum arquivo movido para `docs/.coldstorage/` deve ser removido do histórico Git sem autorização explícita do operador.
- **Imutabilidade de proveniência:** documentos arquivados em `docs/.coldstorage/` **não** devem ter seus links históricos internos reescritos quando a alteração puder descaracterizar sua proveniência original. As exceções de links legados são aceitas aqui e documentadas em [`docs/DOCUMENTATION_MAP.md`](../DOCUMENTATION_MAP.md).
- **Relatórios ADR Janitor:** todos os 34 arquivos `adr-archive-report-*.md` foram preservados integralmente em `reports/adr-archive/`.

---

## 5. Proibição de Uso como Decisão Ativa

- Agentes de IA e mantenedores **não devem** tratar qualquer arquivo dentro de `docs/.coldstorage/` como decisão arquitetural vigente, contrato ativo ou especificação corrente.
- A autoridade ativa reside exclusivamente em [`docs/DOCUMENTATION_MAP.md`](../DOCUMENTATION_MAP.md), [`docs/adr/ADR-INDEX.md`](../adr/ADR-INDEX.md), [`docs/governance/STATE.md`](../governance/STATE.md) e [`docs/governance/tech-debt-registry.json`](../governance/tech-debt-registry.json).

---

## 6. Estrutura Temática

```text
docs/.coldstorage/
├── README.md                  # Este documento (política e taxonomia do cold storage)
├── planning/
│   ├── gui-pre-mvp/           # Planejamento, escopo e design pré-MVP da GUI Web
│   │   ├── GUI-4A-ACERVO-DESIGN.md
│   │   ├── GUI-ARCHITECTURE-ADJUDICATION.md
│   │   ├── GUI-IMPLEMENTATION-ROADMAP.md
│   │   └── GUI-MVP-SCOPE.md
│   ├── m1/                    # Avaliação histórica de prontidão para M1
│   │   └── NEXT_MILESTONE_READINESS.md
│   └── bilateral/             # Plano reconciliado de fases anteriores (Garimpo/Bilateral)
│       └── PLANO-ACAO-BILATERAL-GARIMPO.md
├── reports/
│   └── adr-archive/           # 34 relatórios históricos gerados pelo ADR Janitor
└── legacy/                    # Reservado para futuros artefatos legados arquivados
```
