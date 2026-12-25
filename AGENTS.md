# AGENTS.md — Workspace AgentOps & Engineering Standard (SSOT)

## 1. Overview & Identity

This workspace (`image-encoder`) is a **local-first multimedia archive lifecycle manager** governed by the **SynPraxis AgentOps Platform**.
All canonical architecture invariants, engineering rules, testing commands, and documentation conventions are anchored in this document.

> **Current canonical state (`M0`):** see [docs/governance/STATE.md](./docs/governance/STATE.md), [docs/DOCUMENTATION_MAP.md](./docs/DOCUMENTATION_MAP.md), and [docs/adr/ADR-INDEX.md](./docs/adr/ADR-INDEX.md).

---

## 2. Engineering Invariants for AI Agents

1. **Zero Mandatory Runtime Dependencies:** `pyproject.toml` keeps `dependencies = []` (Python `>=3.12,<3.15` stdlib only). External media tools (`ffmpeg`, `ffprobe`, `exiftool`) run solely in `src/image_encoder/adapters/` or `core/quality_gate/providers/` via `shell=False` and minimal environment allowlists.
2. **Core Isolation:** `src/image_encoder/core/` must remain free of `subprocess`, hardcoded binary paths, and third-party runtime imports. `src/image_encoder/cli/` must not import `sqlite3` or `LedgerRepository`.
3. **Immutable Originals & Non-Destruction:** Originals and `Blob`s (`SHA-256`) are never overwritten. Edits/optimizations create new `Blob`s connected via `Derivation` edges.
4. **Assurance Scope & Calibration Honesty:** `assurance_scope` remains `"structural_only"` and official profiles (`sdr_default`, `screenshot_ui`) remain `parameters_calibrated=False`, `min_savings_pct=None` until formally calibrated with a real corpus and approved ADR.
5. **Fail-Closed Perceptual Validation:** Missing `exiftool`/ICC, incompatible color domains, missing matrix tags on one side, HDR/BT.2020, or animated media must return `{}` with persistent warnings without failing Hard Gates.
6. **ADR Governance & Algorithmic ERs:** Significant architectural changes (DCI >= 1.5) require ADRs in `docs/adr/`. Agents are **strictly prohibited** from manually creating or forging `*-ER.md` files; use `spx adr archive`.
7. **Anti-Stub Invariant:** Complete physical implementations only; no permissive mocks masking runtime errors in production code.
8. **Strict Typing & Quality:** Production Python code must satisfy the project's Ruff, strict mypy, and pytest quality requirements. The timing and scope of validation are governed by Section 4; these checks are not required after every edit or intermediate commit.
9. **Zero Orphaned Servers:** Never leave background servers or temporary test directories active when finishing a turn.
10. **Linguistic Governance (Dual Consumption: PT-BR vs EN-US):**
    - **Human Consumption & Chat (PT-BR):** manuals, executive summaries, task reports, handoffs, and interactive chat.
    - **Agentic Consumption & Code (EN-US):** source code, tests, typing, API docstrings, commit messages, and agent-consumed artifacts.

---

## 3. Useful Commands Matrix

| Command | Description |
| :--- | :--- |
| `uv run --extra dev ruff check src/ tests/ scripts/calibrate_sdr.py` | Static analysis (`ruff`) |
| `uv run --extra dev mypy src/` | Strict typing (`mypy --strict`) |
| `uv run --extra dev pytest -q` | Automated test suite (`pytest`) |
| `uv run image-encoder doctor --format text` | Inspect Python, SQLite, and external tools |
| `spx adr archive --dry-run --workspace .` | Read-only ADR Janitor audit |
| `spx adr archive ADR-XXX --workspace .` | Archive completed ADR and generate `*-ER.md` |
| `spx sync` / `spx audit` | SynPraxis RAG sync and workspace audit |

---

## 4. Validation Cadence & Output Discipline

Validation is performed at the end of a **coherent implementation unit**, not automatically after every file edit, small modification, or intermediate commit.

1. **Batch by default:** Group related changes and run one consolidated validation pass when the approved implementation scope is complete.
2. **No per-edit or per-commit full suites:** Do not automatically run Ruff, mypy, the full pytest suite, builds, or equivalent broad checks after each modification or intermediate commit.
3. **Targeted checks only when justified:** During implementation, run a focused test or check only when needed to diagnose a concrete issue or to assess a specific material risk.
4. **Final validation:** At the end of the implementation unit, run the checks relevant to the changed scope. For production-code changes, this will normally include the applicable Ruff, mypy, and pytest checks; include build or integration checks only when relevant.
5. **Failure recovery:** When a check fails, diagnose and fix the issue, then rerun the failed check and the tests directly affected by the correction. Repeat the broader validation pass only when the correction materially affects wider behavior or a full rerun is needed to establish confidence.
6. **Documentation-only changes:** Do not run code-quality suites for documentation-only changes unless the change affects generated documentation, executable examples, tooling, or another testable behavior.
7. **Concise evidence:** Report the commands/checks run and a compact pass/fail summary. Do not paste extensive successful logs. For failures, include only the relevant error excerpts and diagnostic evidence.
8. **Do not bypass required gates:** This cadence does not authorize disabling or bypassing explicitly required repository, CI, branch-protection, or security checks. Avoid introducing additional per-commit full-suite execution where it is not required by the repository.

**Completion criterion:** The implementation unit is complete when its applicable final checks pass and no unresolved critical or material issue blocks the approved scope. Marginal refactors, speculative improvements, and cosmetic cleanup must not trigger extra validation cycles or reopen completed work; record worthwhile non-blocking items for a later cycle.

**Principle:** Validate sufficiently, at the right time. Do not turn every edit or commit into an independent testing cycle.

---

## 5. Reference Links

- [README.md](./README.md) · [USAGE.md](./USAGE.md) · [CHANGELOG.md](./CHANGELOG.md) · [docs/releases/v0.2.0.md](./docs/releases/v0.2.0.md) · [docs/governance/STATE.md](./docs/governance/STATE.md)
- [docs/DOCUMENTATION_MAP.md](./docs/DOCUMENTATION_MAP.md) · [docs/governance/tech-debt-registry.json](./docs/governance/tech-debt-registry.json)
