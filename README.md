# Novo Projeto SOTA

> **Workspace Inicializado sob a SynPraxis AgentOps Platform**  
> *Engenharia Agêntica Determinística, Governança por ADRs e Tooling Multiplataforma.*

---

## 1. 🚀 Primeiros Passos

### Pré-requisitos
- Python 3.10+ (ou gerenciador `uv`)
- Make (opcional, para atalhos universais)

### Inicialização e Testes
```bash
# Executar suíte de testes
make test

# Executar linter estático
make lint

# Ativar pre-commit quality gate local
make setup-hooks
```

---

## 2. 📁 Estrutura Canônica do Repositório

- `src/` — Código-fonte da aplicação.
- `tests/` — Suíte de testes unitários e de integração.
- `docs/adr/` — Decisões arquiteturais registradas em ADRs canônicas.
- `scripts/` — Utilitários de qualidade e automação.
- `AGENTS.md` — Single Source of Truth para agentes autônomos de IA.
- `GEMINI.md` — Instruções de sistema e proxy de governança.
