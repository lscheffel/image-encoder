# Plano de Aquisição Mínima do Corpus e Matriz de Licenças

> **Status:** `PROPOSAL` (preparação documental — **nenhum arquivo foi baixado nesta rodada**).  
> **Escopo:** `M1-A` (SDR), `M1-B` (HDR), Conformance, Functional & Robustness e Bilateral Integration.  
> **Referência:** [`docs/plans/M1-CORPUS-GUI-ROADMAP.md`](../M1-CORPUS-GUI-ROADMAP.md) · [`docs/.coldstorage/planning/m1/NEXT_MILESTONE_READINESS.md`](../../.coldstorage/planning/m1/NEXT_MILESTONE_READINESS.md)
> **Invariantes:** `parameters_calibrated=False`, `min_savings_pct=None`, `assurance_scope="structural_only"`, `hdr_strict.operational=False`.

---

## 1. Regras Obrigatórias de Licenciamento e Armazenamento

1. **Zero licença presumida:** cada arquivo (ou grupo homogêneo com origem e termos idênticos comprovados) recebe registro individual em `manifests/licenses.csv` com `source_url`, `declared_license`, `license_evidence_ref` (URL/commit/arquivo `LICENSE` + data UTC de verificação), `local_use_allowed`, `redistribution_allowed`, `distributable_corpus_eligible` e `attribution_required`.
2. **Distinção jurídica obrigatória (três eixos independentes):**
   - **Uso local** (execução de testes/calibração na máquina do usuário);
   - **Redistribuição** (compartilhamento/espelhamento do binário com terceiros);
   - **Incorporação ao corpus distribuível** (inclusão no conjunto eventualmente redistribuído com o projeto).
   Essas permissões **não** se implicam mutuamente. Em particular, `Unsplash License` **não** equivale a `CC0-1.0`, e `Freeware` **não** é licença livre/open-source.
3. **Segregação obrigatória por regime jurídico:**
   - **Bucket A — `CC0-1.0`:** uso local, redistribuição e incorporação ao corpus distribuível permitidos.
   - **Bucket B — Permissivas (`MIT`, `BSD`, `Apache-2.0`, `Unsplash License`):** uso local permitido; redistribuição sujeita às restrições específicas de cada licença (`Unsplash License` proíbe revenda/redistribuição como repositório de fotos concorrente e **não** é equiparada a `CC0-1.0`).
   - **Bucket C — `Freeware` (`PNGSuite`):** **não** classificado como licença livre/open-source; segregado apenas para testes locais de conformidade técnica (não incorporar ao corpus distribuível).
   - **Bucket D — Copyleft / ShareAlike (`CC-BY-SA`):** **segregado** em diretório lógico próprio no manifesto; exige atribuição explícita e **não** deve ser misturado ao conjunto permissivo distribuível.
   - **Bucket E — Excluídos / `UNKNOWN` / Quarentena:** **DIV2K** (excluído por decisão consolidada — uso acadêmico), **`raw.pixls.us`** (mantido em `UNKNOWN`/quarentena até confirmação individual da licença por arquivo), `Wikimedia Metadata Test`, `ColourManagement.net`/`PDI` e `ExifTool t/images/` ficam **fora** do conjunto distribuível até verificação documental individual.
4. **Zero binários no Git do `image-encoder`:** apenas manifestos (`corpus-index.json`, `files.csv`, `licenses.csv`, `expected-results.json`) e scripts reproduzíveis de aquisição serão versionados; os arquivos baixados residem em diretório externo local (`$IMAGE_ENCODER_CORPUS_DIR`).
5. **Três níveis epistêmicos no manifesto:** distinguir sempre `declared` (pela fonte), `tool_verified` (comprovado por `ffprobe`/`exiftool`) e `expected` (comportamento alvo do teste).

---

## 2. Lista de Aquisição Mínima e Matriz de Licenças

### 2.1 Bucket A — `CC0-1.0` (`declared_only` — Elegibilidade `PROVISIONAL` até verificação individual `R-005`)

| ID do Lote | Fonte / Subconjunto | URL de Origem | Licença | Uso Local | Redistribuição | Incorporável ao Distribuível | Atribuição | Evidência Documental | Corpus Alvo |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| `ACQ-HEIC-01` | **HEIC.fyi** (29 arquivos HEIC/HEIF: Display P3 10-bit, HDR PQ BT.2020, orientações 1–8, grids, depth, corrompidos) | `https://heic.fyi/heic-sample-files` | `CC0-1.0` *(verificado em `LICENSE.txt`)* | Sim | Sim | Sim *(`LICENSE.txt` + `SHA256SUMS` verificados; **procedural test charts**, não fotos de câmera)* | Não | `LICENSE.txt` + `SHA256SUMS` (`29/29` OK) no ZIP oficial | `HDR estrutural`, `Conformance`, `Bilateral` |
| `ACQ-IMZ-GB82` | **imazen/codec-corpus** → `gb82/` (25 fotos de benchmark) | `https://github.com/imazen/codec-corpus/tree/main/gb82` | `CC0-1.0` *(declared)* | Sim | Sim *(declared)* | **`PROVISIONAL`** *(verificar `LICENSE` + SHA)* | Não | `LICENSE`/README do subdiretório + commit SHA do clone | `Calibration SDR` |
| `ACQ-IMZ-GB82SC` | **imazen/codec-corpus** → `gb82-sc/` (10 capturas *screen content*) | `https://github.com/imazen/codec-corpus/tree/main/gb82-sc` | `CC0-1.0` *(declared)* | Sim | Sim *(declared)* | **`PROVISIONAL`** *(verificar `LICENSE` + SHA)* | Não | `LICENSE`/README do subdiretório + commit SHA do clone | `Calibration SDR` |

### 2.2 Bucket B — Permissivas (`Unsplash` / `IJG + BSD` — `declared_only`, não equiparar a `CC0-1.0`)

| ID do Lote | Fonte / Subconjunto | URL de Origem | Licença | Uso Local | Redistribuição | Incorporável ao Distribuível | Atribuição | Evidência Documental | Corpus Alvo |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| `ACQ-IMZ-CLIC25` | **imazen/codec-corpus** → `clic2025/` (seleção de 15–25 fotos ~2048px) | `https://github.com/imazen/codec-corpus/tree/main/clic2025` | `Unsplash License` *(declared; ≠ CC0)* | Sim | Restrita *(não empacotar como acervo concorrente)* | **Não** *(apenas download sob demanda)* | Recomendada | `LICENSE`/README da pasta `clic2025/` + commit SHA | `Calibration SDR` |
| `ACQ-IMZ-MOZJPEG` | **imazen/codec-corpus** → `mozjpeg/` (subconjunto selecionado de JPEG conformance) | `https://github.com/imazen/codec-corpus/tree/main/mozjpeg` | `IJG + BSD` *(declared)* | Sim | Sim *(declared, com aviso)* | **`PROVISIONAL`** *(verificar `LICENSE` + avisos)* | Preservar aviso | `LICENSE`/aviso da pasta `mozjpeg/` + commit SHA | `Conformance` |

### 2.3 Bucket C — `Freeware` (Segregado — Uso Local de Conformidade)

| ID do Lote | Fonte / Subconjunto | URL de Origem | Licença | Uso Local | Redistribuição | Incorporável ao Distribuível | Atribuição | Evidência Documental | Corpus Alvo |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| `ACQ-IMZ-PNGSUITE` | **imazen/codec-corpus** → `pngsuite/` (espelho do PNGSuite, ~178 arquivos / 720 KB) | `https://www.libpng.org/pub/png/pngsuite.html` | `Freeware` *(≠ licença livre)* | Sim | **Não presumida** | **Não** *(segregado)* | Preservar README | `README`/termo `pngsuite` + commit SHA | `Conformance` |

### 2.4 Bucket D — `CC-BY-SA` (Segregado — ShareAlike)

| ID do Lote | Fonte / Subconjunto | URL de Origem | Licença | Uso Local | Redistribuição | Incorporável ao Distribuível | Atribuição | Evidência Documental | Corpus Alvo |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| `ACQ-WIKIMEDIA-META` | **Wikimedia Metadata Test** (`Metadata_test_file_-_includes_data_in_IIM,_XMP,_and_Exif.jpg`) | `https://commons.wikimedia.org/wiki/File:Metadata_test_file_-_includes_data_in_IIM,_XMP,_and_Exif.jpg` | `CC-BY-SA-4.0` *(verificado via API Wikimedia)* | Sim | Apenas ShareAlike | **Não** *(segregado)* | **Obrigatória** (`Carlseibert`) | API Wikimedia Commons (`SHA-1` `561faf8fcd3ab4849d7ec03c9a513b7943924e12` conferido) | `Conformance (Metadados)`, `Bilateral` |
| `ACQ-IMZ-CID22` | **imazen/codec-corpus** → `CID22/` (opcional, se `gb82` + `clic2025` não bastarem) | `https://github.com/imazen/codec-corpus/tree/main/CID22` | `CC-BY-SA 4.0` | Sim | Apenas ShareAlike | **Não** *(segregado)* | **Obrigatória** (+ citação) | `LICENSE` da pasta `CID22/` + commit SHA | `Calibration SDR` (segregado) |
| `ACQ-AVIF-LINKU` | **link-u/avif-sample-images** (opcional, se `imazen/avif/` não cobrir edge case) | `https://github.com/link-u/avif-sample-images` | `CC-BY-SA` | Sim | Apenas ShareAlike | **Não** *(segregado)* | **Obrigatória** | `LICENSE` do repo + commit SHA | `Conformance` (segregado) |

### 2.5 Bucket E — `UNKNOWN` / Quarentena / Excluídos (Fora do Corpus Distribuível)

| Fonte | Licença / Status | Uso Local | Redistribuição | Incorporável ao Distribuível | Motivo / Decisão |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **DIV2K** (`https://data.vision.ee.ethz.ch/cvl/DIV2K/`) | Restrita (acadêmica) | Não autorizado neste ciclo | Não | **Não** | **EXCLUÍDO** por decisão consolidada |
| **`raw.pixls.us`** (`https://raw.pixls.us/`) | **`UNKNOWN`** *(pendente confirmação individual)* | Somente após confirmação por arquivo | `UNKNOWN` | **Não** *(quarentena)* | Não presumir CC0 em lote; registrar evidência individual de cada RAW selecionado |
| **ColourManagement.net / PDI Test Images** | **`UNKNOWN`** | Não | Não | **Não** | Direitos autorais e redistribuição não confirmados |
| **ExifTool `t/images/`** | **`UNKNOWN`** *(mista por subarquivo)* | Somente após checagem por arquivo | `UNKNOWN` | **Não** *(quarentena)* | Subarquivos podem herdar licenças distintas |

---

## 3. Esquema dos Manifestos (a serem preenchidos na aquisição)

```text
image-encoder-corpus/manifests/
├── corpus-index.json      # Metadados globais, corpus_id, commit SHAs das fontes, data UTC
├── files.csv              # 1 linha por arquivo: id, rel_path, sha256, formatos, cor, metadados, evidence_level
├── licenses.csv           # 1 linha por arquivo: id, bucket, source_url, license, attribution, redistributable, commercial_ok
└── expected-results.json  # Expectativas estruturais / Hard Gates / falhas intencionais (não inclui limiares calibrados)
```

### Campos obrigatórios de `files.csv`
`id,rel_path,corpus_set,license_bucket,sha256,size_bytes,declared_format,verified_format,width,height,bit_depth,pix_fmt,color_primaries,color_transfer,color_space,color_range,icc_sha256,has_exif,has_gps,has_xmp,has_iptc,has_gainmap,evidence_level,expected_behavior`

### Valores válidos para `evidence_level`
- `declared`: informado apenas pela fonte externa ou nome do arquivo.
- `tool_verified`: confirmado localmente via `ffprobe` e `exiftool` após download.
- `expected`: comportamento esperado pelo teste (ainda não validado).

---

## 4. Procedimento Reproduzível de Aquisição (Para Execução Futura Autorizada)

> **Não executar nesta rodada.** Executar somente após aprovação explícita de Luciano.

1. Definir diretório externo fora do repositório: `export IMAGE_ENCODER_CORPUS_DIR="$HOME/corpora/image-encoder-corpus"`.
2. Baixar os **29 arquivos CC0 de `heic.fyi`** em `$IMAGE_ENCODER_CORPUS_DIR/calibration/hdr/raw-heic-fyi/` e registrar SHA-256.
3. Clonar `imazen/codec-corpus` com **sparse-checkout** em diretório temporário de cache (ex.: apenas `gb82`, `gb82-sc`, `clic2025`, `pngsuite`, `mozjpeg`) e fixar o `commit SHA` exato em `corpus-index.json`.
4. Verificar licença da página do arquivo **Wikimedia Metadata Test** antes de baixá-lo para `conformance/metadata/`.
5. Executar script de inventário (`ffprobe` + `exiftool` em modo somente leitura) para preencher `files.csv` e `licenses.csv` separando `declared` de `tool_verified`.
6. Validar lacunas pós-download: confirmar existência real de **HLG (`arib-std-b67`)**, **GainMap**, **CLLI/MDCV**, **JPEG CMYK** e **YCbCr sem tags**. Registrar qualquer ausência em `expected-results.json` sem simular arquivos HDR.
