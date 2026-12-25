# Protocolo de Benchmark — 6 Casos-Oráculo (`image-encoder`)

> **Objetivo:** Medir gargalos reais de **I/O**, **hashing**, **detecção de compostos/dinâmicos**, **encoding AVIF/WebP (8-bit vs 10-bit)** e **overhead de metadados (`exiftool` spawn vs `-stay_open`)** na máquina real do operador (**Windows nativo**) antes de congelar a stack/linguagem definitiva.

---

## 1. Amostra Obrigatória (6 Casos-Oráculo)

Coloque **1 ou mais exemplos reais** de cada categoria em uma pasta de amostra (ex.: `E:\bench_sample\`):

| # | Caso-oráculo | Formato típico | O que valida |
| :-: | :--- | :--- | :--- |
| 1 | **Screenshot / UI** | `.png` (texto/bordas nítidas) | Nitidez, compressão vs artefatos, `OutBytes < InBytes` |
| 2 | **Foto pesada** | `.jpg` / `.png` (`>= 4 MB`, 4K/Ultra) | Ganho real de AVIF/WebP e custo de CPU/tempo |
| 3 | **JPG já comprimido** | `.jpg` pequeno (`< 500 KB`, WhatsApp/web) | Heurística *smart-skip* e fallback `No-Worse-Off` (não inflar) |
| 4 | **HEIC HDR / 10-bit / Display P3** | `.heic` / `.heif` (iPhone) | Decode, preservação de bit-depth/perfil ICC/HDR |
| 5 | **Live Photo / Motion Photo** | `.heic` + `.mov` (Apple) ou `.jpg` com `GCamera:MotionPhoto` (Android) | Proteção contra achatamento/separação de ativos compostos |
| 6 | **Arquivo corrompido / truncado / 0 bytes** | `.jpg` / `.png` inválido | Isolamento de falha sem travar o lote |

---

## 2. Métricas Coletadas

1. **Inventário & Hashing (`stdlib`):**
   - `partial_sha256` (primeiros + últimos 64 KiB + tamanho) vs `full_sha256`;
   - Taxa de leitura em `MB/s` e `arquivos/s` na unidade de entrada (`G:\`, `E:\` ou SSD local).
2. **Detecção de Compostos / Dinâmicos:**
   - Pares `Live Photo` (mesma pasta, `.heic`/`.heif` + `.mov`);
   - Assinatura `Motion Photo` Android (`GCamera:MotionPhoto` / trailer `ftyp`);
   - Imagens animadas (`GIF` / `WebP` multi-frame).
3. **Topologia de Cópia / Staging (opcional `--copy-dest`):**
   - Mede throughput de cópia defensiva `in → work` (e verificação `size + mtime` antes/depois).
4. **Encoding (quando `ffmpeg` / `avifenc` estiver disponível):**
   - `ffmpeg` `libaom-av1` 8-bit (`yuv420p`, `q60`, `cpu-used 6` — *baseline dos scripts `.ps1`*);
   - `ffmpeg` `libaom-av1` 10-bit (`yuv420p10le`, `q60`, `cpu-used 6`);
   - `ffmpeg` `libwebp` (`q85`, `compression_level 4`);
   - `avifenc` (se instalado) como comparativo direto contra `libaom` via `ffmpeg`.
5. **Metadados (quando `exiftool` estiver disponível):**
   - Tempo de **1 subprocesso por arquivo** vs **`exiftool -stay_open`** em lote (medindo o ganho real projetado para 15.000 fotos).
6. **Hard Gates avaliados:**
   - Integridade básica (`output_bytes > 0` e código de saída `0`);
   - `no_worse_off_size` (`output_bytes < input_bytes`);
   - Flag de proteção (`skip_compound_or_dynamic` para Motion Photo / animado / 0 bytes).

---

## 3. Como Executar

### Windows Nativo (recomendado para medir `G:\` e `E:\`)

```powershell
# Somente leitura + probing + relatorio JSON (sem alterar originais)
python .\scripts\benchmark_oracle.py `
  --source "E:\bench_sample" `
  --out-dir "E:\bench_out" `
  --universe 15000

# Incluindo teste de staging defensivo (copia + SHA-256)
python .\scripts\benchmark_oracle.py `
  --source "G:\Meu Drive\PastaTeste" `
  --out-dir "E:\bench_out" `
  --copy-stage `
  --universe 15000
```

### Linux / WSL2 (smoke test)

```bash
python3 scripts/benchmark_oracle.py \
  --source ./sample_dir \
  --out-dir ./tmp_bench_out \
  --universe 15000
```

---

## 4. Artefatos Gerados

- `<out-dir>/benchmark-report.json`: relatório estruturado com metadados do ambiente, capacidades detectadas, resultados por arquivo/backend e projeção para `--universe` (default: `15000`).
- Resumo tabular no terminal.
- Os arquivos de `--source` **nunca** são modificados ou removidos.

---

## 5. Critérios de Decisão para Escolha de Stack (após medir)

- **Python 3.12+ (alinhado ao `image-rotation`):** preferido se o gargalo estiver em `ffmpeg`/`libaom`/`exiftool`/`I/O` (já que o custo fica nos binários C/C++ nativos, e não no interpretador).
- **TypeScript/Node (`sharp`/`libvips`) ou Rust/Go:** justificado apenas se o benchmark provar gargalo relevante no *control-plane* (hashing, varredura, orquestração, decode em memória) ou requisito forte de binário único zero-runtime no Windows.
