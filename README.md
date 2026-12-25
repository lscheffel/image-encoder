# `image-encoder` — Gestor Local do Ciclo de Vida de Acervos Multimídia

![Versão](https://img.shields.io/badge/versão-0.2.0-blue)
![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.14-3776AB)
![Deps Runtime](https://img.shields.io/badge/runtime_deps-0_(stdlib)-brightgreen)
![SQLite](https://img.shields.io/badge/SQLite-WAL_%2B_v4-003B57)
![Escopo](https://img.shields.io/badge/assurance_scope-structural__only-amber)

Sistema **local-first**, com **zero dependências Python obrigatórias em runtime**, para gestão do ciclo de vida de acervos multimídia pessoais: ingestão defensiva, identidade imutável (`Blob` / `Asset` / `Derivation` / `Location`), Ledger transacional (`SQLite WAL` + manifestos JSONL selados), deduplicação não-destrutiva em 3 níveis, empacotamento de *cold archive* em shards ZIP (`STORE`, ZIP64), **Quality Gate** independente do encoder, integração bilateral desacoplada com [`image-rotation`](../image-rotation) e conversão em lote declarativa **No-Worse-Off**.

> **Estado atual (`release/gui-mvp` → `v0.2.0`):** Fases **3A–3D**, **4A**, **4B / 4B.5 / 4B.6**, **4C**, **5A** e **5B (Rev. 1–4)** concluídas. **GUI Web Standalone MVP (`v0.2.0`, `TD-006` `IN_PROGRESS`):** `GUI-1`..`GUI-7.1` implementadas e adjudicadas; `GUI-7.2`..`GUI-7.5` encerradas como reconciliação documental; `GUI-MVP` encerrada como marco funcional. **`ADR-011` permanece `ACCEPTED — NOT ARCHIVED` (`16/19`, `EM_ANDAMENTO / IN_PROGRESS`)** porque o *Zero-Unchecked Invariant* ainda não foi satisfeito (`ProgressCallback` e `CancellationToken` em `ingest`/`dedup`/`archive`/`catalog` permanecem `OPEN`, sem ER gerado). **Perfis oficiais permanecem não calibrados** (`parameters_calibrated=False`, `min_savings_pct=None`, `assurance_scope="structural_only"`, `hdr_strict.operational=False`). `FastAPI + Uvicorn` ficam exclusivamente no extra opcional `[web]` (`dependencies = []` no core). Os 9 commits de evolução do protocolo `BILATERAL AUTO 4.0.1` (`docs/skills/bilateral-auto/`) foram excluídos deste release e preservados em `feat/gui-mvp`.

---

## Documentação Canônica

- [USAGE.md](./USAGE.md) — guia operacional completo da CLI (`image-encoder`)
- [CHANGELOG.md](./CHANGELOG.md) — histórico cronológico (Keep a Changelog)
- [docs/releases/v0.2.0.md](./docs/releases/v0.2.0.md) — notas da release `v0.2.0` (GUI Web Standalone MVP)
- [docs/governance/STATE.md](./docs/governance/STATE.md) — memória persistente, matriz de ADRs e débito técnico
- [AGENTS.md](./AGENTS.md) / [GEMINI.md](./GEMINI.md) — invariantes e regras para agentes
- [docs/DOCUMENTATION_MAP.md](./docs/DOCUMENTATION_MAP.md) — mapa canônico e disposição de documentos
- [docs/adr/ADR-INDEX.md](./docs/adr/ADR-INDEX.md) — índice oficial de ADRs
- [docs/governance/tech-debt-registry.json](./docs/governance/tech-debt-registry.json) — registro estruturado de débito técnico
- [docs/plans/M1-CORPUS-GUI-ROADMAP.md](./docs/plans/M1-CORPUS-GUI-ROADMAP.md) — roadmap consolidado `M1` + Corpus + GUI Web
- [docs/specifications/APPLICATION-CONTRACTS-GUI.md](./docs/specifications/APPLICATION-CONTRACTS-GUI.md) — contratos de aplicação da GUI Web

---

## Arquitetura

```mermaid
flowchart TD
    CLI["CLI (argparse JSON/text)<br/>src/image_encoder/cli/"] --> APP["Application Services<br/>src/image_encoder/application/"]
    HOST["image-rotation (Host)<br/>CLI JSON out-of-process (ADR-009)"] -->|handoff.json 1.0| CLI
    APP --> CORE["Core Domain (zero deps / zero subprocess)<br/>identity, models, ingest, dedup, archiver,<br/>quality_gate, handoff, encoder"]
    APP --> ADAPT["External Adapters (shell=False, allowlist env)<br/>ffmpeg_encoder, ffmpeg_perceptual, exiftool_applier"]
    APP --> PERS["Persistence (SQLite WAL v4 + JSONL 1.1)<br/>src/image_encoder/persistence/"]
    CORE --> PERS
```

### Garantias e Invariantes Principais

1. **Identidade imutável (`ADR-002`):** `Blob` (`SHA-256`), `Asset` (UUIDv7), `Derivation` (DAG) e `Location` (`volume_guid + relative_path`).
2. **Persistência dupla com autoridade clara (`ADR-003`):** `SQLite (WAL)` ativo + manifestos `vault-manifest.jsonl` / `archive-manifest.jsonl` selados e reconstruíveis.
3. **Topologias parametrizáveis (`ADR-005`):** caminhos variáveis (`in`, `work`, `out`, `archive_dir`), staging defensivo e shards ZIP (`STORE`, ZIP64, alvo padrão `300 MiB`).
4. **Quality Gate independente (`ADR-004`, `ADR-008`):** *Hard Gates* bloqueantes separados de *Soft Metrics* (eficiência e métricas perceptuais opcionais).
5. **Conversão declarativa *No-Worse-Off* (`ADR-010` Rev. 4):** `encode-plan.json` imutável com `plan_fingerprint_sha256`, `encode-journal-<seq>.jsonl` encadeado, `promotion_intent` não cancelável e lock atômico `O_EXCL`.
6. **Validação perceptual fail-closed (Fase 5B Rev. 4):** `FFmpeg` (`SSIM`, `PSNR`, `XPSNR`) normalizado para `yuv444p` full-range `bt709` com verificação obrigatória de `color_space`, `color_primaries`, `color_transfer`, `color_range` e **perfis ICC via `exiftool`**; qualquer incompatibilidade ou ausência do `exiftool` retorna `{}` com avisos persistidos sem falhar os *Hard Gates*.

---

## Mapa de Diretórios

```text
src/image_encoder/
├── core/                  # Domínio puro (zero deps, zero subprocess)
│   ├── encoder/           # Contratos, perfis, No-Worse-Off, journal, lock
│   ├── handoff/           # Contratos handoff.json 1.0 (ADR-009)
│   └── quality_gate/      # Perfis, regras, agregação, evaluator, journal
├── adapters/              # ffmpeg_encoder, ffmpeg_perceptual, exiftool_applier, process_utils
├── application/           # Serviços desacoplados da CLI (doctor, catalog, ingest, dedup, archive, ledger, gate, handoff, encode)
├── cli/                   # CLI argparse zero-dep (stdout JSON/text, stderr progresso)
└── persistence/           # SQLite WAL, migrações v1..v4, repositórios
scripts/
├── benchmark_oracle.py    # Harness de benchmark nos 6 casos-oráculo (ADR-001 FROZEN)
├── calibrate_sdr.py       # Sweep exploratório SDR com proveniência completa (Fase 5B Rev. 3)
├── quality_gate.sh        # Gate local de qualidade
└── legacy/                # Scripts PowerShell legados preservados para referência histórica
docs/                      # Documentação canônica (adr/, governance/, plans/, reference/, releases/, reports/, specifications/, skills/, .coldstorage/)
tests/                     # 11 arquivos de teste (Fases 3A–5B Rev. 4)
```

---

## Requisitos e Instalação

- **Core mínimo (obrigatório):** **Python `>=3.12,<3.15`** e `sqlite3` (stdlib). `pyproject.toml` mantém `dependencies = []` (zero dependências Python obrigatórias no core).
- **Extras Python (`[project.optional-dependencies]`):**
  - `perceptual`: `pillow` + `imagehash` (backend Python opcional para deduplicação perceptual L3 / pHash; **não** provisiona `ffmpeg`, `ffprobe` ou `exiftool`).
  - `dev`: `pytest`, `ruff`, `mypy`.
- **Ferramentas externas de sistema:**
  - *Ativas no `src/`:* `ffmpeg`, `ffprobe`, `exiftool` (conversão AVIF, inspeção/Quality Gate e validação ICC).
  - *Reservadas/opcionais (apenas verificadas pelo `doctor`):* `avifenc`, `jpegtran`.

```bash
# 1. Verificar pré-requisitos e ver os comandos exatos para seu SO (somente leitura)
python3 scripts/bootstrap.py --profile full

# 2. Instalação completa padrão (perceptual + dev, lockfile reproduzível)
uv sync --locked --extra perceptual --extra dev

# Alternativa: instalação reduzida (apenas core stdlib, sem backend perceptual)
uv sync --locked

# 3. Validar ambiente efetivamente disponível
uv run --locked image-encoder doctor --format text
```

### Qualidade e Testes

```bash
uv run --locked --extra dev ruff check src/ tests/ scripts/calibrate_sdr.py scripts/bootstrap.py
uv run --locked --extra dev mypy src/
uv run --locked --extra dev pytest -q
```

Consulte [USAGE.md](./USAGE.md#1-instalação-dependências-e-diagnóstico) para a matriz completa de dependências por funcionalidade, instalação por sistema operacional (Debian/Ubuntu e Windows WinGet) e resolução de problemas.

---

## Scripts Legados Preservados (Referência Histórica)

- `scripts/legacy/inventario-acervo-2026-12-17.ps1`
- `scripts/legacy/converter-lote-resumivel-v2-2026-12-17.ps1`

Mantidos apenas como referência experimental da concepção original; **não** fazem parte do runtime atual.
