# GUI-4A — Workspace `Acervo`: Design Técnico e Plano de Implementação

- **Missão:** `GUI-4A — ACERVO: TECHNICAL DESIGN AND IMPLEMENTATION PLAN`
- **Referência bilateral:** `BILAT-20261224-040`
- **Branch / Base:** `feat/gui-mvp` @ `196ef36a80447ae99010174ac81113f830285ab6` (após fechamento de `GUI-3.1`)
- **Escopo:** **somente design e planejamento** — zero implementação de código `GUI-4`.
- **Status:** `GUI_4A_DESIGN_READY`

---

## 1. Decisões de Produto Vinculantes

1. **Catálogo SQLite fixo (single-catalog):**
   - Em desenvolvimento e no MVP Standalone existe **um único catálogo SQLite autoritativo** definido na inicialização (`--catalog` / `CATALOG`).
   - **Não** há troca de catálogo nem seletor multi-catálogo na GUI. A UI exibe o caminho e o status do catálogo exclusivamente em modo somente leitura.
2. **Raízes de imagens (`image roots`) selecionáveis pela GUI:**
   - O usuário pode selecionar pastas diretamente no workspace **Acervo** via **seletor nativo do sistema operacional** disparado pelo backend local.
   - O backend valida, normaliza e registra cada raiz autorizada (múltiplas raízes suportadas).
   - A GUI permite listar, inspecionar acessibilidade e remover raízes adicionadas via GUI (sem nunca apagar arquivos em disco).
   - **Proibido:** depender de `input[type=file]`/`webkitdirectory`, assumir handles da File System Access API no backend ou expor navegador irrestrito do filesystem (`/api/v1/fs/tree`).

---

## 2. Análise de Viabilidade do Seletor Nativo (Windows / Linux / WSL2)

### 2.1 Sonda empírica realizada no ambiente atual (Debian WSL2 + WSLg)

| Ferramenta / Variável | Resultado observado |
| :--- | :--- |
| `zenity`, `kdialog`, `qarma`, `yad` | `MISSING` |
| `powershell.exe` | **Disponível** (`/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe`) |
| `wslpath` | **Disponível** (`/usr/bin/wslpath`) |
| `tkinter` (`.venv`) | **Disponível** (`OK`) |
| `DISPLAY` / `WAYLAND_DISPLAY` | `':0'` / `'wayland-0'` |
| `WSL_DISTRO_NAME` / `WSL_INTEROP` | `'Debian'` / `'/run/WSL/1214_interop'` |

### 2.2 Comparação de abordagens

| Mecanismo | Vantagens | Desvantagens / Riscos | Deps extras |
| :--- | :--- | :--- | :---: |
| **`powershell.exe` `FolderBrowserDialog` (+ `wslpath -u` no WSL2)** | Diálogo nativo do Windows Explorer; enxerga `C:\`, `D:\`, `G:\` (Google Drive) e `\\wsl.localhost\...` | Requer timeout e conversão segura de path via `wslpath -u` (`shell=False`) | Nenhuma |
| **`zenity` / `kdialog` (Linux nativo)** | Nativo GTK/KDE, UX familiar | Ausente no Debian WSL2 atual | Binário do SO |
| **`tkinter.filedialog.askdirectory` (stdlib em subprocesso)** | Zero deps externas, funciona em WSLg (`DISPLAY=:0`), Linux e Windows | Estética Tk simples; requer subprocesso isolado para não bloquear event loop nem travar main thread | Nenhuma |
| **`<input webkitdirectory>` / File System Access API** | Roda no browser | **Inviável:** não entrega caminho absoluto confiável para o backend Python | Rejeitada |

### 2.3 Arquitetura recomendada

Criar `src/image_encoder/adapters/directory_picker.py` (stdlib pura, `shell=False`, zero novas dependências em `pyproject.toml`) com execução **single-flight em subprocesso isolado** (`start_new_session=True` no POSIX, timeout `120s`, limpeza de grupo de processo idêntica ao `GUI31-PROC-001`):

1. **Windows (`sys.platform == "win32"`):** `powershell.exe` STA (`FolderBrowserDialog`) → fallback `tkinter`.
2. **WSL2 (`WSL_DISTRO_NAME` ou `WSL_INTEROP`):** `powershell.exe` STA (`FolderBrowserDialog`) + `wslpath -u` → fallback `tkinter` (WSLg).
3. **Linux nativo (`DISPLAY`/`WAYLAND_DISPLAY`):** `zenity` → `kdialog` → `tkinter`.
4. **Ambiente headless / indisponível:** retorna `503 picker_unavailable` com instruções claras. Na GUI, o usuário pode colar/informar um caminho absoluto explicitamente (submetido ao `POST /api/v1/roots` com validação integral no backend — nunca confiando em validação do frontend).

---

## 3. Contratos de API e Interação (`GUI-4`)

| Método / Rota | Auth | Request / Query | Response / Erros |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/roots` | Cookie `HttpOnly` | — | `200`: lista `{root_id, path, label, source: "cli" \| "picker" \| "manual", accessible, removable}` |
| `POST /api/v1/roots/pick` | Cookie + `X-Session-Token` + `Origin` | `{}` (opcional `{title?}`) | `200`: `{status: "selected" \| "cancelled", picker_mode: "native", root?}` · `409 picker_busy` · `503 picker_unavailable` · `400 invalid_root` |
| `POST /api/v1/roots` | Cookie + `X-Session-Token` + `Origin` | `{path: string}` | `201`: `{root}` · `200`: se já registrada (idempotente/duplicata) · `400 invalid_root` / `path_not_found` / `not_a_directory` / `permission_denied` |
| `DELETE /api/v1/roots/{root_id}` | Cookie + `X-Session-Token` + `Origin` | — | `200`: `{removed: true, root_id}` · `404 root_not_found` · `409 root_not_removable` (raízes CLI de startup) |
| `GET /api/v1/catalog/status` | Cookie `HttpOnly` | — | Já existe (`catalog_path` fixo read-only + contagens) |
| `GET /api/v1/catalog/assets` | Cookie `HttpOnly` | `query`, `kind`, `gate_status`, `encode_status`, `limit`, `cursor` | Já existe (`PageEnvelope`, `per_page_read_snapshot`) |
| `GET /api/v1/catalog/derivations` | Cookie `HttpOnly` | `asset_id`, `limit`, `cursor` | Já existe (`PageEnvelope`) |
| `GET /api/v1/system/doctor` | Cookie `HttpOnly` | — | Já existe |
| `GET /api/v1/inspection/profiles` | Cookie `HttpOnly` | — | Já existe |

> **Observação de persistência:** raízes adicionadas pela GUI vivem em memória no `PathGuard` / `RootRegistry` da instância da sessão/servidor no MVP (sem alterar o schema SQLite nesta fase). Raízes iniciais passadas via `--root` são marcadas `source: "cli", removable: false`.

---

## 4. Modelo de Ameaças e Integração com `PathGuard`

| Ameaça | Mitigação obrigatória |
| :--- | :--- |
| Traversal (`..`, `\`, NUL) ou nomes reservados Windows | Validação estrita no backend antes de registrar qualquer raiz (reuso das regras de `PathGuard`). |
| Escape por symlink | Resolver `realpath` canônico antes de registrar; verificar duplicidade pelo caminho canônico. |
| Duplicata ou raiz aninhada redundante | Deduplicar pelo caminho canônico (`root_id` determinístico por hash SHA-256 truncado do path canônico); sinalizar se já estiver registrada. |
| Vazamento de paths locais para origens não confiáveis | Todas as rotas de raízes protegidas por `Host` exato, `Origin` estrito, cookie `HttpOnly; SameSite=Strict` e `X-Session-Token` em mutações. |
| Picker travado ou órfão após encerramento | Execução single-flight (`asyncio.Lock`/`threading.Lock`), `start_new_session=True`, timeout `120s`, encerramento de grupo de processo no shutdown do servidor. |
| Remoção acidental de arquivos | `DELETE /api/v1/roots/{root_id}` remove **somente** o registro em memória; nunca toca o filesystem. |
| Confiança indevida na UI | Nenhuma validação client-side substitui a validação do backend. |

---

## 5. Mapeamento no `AppShell` Existente (5 slots)

1. **`GlobalHeader`:** título `Acervo`, badge `structural_only`, chip read-only do catálogo fixo (`catalog.sqlite`).
2. **`ActivityRail`:** mantém os 4 workspaces (`Acervo`, `Operações`, `Inspeção`, `Sistema`).
3. **`WorkspaceViewport`:**
   - **Acervo:** faixa **Raízes Autorizadas** (botão `+ Selecionar Pasta` → `POST /api/v1/roots/pick`, chips/lista com status `accessible` e botão remover, fallback de input explícito se `picker_unavailable`) + cards de resumo (`catalog_status`) + tabela paginada de ativos (`list_assets`, cursor keyset `Anterior`/`Próxima`, filtros).
   - **Sistema:** saída real de `doctor`, disponibilidade de ferramentas (`ffmpeg`, `ffprobe`, `exiftool`, `avifenc`), perfis e fingerprints (`list_profiles`), invariantes (`parameters_calibrated: false`, `hdr_strict: non_operational`).
4. **`ContextualPanel`:** detalhes do ativo selecionado + lista lazy de derivações (`list_derivations`) + card read-only do catálogo fixo.
5. **`StatusFooter`:** invariantes contínuos (`structural_only`, `calibrated: false`, `hdr_strict: non_operational`, tema, modo loopback).

---

## 6. Decomposição de Implementação (`GUI-4`)

1. **Backend adapter:** `src/image_encoder/adapters/directory_picker.py` (`DirectoryPicker` protocol + seleção por plataforma + single-flight + cleanup de grupo de processo).
2. **Backend API:** estender `PathGuard` com métodos thread-safe `add_root`, `remove_root`, `list_roots` (preservando raízes CLI como não removíveis) + adicionar rotas `/api/v1/roots*` em `src/image_encoder/api/app.py`.
3. **Frontend API client:** estender `frontend/src/api/client.ts` e `contracts.ts` com chamadas tipadas para `bootstrapSession` (lazy on demand), `doctor`, `profiles`, `catalog/status`, `catalog/assets`, `catalog/derivations` e `roots`.
4. **Frontend workspaces:** substituir conteúdo estático de `Acervo` e `Sistema` por views reais com estados `loading`, `empty`, `error`, `picker_busy`, `picker_unavailable` e badges honestos.

---

## 7. Plano de Testes Obrigatório para `GUI-4`

- **PathGuard / raízes:** traversal, symlink escape, nomes reservados Windows, caminho inexistente, arquivo em vez de diretório, erro de permissão, duplicata canônica, tentativa de remover raiz CLI (`409`).
- **Picker nativo:** seleção bem-sucedida, cancelamento pelo usuário (`status="cancelled"`), single-flight (`409 picker_busy`), indisponibilidade (`503 picker_unavailable`), timeout e limpeza de subprocesso/grupo.
- **Segurança:** acesso sem cookie (`401`), mutação sem `X-Session-Token` (`403`), `Origin`/`Host` inválido (`403`).
- **Frontend (Vitest):** bootstrap + renderização de `Acervo` e `Sistema`, listagem/paginação keyset, seleção/cancelamento/erro de picker, fallback quando `picker_unavailable`, remoção de raiz e preservação visual dos invariantes (`structural_only`, `hdr_strict non_operational`).

---

## 8. Limitações Conhecidas e Decisões Futuras

- Persistência de raízes adicionadas pela GUI entre reinícios do servidor fica adiada para ciclo posterior (após estabilização de `GUI-4`..`GUI-6`).
- Suporte a múltiplos catálogos SQLite está explicitamente fora de escopo.
- No WSL2, caminhos de rede Windows ou unidades virtuais (ex.: `G:\`) dependem da resolução do `wslpath -u` e das montagens `/mnt/<drive>` ativas.
