---
adr_ref: ADR-009
title: "Blueprint — Contrato de Handoff e Integração com image-rotation"
depends_on: [ADR-002, ADR-003, ADR-006, ADR-008]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008]
---

# ADR-009-BP: Blueprint — Dual Deployment & Handoff `image-encoder ↔ image-rotation`

## 1. Topologia Obrigatória (Separação de Responsabilidades)

```mermaid
flowchart TD
    subgraph Standalone["Modo Standalone"]
        CLI["CLI JSON image-encoder (ADR-007)"]
    end
    subgraph Editor["image-rotation (host independente)"]
        HOST["Host Adapter específico (Fase 4C)"]
        HTTP["API HTTP loopback existente (127.0.0.1:8765)"]
    end
    DIR["handoff_dir/<request_id>/ (handoff.json + staging exclusivo)"]
    HOST -- "execução (Modelo B: subprocess shell=False)" --> CLI
    HOST -- "controle de edição no editor" --> HTTP
    HOST -. "manifesto durável" .-> DIR
    CLI --> APP["Application Services (image_encoder.application)"]
    APP --> CORE["Domain Core (identidade, dedup, gate, archive, handoff)"]
    APP --> PERS["Ledger SQLite WAL + Journal + Manifestos (próprios)"]
    DIR -. "retorno + SHA-256" .-> APP
```

| Fronteira | Responsabilidade exclusiva |
| :--- | :--- |
| **Host Adapter (`image-rotation`)** | Descobre `image-encoder`, traduz ações do editor em requisições, gerencia lifecycle do subprocesso |
| **CLI JSON (`image-encoder`)** | Fronteira de execução *out-of-process* (**Modelo B**): `stdout` JSON exclusivo, `stderr` progresso/logs |
| **API HTTP loopback (`image-rotation`)** | Fronteira de controle para operações executadas pelo editor (já existente: `X-Session-Token` + cookie `HttpOnly`) — **nenhuma API HTTP nova criada** |
| **`handoff.json` (versionado)** | Contrato durável de proveniência, identidade e transferência em `handoff_dir/<request_id>/` |
| **Core & Application Services** | Única implementação de domínio; zero acesso direto de terceiros a SQLite/journal |

## 1.1 Requisitos Obrigatórios (`P-01` a `P-05`)

- **`P-01` — Processo externo:** `subprocess` com lista de argumentos (`shell=False`), caminho de instalação verificável, timeout e cancelamento controlado (`SIGINT` → `exit_code = 130`), tratamento de encerramento inesperado.
- **`P-02` — Transporte:** diretório exclusivo por solicitação (`handoff_dir/<request_id>/`) + manifesto versionado; requisição passada por arquivo (sem excesso de argumentos em linha de comando); `stdout` exclusivo para envelope JSON; `stderr` para progresso/logs.
- **`P-03` — Capability discovery:** `image-encoder doctor --format json` informa versão do Core, versão do contrato, capacidades instaladas, operações suportadas e compatibilidade entre host e engine.
- **`P-04` — Segurança:** confirmar bind loopback (`127.0.0.1`) e autenticação existente (`X-Session-Token` + cookie `HttpOnly; SameSite=Strict`) no `image-rotation`; validar caminhos proibindo traversal (`..`), symlinks/junctions indevidos e retornos fora das raízes permitidas; **`OVERWRITE` proibido**.
- **`P-05` — Execução incerta:** distinguir estados `pending → dispatched → accepted → processing → returned → verified` (+ `stale`, `failed`, `cancelled`); reconciliar após resposta perdida; **proibido reenvio cego**; idempotência baseada em `request_id` + fingerprint da requisição + evidências (`result_blob_sha256`).

---

## 2. Contrato Conceitual do Plugin (`DEC-015`)

- **Descritor de plugin:**
  - `plugin_id`: `"image-encoder"`
  - `plugin_version`: semver (ex.: `"0.1.0"`)
  - `core_compatibility_range`: faixa semver suportada do Core (ex.: `">=0.1,<1.0"`)
  - `host_compatibility_range`: faixa semver suportada do `image-rotation`
- **Capability discovery:** via `image-encoder doctor --format json` (expõe disponibilidade de ferramentas, `inspection_providers`, suporte a `stay_open`, e capacidades reais sem executar inspeção destrutiva).
- **Ciclo de vida & operações:**
  - `initialize`: valida compatibilidade de faixa semver e verifica saúde (`doctor`).
  - `request / response`: envelope JSON canônico da `ADR-007` (`schema_version`, `ok`, `exit_code`, `summary`, `data`, `warnings`, `errors`).
  - `progress`: eventos estruturados em **`stderr`** (nunca poluindo `stdout` JSON).
  - `cancellation`: `SIGINT` / sinal controlado → `exit_code = 130` preservando estado recuperável.
  - `error_propagation`: códigos de saída determinísticos (`0`, `1`, `2`, `3`, `4`, `130`).
  - `health / status`: `doctor` + `catalog status`.
  - `shutdown`: encerramento limpo de sessões persistentes (`-stay_open`) e `SQLite` WAL checkpoint.
- **Distribuição & configuração (sem marketplace):**
  1. Instalação standalone permanece autônoma (`uv` / executável próprio).
  2. Host detecta a extensão via descoberta configurável (ex.: caminho no PATH ou variável explícita).
  3. Ativar/desativar no editor não altera instalação, catálogo ou configuração standalone.
  4. Atualização independente regida por `core_compatibility_range` e `host_compatibility_range`.

---

## 3. Schema `handoff.json` (`schema_version: "1.0"`) — Identidades Separadas (`DEC-016`)

```json
{
  "schema_version": "1.0",
  "batch_id": "2026-12-20-001",
  "created_at": "2026-12-20T03:00:00+00:00",
  "unknown_fields_policy": "ignore_and_preserve",
  "items": [
    {
      "request_id": "01950f8a-0000-7000-8000-000000000001",
      "image_encoder_asset_id": "01950f8a-7b3c-7000-8000-000000000001",
      "image_rotation_asset_id": null,
      "source_blob_sha256": "<64-hex>",
      "source_derivation_id": null,
      "source_rel_path": "2026/12/IMG_1234.JPG",
      "requested_ops": ["rotate_check"],
      "recipe": null,
      "hints": {
        "needs_rotation_check": true,
        "exif_orientation": 6,
        "is_hdr": false,
        "icc_profile_name": "Display P3"
      },
      "state": "pending",
      "return": {
        "edit_session_id": null,
        "source_blob_sha256_echo": null,
        "image_rotation_asset_id": null,
        "result_blob_sha256": null,
        "result_rel_path": null,
        "tool": "image-rotation",
        "tool_version": null,
        "operations_applied": [],
        "lossless": null,
        "fallback_reason": null,
        "error": null,
        "returned_at": null
      }
    }
  ]
}
```

- **Nunca fundir espaços de identidade:** `image_encoder_asset_id` e `image_rotation_asset_id` são chaves distintas correlacionadas apenas no `handoff.json`.

- **Compatibilidade futura:** campos desconhecidos devem ser ignorados na leitura e preservados na reserialização (zero quebra em evolução aditiva `1.x`).
- **Campos opcionais:** tudo em `return.*` aceita `null` quando não fornecido nativamente pelo `image-rotation` (`DEC-004`).

---

## 3. Máquina de Estados do Handoff (`DEC-005`)

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> dispatched : staged copy + manifest written
    dispatched --> returned : output file matched to request_id
    returned --> verified : SHA-256 + DAG + Quality Gate recorded
    pending --> cancelled
    dispatched --> cancelled
    dispatched --> stale : newer derivation superseded source
    dispatched --> failed : editor error or corrupt output
    returned --> failed : source_blob_sha256_echo mismatch
    returned --> stale : request superseded before verification
```

**Regras de segurança:**
1. Retorno com `source_blob_sha256_echo` presente e divergente → `failed` (nunca aceito).
2. Solicitação `stale` → retorno ignorado para projeção vigente (evita contaminar derivação mais recente).
3. `result_blob_sha256 != source_blob_sha256` → cria novo `Blob` e aresta `Derivation(kind="edited")` com `fallback_reason`.
4. Reexecução com mesmo `request_id` + mesmo `result_blob_sha256` → idempotente; hash divergente → erro explícito de integridade.
5. `fallback_reason` (ex.: `PROCESSING_RECIPE_V2_PIXEL_REENCODE`) é repassado em `QualityGateRequest.external_evidence` (`ADR-008`).

---

## 4. Recuperação Pós-Falha
- Se o processo morrer entre cópia para `handoff_dir/` e gravação de `handoff.json`, arquivos `.partial` são limpos e o `dispatch` é repetido de forma idempotente.
- Se o processo morrer após o `image-rotation` gravar o derivado mas antes de `verified`, a varredura de retorno re-identifica o arquivo por `request_id`/sufixo derivado (`-rotated`, `-filtered`, `-fx`, `-edited`, `-converted`) + `SHA-256` e retoma sem duplicar `Blob`s.
