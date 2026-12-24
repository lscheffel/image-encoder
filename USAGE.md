# USAGE — Guia Operacional da CLI (`image-encoder`)

Todas as operações abaixo refletem exatamente o parser definido em [`src/image_encoder/cli/main.py`](./src/image_encoder/cli/main.py).

- **Formato de saída:** `--format json` (padrão, estável para automação) ou `--format text` (legível para humanos).
- **Simulação segura:** `--dry-run` está disponível nos comandos que alteram estado (sem escrita em disco).
- **Isolamento de streams:** resultados vão para `stdout`; progresso e erros vão para `stderr`.

---

## 1. Instalação, Dependências e Diagnóstico

### 1.1 Matriz Real de Dependências

| Componente | Tipo | Usado efetivamente em `src/` | Impacto se ausente |
| :--- | :--- | :--- | :--- |
| **Python `>=3.12,<3.15`** | Obrigatório | Todo o projeto | Não executa |
| **`sqlite3`** | Runtime stdlib | `persistence/` | Não executa |
| **`ffmpeg`** | Externa ativa | `adapters/ffmpeg_encoder.py`, `adapters/ffmpeg_perceptual.py`, `providers/decoder.py` | Sem encode AVIF, decode check e métricas perceptuais |
| **`ffprobe`** | Externa ativa | `providers/ffprobe.py`, `adapters/ffmpeg_perceptual.py` | Sem inspeção de stream/cor e sem métricas perceptuais |
| **`exiftool`** | Externa ativa | `providers/exiftool.py`, `adapters/exiftool_applier.py`, `adapters/ffmpeg_perceptual.py` | Sem cópia/inspeção de metadados e validação ICC fail-closed |
| **`avifenc`** | Externa reservada | *Apenas verificada no `doctor`* | Nenhum impacto atual no `src/` |
| **`jpegtran`** | Externa reservada | *Apenas verificada no `doctor`* | Nenhum impacto atual no `src/` (usada pelo irmão `image-rotation`) |
| **`pillow` (`PIL`)** | Python opcional (`perceptual`) | `core/dedup.py` (detecção pHash) | `dedup perceptual` fica indisponível |
| **`imagehash`** | Python opcional (`perceptual`) | `core/dedup.py` (detecção pHash) | `dedup perceptual` fica indisponível |
| **`pytest` / `ruff` / `mypy`** | Dev (`dev`) | Testes, lint e typecheck | Apenas desenvolvimento |

### 1.2 Provisionamento Assistido (`scripts/bootstrap.py`)

O script `scripts/bootstrap.py` (zero dependências) é **somente leitura por padrão** e nunca instala pacotes privilegiados sem opt-in explícito:

```bash
# Diagnostica SO, uv, ferramentas externas e módulos Python (sem alterar o sistema)
python3 scripts/bootstrap.py --profile full

# Saída JSON para automação
python3 scripts/bootstrap.py --format json --include-reserved

# Instalar ambiente Python completo (perceptual + dev, com --locked) e rodar doctor ao final
python3 scripts/bootstrap.py --profile full --install-python
```

### 1.3 Ferramentas Externas por Sistema Operacional

- **Debian / Ubuntu e derivados (`apt-get`):**
  ```bash
  sudo apt-get update && sudo apt-get install -y ffmpeg libimage-exiftool-perl
  # Opcionais / reservadas (para parity 5/5 no doctor e uso futuro/image-rotation):
  sudo apt-get install -y libavif-bin libjpeg-turbo-progs
  ```
- **Windows (`winget`):**
  ```powershell
  winget install --id Gyan.FFmpeg -e --accept-source-agreements
  winget install --id OliverBetz.ExifTool -e --accept-source-agreements
  ```
  *(No Windows, `avifenc` e `jpegtran` são reservadas/opcionais e não têm ID WinGet garantido universalmente; instale manualmente se precisar para benchmarks ou `image-rotation`.)*

### 1.4 Diagnóstico do Ambiente (`doctor`)

Verifica Python, SQLite, classificação das ferramentas externas (`external_active` vs `external_reserved`), módulos Python (`pillow`, `imagehash`), disponibilidade por funcionalidade (`feature_availability`) e catálogo opcional. **Ausência de dependência opcional gera aviso, não falha (`exit 0`).**

> Executáveis externos são verificados por presença no `PATH` (`shutil.which`) e módulos Python via `importlib.util.find_spec`; isso **não** equivale a validação funcional completa.

```bash
image-encoder doctor --format text
image-encoder doctor --catalog ./catalog.db --format json
```

---

## 2. Catálogo e Reconciliação (`catalog`)

```bash
# Inventário somente leitura de uma pasta/volume
image-encoder catalog scan --catalog ./catalog.db --root /caminho/acervo --volume-id VOL_E

# Resumo atual do catálogo
image-encoder catalog status --catalog ./catalog.db --format text

# Reconciliar movimentações/renomeações manuais
image-encoder catalog reconcile --catalog ./catalog.db --root /caminho/acervo --volume-id VOL_E --dry-run
```

*(Adicione `--incomplete` em `catalog reconcile` quando a varredura for parcial.)*

---

## 3. Ingestão Defensiva (`ingest`)

Copia com verificação `size/mtime`, `fsync` e `SHA-256` em fluxo `IN → WORK → OUT`:

```bash
image-encoder ingest run \
  --catalog ./catalog.db \
  --in /caminho/in \
  --work /caminho/work \
  --out /caminho/out \
  --dry-run

# Retomada idempotente após interrupção
image-encoder ingest resume \
  --catalog ./catalog.db \
  --in /caminho/in \
  --work /caminho/work \
  --out /caminho/out
```

---

## 4. Deduplicação Não-Destrutiva (`dedup`)

```bash
# Nível 1: duplicatas exatas (SHA-256)
image-encoder dedup exact --catalog ./catalog.db

# Nível 2: irmãos cross-format (ex.: PNG + JPG/HEIC próximos no tempo)
image-encoder dedup cross-format --catalog ./catalog.db --max-time-delta 2.0

# Nível 3: similaridade perceptual por pares (exige algoritmo e limiar explícitos)
image-encoder dedup perceptual \
  --catalog ./catalog.db \
  --algorithm phash \
  --algorithm-version 1.0 \
  --max-hamming 6 \
  --dry-run
```

---

## 5. *Cold Archive* em Shards ZIP (`archive`)

Empacota blobs em modo `STORE` (ZIP64) com tamanho-alvo padrão de `300 MiB` (`314572800` bytes) para upload em nuvem fria (ex.: TeraBox):

```bash
# Planejar shards sem gravar arquivos
image-encoder archive plan --catalog ./catalog.db --target-bytes 314572800

# Criar, verificar e registrar shards
image-encoder archive create \
  --catalog ./catalog.db \
  --archive-dir /caminho/shards \
  --target-bytes 314572800 \
  --destination terabox

# Verificar um shard de forma independente (não exige SQLite)
image-encoder archive verify --shard /caminho/shards/originals-part-001.zip

# Reconciliar shards já promovidos com o Ledger
image-encoder archive reconcile \
  --catalog ./catalog.db \
  --archive-dir /caminho/shards \
  --destination terabox
```

---

## 6. Ledger e Manifestos Selados (`ledger`)

```bash
# Verifica integrity_check e foreign_key_check do SQLite
image-encoder ledger verify --catalog ./catalog.db

# Exporta vault-manifest.jsonl e archive-manifest.jsonl selados
image-encoder ledger export --catalog ./catalog.db --out-dir ./manifests

# Reconstrói catalog.db a partir dos manifestos selados
image-encoder ledger rebuild \
  --vault-manifest ./manifests/vault-manifest.jsonl \
  --archive-manifest ./manifests/archive-manifest.jsonl \
  --catalog ./catalog-rebuilt.db
```

---

## 7. Quality Gate Operacional (`gate`)

```bash
# Listar perfis imutáveis embutidos
image-encoder gate profiles --format text

# Avaliar uma transformação com inspeção real (fail-closed sem adaptador)
image-encoder gate evaluate \
  --catalog ./catalog.db \
  --journal-dir ./journal \
  --asset-id <UUIDv7> \
  --original-sha256 <SHA256> \
  --candidate-sha256 <SHA256> \
  --profile sdr_default \
  --profile-version 1.0 \
  --original-path /caminho/orig.png \
  --candidate-path /caminho/cand.avif \
  --inspect \
  --stay-open

# Histórico imutável de avaliações
image-encoder gate history --catalog ./catalog.db --asset-id <UUIDv7>
```

> **Nota (Fase 5B Rev. 4):** quando métricas perceptuais (`FFmpeg` `SSIM`/`PSNR`/`XPSNR`) são ativadas, a validação exige compatibilidade completa de domínio de cor e **presença do `exiftool`** para verificação ICC. Se ausente ou incompatível, retorna `{}` com avisos persistidos em `GateEvaluationRecord.warnings`, **sem** falhar os *Hard Gates* estruturais.

---

## 8. Handoff Bilateral com `image-rotation` (`handoff`)

```bash
# Criar solicitação exclusiva com handoff.json 1.0
image-encoder handoff create \
  --handoff-root ./handoff \
  --asset-id <UUIDv7> \
  --source-path /caminho/foto.jpg \
  --source-sha256 <SHA256> \
  --op rotate_check

# Marcar como despachada / inspecionar / cancelar
image-encoder handoff dispatch --handoff-root ./handoff --request-id <REQ_ID>
image-encoder handoff status --handoff-root ./handoff --request-id <REQ_ID>
image-encoder handoff cancel --handoff-root ./handoff --request-id <REQ_ID> --reason "cancelled_by_user"

# Reconciliar retorno editado, registrar derivação e submeter ao Quality Gate
image-encoder handoff reconcile \
  --catalog ./catalog.db \
  --journal-dir ./journal \
  --handoff-root ./handoff \
  --request-id <REQ_ID> \
  --result-path /caminho/foto-rotated.jpg \
  --profile sdr_default
```

---

## 9. Conversão Declarativa em Lote (`encode`)

```bash
# 1. Planejar (imutável, com plan_fingerprint_sha256)
# Use --allow-uncalibrated-perceptual apenas se aceitar promoção lossy provisória
image-encoder encode plan \
  --source-root /caminho/in \
  --dest-root /caminho/out \
  --plan-path ./encode-plan.json \
  --profile sdr_default \
  --allow-uncalibrated-perceptual \
  --perceptual-metrics

# 2. Executar o plano validado
image-encoder encode run \
  --plan-path ./encode-plan.json \
  --source-root /caminho/in \
  --work-root /caminho/work \
  --dest-root /caminho/out \
  --catalog ./catalog.db \
  --journal-dir ./journal \
  --timeout 120

# 3. Retomar de forma idempotente após interrupção
image-encoder encode resume \
  --plan-path ./encode-plan.json \
  --source-root /caminho/in \
  --work-root /caminho/work \
  --dest-root /caminho/out \
  --catalog ./catalog.db \
  --journal-dir ./journal
```

> **Escopo de garantia:** `assurance_scope` é sempre `"structural_only"`. Perfis oficiais (`sdr_default`, `screenshot_ui`) continuam não calibrados (`parameters_calibrated=False`, `min_savings_pct=None`).

---

## 10. Scripts de Benchmark e Calibração Exploratória

```bash
# Benchmark de casos-oráculo (ADR-001 FROZEN; pronto para reativação)
python3 scripts/benchmark_oracle.py --source /caminho/amostra --out-dir /caminho/bench_out --copy-stage

# Sweep exploratório SDR (não altera perfis oficiais nem Ledger)
uv run --locked --extra dev python scripts/calibrate_sdr.py --out-dir docs/reports/calibration
```

---

## 11. Troubleshooting Rápido

- **`perceptual_icc:unavailable_exiftool`:** `exiftool` não encontrado no `PATH`; instale-o para habilitar métricas perceptuais com verificação ICC fail-closed.
- **`missing_color_space_one_side`:** uma das imagens YUV não possui tag `color_space` (ver `TD-004` em `docs/governance/tech-debt-registry.json`).
- **`review_required` em `encode run`:** comportamento esperado quando `--allow-uncalibrated-perceptual` não foi declarado ou quando uma propriedade obrigatória do Gate ficou `unknown`.

---

## Desenvolvimento Unificado (GUI + API Loopback — `GUI-3.1`)

### Pré-requisitos
- Python `>=3.12,<3.15` com `.venv` e extra opcional `[web]` (`uv pip install -e ".[web,dev]"`).
- Node.js / npm e dependências do frontend instaladas (`cd frontend && npm install`).
- GNU Make (`make help`).

### Comandos

| Comando | Função |
| :--- | :--- |
| `make help` | Lista alvos, variáveis e pré-requisitos |
| `make dev` | Inicia backend (`127.0.0.1:8765`) e frontend Vite (`127.0.0.1:5173`) juntos usando o catálogo dev fixo |
| `make dev-backend` | Inicia somente o backend loopback com `--dev-origin` opt-in usando o mesmo catálogo dev fixo |
| `make dev-frontend` | Inicia somente o Vite dev server com proxy `/api` → backend |

### Variáveis configuráveis
- `CATALOG` (opcional para `dev` e `dev-backend`) — override do catálogo SQLite dev fixo resolvido automaticamente por `scripts/dev_config.py`:
  - **Linux/POSIX:** `$XDG_DATA_HOME/image-encoder/dev/catalog.sqlite` (fallback: `~/.local/share/image-encoder/dev/catalog.sqlite`)
  - **macOS:** `~/Library/Application Support/image-encoder/dev/catalog.sqlite`
  - **Windows:** `%LOCALAPPDATA%\image-encoder\dev\catalog.sqlite`
  - Nunca utiliza o diretório de corpus (`$HOME/corpora/image-encoder-corpus`) e nunca cria um banco novo por execução. A CLI `image-encoder serve --catalog <path>` continua exigindo `--catalog` explicitamente.
- `ROOT` (opcional para `dev` e `dev-backend`) — diretório inicial permitido para `PathGuard`; raízes também podem ser adicionadas pela GUI em `Acervo`.
- `BACKEND_PORT` (padrão `8765`) e `FRONTEND_PORT` (padrão `5173`).

### Topologia de segurança em desenvolvimento vs produção
- **Desenvolvimento (`make dev`):** navegador acessa `http://127.0.0.1:5173`; requisições `/api` passam pelo proxy Vite (`changeOrigin: true`, validação de `Host`/`Origin` na borda do proxy, remoção de `X-Forwarded-*`/`Forwarded`). O backend aceita a origem do Vite **apenas** via flag opt-in `--dev-origin` (restrita a `http://127.0.0.1:<port>` ou `http://localhost:<port>`, sem CORS wildcard).
- **Produção standalone (`image-encoder serve --static-dir frontend/dist`):** compile o frontend (`cd frontend && npm run build`) e passe `--static-dir frontend/dist` ao `image-encoder serve --catalog <path> [--root <path>] --port 0`. O próprio servidor loopback serve HTML/JS/CSS e **apenas** a allowlist explícita de rotas internas SPA (`/`, `/acervo`, `/operacoes`, `/inspecao`, `/sistema`) sob a **mesma origem**, sem `--dev-origin`, sem CDN e sem mascarar rotas `/api/*`, `/assets/*` ou rotas desconhecidas (que retornam JSON `404`). No frontend, a URL é sincronizada via History API e `popstate` (reload direto e Voltar/Avançar restauram o workspace; rotas desconhecidas exibem painel `404`). Se `--static-dir` estiver ausente ou sem `index.html`, o comando falha fechado com erro operacional explícito.
- **Encerramento:** `Ctrl+C` (`SIGINT`/`SIGTERM`) encerra ambos os processos e seus grupos sem deixar órfãos; falha inesperada em um processo encerra imediatamente o outro. No servidor standalone, `shutdown` aguarda operações com `promotion_active`.

### Solução de problemas
- **`CATALOG`/`ROOT` ausente:** informe ambos explicitamente na linha de comando.
- **`frontend/node_modules` ausente:** execute `cd frontend && npm install`.
- **Extra `[web]` ausente:** execute `uv pip install -e ".[web]"`.
- **Porta em uso:** defina `BACKEND_PORT` e/ou `FRONTEND_PORT` alternativos.
