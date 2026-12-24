# GUI-4A — Workspace `Acervo`: Design Técnico e Plano de Implementação (Revisão 2)

- **Missão:** `GUI-4A REVISION — PATHGUARD ROOT REGISTRATION AND CROSS-PLATFORM PICKER`
- **Referência bilateral:** `BILAT-20261224-042` (após fechamento de `GUI-3.1` em `196ef36a80447ae99010174ac81113f830285ab6`)
- **Branch / Base:** `feat/gui-mvp` @ `f1185c27877bbc3b8f821d67802831d60460b896`
- **Escopo:** **somente revisão de design** — zero implementação de código `GUI-4`.
- **Status:** `GUI_4A_DESIGN_REVISED_READY`

---

## 1. Resolução Explícita dos 5 Findings (`BILAT-20261224-042`)

| ID | Severidade | Decisão arquitetural consolidada | Seção |
| :--- | :---: | :--- | :---: |
| **`GUI4A-PATH-001`** | `BLOCKER` | Operação **distinta** `validate_root_candidate()` independente das raízes já autorizadas; `validate_path()` permanece restrito às raízes registradas. Nenhuma janela ampla de autorização. | §3.1 |
| **`GUI4A-PATH-002`** | `BLOCKER` | Abstração única **consciente de plataforma** (`normalize_platform_path`) distinguindo Windows nativo (`C:\Fotos`), WSL2 (`wslpath -u` → `/mnt/c/Fotos`) e POSIX. UNC/rede permanecem rejeitados. | §3.2 |
| **`GUI4A-PICKER-001`** | `HIGH` | Ciclo de vida de subprocesso **separado por SO**: POSIX (`start_new_session=True` + `os.killpg` por PGID estável) vs Windows (`CREATE_NEW_PROCESS_GROUP` + `taskkill /PID <pid> /T /F` com fallback `proc.kill()`), sempre fora do event loop ASGI. | §4 |
| **`GUI4A-ROOT-001`** | `HIGH` | Suportar **zero raízes iniciais** (`allow_empty_roots=True`) no servidor GUI (`image-encoder serve` / `make dev`), mantendo **fail-closed** em todas as operações de filesystem até que ao menos uma raiz seja registrada. | §3.3 |
| **`GUI4A-ROOT-002`** | `HIGH` | **Leases/refcounts explícitos por operação** (`acquire_root_leases` / `release_root_leases`), IDs estáveis (`UUIDv7`, não hash truncado) e recusa `409 root_in_use` ao tentar remover raiz com operação ativa. | §3.4 |

---

## 2. Decisões de Produto Vinculantes

1. **Catálogo SQLite fixo (single-catalog):** um único catálogo autoritativo definido na inicialização (`--catalog` / `CATALOG`). Sem troca de catálogo ou seletor multi-catálogo na GUI.
2. **Raízes de imagens (`image roots`) selecionáveis pela GUI:** múltiplas raízes autorizadas via seletor nativo do SO (ou input manual validado no backend como fallback explícito).
3. **Zero navegador irrestrito:** `/api/v1/fs/tree` permanece **fora** do `image-encoder`. `input[type=file]`/`webkitdirectory` e File System Access API handles continuam **rejeitados**.

---

## 3. Contratos de Caminho, `PathGuard` e Concorrência

### 3.1 `GUI4A-PATH-001` — Validação de Raiz Candidata vs Validação Normal de Arquivo

Para eliminar a circularidade, duas operações conceitualmente e tecnicamente distintas passam a coexistir em `src/image_encoder/api/path_guard.py`:

1. **`validate_root_candidate(raw_path: str | Path) -> Path` (registro de nova raiz):**
   - **Independente** de `self._roots` (não exige que a candidata já esteja dentro de uma raiz existente).
   - Aplica `normalize_platform_path(raw_path)` (§3.2).
   - Exige caminho **absoluto** (caminhos relativos são rejeitados com `400 relative_root_rejected`).
   - Rejeita `..`, NUL, componentes terminados em `.` ou espaço (no Windows), nomes reservados (`CON`, `PRN`, `AUX`, `NUL`, `COM1..9`, `LPT1..9`), e caminhos UNC/rede.
   - Resolve symlinks via `resolve(strict=True)` — **decisão explícita:** se o usuário selecionou um symlink apontando para um diretório real, a raiz é **aceita e registrada pelo seu alvo canônico real** (exibindo na UI o caminho canônico resolvido e marcando `resolved_from_symlink=true`). Alvo quebrado/inexistente é rejeitado (`400 path_not_found`).
   - Exige `is_dir()` (`400 not_a_directory`) e teste real de acessibilidade (`os.scandir()`/`os.access(R_OK | X_OK)` → `403 permission_denied` ou `400 inaccessible_root`).
   - **Somente após** todas as checagens acima, o caminho canônico é registrado atomicamente sob lock.
   - **Política para raízes aninhadas (ancestral/descendente):**
     - **Duplicata canônica exata:** idempotente (`200 OK` com o registro existente e `already_registered=true`).
     - **Descendente de raiz já registrada (ex.: `/fotos/2026` dentro de `/fotos`):** **aceita** e sinalizada com `redundant_under: <parent_root_id>` para transparência na UI (sem ambiguidade, pois ambas estão explícitas na lista).
     - **Ancestral de raiz já registrada (ex.: `/fotos` contendo `/fotos/2026`):** **aceita** sem remover automaticamente a raiz filha (preserva raízes CLI não removíveis e leases ativos de jobs em andamento).

2. **`validate_path(raw_path: str | Path, ...) -> Path` (operações normais):**
   - **Inalterado em sua garantia de segurança:** continua exigindo que o caminho resolvido esteja contido em alguma raiz **já registrada** em `self._roots`. Se `self._roots` estiver vazio, falha imediatamente fechado (`409 no_authorized_roots`).

### 3.2 `GUI4A-PATH-002` — Semântica Cross-Platform de Caminhos

Centralizar em uma única abstração (`normalize_platform_path(raw: str) -> Path` em `src/image_encoder/api/path_guard.py`), sem checks espalhados em handlers HTTP:

| Plataforma de execução (`sys.platform` / env) | Entrada válida | Entrada rejeitada | Regra de identidade / deduplicação |
| :--- | :--- | :--- | :--- |
| **Linux / macOS nativo** | `/home/user/fotos` | `C:\Fotos`, `\\srv\share`, `//srv/share`, relativos, `..`, NUL | Case-sensitive (`str(resolved)`) |
| **WSL2** (`WSL_DISTRO_NAME` ou `WSL_INTEROP`) | `/mnt/c/Fotos`, `/home/user/fotos` (retorno de `powershell.exe` é convertido via `wslpath -u` **antes** de chegar ao `PathGuard`) | `C:\Fotos` cru sem conversão, `\\srv\share`, relativos, `..`, NUL | Case-sensitive sobre o caminho POSIX convertido; nunca interpretar `C:\Fotos` silenciosamente como caminho POSIX relativo |
| **Windows nativo** (`os.name == "nt"`) | `C:\Fotos`, `D:\Acervo\2026` | `\\srv\share`, `//srv/share`, `\\?\UNC\...`, relativos, `..`, NUL, `CON`/`NUL`/`COM1..9`/`LPT1..9`, trailing dot/space | Case-insensitive (`os.path.normcase(str(resolved))`) |

- Separadores `\` são rejeitados ou tratados explicitamente conforme a plataforma — **nunca** substituídos às cegas para mascarar sintaxe estrangeira.
- Caminhos UNC/rede permanecem **rejeitados em todas as plataformas**.

### 3.3 `GUI4A-ROOT-001` — Inicialização com Zero Raízes (`allow_empty_roots`)

Inspeção real do repositório (`grep` confirmado):
- `src/image_encoder/api/path_guard.py:65`: hoje exige `if not allowed_roots: raise PathGuardError("no_allowed_roots", ...)`.
- `src/image_encoder/api/server.py:31`: hoje exige `if not allowed_roots: raise ValueError(...)`.
- `src/image_encoder/cli/main.py:298`: hoje exige `--root` com `required=True`.

**Decisão:**
- `PathGuard(..., allow_empty_roots: bool = False)`: mantém `allow_empty_roots=False` como default estrito para compatibilidade de testes/chamadores existentes; o servidor GUI (`ApiConfig`, `serve_loopback`) passa `allow_empty_roots=True`.
- `image-encoder serve`: `--root` passa a ser **opcional** (repetível quando informado). Se zero raízes forem informadas:
  - O servidor sobe normalmente (permitindo `GET /api/v1/system/doctor`, `GET /api/v1/inspection/profiles`, `GET /api/v1/catalog/status`, `GET /api/v1/roots` e `POST /api/v1/roots/pick`).
  - Todas as operações de filesystem (`scan`, `ingest`, `encode`, `archive`, `handoff`) falham **fechadas** (`409 no_authorized_roots`) até que ao menos uma raiz seja registrada.
- **`Makefile` (`make dev`):** `CATALOG` continua obrigatório; `ROOT` torna-se **opcional** (se informado, passado como `--root "$(ROOT)"`; se omitido, sobe com zero raízes iniciais para seleção via GUI). `make catalog scan`/`reconcile` da CLI permanecem inalterados (`--root` obrigatório).

### 3.4 `GUI4A-ROOT-002` — Concorrência, IDs Estáveis e Remoção com Leases

1. **Identidade estável:** cada raiz recebe `root_id = generate_uuidv7()` (já existente em `core/identity.py`), sem depender de hash truncado. A deduplicação usa `canonical_key` (`normcase(str(canonical_path))` no Windows, `str(canonical_path)` no POSIX).
2. **Thread-safety sem lock longo:** `PathGuard` protege apenas o dicionário `_roots_by_id` e os refcounts `_active_leases: dict[str, int]` com um `threading.RLock`. **Nenhuma** operação de filesystem ou subprocesso roda sob esse lock.
3. **Leases por operação (`acquire_root_leases` / `release_root_leases`):**
   - Ao submeter um job (`POST /api/v1/operations/{kind}` ou `handoff`), o backend valida cada caminho e **retorna e incrementa o lease** (`refcount += 1`) das raízes que o cobrem **antes** de soltar o lock.
   - O worker mantém o lease durante toda a execução e libera em `finally` (`refcount -= 1`), independentemente de sucesso, erro ou cancelamento.
   - O worker recebe um snapshot imutável dos caminhos validados (reduzindo TOCTOU); revalidação de existência/contenção ocorre na fronteira de operação antes de escrever.
4. **Remoção (`DELETE /api/v1/roots/{root_id}`):**
   - Raiz inexistente → `404 root_not_found`.
   - Raiz registrada via CLI (`source == "cli"`) → `409 root_not_removable`.
   - Raiz com `refcount > 0` (operação enfileirada ou em execução) → **`409 root_in_use`** (informa `active_operations_count`).
   - Raiz livre (`source != "cli"` e `refcount == 0`) → removida atomicamente do registro em memória (**nunca** apaga arquivos em disco).

---

## 4. `GUI4A-PICKER-001` — Ciclo de Vida Cross-Platform do Seletor Nativo

Adapter dedicado `src/image_encoder/adapters/directory_picker.py` (stdlib pura, `shell=False`, zero novas deps em `pyproject.toml`):

1. **Não bloquear o event loop ASGI:** `pick_directory()` executa o subprocesso via `asyncio.to_thread(...)` (ou `asyncio.create_subprocess_exec`), com **single-flight** (`threading.Lock` não-bloqueante → `409 picker_busy` se já houver diálogo aberto) e timeout de **`120s`**.
2. **Isolamento e limpeza por SO:**
   - **POSIX (Linux / WSL2):** `start_new_session=True`; encerramento via PGID estável (`proc.pid`) com `SIGTERM` → grace `2s` → `SIGKILL` (mesmo padrão validado em `GUI31-PROC-001`, independente de `proc.poll()`).
   - **Windows nativo (`os.name == "nt"`):** `creationflags=subprocess.CREATE_NEW_PROCESS_GROUP`; encerramento via `taskkill /PID <pid> /T /F` (termina árvore inteira do diálogo, sem depender de `os.killpg`), com fallback `proc.kill()` + `proc.wait(timeout=2.0)` e supressão segura de erros de processo já encerrado.
3. **Estratégia por ambiente:**
   - **Windows nativo:** `powershell.exe -NoProfile -NonInteractive -STA -Command ...` (`System.Windows.Forms.FolderBrowserDialog` imprimindo UTF-8 no stdout) → fallback `sys.executable -c ...` (`tkinter.filedialog.askdirectory`).
   - **WSL2 (`WSL_DISTRO_NAME` ou `WSL_INTEROP`):** `powershell.exe -NoProfile -NonInteractive -STA ...` com **`[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`**; a saída é validada como string não-vazia e convertida explicitamente via **`wslpath -u -- <win_path>`** (`shell=False`, timeout `5s`). Falha de conversão ou saída malformada retorna `400 invalid_picker_output` (**nunca** interpreta path Windows como POSIX). Fallback: `tkinter` em subprocesso isolado (WSLg `DISPLAY`/`WAYLAND_DISPLAY`).
   - **Linux nativo (`DISPLAY`/`WAYLAND_DISPLAY`):** `zenity` → `kdialog` → `tkinter` em subprocesso isolado.
   - **Headless / indisponível:** retorna `503 picker_unavailable` (a UI oferece input manual de caminho absoluto, submetido ao `POST /api/v1/roots` com `validate_root_candidate`).
4. **Cancelamento e shutdown:** no shutdown do servidor, `picker.shutdown()` encerra qualquer diálogo aberto antes de liberar a porta (zero processos órfãos).

---

## 5. Contratos de API Atualizados (`GUI-4`)

| Método / Rota | Auth | Request / Query | Response / Códigos de erro |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/roots` | Cookie `HttpOnly` | — | `200`: `{roots: [{root_id, path, label, source, accessible, removable, active_leases, resolved_from_symlink, redundant_under}]}` |
| `POST /api/v1/roots/pick` | Cookie + `X-Session-Token` + `Origin` | `{title?}` | `200`: `{status: "selected" \| "cancelled", picker_mode: "native", root?, already_registered?}` · `409 picker_busy` · `503 picker_unavailable` · `400 invalid_picker_output` / `invalid_root` · `403 permission_denied` |
| `POST /api/v1/roots` | Cookie + `X-Session-Token` + `Origin` | `{path: string}` | `201`: `{root, already_registered: false}` · `200`: `{root, already_registered: true}` · `400` (`empty_path`, `relative_root_rejected`, `path_traversal`, `unc_path_rejected`, `drive_path_rejected`, `reserved_name`, `path_not_found`, `not_a_directory`) · `403 permission_denied` |
| `DELETE /api/v1/roots/{root_id}` | Cookie + `X-Session-Token` + `Origin` | — | `200`: `{removed: true, root_id}` · `404 root_not_found` · `409 root_not_removable` · `409 root_in_use` |

---

## 6. Modelo de Ameaças Atualizado

| Ameaça | Mitigação |
| :--- | :--- |
| Escape por traversal/symlink/reserved names | `validate_root_candidate()` resolve alvo real (`strict=True`), rejeita `..`, NUL, UNC, nomes reservados; `validate_path()` confina operações normais às raízes registradas. |
| Interpretação silenciosa de path Windows em WSL2/POSIX | `normalize_platform_path()` rejeita drive Windows cru fora de `nt`; conversão WSL2 ocorre exclusivamente via `wslpath -u --`. |
| Race de remoção durante job ativo | Leases/refcounts atômicos sob `RLock`; `DELETE` retorna `409 root_in_use` enquanto `refcount > 0`. |
| Picker travado/órfão ou bloqueio do event loop | Subprocesso isolado em thread, single-flight, timeout `120s`, cleanup POSIX (`killpg`) e Windows (`taskkill /T /F`), shutdown hook. |
| Exposição de paths a outras origens | Cookie `HttpOnly; SameSite=Strict`, `X-Session-Token`, `Host`/`Origin` exatos, sem CORS wildcard. |

---

## 7. Matriz de Testes Obrigatória para `GUI-4`

- **`PathGuard` (`validate_root_candidate` & `validate_path`):** zero-root startup (`allow_empty_roots=True` falha fechado em `validate_path`), caminho relativo rejeitado, traversal, symlink válido (aceito como alvo canônico) vs symlink quebrado, arquivo vs diretório, permissão negada, UNC rejeitado, nomes reservados Windows, duplicata canônica idempotente, raiz aninhada (descendente/ancestral), Windows case-insensitive vs POSIX case-sensitive.
- **Leases & remoção:** `DELETE` em raiz CLI (`409 root_not_removable`), `DELETE` com job ativo (`409 root_in_use`), `DELETE` após conclusão (`200`), liberação garantida em exceção/cancelamento.
- **Picker nativo:** mocked/fake subprocesso cobrindo seleção, cancelamento, `409 picker_busy`, `503 picker_unavailable`, saída malformada, timeout, conversão UTF-8 `wslpath -u`, cleanup POSIX e branch Windows (`taskkill /T /F`).
- **API & Segurança:** `401` sem cookie, `403` sem `X-Session-Token`/`Origin`/`Host` inválido.
- **Frontend (Vitest):** bootstrap + `Acervo` (zero raízes, seleção, cancelamento, `picker_unavailable` + fallback manual, remoção bloqueada `409`, paginação keyset, `list_derivations`) + `Sistema` (`doctor`, `profiles`, invariantes `structural_only` / `hdr_strict non_operational`).

---

## 8. Análise de Compatibilidade e Sequência de Implementação (`GUI-4`)

- **Compatibilidade CLI:** `catalog scan` e `catalog reconcile` permanecem com `--root` obrigatório. `image-encoder serve` torna `--root` opcional (`allow_empty_roots=True`).
- **Compatibilidade `make dev`:** `CATALOG` continua obrigatório; `ROOT` torna-se opcional.
- **Arquivos esperados em `GUI-4`:**
  1. `src/image_encoder/api/path_guard.py` (`normalize_platform_path`, `validate_root_candidate`, `allow_empty_roots`, `RootEntry`, `UUIDv7`, `add_root`/`remove_root`/`list_roots`, leases).
  2. `src/image_encoder/adapters/directory_picker.py` (novo adapter cross-platform single-flight, stdlib pura).
  3. `src/image_encoder/api/app.py`, `src/image_encoder/api/server.py`, `src/image_encoder/cli/main.py`, `Makefile` (`--root` opcional em `serve`/`make dev`, rotas `/api/v1/roots*`, shutdown do picker, acquire/release de leases em operações).
  4. `frontend/src/api/{contracts,client}.ts`, `frontend/src/components/workspaces/` (views reais de `Acervo` e `Sistema`).
  5. Testes em `tests/test_path_guard_roots.py`, `tests/test_directory_picker.py`, `frontend/src/`.

## 9. Riscos Residuais

- Raízes adicionadas via GUI são em memória durante a vida do processo servidor no MVP (persistência em SQLite fica para fase posterior).
- No WSL2, drives virtuais Windows (ex.: `G:\`) dependem da montagem `/mnt/<drive>` ativa no momento da conversão por `wslpath -u`.
- `taskkill` no Windows nativo depende do utilitário padrão do SO presente no PATH do sistema.
