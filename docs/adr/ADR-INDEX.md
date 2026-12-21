# ADR Index

> Índice gerado automaticamente pelo motor de auditoria da skill `adr-archive`.

| ADR | Título | Arquivada | Progresso | Implementação | Dependências | Janitor Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| ADR-001 | Congelamento do Benchmark Completo nos 6 Casos-Oráculo | Sim (Frozen) | N/A | FROZEN | - | FROZEN_OK |
| ADR-002 | Modelo de Identidade, Proveniência (DAG) e Estados Ortogonais (C1) | Sim | 6/6 | CONSOLIDADA | - | ARCHIVED_OK |
| ADR-003 | Hierarquia de Persistência — SQLite (WAL) + Manifestos Portáteis Selados (C2) | Sim | 4/4 | CONSOLIDADA | ADR-002 | ARCHIVED_OK |
| ADR-004 | Quality Gate em Duas Camadas (Hard Gates vs Soft Metrics) (C3) | Não | N/A | REALIZADA_VIA_ADR-008_ADR-010 | ADR-002 | NO_TODO |
| ADR-005 | Topologias Configuráveis, Staging e Cold Archive em Shards ZIP (C4) | Sim | 5/5 | CONSOLIDADA | ADR-002, ADR-003 | ARCHIVED_OK |
| ADR-006 | Core Headless, Execução Windows Nativa e Contrato de Handoff image-rotation (C5) | Não | N/A | REALIZADA_VIA_ADR-007_ADR-009 | ADR-002, ADR-003 | NO_TODO |
| ADR-007 | Application Services e Contrato da CLI Operacional | Sim | 20/20 | CONSOLIDADA | ADR-002, ADR-003, ADR-005 | ARCHIVED_OK |
| ADR-008 | Quality Gate Operacional Independente do Encoder | Não | 33/34 | IN_PROGRESS | ADR-002, ADR-003, ADR-004, ADR-007 | IN_PROGRESS |
| ADR-009 | Contrato de Handoff e Integração Desacoplada com image-rotation | Não | 25/25 | CONCLUIDA | ADR-002, ADR-003, ADR-006, ADR-008 | READY_TO_GENERATE_ER |
| ADR-010 | Motor de Conversão em Lote Declarativo e Política No-Worse-Off | Não | N/A | CONCLUIDA | ADR-002, ADR-003, ADR-004, ADR-007, ADR-008 | NO_TODO |
