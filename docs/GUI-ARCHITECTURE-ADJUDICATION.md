# GUI-0 — Adjudicação Arquitetural e Prontidão para Implementação

- **Missão:** `GUI-0 — ARCHITECTURE ADJUDICATION AND IMPLEMENTATION READINESS`
- **Referência bilateral:** `BILAT-20261224-022` (em resposta a `BILAT-20261224-021`)
- **Branch / HEAD auditado:** `feat/m1-corpus-acquisition` @ `870dc8a23e0b97462d1508c1ac50c2d96ef6df5c` (`main` @ `9f3179e739e7c3e9273f03c186a8a1e7ebc3fc91`)
- **Escopo:** somente arquitetura, reconciliação documental e planejamento — **zero alteração em código de produção, `image-rotation`, calibração ou manifestos**.
- **Status:** `GUI_ARCHITECTURE_READY_FOR_FORMAL_APPROVAL`

---

## 1. Veredito Consolidado (`G1`–`G5`)

| Eixo | Avaliação | Disposição Recomendada |
| :--- | :--- | :--- |
| **`G1` — `ADR-011` (API HTTP Loopback Standalone)** | Base de segurança e fronteira Standalone/Hosted sólida; 4 pontos pontuais exigem formalização antes de `ACCEPTED` | **`REVISE`** (revisão cirúrgica antes de `PROPOSED → ACCEPTED`) |
| **`TD-006` (API local / Web UI — Fase 4D)** | Continua adequadamente postergado até aprovação formal da `ADR-011` | Manter **`DEFERRED`**; transicionar para `IN_PROGRESS` somente após aceite de `ADR-011` + `DEC-012` |
| **`G2` — Contratos de Aplicação** | `CommandResult`, `ExitCode`, `doctor`, `catalog_status`, `scan`, `encode`, `handoff` e `list_profiles` já existem; faltam `ProgressEvent` estendido, `CancellationToken` e paginação keyset | Entrega **incremental viável** sem exigir todos os contratos antes da UI shell |
| **`G3` — Arquitetura Frontend** | Referência *Darkroom Studio* (`image-rotation`) confirmada em React 19 + Vite 6 + TypeScript + Tailwind v4 + Radix UI + Lucide | **Reuso conceitual apenas**; implementação independente em `frontend/` (zero acoplamento em processo ou SQLite compartilhado) |
| **`G4` — Honestidade Operacional** | Obrigação de expor `assurance_scope="structural_only"`, `parameters_calibrated=false` e estados reais (`operational` / `uncalibrated` / `non_operational` / `blocked`) | Invariante vinculante em todas as telas de API e UI |
| **`G5` — Consistência Documental** | `STATE.md`, `NEXT_MILESTONE_READINESS.md`, `ADR-011-PI.md` e `TD-001` contêm afirmações anteriores à preservação ICC (`9f3179e`) e ao fechamento `M1-A.3c` (`870dc8a`) | Preservados como histórico; atualização consolidada recomendada após aprovação de `GUI-0` |

---

## 2. Análise Detalhada

### 2.1 `G1` — Avaliação da `ADR-011`

O conjunto [`ADR-011.md`](./adr/ADR-011.md), [`ADR-011-BP.md`](./adr/ADR-011-BP.md), [`ADR-011-TODO.md`](./adr/ADR-011-TODO.md) e [`ADR-011-PI.md`](./adr/ADR-011-PI.md) **está tecnicamente correto em sua espinha dorsal**:

- **Correto e consistente:** bind estrito em `127.0.0.1:0` (porta efêmera), allowlist de `Host` (DNS rebinding), `Origin` estrito, `bootstrap_nonce` de uso único (`hmac.compare_digest`), par de credenciais CSPRNG distintas (`ie_session_id` cookie `HttpOnly; SameSite=Strict` + `X-Session-Token` anti-CSRF guardados como SHA-256), `PathGuard`, proteção de `promotion_intent` no shutdown gracioso, `pyproject.toml dependencies = []` e separação estrita Standalone (HTTP loopback) vs Hosted (`ImageEncoderHostAdapter` CLI JSON).
- **4 ajustes pontuais recomendados antes de `PROPOSED → ACCEPTED`:**
  1. **Adjudicar `ADR-011/DEC-012`:** confirmar **`FastAPI + Uvicorn`** em `[project.optional-dependencies].web` (preservando `dependencies = []` no core).
  2. **Autenticação de SSE:** `EventSource` nativo do navegador **não** envia headers customizados (`X-Session-Token`). Explicitamente documentar que `GET /api/v1/operations/{op_id}/events` autentica exclusivamente via cookie `ie_session_id` (`HttpOnly; SameSite=Strict`) + validação de `Host`/`Origin` — **proibido** passar token em query string.
  3. **Expiração e rate-limit de bootstrap/sessão:** definir TTL explícito para `SessionRecord` em memória e limite simples de tentativas inválidas de `bootstrap_nonce`.
  4. **Contrato CLI de `image-encoder serve`:** especificar flags obrigatórias (`--catalog`, `--root` repetível, `--host` restrito a loopback, `--port` default `0`) e falha imediata caso nenhuma raiz seja registrada.

### 2.2 `G2` — Auditoria Real dos Contratos (`src/image_encoder/application/`)

| Contrato / Serviço | Estado real verificado | Necessário para GUI MVP? |
| :--- | :---: | :---: |
| `contracts.py` (`CommandResult`, `ExitCode`, `CommandError`, `ENVELOPE_SCHEMA_VERSION="1.0"`) | **EXISTE** | Sim |
| `doctor.run_doctor` (inclui `avif_icc_preservation.workflow_integrated=True`) | **EXISTE** | Sim (**Sistema**) |
| `catalog.catalog_status`, `scan_root`, `reconcile_catalog_root` | **EXISTE** | Sim (**Acervo** / **Operações**) |
| `quality_gate.list_profiles`, `evaluate`, `project_evaluation`, `reconcile_journal` | **EXISTE** | Sim (**Inspeção** / **Sistema**) |
| `encode.plan_encode`, `execute_encode` (roteamento seletivo ICC `avifenc`/`ffmpeg`) | **EXISTE** | Sim (**Operações**) |
| `ingest`, `dedup`, `archive`, `handoff` (`create`, `dispatch`, `status`, `cancel`, `reconcile`) | **EXISTE** | Parcial (MVP: leitura + disparo básico) |
| `ProgressEvent` estendido (`operation_id`, `stage`, `state`, `determinate`, `warnings_count`) + wiring `ProgressCallback` | **PROPOSTO** | Sim (**GUI-2** / **GUI-5**) |
| `CancellationToken` cooperativo em `execute_encode` (reusando `validate_transition` em `core/encoder/contracts.py:92-104`) | **PROPOSTO** | Sim (**GUI-2** / **GUI-5**) |
| `list_assets`, `list_derivations`, `list_review_queue` (`PageEnvelope`, `per_page_read_snapshot`) | **PROPOSTO** | Sim (**GUI-2** / **GUI-4** / **GUI-6**) |
| `src/image_encoder/api/` e `image-encoder serve` | **PROPOSTO** (`ADR-011`) | Sim (**GUI-1**) |

### 2.3 `G3` — Reuso Conceitual do `image-rotation` (*Darkroom Studio*)

Referência inspecionada (somente leitura) em `../image-rotation/frontend/` (`react@^19.0.0`, `vite@^6.0.0`, `typescript@^5.7.0`, `tailwindcss@^4.0.0`, `@radix-ui/*`, `lucide-react`, `@tanstack/react-virtual`, `vitest`):

- **Reusar conceitualmente:** shell persistente de 5 slots (`AppShell`, `ActivityRail`, `GlobalHeader`, `resizeFsm`), `CommandPalette`, tokens semânticos OKLCH (`darkroom`, `midnight`, `light`), navegação acessível por teclado e padrão de `LoopbackSecurityMiddleware`.
- **Implementar independentemente no `image-encoder`:** `frontend/` próprio, workspaces orientados a ciclo de vida de arquivo (**Acervo**, **Operações**, **Inspeção**, **Sistema**), cliente API tipado sobre `CommandResult` e stream SSE.
- **Adiar para fase posterior:** biblioteca/pacote compartilhado entre os dois repositórios, revisão visual A/B lado a lado e *Purge Queue* destrutiva.
- **Proibido:** SQLite compartilhado, importação cross-repo ou acoplamento in-process.

### 2.4 `G4` — Honestidade Operacional Obrigatória

Toda superfície da API e da GUI **deve** exibir de forma inequívoca:
- `assurance_scope = "structural_only"`
- `parameters_calibrated = false` e `min_savings_pct = null`
- Distinção visual explícita entre estados **`operational`**, **`uncalibrated`**, **`non_operational`** (ex.: `hdr_strict`) e **`blocked`**
- Avisos (`warnings[]`) e `review_required` **nunca** renderizados como sucesso genérico verde
- Nenhuma alegação de suporte operacional a HDR 10-bit PQ/HLG (`TD-002` / `DEC-011` `OPEN`)

### 2.5 `G5` — Inconsistências Documentais Identificadas e Hash `licenses.csv`

| Documento | Afirmação obsoleta encontrada | Ação recomendada |
| :--- | :--- | :--- |
| `STATE.md` | Datado de `2026-12-21`, branch `docs/m1-corpus-gui-roadmap`, `main` `ad8a605`, sem mencionar `ADR-011`, preservação ICC (`9f3179e`) nem fechamento `M1-A.3c` (`870dc8a`) | Atualizar em commit documental pós-aprovação `GUI-0` (preservar tabela histórica) |
| `docs/NEXT_MILESTONE_READINESS.md` | Referencia meta arbitrária `50–75 imagens` (aposentada em `M1-A.0`) e `ad8a605` | Atualizar como ponteiro para `GUI-IMPLEMENTATION-ROADMAP.md` e `M1-A-3C-CORPUS-DISPOSITION.md` |
| `docs/adr/ADR-011-PI.md` | Cita branch `docs/m1-corpus-gui-roadmap` como atual | Atualizar ao aprovar `ADR-011` |
| `docs/governance/tech-debt-registry.json` (`TD-001`) | Menciona apenas corpus sintético | Atualizar evidência para `v1.1` (18 originais) + `M1-A.3c` (21 utilizáveis, `GAP_420_SRGB` residual) |

- **Verificação do hash `v1.1 licenses.csv`:** conferido diretamente em `$HOME/corpora/image-encoder-corpus/manifests/licenses.csv` → **`9b8c0cefa44e1030c903e469ae95b69644394367f0a8839344619ba8759cfa94`** (íntegro e idêntico ao registro canônico em `docs/M1-A-3C-CORPUS-DISPOSITION.md`).

---

## 3. Decisões que Exigem Aprovação de Luciano

1. **Aprovar revisão cirúrgica e aceite da `ADR-011` (`PROPOSED → ACCEPTED`)**, confirmando `ADR-011/DEC-012` (`FastAPI + Uvicorn` em extra opcional `[web]`).
2. **Autorizar transição de `TD-006`** (`DEFERRED → IN_PROGRESS`) escopada ao MVP Standalone (sem A/B visual e sem *Purge Queue*).
3. **Autorizar início da primeira missão de implementação (`GUI-1` ou `GUI-2`)** — recomendação: iniciar por **`GUI-2`** (contratos puros em `application/`, zero novas dependências) ou **`GUI-1` + `GUI-2`** em sequência estrita conforme [`GUI-IMPLEMENTATION-ROADMAP.md`](./GUI-IMPLEMENTATION-ROADMAP.md).
4. **Confirmar política de branch** para implementação da GUI (ex.: nova branch `feat/gui-loopback-api` a partir da base reconciliada).
