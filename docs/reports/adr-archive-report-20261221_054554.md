# ADR Archive Janitor Report (20261221_054554)

## 1. Ações Requeridas (Anomalias Detectadas)

- READY_TO_GENERATE_ER: ADR-009 (Path: /home/loupan/projetosVS/image-encoder/docs/adr)
- UNRESOLVED_DEPENDENCY: ADR-008 depende de ADR-004 que ainda não possui ER consolidado.
- UNRESOLVED_DEPENDENCY: ADR-009 depende de ADR-006 que ainda não possui ER consolidado.
- UNRESOLVED_DEPENDENCY: ADR-009 depende de ADR-008 que ainda não possui ER consolidado.
- UNRESOLVED_DEPENDENCY: ADR-010 depende de ADR-004 que ainda não possui ER consolidado.
- UNRESOLVED_DEPENDENCY: ADR-010 depende de ADR-008 que ainda não possui ER consolidado.

## 2. Débitos Técnicos Registrados (tech-debt-registry.json)

| ID | Severidade | Domínio | Status | Mitigação | Descrição |
|----|------------|---------|--------|-----------|-----------|
| TD-001 | high | calibration | 🔴 OPEN | N/A | O sweep de calibração atual (scripts/calibrate_sdr.py) utiliza apenas corpus sintético exploratório (exploratory-sdr-8280d67014aea511). Os perfis oficiais sdr_default e screenshot_ui permanecem com parameters_calibrated=False, min_savings_pct=None e assurance_scope='structural_only'. |
| TD-002 | high | hdr-validation | 🔴 OPEN | N/A | O perfil hdr_strict permanece não operacional e bloqueado (fail-closed) por ausência de amostra real HEIC 10-bit HDR/Display P3 para validação ponta a ponta no encoder, ExifTool, FFprobe e Quality Gate. |
| TD-003 | medium | perceptual-metrics | 🔴 ACCEPTED_RISK | N/A | Métricas FFmpeg SSIM/PSNR/XPSNR são proxies objetivos complementares e não garantem equivalência perceptual universal. O provedor opera em modo fail-closed quando ExifTool/ICC ou tags de cor são incompatíveis ou ausentes. |
| TD-004 | medium | encoding | 🔴 OPEN | N/A | Observado empiricamente na Fase 5B Rev. 3: o encoder de produção produz AVIF yuv420p sem tag color_space explícita. Como o provedor perceptual da Rev. 3/4 é estritamente fail-closed, a comparação perceptual sobre essa saída sem tag é rejeitada com missing_color_space_one_side sem falhar Hard Gates. |
| TD-005 | medium | ingest-storage | 🔴 OPEN | N/A | A ingestão defensiva valida estabilidade de size/mtime e SHA-256, mas ainda não foi testada empiricamente contra arquivos online-only/placeholders do Google Drive Desktop sob sincronização ativa. |
| TD-006 | low | api-ui | 🔴 DEFERRED | N/A | A API HTTP local e interface Web enxuta para revisão visual A/B, fila de duplicatas e Purge Queue permanecem postergadas. A fronteira inicial é CLI JSON (Modelo B). |
| TD-007 | medium | platform-durability | 🔴 ACCEPTED_RISK | N/A | POSIX suporta fsync(dir_fd) após rename atômico; no Windows NTFS, o flush de metadados de diretório não possui equivalente idêntico garantido via Python stdlib. A promoção atômica usa os.replace() no mesmo volume e reconciliação via journal. |
| TD-008 | low | governance | 🔴 ACCEPTED_RISK | N/A | Defeito do gerador algorítmico adr-archive/audit.py (template v2.1.0 empacotado com skill v3.1.0): ADR-002-ER.md, ADR-003-ER.md, ADR-005-ER.md e o recém-gerado ADR-007-ER.md contêm links ./ADR-00X.md (em vez de ./archive/ADR-00X.md) e, nos casos 002/003/005, links para ./archive/ADR-00X-{BP,PI}.md inexistentes. Adicionalmente, ADRs em docs/adr/archive/ preservam slugs/caminhos históricos. Responsável upstream no SynPraxis ainda não confirmado; project-maintainers coordena o acompanhamento. |
| TD-009 | low | calibration-provenance | 🔴 OPEN | N/A | docs/reports/calibration/sdr-calibration-report.json foi gerado com git_dirty=True durante a execução da Fase 5B Rev. 3 (embora script_sha256 e corpus_id estejam gravados). Para proveniência estrita em eventual calibração oficial, uma reprodução em árvore limpa é necessária. |
| TD-010 | low | cold-archive | 🔴 DEFERRED | N/A | O image-encoder gera, verifica e reconcilia shards ZIP (STORE, ZIP64) e archive-manifest.jsonl localmente; o upload/download na nuvem TeraBox permanece manual. |
| TD-011 | low | ci-automation | 🔴 OPEN | N/A | O repositório não possui pipeline remoto automatizado para executar ruff check, mypy --strict e pytest em pull requests ou pushes. |


## 3. Débitos Técnicos Consolidados dos TODOs

> Tarefas pendentes extraídas dos TODOs (desduplicadas por similaridade, excluindo rascunhos e congeladas).

- **ADR-008**: **Pendência residual (não bloqueia 4B):** validação operacional de `hdr_strict` com amostra real HEIC 10-bit HDR (`ADR-001` congelada).
