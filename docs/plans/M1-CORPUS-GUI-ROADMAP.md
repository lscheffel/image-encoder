---
bilateral:
  schema: "1.1"
  protocol_version: "2.3.0"
  mode: "AUTO"
  role: "CONSOLIDATOR"
artifact: M1-CORPUS-GUI-ROADMAP
status: "PROPOSAL_FOR_ADJUDICATION"
implementation_authorized: false
repositories:
  image_encoder:
    branch: "docs/m1-corpus-gui-roadmap"
    base_main: "ad8a605"
  image_rotation:
    branch: "dev-v0.9"
    head: "16368b5"
    working_tree: "dirty (uncommitted bilateral WIP)"
  synpraxis:
    branch: "main"
    head: "b96ffa3a"
---

# Especificação Consolidada — M1, Corpora de Validação, GUI Web e Integração Bilateral

> **Status:** Especificação arquitetural e plano de trabalho prontos para adjudicação bilateral (Gemini / ChatGPT / Luciano).  
> **Autorização:** Implementação operacional da GUI, API HTTP, calibração oficial, alteração de ADR ou mudança no contrato bilateral **NÃO estão autorizadas**.  
> **Invariantes preservados:** `parameters_calibrated=False`, `min_savings_pct=None`, `assurance_scope="structural_only"`, `hdr_strict.operational=False`.

---

## 1. Estado Atual e Separação Epistêmica

### 1.1 Fatos verificados nos repositórios

- **`image-encoder`:** base `main` em `ad8a605` (árvore limpa, sincronizada com `origin/main`). `ADR-001` = `FROZEN_OK`; `ADR-002`..`ADR-010` = `ARCHIVED_OK`; `TD-001` = `OPEN`; `TD-002` = `OPEN`; `TD-004` = `RESOLVED`; `TD-006` = `DEFERRED`; `ADR-009/DEC-011` = `PENDING`/`OPEN`. `pyproject.toml` mantém `dependencies = []` (extras: `perceptual`, `dev`).
- **`image-rotation`:** branch `dev-v0.9` em `16368b5`, com **alterações locais não commitadas** (WIP bilateral: `frontend/src/components/ImageEncoderPanel.tsx`, `src/image_rotation/api/routes/image_encoder.py`, `src/image_rotation/platform/image_encoder_adapter.py`, modificações em `App.tsx`, `client.ts`, `InspectorContent.tsx`, `api/app.py`, `core/coordinator.py` e testes correspondentes). Nenhuma alteração foi feita em `image-rotation`.
- **`synpraxis`:** `main` em `b96ffa3a` (árvore limpa, sincronizada com `origin/main`).

### 1.2 Invariantes e bloqueios vigentes

| Item | Estado | Regra |
| :--- | :--- | :--- |
| `parameters_calibrated` | `False` | Não promover sem corpus real SDR e ADR aprovada |
| `min_savings_pct` | `None` | Não definir limiar por inferência |
| `assurance_scope` | `"structural_only"` | Não ampliar sem evidência e aprovação |
| `hdr_strict.operational` | `False` | Fail-closed em `plan_encode` e `execute_encode` |
| `M1-A` (SDR, `TD-001`, `TD-009`) | **Bloqueada** | Falta corpus real SDR (50–75 imagens) |
| `M1-B` (HDR, `TD-002`, `DEC-011`) | **Bloqueada** | Falta corpus real HEIC 10-bit HDR / Display P3 |
| `TD-004` (tags de cor no encoder) | **`RESOLVED`** | Corrigido em `ADR-010` Rev. 5 (`build_color_args`) |
| `TD-006` (Fase 4D) | **`DEFERRED`** | Reavaliado abaixo devido à topologia Web |

---

## 2. Corpora de Validação e Fontes Públicas

### 2.1 Matriz de cobertura e quantidades alvo

| Corpus | Objetivo | Meta inicial | Bloqueio / Critério |
| :--- | :--- | :---: | :--- |
| **1. Calibration Corpus — SDR** | Calibração empírica de `sdr_default` (`yuv420p`, `crf=25`, `cpu_used=6`) e `screenshot_ui` (`yuv444p`, `crf=20`, `cpu_used=6`) via `scripts/calibrate_sdr.py` | 50–75 imagens reais | Sem substituto sintético; `git_dirty=False` (`TD-009`) |
| **2. HDR Corpus** | Validação ponta a ponta (`ffprobe`, `exiftool`, encoder, provedor perceptual e `image-rotation` para `DEC-011`) | 10–20 arquivos reais | Distinguir bit depth, primárias, transferência (`smpte2084`/PQ, `arib-std-b67`/HLG), matriz, range, GainMap e GPS. Display P3 10-bit isolado ≠ HDR |
| **3. Format & Metadata Conformance** | Robustez de formatos (JPEG, PNG, TIFF, WebP, GIF, BMP, AVIF, HEIC/HEIF, RAW/DNG conforme suporte real) e metadados (8 orientações EXIF, GPS, XMP, IPTC/IIM, ICC) | ~100–200 fixtures selecionadas | Não presumir suporte a todos os RAW; registrar matriz real |
| **4. Functional & Robustness** | Ingest, catalog, reconcile, dedup L1–L3, Gate, Derivation, Ledger, Archive, Handoff, cancelamento e recuperação | ~30–50 casos controlados | Inclui duplicatas exatas/metadados/quase-duplicatas, Unicode, truncados/corrompidos, sidecars XMP |
| **5. Bilateral Integration** | Fluxo real `image-encoder ↔ image-rotation` (Modelo B CLI JSON out-of-process) | ~15–20 casos | Valida `doctor --format json`, `request_id`, `source_blob_sha256`, stdout JSON / stderr progresso, cancelamento e bloqueio de `stale` |

### 2.2 Matriz real de suporte do `image-encoder` (fato verificado)

- **Elegíveis para encode AVIF (`ELIGIBLE_ENCODE_EXTS`, `application/encode.py`):** `.jpg`, `.jpeg`, `.png`, `.tif`, `.tiff`, `.bmp`.
- **Protegidos / cópia sem re-encode (`PROTECTED_COPY_EXTS`, `application/encode.py`):** `.avif`, `.webp`, `.heic`, `.heif`, `.gif`, `.apng`.
- **Inspeção (`FFprobeInspector`):** `jpg`, `jpeg`, `png`, `webp`, `gif`, `heic`, `heif`, `avif`, `tif`, `tiff`, `bmp`, `mov`, `mp4`.
- **RAW/DNG (`CR2`, `CR3`, `NEF`, `ARW`, `RAF`, `ORF`, `RW2`, `DNG`):** **não** listados nos conjuntos de encode/inspeção nativos acima; devem ser tratados como *fora do escopo de conversão* e verificados apenas como casos de rejeição/pass-through até eventual ADR.

### 2.3 Estrutura de diretórios e manifesto

Adotar a árvore `image-encoder-corpus/` com `manifests/{corpus-index.json, files.csv, licenses.csv, expected-results.json}` e subpastas `calibration/{sdr,hdr}/`, `conformance/`, `functional/` e `integration/`.

**Esquema mínimo por entrada (`files.csv` / `corpus-index.json`):**
`id`, `rel_path`, `sha256`, `declared_format` (fonte), `verified_format` (`ffprobe`/`exiftool`), `width`, `height`, `bit_depth`, `channels_subsampling`, `color_primaries`, `color_transfer`, `color_space`, `color_range`, `icc_sha256`, `has_exif`, `has_gps`, `has_xmp`, `has_iptc`, `has_gainmap`, `categories[]`, `source_url`, `license`, `expected_behavior`, `evidence_level` (`declared` | `tool_verified` | `expected`).

**Armazenamento:** **não** versionar binários no Git do `image-encoder`. Manter manifestos e scripts de aquisição reproduzíveis versionados; binários em diretório externo local com verificação SHA-256 sob demanda.

### 2.4 Avaliação comparativa das fontes públicas

| Fonte | Cobertura | Licença declarada / Restrições | Download | Integridade | Corpus alvo | Limitações / Lacunas | Prioridade |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| **[heic.fyi](https://heic.fyi/heic-sample-files)** | 29 HEIC/HEIF: Display P3 10-bit, HDR PQ BT.2020, orientações 1–8, grids, depth, corrompidos | **CC0-1.0** *(declarada na fonte e verificada em `LICENSE.txt` do ZIP oficial; **procedural test charts**, não fotos de câmera)* | Direto (`heic-fyi-sample-files.zip`) | `SHA256SUMS` oficial (`29/29` OK) | **HDR estrutural**, Conformance, Bilateral | Sem fotos reais de câmera; não substitui corpus HDR real (`TD-002`/`DEC-011`) | **Alta** |
| **[imazen/codec-corpus](https://github.com/imazen/codec-corpus)** | ~600 MB: CLIC 2025, CID22, GB82/GB82-SC, JPEG/AVIF/HEIC/PNGSuite/APNG/WebP/BMP conformance | **Mista por pasta** (`gb82*` CC0; `clic2025` Unsplash ≠ CC0; `CID22` CC-BY-SA 4.0 com atribuição; `pngsuite` freeware ≠ licença livre; `mozjpeg` IJG+BSD) | Git sparse-checkout | Commit SHA + SHA-256 | **SDR Calibration**, Conformance, Functional | **Não assumir licença única.** Exige revisão por subpasta | **Alta** |
| **[PNGSuite](https://www.libpng.org/pub/png/pngsuite.html)** | Grayscale, RGB, paleta, alpha, 1–16 bit, interlaced | **Freeware** *(≠ licença livre; já espelhado em `imazen/codec-corpus`)* | Direto (ou via imazen) | SHA-256 | Conformance (PNG, uso local segregado) | Sobreposição total com `imazen/codec-corpus/pngsuite` | **Alta** (via imazen) |
| **[Wikimedia Metadata Test](https://commons.wikimedia.org/wiki/File:Metadata_test_file_-_includes_data_in_IIM,_XMP,_and_Exif.jpg)** | JPEG com EXIF, XMP, IPTC/IIM, GPS e divergências deliberadas | **`CC-BY-SA 4.0`** *(Bucket D, segregado; atribuição obrigatória: `Carlseibert`)* | Direto (API Wikimedia) | SHA-1 oficial + SHA-256 | Conformance (Metadados), Bilateral | Apenas 1 arquivo; ShareAlike | **Alta** |
| **[raw.pixls.us](https://raw.pixls.us/)** | RAW/DNG de diversas câmeras | **`UNKNOWN` por arquivo** *(quarentena; sem licença geral presumida)* | Não incluído nesta aquisição | — | Fora do conjunto distribuível | RAW fora da matriz de encode do encoder | **Quarentena** |
| **[DIV2K](https://data.vision.ee.ethz.ch/cvl/DIV2K/)** | 1.000 PNG 2K RGB | **Uso acadêmico/pesquisa** (não comercial) | Download pesado | SHA-256 | SDR (complementar) | Restrição de licença + tamanho; `clic2025`/`gb82` já cobrem fotografia SDR | **Baixa** |
| **[link-u/avif-sample-images](https://github.com/link-u/avif-sample-images)** | AVIF 8/10/12-bit, alpha, subsampling, dimensões ímpares | **CC-BY-SA** (exige atribuição/ShareAlike) | Git | Commit SHA | Conformance (AVIF) | Fraco em EXIF; sobreposição parcial com `imazen` | **Média** |
| **[exiftool/exiftool `t/images/`](https://github.com/exiftool/exiftool)** | Casos de borda de metadados em múltiplos formatos | Licença do repositório ExifTool (verificar subarquivos) | Git sparse-checkout | Commit SHA | Conformance (Metadados) | Muitos arquivos minúsculos/sintéticos | **Média** |
| **ColourManagement.net / PDI Test Images** | Adobe RGB, CMYK, tagged/untagged ICC | Direitos autorais específicos (verificar antes de uso) | Manual | SHA-256 | Conformance (ICC/CMYK) | Restrições de redistribuição incertas | **Média** (seletiva) |

### 2.5 Proposta mínima de aquisição (custo-benefício)

1. **`heic.fyi` (29 arquivos CC0):** resolve a maior lacuna de `M1-B` (Display P3 10-bit e HDR PQ BT.2020) e casos de borda HEIC.
2. **Sparse-checkout seletivo de `imazen/codec-corpus`:** apenas `gb82/`, `gb82-sc/`, `clic2025/`, `pngsuite/`, `avif/` (se HDR/gainmap) e fixtures específicas de `jpeg/`/`heic/` — evitando baixar 600 MB indiscriminadamente e restringindo a licenças compatíveis (`CC0`, `Unsplash`, `Freeware`, `MIT/BSD`).
3. **1 arquivo Wikimedia** para conflitos EXIF/XMP/IPTC/GPS.
4. **Lacunas a verificar após download:** confirmar com `ffprobe`/`exiftool` se há **HLG (`arib-std-b67`)**, **GainMap ISO/Apple**, **CLLI/MDCV**, **JPEG CMYK** e **YCbCr sem tags** reais. O que faltar deve ser listado explicitamente como lacuna antes de rodar `M1-B`.

---

## 3. GUI Web — Arquitetura, Alinhamento ao `image-rotation` e Contratos

### 3.1 Padrões verificados diretamente no `image-rotation`

Inspeção local de `image-rotation/frontend/src/`:
- **Stack:** React `19.0.0`, Vite `6.0.0`, Tailwind CSS `4.0.0`, TypeScript `5.7.0`, `@radix-ui/react-{dialog,popover,tabs,tooltip}`, `@tanstack/react-virtual`, `lucide-react`, `vitest`.
- **Shell persistente (`components/shell/AppShell.tsx`):** 5 slots (`topSlot` = `GlobalHeader`, `ActivityRail` 48px em modo `studio`, `leftSlot` redimensionável, `canvasSlot` central, `inspectorSlot` condicional redimensionável) usando `--shell-left-w`/`--shell-inspector-w` e FSM de resize com `rAF`.
- **Header (`GlobalHeader.tsx`):** identidade, workspace ativo, status de scan/fila, `Ctrl+K` (Command Palette), toggle `Zen ↔ Studio` (`Ctrl+\`), drawer auxiliar e configurações.
- **Design System (`index.css`):** identidade *Modern Creative Amber* em **OKLCH**, 3 temas (`darkroom`, `midnight`, `light`), tokens semânticos de status distintos do âmbar (`neutral`, `pending`, `processing`, `success`, `warning`, `danger`), densidade adaptativa (`comfortable`/`compact`) e respeito a `prefers-reduced-motion`.
- **Componentes reutilizáveis de referência:** `ui/Button.tsx`, `ui/Dialog.tsx`, `ui/Tooltip.tsx`, `StatusBadge.tsx`, `CommandPalette.tsx`.
- **Padrão bilateral já iniciado em `image-rotation` (WIP não commitado):** `platform/image_encoder_adapter.py` (CLI JSON out-of-process, `shell=False`, allowlist mínima de env, zero repasse de `X-Session-Token`/`ir_session_id`, kill de árvore de processos no cancelamento), `api/routes/image_encoder.py` (rotas sob `LoopbackSecurityMiddleware`) e `frontend/src/components/ImageEncoderPanel.tsx` (painel contextual no `InspectorContent` com degradação graciosa se o binário estiver ausente/incompatível).

### 3.2 Proposta de AppShell e Workspaces do `image-encoder`

Reutilizar o mesmo layout *Darkroom Studio* (5 slots, OKLCH âmbar, `darkroom`/`midnight`/`light`, `comfortable`/`compact`, `Ctrl+K`, `Zen ↔ Studio`), adaptando a `ActivityRail` aos **4 workspaces** derivados dos serviços reais de `application/`:

| Workspace | Serviços de `application/` | Funções principais |
| :--- | :--- | :--- |
| **Acervo** (`archive-browser`) | `catalog` (`status`, `scan`, `reconcile` + futura paginação), `ledger` (`verify`, `export`, `rebuild`) | Navegação de assets, derivações (DAG), duplicatas (`dedup`), filtros e badges de estado |
| **Operações** (`operations`) | `ingest`, `dedup`, `encode` (`plan`, `run`, `resume`), `archive` (`plan`, `create`, `verify`, `reconcile`) | Planejamento declarativo, execução em lote, progresso ao vivo, cancelamento seguro e histórico de jobs |
| **Inspeção** (`inspection`) | `quality_gate` (`list_profiles`, `evaluate`, `history`, `reconcile_journal`), `handoff` (`create`, `dispatch`, `status`, `cancel`, `reconcile`) | Revisão de *Hard Gates* vs *Soft Metrics*, avisos perceptuais/ICC, fila de revisão (`review_required`) e estado de handoffs |
| **Sistema** (`system`) | `doctor` (`--format json`) | Diagnóstico de Python/SQLite/`ffmpeg`/`ffprobe`/`exiftool`/extras opcionais, matriz de perfis e transparência de `assurance_scope` |

**Honestidade operacional obrigatória na UI:** exibir badges distintos para os 5 estados: (1) disponível, (2) implementado mas não operacional (`hdr_strict`), (3) operacional sem calibração (`sdr_default`, `screenshot_ui`), (4) calibrado e validado (nenhum hoje), (5) bloqueado por segurança/evidência ausente. Sempre exibir `assurance_scope="structural_only"` e `warnings` do `CommandResult` sem mascará-los como sucesso genérico.

### 3.3 Contratos mínimos ausentes em `application/` (especificação sem código)

1. **Progresso (`ProgressEvent` / `ProgressCallback`):** já declarados em `application/contracts.py:33-42`, mas desconectados.
   - *Contrato alvo:* adicionar `operation_id: str`, `stage: str`, `state: Literal["started","running","completed","failed","cancelled"]`, `current: int | None`, `total: int | None`, `determinate: bool`, `warnings_count: int`. Quando `total` for desconhecido, `determinate=False` (nunca inventar percentual). CLI continua emitindo progresso apenas em `stderr`.
2. **Cancelamento cooperativo (`CancellationToken`):** `execute_encode` não possui hook de cancelamento hoje.
   - *Contrato alvo:* `Protocol` leve com `is_cancelled() -> bool` + `reason() -> str | None`, verificado entre itens e entre estágios da FSM (`planned → encoding → staging → metadata_applied → inspecting → evaluating`). **Invariante crítico:** recusar cancelamento após `promotion_intent` (`core/encoder/contracts.py:92-104`), preservando consistência transacional.
3. **Consultas paginadas (Acervo / Derivações / Review Queue):** `application/catalog.py` hoje só oferece `scan_root`, `catalog_status` (agregado) e `reconcile_catalog_root`.
   - *Contrato alvo:* 3 consultas read-only retornando `CommandResult` com `items[]`, `next_cursor: str | None`, `total_estimate: int | None`, `snapshot_ts`:
     - `list_assets(filter, sort, limit, cursor)`
     - `list_derivations(asset_id?, kind?, limit, cursor)`
     - `list_review_queue(profile_id?, reason?, limit, cursor)`
   - Nenhum acesso direto da GUI ao SQLite.

### 3.4 Dual Deployment na experiência visual

| Estratégia | Manutenção | Isolamento | UX | Segurança / Execução | Veredito |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Standalone Web + backend loopback** | Média | **Alto** | Nativa completa (4 workspaces) | Próprio servidor loopback com token/cookie, consome `application/` | **Recomendada para Standalone** |
| **Hosted: Painel contextual + API proxy no `image-rotation`** (já prototipado em `ImageEncoderPanel.tsx`) | **Baixa** | **Alto** | Contextual no Inspetor | 100% aderente ao Modelo B (CLI JSON out-of-process), zero SQLite compartilhado | **Recomendada para Hosted v1** |
| **Hosted: iframe / rota cross-origin da GUI standalone** | Alta | Médio | Fragmentada (2 servidores) | Complexidade extra de CSP/cookies/CORS | Não recomendada no v1 |
| **Hosted: compartilhamento de pacote UI (`design-tokens`)** | Baixa | Alto | Consistente | Apenas tokens CSS/componentes puros, execução continua CLI out-of-process | **Recomendada como evolução futura** |

### 3.5 Reavaliação da Fase 4D e `TD-006`

- A escolha da **topologia Web** significa que o modo **Standalone** precisará de uma **API HTTP local mínima** (um daemon loopback expondo `application/` com segurança equivalente ao `LoopbackSecurityMiddleware` do `image-rotation`).
- **O que muda frente à 4D original:** a revisão A/B complexa e a *Purge Queue* não são pré-requisitos para o MVP da Web UI. O MVP de 4D reduz-se a: (1) endpoints REST/SSE para `doctor`, `catalog` paginado, `operations` (com progresso/cancelamento) e `quality_gate`/`handoff`; (2) camada de segurança loopback local-first; (3) frontend React/Vite seguindo o template *Darkroom Studio*.
- **Status:** **`TD-006` permanece `DEFERRED`** até adjudicação formal de Luciano e abertura de ADR própria para a API loopback do `image-encoder`.

---

## 4. Roadmap Consolidado e Dependências

```text
[Etapa 1: Adjudicação deste documento]  <-- PRÓXIMO PASSO (Luciano + ChatGPT)
   ├──► [Frente Corpus] Aquisição mínima (heic.fyi + sparse imazen + Wikimedia)
   │         └──► Verificação real via ffprobe/exiftool (preencher files.csv)
   │                   ├──► [M1-A: SDR] calibrate_sdr.py (git_dirty=False) ──► ADR de parâmetros
   │                   └──► [M1-B: HDR] validação ponta a ponta + image-rotation ──► fecha TD-002 / DEC-011
   │
   ├──► [Frente Contratos] ADR + implementação de ProgressCallback, CancellationToken e paginação em application/
   │         └──► [Frente 4D / GUI Web Standalone] ADR da API loopback + React/Vite Darkroom Studio
   │
   └──► [Frente Bilateral] Revisar/adjudicar WIP já existente em image-rotation (dev-v0.9)
             (sem acoplar execução visual ao in-process)
```

---

## 5. Decisões que Exigem Adjudicação de Luciano

1. **Aprovação do plano de aquisição mínima do corpus** (`heic.fyi` CC0 + sparse-checkout seletivo de `imazen/codec-corpus` + 1 arquivo Wikimedia, com binários fora do Git).
2. **Confirmação de escopo de licenças** (excluir `DIV2K` e revisar subpastas `CC-BY-SA` caso uso comercial seja relevante).
3. **Retomada formal da Fase 4D (`TD-006`):** autorizar abertura de ADR própria para API loopback mínima + GUI Web React/Vite (ou manter `DEFERRED` até avançar `M1`).
4. **Prioridade de execução após aprovação:** (a) aquisição do corpus primeiro, (b) contratos mínimos em `application/` primeiro, ou (c) ambas em paralelo em branches dedicadas.
5. **WIP bilateral em `image-rotation` (`dev-v0.9`):** decidir se o protótipo `ImageEncoderPanel.tsx` / `image_encoder_adapter.py` será revisado e integrado separadamente desta frente do `image-encoder`.
