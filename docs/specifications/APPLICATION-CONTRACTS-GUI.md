# Especificação de Contratos de Aplicação para GUI Web

> **Status:** `PROPOSAL` (especificação técnica — **nenhuma implementação de código nesta rodada**).  
> **Padrões aplicados:** `technical-documentation` (zero fabricações, tipagem completa, diagramas Mermaid) e preparação para `implementation`.  
> **Fronteira:** `src/image_encoder/application/` — a GUI Web **nunca** acessa `sqlite3`, `LedgerRepository` ou `core/` diretamente.  
> **Referências:** [`application/contracts.py`](../../src/image_encoder/application/contracts.py) · [`application/catalog.py`](../../src/image_encoder/application/catalog.py) · [`application/encode.py`](../../src/image_encoder/application/encode.py) · [`core/encoder/contracts.py`](../../src/image_encoder/core/encoder/contracts.py) · [`ADR-011`](../adr/ADR-011.md).

---

## 1. Contrato 1 — Progresso (`ProgressEvent` / `ProgressCallback`)

### 1.1 Estado real atual (verificado no código)
Em `src/image_encoder/application/contracts.py:33-42`, já existem:
- `ProgressEvent(command: str, message: str, current: int | None = None, total: int | None = None)`
- `ProgressCallback = Callable[[ProgressEvent], None]`

Nenhum serviço em `src/image_encoder/application/` aceita ou invoca `ProgressCallback` hoje, e `src/image_encoder/cli/main.py` não o conecta a `emit_progress` (`cli/render.py:14`).

### 1.2 Evolução compatível proposta (aditiva)

```python
ProgressState = Literal["started", "running", "completed", "failed", "cancelled"]

@dataclass(frozen=True)
class ProgressEvent:
    """Non-data progress event emitted to stderr (CLI) or SSE stream (loopback API)."""
    command: str
    message: str
    operation_id: str | None = None
    stage: str = "general"
    state: ProgressState = "running"
    current: int | None = None
    total: int | None = None
    determinate: bool = False
    warnings_count: int = 0
```

### 1.3 Semântica, erros e compatibilidade
1. **Regra de honestidade (`determinate`):** `determinate=True` **somente** quando `total is not None and total > 0 and current is not None`. Nunca inventar percentual para etapas cuja cardinalidade não é conhecida antecipadamente (ex.: varredura recursiva inicial).
2. **Retrocompatibilidade:** todos os novos campos têm valores padrão, mantendo `ENVELOPE_SCHEMA_VERSION = "1.0"` intacto.
3. **Resiliência de callback:** exceções levantadas pelo consumidor do `ProgressCallback` **não** podem abortar a transação ou interromper o lote (registrar aviso interno e seguir).
4. **Canal de entrega:**
   - **CLI:** `stderr` (preservando `stdout` estritamente JSON).
   - **API loopback Standalone (`ADR-011`):** fila em memória serializada como SSE (`text/event-stream`).
5. **Encerramento:** toda operação longa deve emitir exatamente um evento terminal (`completed`, `failed` ou `cancelled`) com o `warnings_count` final.

---

## 2. Contrato 2 — Cancelamento Cooperativo (`CancellationToken`)

### 2.1 Estado real atual (verificado no código)
- `src/image_encoder/application/encode.py` (`execute_encode`, linha 419) **não** recebe parâmetro de cancelamento.
- `src/image_encoder/core/encoder/contracts.py:92-104` (`validate_transition`) **já implementa** o invariante crítico:
  ```python
  if target == "cancelled" and has_promotion_intent:
      raise EncodeError(
          "Cancellation refused: durable promotion_intent has started the critical section."
      )
  ```

### 2.2 Interface proposta

```python
class CancellationToken(Protocol):
    """Cooperative cancellation signal checked safely between work units and FSM stages."""
    def is_cancelled(self) -> bool: ...
    def reason(self) -> str | None: ...
```

### 2.3 Ciclo de vida e seção crítica (`promotion_intent`)

```mermaid
stateDiagram-v2
    [*] --> planned
    planned --> cancelled: token.is_cancelled()
    planned --> encoding
    encoding --> cancelled: token.is_cancelled()
    encoding --> staging
    staging --> cancelled: token.is_cancelled()
    staging --> metadata_applied
    metadata_applied --> cancelled: token.is_cancelled()
    metadata_applied --> inspecting
    inspecting --> cancelled: token.is_cancelled()
    inspecting --> evaluating
    evaluating --> cancelled: token.is_cancelled()
    evaluating --> promoting: promotion_intent persistido (SEÇÃO CRÍTICA)
    promoting --> completed: conclusão obrigatória (cancelamento recusado)
    promoting --> failed: erro físico / rollback
```

### 2.4 Semântica observável pela GUI e CLI (`C3`)
- **Antes de `promotion_intent`:** o cancelamento cooperativo é permitido. O serviço interrompe o item atual como `cancelled`, limpa apenas artefatos parciais de staging sob sua responsabilidade, preserva originais intactos e retorna `CommandResult(ok=False, exit_code=ExitCode.INTERRUPTED, summary={"cancelled": True, "cancellation_applied": True, "reason": ...})`.
- **Após `promotion_intent` (seção crítica):** **não interromper** a promoção. O serviço conclui obrigatoriamente a promoção atômica do item em curso, **não** inicia itens subsequentes do lote e reporta o **resultado efetivamente ocorrido**:
  - Se a promoção concluiu com sucesso: `ok=True`, `exit_code=ExitCode.OK` (ou `ExitCode.PARTIAL_OR_CONFLICT` se o lote tinha mais itens pendentes não executados), com `summary={"cancellation_requested": True, "cancellation_deferred": True, "cancellation_applied": False, "outcome": "optimized" | "copied_original"}`. **Proibido retornar `ExitCode.INTERRUPTED` quando a promoção foi concluída.**
  - Se ocorreu erro físico durante a promoção: reportar o erro real (`ExitCode.INTEGRITY_ERROR` / `ENVIRONMENT_ERROR`), nunca mascarado como cancelamento.
- **Idempotência:** chamar `cancel` em operação já concluída ou cancelada retorna o estado terminal efetivo sem erro destrutivo.

---

## 3. Contrato 3 — Consultas Paginadas Read-Only (`C4`)

### 3.1 Estado real atual (verificado no código)
`src/image_encoder/application/catalog.py` expõe apenas `scan_root`, `catalog_status` (agregado) e `reconcile_catalog_root`. Não há serviço para listar assets, derivações ou itens em revisão sem acesso direto ao SQLite.

### 3.2 Assinaturas e envelope comum

```python
@dataclass(frozen=True)
class PageEnvelope:
    items: list[dict[str, Any]]
    next_cursor: str | None
    total_estimate: int | None
    snapshot_ts: str
    consistency: Literal["per_page_read_snapshot"] = "per_page_read_snapshot"
    query_fingerprint_sha256: str = ""
    assurance_scope: Literal["structural_only"] = "structural_only"
```

Todas as três funções são **estritamente somente leitura**, retornam `CommandResult` com `data=asdict(page)` e exigem `catalog_path: Path`:

| Função | Filtros permitidos | Ordenação determinística (com desempate único) | Uso na GUI |
| :--- | :--- | :--- | :--- |
| `list_assets(...)` | `query?`, `format?`, `has_gps?`, `is_hdr?`, `state?`, `volume_id?`, `limit=50` (`max=200`), `cursor?` | `(created_at DESC, asset_id DESC)` | Workspace **Acervo** |
| `list_derivations(...)` | `asset_id?`, `kind?`, `tool?`, `limit=50` (`max=200`), `cursor?` | `(created_at DESC, derivation_id DESC)` | **Acervo** / **Inspeção** (DAG) |
| `list_review_queue(...)` | `profile_id?`, `reason?`, `limit=50` (`max=200`), `cursor?` | `(evaluated_at DESC, evaluation_id DESC)` | Workspace **Inspeção** |

### 3.3 Validade do cursor, concorrência e semântica de snapshot (`C4` / `E2`)
- **Estrutura do cursor opaco (keyset):** payload JSON codificado em Base64 URL-safe contendo `{"v": 1, "q": <query_fingerprint_sha256>, "k": <last_sort_key>, "id": <last_unique_id>}`.
- **Validação estrita:** cursor malformado, versão `v != 1`, ou `q` divergente dos filtros/ordenação atuais é rejeitado com `ExitCode.INVALID_USAGE` (`code="invalid_cursor"`). **O cursor não detecta mutações arbitrárias no banco entre páginas** (intencional, pois não há snapshot global).
- **Garantia efetiva de consistência:** **`per_page_read_snapshot` (consistência intra-página apenas; NÃO há snapshot global entre múltiplas páginas)**. Cada página é lida em uma transação SQLite WAL de leitura independente (nunca mantida aberta entre requisições HTTP/GUI). Entre páginas distintas, a paginação é *best-effort* em relação a mutações concorrentes.
- **Comportamento sob concorrência (chaves de ordenação imutáveis `created_at` / `evaluated_at`):**
  - Inserções concorrentes no topo não duplicam nem deslocam itens já lidos em páginas anteriores;
  - Remoção do item-âncora entre requisições ainda avança deterministicamente pela comparação lexicográfica estrita (`WHERE (sort_col, id_col) < (?, ?)`);
  - Caso uma futura consulta passe a usar chave de ordenação mutável, ela poderá causar deslocamento/duplicação entre páginas — não coberto por este contrato.
- **Dados obsoletos (`R-004`):** `snapshot_ts` (ISO-8601 UTC) registra apenas o instante em que a página foi lida; **isoladamente não detecta mutações concorrentes**. A GUI sinaliza atualização apenas quando uma ação local mutável ocorre após o carregamento ou mediante refresh explícito do usuário.
- **Honestidade operacional:** `list_review_queue` sempre expõe `assurance_scope`, `warnings[]`, `profile_id`, `parameters_calibrated` e o motivo exato de `review_required`.

---

## 4. Compatibilidade com a Futura Implementação (`implementation` prep)

- **Ordem sugerida:** `ProgressEvent` → `CancellationToken` (reusando `validate_transition` existente) → consultas paginadas em `application/catalog.py` / `application/quality_gate.py`.
- **Critério de validação (quando autorizado):** testes unitários de contrato (sem mocks permissivos), `ruff`, `mypy --strict` e `pytest` consolidados ao final da unidade de implementação (`AGENTS.md` §4).
