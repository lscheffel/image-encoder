---
adr_ref: ADR-007
title: "Blueprint — Application Services e CLI Operacional"
depends_on: [ADR-002, ADR-003, ADR-005]
decisions: [DEC-001, DEC-002, DEC-003, DEC-004, DEC-005, DEC-006, DEC-007, DEC-008]
---

# ADR-007-BP: Blueprint — Application Services e CLI Operacional

## 1. Arquitetura em Camadas

```mermaid
flowchart TD
    CLI["cli/ (argparse, stdout JSON/text, stderr progress)"] --> APP["application/ (Use-case services + DTOs + CommandResult)"]
    API["api/ (futuro — ADR-010)"] -.-> APP
    APP --> CORE["core/ (identity, volume, transfer, ingest, reconcile, dedup, archiver)"]
    APP --> PERS["persistence/ (CatalogDatabase, LedgerRepository, migrations)"]
    CORE --> PERS
```

**Regra de fronteira:** módulos em `src/image_encoder/cli/` **não** podem importar `sqlite3`, `LedgerRepository`, nem executar SQL. Toda coordenação vive em `src/image_encoder/application/`.

---

## 2. Estrutura de Módulos Alvo

```text
src/image_encoder/
├── application/
│   ├── __init__.py
│   ├── contracts.py      # CommandResult, CommandError, ProgressEvent, ExitCode
│   ├── doctor.py         # Environment & catalog diagnostics (ffmpeg, exiftool, Python, SQLite)
│   ├── catalog.py        # scan, status, reconcile
│   ├── ingest.py         # run, resume (IN -> WORK -> OUT)
│   ├── dedup.py          # exact (L1), cross-format (L2), perceptual (L3)
│   ├── archive.py        # plan, create, verify, reconcile (ZIP STORE shards)
│   └── ledger.py         # verify, export, rebuild
└── cli/
    ├── __init__.py
    ├── main.py           # entrypoint `image-encoder`, parser argparse, exit codes
    └── render.py         # JSON envelope (stdout), human text formatter, stderr progress
```

---

## 3. Contrato do Envelope de Saída (`DEC-003`)

Toda operação retorna `CommandResult` serializável:

```json
{
  "schema_version": "1.0",
  "command": "archive.verify",
  "ok": true,
  "exit_code": 0,
  "dry_run": false,
  "summary": {
    "shards_verified": 1,
    "entries_verified": 42
  },
  "data": {},
  "warnings": [],
  "errors": []
}
```

### Códigos de Saída Determinísticos (`DEC-005`)

| Código | Significado | `ok` |
| :---: | :--- | :---: |
| `0` | Sucesso completo | `true` |
| `1` | Falha operacional parcial/conflito (`ok: false`) **ou** decisão esperada não aprovada de avaliação (`ok: true`, ex.: `rejected` / `review_required` com motivos em `data.reason_codes[]`, nunca em `errors[]`) | `false` / `true` |
| `2` | Argumentos/uso inválido | `false` |
| `3` | Violação de integridade / checksum (`ShardIntegrityError`, `ManifestIntegrityError`, `integrity_check`) | `false` |
| `4` | Ambiente ou volume indisponível (`UnresolvedVolumeIdentityError`, catálogo inexistente) | `false` |
| `130` | Interrompido pelo operador (`KeyboardInterrupt` / `SIGINT`) | `false` |

---

## 4. Matriz de Comandos da CLI (`DEC-002`, `DEC-004`)

| Comando | Operação | `--dry-run` | Requer `--catalog`? |
| :--- | :--- | :---: | :---: |
| `image-encoder doctor` | Verifica Python, SQLite, `ffmpeg`/`ffprobe`/`exiftool`/`avifenc`, backend pHash opcional | N/A (read-only) | Opcional |
| `image-encoder catalog scan` | Inventaria arquivos e volumes sem alterar estado | Sim | Sim |
| `image-encoder catalog status` | Resumo de Blobs, Assets, estados ortogonais, operações pendentes e shards | N/A (read-only) | Sim |
| `image-encoder catalog reconcile` | Executa `reconcile_root` (`--complete` / `--incomplete`) | Sim | Sim |
| `image-encoder ingest run` | Executa `IN → WORK → OUT` (exige `--in`, `--work`, `--out`) | Sim | Sim |
| `image-encoder ingest resume` | Retoma operações não concluídas de `ingest_operations` | Sim | Sim |
| `image-encoder dedup exact` | Roda L1 (`SHA-256`) sem fundir Assets | Sim | Sim |
| `image-encoder dedup cross-format` | Roda L2 com `--max-time-delta` explícito | Sim | Sim |
| `image-encoder dedup perceptual` | Roda L3 com `--algorithm`, `--algorithm-version` e `--max-hamming` explícitos | Sim | Sim |
| `image-encoder archive plan` | Planeja shards ZIP com `--target-bytes` (default `300 MiB`) | N/A (read-only) | Sim |
| `image-encoder archive create` | Constrói shards `STORE` verificados + `.receipt.json` + registro no Ledger | Sim | Sim |
| `image-encoder archive verify` | Verifica shard(s) independentemente do SQLite (sem precisar de `--catalog`) | N/A (read-only) | Não (opcional) |
| `image-encoder archive reconcile` | Descobre shards promovidos, reconstrói recibos ausentes e reconcilia Ledger | Sim | Sim |
| `image-encoder ledger verify` | Executa `integrity_check` + `foreign_key_check` | N/A (read-only) | Sim |
| `image-encoder ledger export` | Exporta `vault-manifest.jsonl` e `archive-manifest.jsonl` selados (`.sha256`) | Sim | Sim |
| `image-encoder ledger rebuild` | Reconstrói `catalog.db` limpo a partir de manifestos selados | Sim | Sim (destino novo) |

---

## 5. Regras de Progresso e Retomada (`DEC-005`)

- Progresso vai exclusivamente para **`stderr`** (suprimido com `--quiet` ou quando `--format json` está ativo, salvo `--progress-stderr` explícito).
- `--dry-run` executa toda validação de argumentos, identidade de volume e planejamento em memória, **sem** criar diretórios, `.partial`, ZIPs, manifestos ou mutar linhas no SQLite.
- Em `SIGINT`, a operação interrompe de forma limpa preservando os contratos de recuperação da Fase 3 (`exit_code = 130`).
