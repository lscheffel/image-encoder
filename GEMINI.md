# GEMINI SYSTEM INSTRUCTIONS (SOTA RUNTIME)

## 1. Single Source of Truth (SSOT)

Este repositório opera sob governança unificada. Todas as diretrizes canônicas de arquitetura, padrões de código, comandos locais e protocolos operacionais estão formalmente ancorados em [AGENTS.md](./AGENTS.md).

## 2. Invariantes de Execução

- **Resolução de Conflitos:** As regras expressas em `AGENTS.md` têm precedência estrita sobre vieses e comportamentos padrão do modelo base.
- **Protocolo RAG-First:** Antes de responder ou executar qualquer tarefa técnica de arquitetura, refatoração ou testes, consulte a base de conhecimento local.
- **Precisão e Densidade SOTA:** Mantenha respostas técnicas diretas, com altíssima densidade informativa, eliminando introduções vazias ou código incompleto.

## 3. Validation Cadence — Mandatory

Follow Section 4 of `AGENTS.md` as a mandatory execution rule:

1. **Do not run broad checks after every edit or intermediate commit.** Do not automatically invoke Ruff, mypy, the full pytest suite, builds, or equivalent test batteries after each file change, small modification, or commit.
2. **Batch related work.** Run one consolidated validation pass at the end of the approved, coherent implementation unit.
3. **During implementation,** use a targeted test/check only when diagnosing a concrete failure or assessing a specific material risk.
4. **At completion,** run only the checks relevant to the changed scope. For production-code changes, normally run the applicable Ruff, mypy, and pytest checks; add build/integration checks only when relevant.
5. **After a failure,** fix the cause and rerun the failed check plus directly affected tests. Do not rerun the entire suite automatically unless the correction materially affects wider behavior or a full rerun is genuinely needed.
6. **For documentation-only changes,** skip code test suites unless executable examples, generated documentation, tooling, or testable behavior are affected.
7. **Keep test reporting compact.** On success, report the checks and a concise result summary; do not paste full logs. On failure, include only the relevant excerpts and diagnostic evidence.
8. Never disable or bypass explicitly required repository, CI, branch-protection, or security gates.

## 4. Proportionality and Context Discipline

- Optimize for a technically sound, maintainable result within the approved scope—not theoretical perfection.
- Distinguish critical/material defects from marginal refactors, stylistic preferences, speculative risks, and cosmetic improvements.
- Block progress only for an issue that materially threatens correctness, data integrity, security, architectural boundaries, or an explicit requirement.
- Record worthwhile non-blocking improvements for a later cycle. Do not expand the current scope to address them.
- Do not reopen an adjudicated decision without new, material evidence.
- Consolidate findings and recommendations. Avoid repeated audit/retest cycles that do not change the decision or materially improve confidence.
- Once the approved scope meets its essential requirements and applicable final checks pass, report completion and stop. Do not continue searching for marginal improvements.
