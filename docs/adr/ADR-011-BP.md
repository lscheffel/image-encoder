---
adr_ref: ADR-011
title: "Blueprint — API HTTP Loopback Mínima para GUI Web Standalone"
status: ACCEPTED
depends_on: [ADR-002, ADR-003, ADR-006, ADR-007, ADR-008, ADR-009]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008, DEC-009, DEC-010, DEC-011, DEC-012]
---

# ADR-011 Blueprint — API HTTP Loopback Mínima (`Standalone Web`)

## 1. Arquitetura e Fronteiras

```mermaid
flowchart LR
    subgraph Standalone["Modo Standalone (image-encoder)"]
        WEB["GUI Web React/Vite<br/>(Darkroom Studio)"] -->|"HTTP 127.0.0.1 + SSE<br/>Cookie HttpOnly + X-Session-Token"| API["src/image_encoder/api/<br/>(extra opcional [web])"]
        API --> GUARD["PathGuard &<br/>LoopbackSecurityMiddleware"]
        GUARD --> APP["src/image_encoder/application/<br/>(CommandResult + Progress + Cancel + Pagination)"]
        APP --> CORE["core/ + adapters/ + persistence/"]
    end

    subgraph Hosted["Modo Hosted (image-rotation)"]
        IR_UI["ImageEncoderPanel.tsx"] --> IR_API["image_rotation/api/routes/image_encoder.py"]
        IR_API --> ADAPTER["ImageEncoderHostAdapter<br/>(CLI JSON out-of-process, shell=False)"]
        ADAPTER --> CLI["image-encoder --format json"]
        CLI --> APP
    end
```

**Garantia de isolamento:**
- Zero compartilhamento de SQLite ou credenciais entre `Standalone` e `Hosted`.
- `src/image_encoder/core/` permanece livre de HTTP, `subprocess` e dependências externas.
- `pyproject.toml` mantém `dependencies = []`; qualquer servidor/framework web (`DEC-012`) vive em `[project.optional-dependencies]`.

## 2. Superfície HTTP Mínima (MVP)

| Método / Rota | Serviço `application/` | Contrato / Observação |
| :--- | :--- | :--- |
| `POST /api/v1/session/bootstrap-info` (`GET`) | — (auth) | Entrega `bootstrap_nonce` de uso único apenas para contexto same-origin (`Sec-Fetch-Site: same-origin` ou `Origin` exato; `Cache-Control: no-store`) |
| `POST /api/v1/session/bootstrap` | — (auth) | Troca `bootstrap_nonce` efêmero por cookie `HttpOnly` + `X-Session-Token` (`Cache-Control: no-store`) |
| `GET /api/v1/system/doctor` | `doctor.run_doctor` | Disponibilidade, ferramentas, perfis (`operational`, `parameters_calibrated`), `assurance_scope` |
| `GET /api/v1/catalog/status` | `catalog.catalog_status` | Resumo agregado (read-only) |
| `GET /api/v1/catalog/assets` | `catalog.list_assets` | Paginação keyset (`cursor`, `limit<=200`) |
| `GET /api/v1/catalog/derivations` | `catalog.list_derivations` | Paginação keyset (DAG) |
| `GET /api/v1/inspection/review-queue` | `quality_gate.list_review_queue` | Itens `review_required` + `warnings[]` |
| `GET /api/v1/inspection/profiles` | `quality_gate.list_profiles` | Perfis e fingerprint SHA-256 |
| `POST /api/v1/operations/{kind}` | `ingest` / `dedup` / `encode` / `archive` / `catalog.scan` | Inicia job assíncrono (`202 Accepted` + `operation_id`) |
| `GET /api/v1/operations/{op_id}/events` | `ProgressCallback` | Stream SSE de `ProgressEvent` (inclui `determinate`, `warnings_count`) |
| `POST /api/v1/operations/{op_id}/cancel` | `CancellationToken` | Cancelamento cooperativo; recusa/adia após `promotion_intent` |
| `POST /api/v1/handoff` · `GET /api/v1/handoff/{id}` | `handoff.*` | Operações de handoff explícitas (sem repassar tokens) |

**Fora do MVP (evita expandir Fase 4D):** revisão visual A/B complexa, *Purge Queue* destrutiva, autenticação multi-usuário e exposição em LAN.

## 3. Segurança, Fluxo de Sessão e Ciclo de Vida (`C2` / `E3`)

### 3.1 Sequência completa de bootstrap e sessão

```mermaid
sequenceDiagram
    participant CLI as image-encoder serve
    participant BR as GUI Web (SPA same-origin)
    participant API as FastAPI Loopback (127.0.0.1:port)

    CLI->>API: bind 127.0.0.1:0 (porta efêmera) + gera bootstrap_nonce (CSPRNG)
    CLI->>BR: exibe http://127.0.0.1:<port>/ (SEM nonce/token na URL ou stdout)
    BR->>API: GET /api/v1/session/bootstrap-info (Host exato + Sec-Fetch-Site: same-origin)
    alt Host inválido ou contexto cross-origin
        API-->>BR: 403 Forbidden (Cache-Control: no-store)
    else Contexto same-origin válido e nonce ativo
        API-->>BR: 200 OK {nonce} (Cache-Control: no-store)
    end
    BR->>API: POST /api/v1/session/bootstrap {nonce} (Host + Origin exatos)
    alt Host fora da allowlist (DNS rebinding)
        API-->>BR: 400 / 403 Forbidden
    else Origin ausente ou cross-origin
        API-->>BR: 403 Forbidden
    else bootstrap_nonce inválido ou reutilizado
        API-->>BR: 403 Forbidden
    else Host/Origin/nonce válidos (hmac.compare_digest)
        API->>API: invalida nonce + cria SessionRecord(session_id_hash, csrf_token_hash)
        API-->>BR: 200 OK · Set-Cookie: ie_session_id=<sid> (HttpOnly; SameSite=Strict; Path=/) + JSON {session_token} (Cache-Control: no-store)
        BR->>BR: guarda session_token APENAS em memória JS (nunca lê cookie nem persiste em storage)
    end
    BR->>API: POST /api/v1/operations/encode + Cookie: ie_session_id + Header: X-Session-Token
    alt Host inválido ou Origin divergente
        API-->>BR: 400 / 403 Forbidden
    else Cookie ie_session_id ausente ou sessão expirada
        API-->>BR: 401 Unauthorized
    else X-Session-Token ausente ou hash divergente
        API-->>BR: 403 Forbidden
    else Sessão e CSRF válidos
        API-->>BR: 202 Accepted {operation_id}
    end
```

### 3.2 Regras e respostas de falha

1. **Bind exclusivo e descoberta de porta:** `127.0.0.1:0` (porta efêmera por padrão) ou porta loopback explícita; rejeitar `0.0.0.0` e `::`. A GUI Web é servida pela **mesma origem** (`http://127.0.0.1:<bound_port>/`), eliminando descoberta cross-origin ou CORS amplo.
2. **Proteção contra DNS Rebinding (`Host`):** allowlist exata (`127.0.0.1:<bound_port>` e `localhost:<bound_port>`) em **todas** as requisições HTTP/SSE; `Host` não permitido → **`400`/`403`**.
3. **Validação de `Origin` e SSE:** correspondência exata com `http://127.0.0.1:<bound_port>` ou `http://localhost:<bound_port>` em toda mutação e SSE; `Origin` ausente (em mutações de browser) ou divergente → **`403 Forbidden`**. Como `EventSource` nativo não envia headers customizados, `GET /api/v1/operations/{op_id}/events` autentica exclusivamente via cookie `ie_session_id` (`HttpOnly; SameSite=Strict`) + validação de `Host`/`Origin` (**proibido** enviar `session_token` em query string).
4. **Entrega e bootstrap de uso único (`GET /api/v1/session/bootstrap-info` + `POST /api/v1/session/bootstrap`):** o nonce é gerado com `secrets.token_urlsafe(32)`, nunca é exibido em stdout/stderr/logs/URLs, é entregue apenas via contexto same-origin (`Sec-Fetch-Site: same-origin` ou `Origin` exato, com `Cache-Control: no-store, no-cache, must-revalidate` e `Pragma: no-cache`), comparado via `hmac.compare_digest` e invalidado na primeira troca bem-sucedida. Limite explícito de **`5` tentativas inválidas** por inicialização do servidor (após o limite, `429 bootstrap_locked` até reinício explícito do processo `image-encoder serve`).
   - **Capacidades explícitas por operação (`GUI-1.1`):** `encode` declara `cancellable=true, progress_granularity="per_item"` (com `PromotionGuard` atômico integrado ao `execute_encode` e recuperação de `promotion_intent`). `scan`, `ingest`, `dedup` e `archive` declaram `cancellable=false, progress_granularity="terminal_only"` — requisições de cancelamento retornam `409 cancellation_not_supported` em vez de simular aceitação.
5. **Cookie `HttpOnly`, `X-Session-Token` e TTL de sessão (`A-002` / `R-001` / `C4`):** `ie_session_id` (cookie `HttpOnly; SameSite=Strict; Path=/`) e `session_token` (enviado no corpo JSON do bootstrap e devolvido no header `X-Session-Token`) são **dois valores CSPRNG distintos** (`secrets.token_urlsafe(32)` cada, nunca iguais), armazenados no servidor como hashes SHA-256 em `SessionRecord(session_id_hash, csrf_token_hash, created_at, last_seen_at, expires_at)` em memória. TTL padrão: **24 horas absoluto** e **4 horas de inatividade** (configuráveis), invalidando a sessão expirada com `401 Unauthorized`.
   - **Expiração em streams SSE já abertos (requisito obrigatório de `GUI-1`):** conexões SSE (`GET /api/v1/operations/{op_id}/events`) devem revalidar periodicamente a validade da sessão (`expires_at` absoluto e TTL ocioso) durante toda a vida útil da conexão, encerrando o stream imediatamente quando a sessão expirar. Continua estritamente proibido enviar `session_token` em query string; autenticação permanece baseada exclusivamente no cookie `HttpOnly; SameSite=Strict` + validação exata de `Host`/`Origin`.
   - Em **toda** requisição autenticada/mutável (`POST`/`PUT`/`PATCH`/`DELETE`), o servidor: (a) extrai o cookie `ie_session_id`, calcula `received_sid_hash = sha256(ie_session_id.encode("utf-8")).hexdigest()` e localiza `SessionRecord` pelo `session_id_hash`, (b) verifica validade/expiração (`401 Unauthorized` se ausente ou expirada) e (c) em mutações, extrai `X-Session-Token`, calcula `received_csrf_hash = sha256(token.encode("utf-8")).hexdigest()` e compara via `hmac.compare_digest(received_csrf_hash, record.csrf_token_hash)` (`403 Forbidden` se ausente ou divergente).
   - Fluxo inequívoco de entrega: no bootstrap (`200 OK`), o servidor define `Set-Cookie: ie_session_id=<sid>; HttpOnly; SameSite=Strict; Path=/` e retorna `{"session_token": "<token>"}` no corpo JSON; o frontend **não** lê o cookie `HttpOnly` e mantém `session_token` **exclusivamente em memória JS** (proibido persistir em `localStorage`, `sessionStorage`, IndexedDB ou query string), enviando-o no header `X-Session-Token` nas requisições mutáveis subsequentes.
6. **PathGuard e contrato CLI de `image-encoder serve`:** flags explícitas obrigatórias `--catalog <path>` e `--root <path>` (repetível; inicialização falha com `ExitCode.INVALID_USAGE` se nenhuma raiz for informada), `--host` restrito a loopback (`127.0.0.1` ou `localhost`; default `127.0.0.1`, rejeitando `0.0.0.0`/`::`) e `--port` (default `0` para porta efêmera). Reutilizar `validate_safe_rel_path` (`core/encoder/contracts.py:113`) + bloqueio de `..`, symlinks fora da raiz e nomes reservados Windows.
7. **Ciclo de vida (`image-encoder serve`) e `promotion_intent` (`A-001`):**
   - `shutdown` normal (`SIGINT`/`SIGTERM`):
     1. Para imediatamente de aceitar novas operações (`503 Service Unavailable` / recusa limpa).
     2. Aciona `CancellationToken` cooperativo para operações que **ainda não entraram** na seção crítica (`planned`..`evaluating`). O *bounded grace period* aplica-se **somente** à espera por essas operações pré-seção crítica e por conexões SSE ociosas.
     3. Se qualquer operação já tiver persistido **`promotion_intent`**, o encerramento normal **aguarda obrigatoriamente** a conclusão atômica da promoção em curso antes de sair. **Nenhum timeout de shutdown pode interromper ou matar de forma insegura uma promoção ativa.**
     4. Encerra reportando o resultado efetivo de cada operação (nunca `INTERRUPTED` para promoção concluída) e libera o socket.
   - **Nota sobre falha abrupta (`SIGKILL`/queda de energia):** não há novo mecanismo de recovery na camada HTTP. A recuperação após morte abrupta do processo permanece exclusivamente a cargo do journal append-only `encode-journal-<seq>.jsonl` e da reconciliação `encode.resume` já existentes (`ADR-010`), sujeitos à limitação documentada de durabilidade de diretório no Windows NTFS (`TD-007`).
8. **Separação Standalone / Hosted:** o modo Hosted (`image-rotation`) continua invocando exclusivamente `ImageEncoderHostAdapter` (CLI JSON out-of-process, `shell=False`), sem compartilhar SQLite, cookie `ie_session_id` ou `X-Session-Token`.
9. **Mapeamento de erros:** preservar envelope `CommandResult` (`schema_version="1.0"`, `warnings`, `errors`) mapeando `ExitCode` (`INVALID_USAGE→400`, `INTEGRITY_ERROR→409`, `ENVIRONMENT_ERROR→503`, `INTERRUPTED→409` apenas quando não houve conclusão da promoção).

## 4. Critérios de Rollback

- Como toda a API vive em `src/image_encoder/api/` e em extra opcional `[web]`, desativá-la não afeta CLI, Core, Persistence nem o Host Adapter do `image-rotation`.
