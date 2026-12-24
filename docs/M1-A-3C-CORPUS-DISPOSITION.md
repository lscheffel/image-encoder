# M1-A.3c — Registro Final de Qualificação e Disposição do Corpus (`v1.1` / `v1.2-candidate`)

- **Missão:** `M1-A.3c-R1 — FINAL CORPUS DISPOSITION AND DOCUMENTARY CLOSURE`
- **Referência bilateral:** `BILAT-20261224-020` (em resposta a `BILAT-20261224-019`)
- **Branch / Base:** `feat/m1-corpus-acquisition` @ `cde0ec305514ac9a8a0542cce73141c46c63d968` (`main` @ `9f3179e739e7c3e9273f03c186a8a1e7ebc3fc91`)
- **Status do fechamento:** `DOCUMENTARY_CLOSURE_COMPLETE`
- **Status de calibração:** `NOT_EXECUTED` (nenhuma calibração oficial autorizada ou realizada)
- **Transição para GUI/frontend:** `GUI_TRANSITION: READY`

---

## 1. Sumário Executivo e Adjudicação

O ciclo `M1-A.3` encerra-se formalmente com os seguintes resultados consolidados:

| Workstream | Adjudicação |
| :--- | :--- |
| `M1-A.3a` (Calibration Harness endurecido) | `APPROVED_CLOSED` (`cde0ec3`) |
| `M1-A.3b` (Aquisição direcionada SDR) | `APPROVED_CLOSED` |
| `M1-A.3c` (Qualificação e disposição) | `QUALIFICATION_ACCEPTED_WITH_DOCUMENTED_LIMITATIONS` |
| Freeze incondicional de `v1.2` para calibração | `NOT_APPROVED` |
| Transição para GUI/frontend | `AUTHORIZED_AFTER_DOCUMENTARY_CLOSURE` |

O corpus oficial **`v1.1`** permanece imutável e byte a byte inalterado. O candidato **`v1.2-candidate`** permanece preservado separadamente para rastreabilidade e reprodutibilidade, **sem promoção** ao corpus oficial de calibração.

---

## 2. Distinção Conceitual: Origem, Elegibilidade e Utilidade de Regressão

Para evitar ambiguidade e preservar integridade científica, três eixos são mantidos estritamente separados:

1. **`origin_class` (fato de proveniência):** identifica a origem real da mídia. Originais genuínos de câmera (`CAMERA_ORIGINAL`) **nunca** são reclassificados como sintéticos para contornar regras de elegibilidade ou métricas.
2. **Elegibilidade de calibração:** indica se uma amostra passa **simultaneamente** pelas regras de manifesto/licença (`test_eligibility=AUTOMATED_TEST_ELIGIBLE`, SPDX e `distribution_status` aprovados) **e** completa o pipeline atual de encode + inspeção + métricas perceptuais sem falha determinística.
3. **Utilidade de regressão:** amostras genuínas de câmera que falham no pipeline atual continuam sendo ativos de alto valor diagnóstico e são **retidas para testes de regressão** em ciclos futuros.

---

## 3. Inventário e Hashes dos Manifestos

### 3.1 Corpus oficial `v1.1` (`$HOME/corpora/image-encoder-corpus/manifests/` — **IMUTÁVEL**)

| Arquivo | SHA-256 |
| :--- | :--- |
| `corpus-index.json` | `5347285a8b1eeeabb9a3e672b9b9f562d0f9191d70f3ca568551ff7622ae5a2d` |
| `expected-results.json` | `92ab7f0bc9cf1d0118f006befea8f8efa5f10e34232ad3bf8a5d104a6cea4247` |
| `files.csv` | `70240abfe08e8fe6052bf06451ae77e4b196387f1072ad98f7f658b94b97fd66` |
| `licenses.csv` | `9b8c0cefa44e1030c903e469ae95b69644394367f0a8839344619ba8759cfa94` |

- Total de arquivos: **`340`** (`files.csv` = `340`, `licenses.csv` = `340`).
- `CAMERA_ORIGINAL` + `AUTOMATED_TEST_ELIGIBLE`: **`18`** (`CORPUS-V11-0017..0034`).

### 3.2 Candidato `v1.2-candidate` (`$HOME/corpora/image-encoder-corpus/manifests-v1.2-candidate/` — **PRESERVADO, NÃO PROMOVIDO**)

| Arquivo | SHA-256 |
| :--- | :--- |
| `corpus-index.json` | `40acf96d3b962554175f863c1ece5da56ddd575ce89c4f31e9609d63b2bd5a51` |
| `expected-results.json` | `d13eacdb3ceaaefc915db7e03db08b51c123237a6f44e8ebf3a113d7390038de` |
| `files.csv` | `0e3fe7a1467cb9907077ec3609297929a2b60ba85a40939d2e95a4a53642f10c` |
| `licenses.csv` | `f0b0c11ef79bebf3a3d0ae4f86553f47bf858fedf7d386159aa36d6575f8a310` |

- Total de arquivos verificados: **`345/345`** (IDs 1:1, caminhos confinados em `corpus_root`, SHA-256 exato em disco).
- Linhas com `origin_class=CAMERA_ORIGINAL` e `test_eligibility=AUTOMATED_TEST_ELIGIBLE` no manifesto bruto `v1.2-candidate`: **`23`** (`18` de `v1.1` + `5` novas `CORPUS-V12-0001..0005`).
- Subconjunto **operacionalmente utilizável para calibração SDR atual**: **`21`** (`18` de `v1.1` + `3` novas amostras aprovadas no piloto `M1-A.3c`). Esta contagem de `21` reflete o cruzamento entre a elegibilidade do manifesto e o resultado empírico do piloto — **não** representa uma alteração no campo `test_eligibility` do manifesto bruto `v1.2-candidate`.

---

## 4. Disposição Individual das 5 Novas Amostras (`CORPUS-V12-0001..0005`)

Todas as cinco amostras foram verificadas como `CC0-1.0` (`DISTRIBUTABLE`), sem GainMap (`XMP-hdrgm:Version`), sem MPF, com validação estrutural ICC em bytes quando aplicável. Execução piloto realizada com o harness endurecido (`m1a3a-20261224T042615Z-f033e1340d54`, SHA-256 do relatório: `3f809a43063b51f965674a8a01168148e725983544ed14f8e34d5ca9ebd285d3`).

| ID | Arquivo | Câmera | Subsampling / Cor | `origin_class` | Calibração | Regressão | Motivo / Resultado Piloto |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `CORPUS-V12-0001` | `sdr_19_...jpg` | `Google/Pixel 4a` | `yuvj420p` / `sRGB IEC61966-2.1` | `CAMERA_ORIGINAL` | `USABLE_PILOT_PASS` | `RETAIN` | `avifenc`, `verdict=passed`, ICC exato, economia `78.27%`, SSIM `0.973364`, PSNR `42.87`, XPSNR `44.615` |
| `CORPUS-V12-0002` | `sdr_20_...jpg` | `Google/Pixel 4 XL` | `yuvj420p` / `sRGB IEC61966-2.1` | `CAMERA_ORIGINAL` | **`EXCLUDED_CURRENT_PIPELINE_FAILURE`** | **`RETAIN`** | Falha `avifenc`: `XMP extraction failed: invalid XMP segment GUID` |
| `CORPUS-V12-0003` | `sdr_21_...jpg` | `Google/Pixel 4 XL` | `yuvj420p` / `sRGB IEC61966-2.1` | `CAMERA_ORIGINAL` | **`EXCLUDED_CURRENT_PIPELINE_FAILURE`** | **`RETAIN`** | Codificado (`90.64%`, ICC exato, `verdict=passed`), mas `EXIF Orientation=6` causa falha determinística em `ssim`/`psnr`/`xpsnr` (`recover-metrics` SHA-256: `1e0b7a38...2d1`) |
| `CORPUS-V12-0004` | `sdr_22_...jpg` | `Apple/iPhone 13` | `yuvj420p` / `Display P3` | `CAMERA_ORIGINAL` | `USABLE_PILOT_PASS` | `RETAIN` | `avifenc`, `verdict=passed`, ICC exato, economia `87.36%`, SSIM `0.976883`, PSNR `42.60`, XPSNR `45.7468` |
| `CORPUS-V12-0005` | `sdr_23_...jpg` | `samsung/SM-S901E` | `yuvj420p` / `NO_ICC` | `CAMERA_ORIGINAL` | `USABLE_PILOT_PASS` | `RETAIN` | `ffmpeg`, `verdict=passed`, economia `68.61%`, SSIM `0.980931`, PSNR `42.27`, XPSNR `47.8526` |

> **Nota obrigatória:** resultados de execução piloto validam viabilidade de pipeline e comportamento do harness. Eles **não** constituem calibração oficial nem justificam alteração de `parameters_calibrated`, `min_savings_pct` ou perfis de encode.

---

## 5. Lacunas Residuais e Matriz de Cobertura

| Lacuna | Status | Evidência e Implicação |
| :--- | :--- | :--- |
| `GAP_420_SRGB` | **`RESIDUAL_OPEN`** | 3 candidatas `CAMERA_ORIGINAL` adquiridas (`CORPUS-V12-0001..0003`), porém **apenas 1** (`CORPUS-V12-0001`, `Google/Pixel 4a`) completou o piloto com sucesso. O estrato **não** está totalmente povoado. |
| `GAP_422_MAKER_DIVERSITY` | **`ACCEPTED_RESIDUAL_LIMITATION`** | Apenas 1 fabricante (`OLYMPUS CORPORATION/E-M10MarkII`, `CORPUS-V11-0032`). Candidatos `Pentax K-3`/`K-5` encontrados estavam pós-processados (`ACDSee Pro 8/6`). |
| `GAP_P3_NOICC_DIVERSITY` | `IMPROVED` | `Display P3 SDR` expandido para 2 fabricantes (`samsung`, `Apple`); `NO_ICC` expandido para 2 fabricantes (`NIKON CORPORATION`, `samsung`). |

### Tabulação cruzada (`v1.2-candidate` bruto — `23` `CAMERA_ORIGINAL`, `8` fabricantes, `15` modelos)

| `pix_fmt` | Perfil de Cor | Total Bruto (`v1.2-candidate`) | Utilizável em Calibração |
| :--- | :--- | ---: | ---: |
| `yuvj420p` | `DCI-P3 D65 Gamut with sRGB Transfer` | 1 | 1 |
| `yuvj420p` | `Display P3` | 1 | 1 |
| `yuvj420p` | `NO_ICC` | 3 | 3 |
| `yuvj420p` | `sRGB IEC61966-2.1` | 3 | 1 |
| `yuvj422p` | `sRGB IEC61966-2.1` | 1 | 1 |
| `yuvj444p` | `Adobe RGB (1998)` | 2 | 2 |
| `yuvj444p` | `sRGB IEC61966-2.1` | 12 | 12 |
| **Total** | | **23** | **21** |

---

## 6. Invariantes de Governança Preservados

- `official_v1_1`: `UNCHANGED`
- `v1_2_candidate`: `PRESERVED_NOT_PROMOTED`
- `official_calibration_executed`: `false`
- `parameters_calibrated`: `false`
- `min_savings_pct`: `null`
- `assurance_scope`: `"structural_only"`
- `hdr_strict_operational`: `false`
- `CICP_policy`: `RETAIN_SPLIT` (`AvifencEncoderAdapter` para SDR com ICC válido; `FfmpegEncoderAdapter` para `NO_ICC`)
- `TD-001`: `OPEN` · `TD-002`: `OPEN` · `TD-006`: `DEFERRED` · `DEC-011`: `OPEN`
- `production_code_changes`: `false` · `main_merged`: `false`

---

## 7. Prontidão para Transição GUI/Frontend

As limitações residuais de corpus (`GAP_420_SRGB`, `GAP_422_MAKER_DIVERSITY`) e os dois casos de regressão `Pixel 4 XL` (`XMP` GUID inválido e `EXIF Orientation=6`) **não bloqueiam** o planejamento ou desenvolvimento da interface GUI/frontend.

A GUI pode avançar de forma independente da calibração oficial, operando sobre os contratos existentes e preservando explicitamente `assurance_scope="structural_only"` e `parameters_calibrated=false` até que uma missão futura de engenharia e calibração oficial seja autorizada.

- **Fechamento:** `DOCUMENTARY_CLOSURE_COMPLETE`
- **Próximo passo autorizado:** `GUI_TRANSITION: READY`
