# GUI-4A — Workspace `Acervo`: Design Técnico e Plano de Implementação (Revisão 5)

- **Missão:** `GUI-4A FINAL DESIGN CORRECTION — AVOID PROMOTION LOCK REENTRANCY DEADLOCK`
- **Referência bilateral:** `BILAT-20261224-048` (após fechamento de `GUI-3.1` em `196ef36a80447ae99010174ac81113f830285ab6`, revisão 3 em `26b95a7` e revisão 4 em `051ff3e`)
- **Branch / Base:** `feat/gui-mvp` @ `051ff3ebe325618c38ffe465f5af00b361b4fe83`
- **Escopo:** **somente revisão de design** — zero implementação de código `GUI-4`.
- **Status:** `GUI_4A_DESIGN_REVISED_READY`

---

## 1. Resolução Explícita dos Findings (`BILAT-20261224-042` / `044` / `046` / `048`)

| ID | Severidade | Status | Decisão consolidada | Seção |
| :--- | :---: | :---: | :--- | :---: |
| **`GUI4A-PATH-001`** | `BLOCKER` | `ACCEPTED` | `validate_root_candidate()` independente de `_roots`; `validate_path()` mantém confinamento estrito. | §3.1 |
| **`GUI4A-PATH-002`** | `BLOCKER` | `ACCEPTED` | Abstração única `normalize_platform_path()` (Windows nativo, WSL2 via `wslpath -u`, POSIX). UNC rejeitado em todas as plataformas. | §3.2 |
| **`GUI4A-DEV-001`** | `BLOCKER` | `ACCEPTED_IN_DESIGN` | `scripts/dev_stack.py` incluído no escopo de `GUI-4`; `--root` opcional/repetível no orquestrador, em `make dev` e em `make dev-backend`; `CATALOG` obrigatório. | §3.3 / §7 |
| **`GUI4A-LEASE-001`** | `BLOCKER` | **`RESOLVED`** | Validação de contenção e aquisição de lease ocorrem em **uma única operação atômica** (`validate_and_acquire_leases`) retornando handle `RootLease` idempotente. | §3.4 |
| **`GUI4A-LEASE-002`** | `BLOCKER` | **`RESOLVED`** | `RootLease` é **parâmetro de entrada** de `JobRegistry.submit(..., root_lease=lease)` e é atribuído ao `JobRecord` **antes de `thread.start()`** — proibido atribuir pós-retorno. Rollback explícito em falha de registro e em falha de `thread.start()`. | §3.4 |
| **`GUI4A-LEASE-003`** | `BLOCKER` | **`RESOLVED`** | `JobRecord.promo_lock` permanece `threading.Lock` não-reentrante; no rollback de `thread.start()`, limpar `job.promotion_active.clear()` **diretamente** sob o lock — **proibido** chamar `guard.exit_promotion()` (ou qualquer helper que readquira `promo_lock`) enquanto `promo_lock` estiver adquirido. | §3.4 |
| **`GUI4A-PICKER-002`** | `HIGH` | `ACCEPTED_IN_DESIGN` | `proc.kill()` **não** é descrito como limpeza de árvore. No Windows: resolver `taskkill.exe` via `%SystemRoot%\System32\taskkill.exe` (`/PID <pid> /T /F`), tratar timeout/exit não-zero/ausência e **reportar explicitamente falha degradada** (nunca declarar sucesso falso) caso não seja possível encerrar a árvore inteira; alternativa stdlib-only aceita: Job Object Win32 (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`). | §4 |
| **`GUI4A-ROOT-003`** | `MEDIUM` | `ACCEPTED_IN_DESIGN` | Matriz explícita de dependência de raiz por operação: `dedup` e `archive (dry_run=True)` permanecem **disponíveis com zero raízes**; operações dependentes de filesystem falham fechado com `409 no_authorized_roots`. | §3.5 |

---

## 2. Decisões de Produto Vinculantes

1. **Catálogo SQLite fixo (single-catalog):** um único catálogo autoritativo definido na inicialização (`--catalog` / `CATALOG`). Sem troca de catálogo ou seletor multi-catálogo na GUI.
2. **Raízes de imagens (`image roots`) selecionáveis pela GUI:** múltiplas raízes autorizadas via seletor nativo do SO (ou input manual validado no backend como fallback explícito).
3. **Zero navegador irrestrito:** `/api/v1/fs/tree` permanece **fora** do `image-encoder`. `input[type=file]`/`webkitdirectory` e File System Access API handles continuam **rejeitados**.

---

## 3. Contratos de Caminho, `PathGuard`, Concorrência e Leases

### 3.1 `GUI4A-PATH-001` — Validação de Raiz Candidata vs Validação Normal

1. **`validate_root_candidate(raw_path: str | Path) -> Path`:**
   - Independente de `self._roots`. Aplica `normalize_platform_path(raw_path)` (§3.2).
   - Rejeita caminhos relativos (`400 relative_root_rejected`), `..`, NUL, componentes terminados em `.`/espaço (Windows), nomes reservados (`CON`, `PRN`, `AUX`, `NUL`, `COM1..9`, `LPT1..9`) e UNC/rede.
   - Resolve symlinks via `resolve(strict=True)`: symlink apontando para diretório real é aceito pelo seu alvo canônico (`resolved_from_symlink=true`); alvo quebrado/inexistente → `400 path_not_found`.
   - Exige `is_dir()` (`400 not_a_directory`) e acessibilidade real (`os.scandir()`/`os.access(R_OK | X_OK)` → `403 permission_denied`).
   - Raízes aninhadas: duplicata canônica → `200 OK` idempotente (`already_registered=true`); descendente → aceita e sinalizada com `redundant_under: <parent_root_id>`; ancestral → aceita sem remover raízes filhas.
2. **`validate_path(raw_path: str | Path, ...) -> Path`:**
   - Continua exigindo contenção em alguma raiz já registrada. Se `_roots_by_id` estiver vazio, falha fechado (`409 no_authorized_roots`).

### 3.2 `GUI4A-PATH-002` — Semântica Cross-Platform de Caminhos

Centralizada em `normalize_platform_path(raw: str) -> Path` em `src/image_encoder/api/path_guard.py`:

| Ambiente | Válido | Rejeitado | Identidade / deduplicação |
| :--- | :--- | :--- | :--- |
| **Linux / macOS nativo** | `/home/user/fotos` | `C:\Fotos`, `\\srv\share`, `//srv/share`, relativos, `..`, NUL | Case-sensitive (`str(resolved)`) |
| **WSL2** (`WSL_DISTRO_NAME` / `WSL_INTEROP`) | `/mnt/c/Fotos`, `/home/user/fotos` (saída de `powershell.exe` convertida via `wslpath -u --` antes do `PathGuard`) | `C:\Fotos` cru sem conversão, UNC, relativos, `..`, NUL | Case-sensitive sobre o caminho POSIX convertido |
| **Windows nativo** (`os.name == "nt"`) | `C:\Fotos`, `D:\Acervo\2026` | UNC (`\\srv\share`, `//srv/share`, `\\?\UNC\...`), relativos, `..`, NUL, reservados, trailing dot/space | Case-insensitive (`os.path.normcase(str(resolved))`) |

### 3.3 `GUI4A-DEV-001` — Opcionalidade Consistente de `ROOT` em `serve`, `Makefile` e `scripts/dev_stack.py`

- **`PathGuard(..., allow_empty_roots: bool = False)`:** default estrito preservado para chamadores legados; `ApiConfig` e `serve_loopback` usam `allow_empty_roots=True`.
- **`image-encoder serve`:** `--root` torna-se **opcional e repetível** (`default=[]`). Zero raízes sobe o servidor normalmente; operações dependentes de raiz falham com `409 no_authorized_roots` até registro via GUI.
- **`scripts/dev_stack.py` (incluído no escopo de `GUI-4`):**
  - `_build_parser()` altera `--root` para `action="append", default=[]` (zero, uma ou múltiplas raízes).
  - Quando `args.root` estiver vazio, **nenhum** argumento `--root` é emitido na linha de comando de `image-encoder serve`.
  - Quando `args.root` tiver 1 ou mais itens, cada um é emitido como `--root <path>`.
  - `CATALOG` permanece **obrigatório**.
- **`Makefile`:**
  - `make dev CATALOG=<path>` funciona **sem `ROOT`** (e `make dev CATALOG=<path> ROOT=<path>` permanece suportado).
  - `make dev-backend CATALOG=<path>` também aceita **zero raízes** (consistente com `image-encoder serve` e `make dev`).
  - `help`, exemplos e checagens de pré-requisito são atualizados consistentemente; `ROOTS` não substitui `ROOT`, preservando compatibilidade com `ROOT=<path>`.
  - Comandos CLI existentes (`catalog scan`, `catalog reconcile`) permanecem com `--root` obrigatório.

### 3.4 `GUI4A-LEASE-001` & `GUI4A-LEASE-002` — Validação + Aquisição Atômica de Leases e Ownership antes de `thread.start()`

**Proibido:**
- Fazer `validate_path()` seguido de `acquire_root_leases()` em duas chamadas separadas.
- Transferir ou atribuir `job.root_lease` **depois** que `jobs.submit(...)` retorna (o worker pode concluir e executar `finally` antes da atribuição, vazando o refcount).

```python
@dataclass(frozen=True)
class RootLease:
    """Opaque, idempotent lease handle returned by PathGuard.validate_and_acquire_leases."""
    root_ids: tuple[str, ...]
    resolved_paths: tuple[Path, ...]
    release: Callable[[], None]  # idempotent; protected by internal _released flag under RLock
```

1. **Pré-validação fora do lock (evita I/O longo sob lock):**
   - Para cada caminho da operação, executar `normalize_platform_path`, validação sintática, `resolve(strict=False)` e checagens de existência/tipo (`must_be_dir`/`must_be_file`).
2. **Checagem final + aquisição atômica sob `self._lock` (`RLock`):**
   - Dentro de uma única seção crítica `with self._lock:`:
     - Re-verificar se `_roots_by_id` não está vazio (`409 no_authorized_roots`).
     - Mapear **cada** caminho resolvido para sua(s) raiz(es) registrada(s) atual(is) (`matched_ids: set[str]`). Se qualquer caminho deixou de pertencer a uma raiz registrada (ex.: removida/substituída entre a pré-validação e o lock), **abortar fechado sem incrementar nenhum refcount** (`409 root_changed_retry`).
     - Incrementar `self._active_leases[rid] += 1` para cada `rid` em `matched_ids`.
     - Construir e retornar `RootLease(root_ids=tuple(sorted(matched_ids)), resolved_paths=..., release=...)`, cuja função `release()` captura um `_released = False` local e garante **no máximo um decremento** por handle (evitando double-release e underflow).
3. **Transferência atômica de ownership antes do início do worker (`JobRegistry`):**
   - **Contrato obrigatório de submissão:**
     ```python
     def submit(
         self,
         kind: str,
         runner: JobRunner,
         *,
         operation_id: str | None = None,
         root_lease: RootLease | None = None,
     ) -> JobRecord: ...
     ```
   - `JobRecord` recebe o campo `root_lease: RootLease | None = field(default=None, repr=False)` **na construção**, ainda sob `self._lock`, **antes** de ser inserido em `self._jobs[op_id]` e **antes** da criação/inicialização da thread (`thread.start()`).
   - **Falha de registro antes da transferência de ownership** (`JobRegistryShuttingDownError` ou `ValueError` de `operation_id` duplicado, lançados antes de `self._jobs[op_id] = job`): o ownership **não** foi transferido; a rota HTTP permanece responsável por chamar `lease.release()` no `except` (**zero leak**).
   - **Registro bem-sucedido (`self._jobs[op_id] = job`):** o ownership passa **atomicamente** ao `JobRegistry` / `JobRecord` (a rota HTTP **não** chama mais `lease.release()` após retorno de `submit()`).
   - **Falha em `thread.start()` (`GUI4A-LEASE-003` — sem reentrância em `promo_lock`):** `JobRecord.promo_lock` **permanece** um `threading.Lock` não-reentrante (proibido trocá-lo para `RLock` apenas para acomodar o rollback). Se `thread.start()` lançar exceção (ex.: `RuntimeError`), o próprio `JobRegistry.submit()` executa rollback imediato:
     1. Sob `with self._lock, job.promo_lock:`:
        - Marcar `job.state = "failed"`, `job.error = f"{type(exc).__name__}: {exc}"`, `job.finished_at = _utc_now_iso()`.
        - Limpar `job.promotion_active.clear()` **diretamente** (proibido chamar `guard.exit_promotion()` ou qualquer outro helper que tente readquirir `job.promo_lock` enquanto o lock já está retido).
     2. **Fora** de `job.promo_lock` (e de `self._lock`):
        - Chamar `job.root_lease.release()` se não for `None` (idempotente).
        - Emitir exatamente um evento terminal `"failed"` via `self._append_event(...)`.
        - Acionar `job.done_event.set()` e `with job.condition: job.condition.notify_all()`.
     3. Repropagar a exceção original lançada por `thread.start()`.
     - Resultado garantido: zero deadlock, zero lease vazado, zero job permanentemente ativo e semântica de `PromotionGuard` preservada.
   - **Execução do `_worker()`:** no bloco `finally:`, `if job.root_lease is not None: job.root_lease.release()` garante liberação **exatamente uma vez** em todos os caminhos de saída (conclusão imediata, exceção imediata, cancelamento cooperativo e shutdown).
   - **Precisão sobre cancelamento e arquitetura real do `JobRegistry`:** o `JobRegistry` atual **não** possui agendador de fila separado; ele inicia a thread do worker imediatamente após o registro (o estado inicial `"queued"` cobre apenas a janela transitória até `_worker()` alterar para `"running"`). Se `cancel()` correr com a inicialização do worker, o `cancellation_token` é marcado antes ou durante o `runner(...)`, e o `finally` do `_worker()` continua liberando `job.root_lease` exatamente uma vez. *Caso um agendador de fila seja introduzido no futuro*, o cancelamento em fila deverá obrigatoriamente liberar `job.root_lease` mesmo que o worker nunca seja iniciado.
4. **Endpoints síncronos (`POST /api/v1/handoff`, `GET /api/v1/handoff/{request_id}`):**
   - Não usam `JobRegistry`; aplicam `try: ... finally: lease.release()` diretamente na requisição (ou context manager equivalente).
5. **Remoção (`DELETE /api/v1/roots/{root_id}`):**
   - Serializada pelo mesmo `self._lock`:
     - Inexistente → `404 root_not_found`.
     - `source == "cli"` → `409 root_not_removable`.
     - `self._active_leases.get(root_id, 0) > 0` → **`409 root_in_use`** (com `active_operations_count`).
     - Livre (`refcount == 0`) → removida atomicamente; nunca apaga arquivos em disco.
6. **IDs estáveis:** `root_id = generate_uuidv7()` (`core/identity.py`), sem hash truncado.

### 3.5 `GUI4A-ROOT-003` — Matriz Explícita de Dependência de Raiz por Operação

| Rota / Operação | Serviço real (`application/`) | Requer imagem root? | Com zero raízes | Leases adquiridos |
| :--- | :--- | :---: | :--- | :--- |
| `GET /api/v1/system/doctor` | `run_doctor` | **Não** | `200 OK` | Nenhum |
| `GET /api/v1/inspection/profiles` | `list_profiles` | **Não** | `200 OK` | Nenhum |
| `GET /api/v1/inspection/review-queue` | `list_review_queue` | **Não** (catalog-only) | `200 OK` | Nenhum |
| `GET /api/v1/catalog/status` | `catalog_status` | **Não** (catalog-only) | `200 OK` | Nenhum |
| `GET /api/v1/catalog/assets` | `list_assets` | **Não** (catalog-only) | `200 OK` | Nenhum |
| `GET /api/v1/catalog/derivations` | `list_derivations` | **Não** (catalog-only) | `200 OK` | Nenhum |
| `GET/POST/DELETE /api/v1/roots*` | `PathGuard` / `DirectoryPicker` | **Não** (gerenciamento) | `200`/`201` | Nenhum |
| `POST /api/v1/operations/dedup` | `run_dedup_exact` | **Não** (catalog-only) | **`200`/`202 OK`** | Nenhum |
| `POST /api/v1/operations/archive` (`dry_run=true`) | `plan_archive_shards` | **Não** (catalog-only) | **`200`/`202 OK`** (em `GUI-4`, não validar `archive_dir` quando `dry_run=true`) | Nenhum |
| `POST /api/v1/operations/archive` (`dry_run=false`) | `create_archive_shards` | **Sim** (`archive_dir`) | `409 no_authorized_roots` | `archive_dir` |
| `POST /api/v1/operations/scan` | `scan_root` | **Sim** (`root_dir`) | `409 no_authorized_roots` | `root_dir` |
| `POST /api/v1/operations/ingest` | `run_ingest` | **Sim** (`in_dir`, `work_dir`, `out_dir`) | `409 no_authorized_roots` | `in_dir`, `work_dir`, `out_dir` |
| `POST /api/v1/operations/encode` | `execute_encode` | **Sim** (`plan_path`, `source_root`, `work_root`, `dest_root`, `journal_dir`) | `409 no_authorized_roots` | Todos os 5 caminhos |
| `POST /api/v1/handoff` | `create_handoff` | **Sim** (`handoff_root`, `source_path`) | `409 no_authorized_roots` | `handoff_root`, `source_path` (síncrono `try/finally`) |
| `GET /api/v1/handoff/{request_id}` | `get_handoff_status` | **Sim** (`handoff_root`) | `409 no_authorized_roots` | `handoff_root` (síncrono `try/finally`) |

---

## 4. `GUI4A-PICKER-002` — Ciclo de Vida Cross-Platform e Limpeza de Árvore no Windows

Adapter `src/image_encoder/adapters/directory_picker.py` (stdlib pura, `shell=False`, zero novas dependências):

1. **Execução não bloqueante e single-flight:** `asyncio.to_thread(...)`, `threading.Lock` não-bloqueante (`409 picker_busy`), timeout de **`120s`**.
2. **POSIX (Linux / WSL2):** `start_new_session=True`; cleanup por PGID estável (`proc.pid`) com `SIGTERM` → grace `2s` → `SIGKILL`, independente de `proc.poll()` (mesmo padrão aprovado em `GUI31-PROC-001`).
3. **Windows nativo (`os.name == "nt"`):**
   - Criação com `creationflags=subprocess.CREATE_NEW_PROCESS_GROUP` (sem `shell=True`).
   - **Resolução explícita de `taskkill.exe`:** resolver primeiro via `Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"` (e fallback para `shutil.which("taskkill.exe")` apenas se o caminho de sistema não existir).
   - **Execução:** `taskkill.exe /PID <proc.pid> /T /F` (timeout `5s`, `shell=False`) **mesmo se `proc.poll() is not None`** (descendentes podem sobreviver ao líder).
   - **Tratamento honesto de falhas (sem falso sucesso):**
     - `proc` já encerrado e `taskkill` retorna "process not found" (ex.: exit `128`): tratar como grupo já encerrado apenas se confirmado.
     - `taskkill.exe` **ausente** (`FileNotFoundError`), **timeout** (`TimeoutExpired`), ou **exit code não-zero** inesperado: **NÃO** tratar `proc.kill()` como equivalente à limpeza de árvore! Retornar `PickerCleanupResult(tree_verified=False, error=..., pid=proc.pid, pgid=proc.pid)` registrando aviso explícito e retendo a identidade do processo para tentativa posterior ou diagnóstico.
     - *Alternativa stdlib-only aceita na implementação:* associar o subprocesso a um **Win32 Job Object** via `ctypes` com `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` (eliminando dependência de `taskkill.exe`).
4. **Estratégia de seleção por ambiente:**
   - **Windows nativo:** `powershell.exe -NoProfile -NonInteractive -STA` (`FolderBrowserDialog` em UTF-8) → fallback `tkinter` em subprocesso isolado.
   - **WSL2:** `powershell.exe` com `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8` + conversão obrigatória via `wslpath -u -- <win_path>` (`shell=False`, timeout `5s`). Saída malformada ou erro de conversão → `400 invalid_picker_output`. Fallback: `tkinter` (WSLg).
   - **Linux nativo:** `zenity` → `kdialog` → `tkinter` em subprocesso isolado.
   - **Headless / indisponível:** `503 picker_unavailable` (UI oferece fallback de input manual validado no backend).
5. **Shutdown:** `picker.shutdown()` encerra qualquer diálogo aberto antes de liberar a porta.

---

## 5. Contratos HTTP Atualizados (`GUI-4`)

| Método / Rota | Auth | Response / Erros |
| :--- | :--- | :--- |
| `GET /api/v1/roots` | Cookie `HttpOnly` | `200`: `{roots: [{root_id, path, label, source, accessible, removable, active_leases, resolved_from_symlink, redundant_under}]}` |
| `POST /api/v1/roots/pick` | Cookie + `X-Session-Token` + `Origin` | `200`: `{status: "selected" \| "cancelled", picker_mode: "native", root?, already_registered?}` · `409 picker_busy` · `503 picker_unavailable` · `400 invalid_picker_output` / `invalid_root` · `403 permission_denied` |
| `POST /api/v1/roots` | Cookie + `X-Session-Token` + `Origin` | `201`: `{root, already_registered: false}` · `200`: `{root, already_registered: true}` · `400` · `403 permission_denied` |
| `DELETE /api/v1/roots/{root_id}` | Cookie + `X-Session-Token` + `Origin` | `200`: `{removed: true, root_id}` · `404 root_not_found` · `409 root_not_removable` · `409 root_in_use` |

---

## 6. Matriz de Testes Obrigatória para `GUI-4`

- **`PathGuard` & Leases:**
  - `validate_root_candidate()` independente de `_roots`; `validate_path()` confinado.
  - Zero-root startup (`allow_empty_roots=True`): `dedup` e `archive (dry_run=true)` passam; `scan`, `ingest`, `encode`, `archive (dry_run=false)` e `handoff` falham com `409 no_authorized_roots`.
  - **Race determinística `DELETE` vs aquisição:** provar que `DELETE` não pode suceder entre pré-validação e incremento de lease (e se `DELETE` vencer primeiro, a operação falha fechado com `409 root_changed_retry`).
  - **Ownership atômico `JobRegistry.submit(..., root_lease=lease)` (`GUI4A-LEASE-002`):**
    - Teste determinístico onde o worker conclui imediatamente: `lease` é liberado exatamente uma vez (zero leak).
    - Teste determinístico onde o worker lança exceção imediatamente: `lease` é liberado exatamente uma vez.
    - **`T_START_FAILURE_NO_DEADLOCK`:** forçar `Thread.start()` a lançar exceção; afirmar que `submit()` retorna propagando a exceção original dentro de timeout limitado (sem hang por reentrância em `promo_lock`).
    - **`T_START_FAILURE_TERMINAL`:** afirmar que o `JobRecord` registrado atinge `state == "failed"`, `finished_at` preenchido, `promotion_active` limpo, `done_event.is_set() == True` e exatamente um evento terminal `"failed"`.
    - **`T_START_FAILURE_LEASE_RELEASE`:** afirmar que `RootLease.release()` é invocado exatamente uma vez e a raiz correspondente pode ser removida em seguida via `DELETE`.
    - **`T_START_FAILURE_EXCEPTION`:** afirmar que a exceção original de `thread.start()` é repropagada após o rollback.
    - **`T_NORMAL_PROMOTION_LOCK`:** preservar os testes existentes de sincronização promoção/cancelamento; nenhuma flexibilização da semântica de `PromotionGuard` / `threading.Lock`.
    - Teste de rejeição no `submit()` antes da transferência de ownership (`JobRegistryShuttingDownError` / `ValueError` de ID duplicado): rota libera o `lease`.
    - Teste de `submit()` bem-sucedido: `JobRecord.root_lease` já aponta para o lease **antes** da execução do worker começar.
    - Teste de corrida entre `cancel()` e startup do worker: `lease` é liberado exatamente uma vez.
    - Teste de `lease.release()` repetido: permanece idempotente sem underflow.
    - Teste de `DELETE`: retorna `409 root_in_use` enquanto o lease está ativo e sucede após a liberação.
  - `DELETE` em raiz CLI retorna `409 root_not_removable`.
  - Symlink válido (alvo canônico), symlink quebrado, traversal, reservados Windows, UNC, duplicata idempotente, raiz aninhada (`redundant_under`), case-sensitive (POSIX) vs case-insensitive (Windows).
- **`dev_stack.py` & `Makefile`:**
  - `make dev CATALOG=<path>` sem `ROOT` funciona e **não** emite `--root`.
  - `make dev CATALOG=<path> ROOT=<path>` continua suportado.
  - `scripts/dev_stack.py` aceita 0, 1 ou múltiplos `--root`.
- **Picker nativo:**
  - Seleção, cancelamento, `409 picker_busy`, `503 picker_unavailable`, saída malformada, `wslpath -u` UTF-8, cleanup POSIX.
  - Windows: `taskkill` sucesso, `taskkill` ausente (reporta falha degradada, não falso sucesso), `taskkill` exit não-zero, líder já encerrado com descendente vivo.
- **Frontend (Vitest):** `Acervo` (zero raízes, picker, fallback manual, `409 root_in_use`, paginação keyset, derivações) e `Sistema` (`doctor`, `profiles`, invariantes `structural_only` / `hdr_strict non_operational`).

---

## 7. Escopo de Arquivos para `GUI-4`

1. `src/image_encoder/api/path_guard.py` (`normalize_platform_path`, `validate_root_candidate`, `allow_empty_roots`, `RootEntry`, `UUIDv7`, `RootLease`, `validate_and_acquire_leases`, `add_root`/`remove_root`/`list_roots`).
2. `src/image_encoder/adapters/directory_picker.py` (novo adapter cross-platform single-flight, stdlib pura, `PickerCleanupResult` honesto).
3. `src/image_encoder/api/jobs.py` (`JobRecord.root_lease`, `JobRegistry.submit(..., root_lease=...)` atribuído antes de `thread.start()`, rollback em falha de `thread.start()`, liberação única no `finally` do `_worker()`).
4. `src/image_encoder/api/app.py` (rotas `/api/v1/roots*`, `validate_and_acquire_leases` em operações/handoff, `archive (dry_run=true)` catalog-only, shutdown do picker).
5. `src/image_encoder/api/server.py` e `src/image_encoder/cli/main.py` (`--root` opcional em `serve`, `allow_empty_roots=True`).
6. **`scripts/dev_stack.py` e `Makefile`** (`--root` opcional/repetível, omissão de `--root` quando vazio, `make dev` e `make dev-backend` suportando zero raízes, `CATALOG` obrigatório).
7. `frontend/src/api/{contracts,client}.ts` e `frontend/src/components/workspaces/` (views reais de `Acervo` e `Sistema`).
8. Testes: `tests/test_path_guard_roots.py`, `tests/test_directory_picker.py`, atualização de `tests/test_dev_orchestration.py` e testes Vitest em `frontend/src/`.
