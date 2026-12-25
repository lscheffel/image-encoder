# ADR Archive Janitor Report (20261225_015652)

## 1. Ações Requeridas (Anomalias Detectadas)

Nenhuma ação corretiva necessária. Repositório higienizado.


## 2. Débitos Técnicos Registrados (tech-debt-registry.json)

| ID | Severidade | Domínio | Status | Mitigação | Descrição |
|----|------------|---------|--------|-----------|-----------|
| TD-001 | high | calibration | 🔴 OPEN | N/A | O corpus oficial v1.1 possui 18 CAMERA_ORIGINAL e o ciclo M1-A.3c preservou v1.2-candidate com 21 amostras utilizáveis em piloto (2 excluídas para regressão: CORPUS-V12-0002/0003; GAP_420_SRGB residual). Os perfis oficiais sdr_default e screenshot_ui permanecem com parameters_calibrated=False, min_savings_pct=None e assurance_scope='structural_only'. |
| TD-002 | high | hdr-validation | 🔴 OPEN | N/A | O perfil hdr_strict permanece não operacional e bloqueado (fail-closed) por ausência de amostra real HEIC 10-bit HDR/Display P3 para validação ponta a ponta no encoder, ExifTool, FFprobe e Quality Gate. |
| TD-003 | medium | perceptual-metrics | 🔴 ACCEPTED_RISK | N/A | Métricas FFmpeg SSIM/PSNR/XPSNR são proxies objetivos complementares e não garantem equivalência perceptual universal. O provedor opera em modo fail-closed quando ExifTool/ICC ou tags de cor são incompatíveis ou ausentes. |
| TD-004 | medium | encoding | 🟢 RESOLVED | ADR-010 | Observado empiricamente na Fase 5B Rev. 3 e corrigido em ADR-010 Rev. 5: FfmpegEncoderAdapter agora sonda a origem via ffprobe e emite tags SDR explícitas apenas quando conhecidas (ou bt709/tv para fontes RGB/GBR SDR), nunca inventando matriz para YCbCr sem tag nem emitindo tags SDR em HDR/BT.2020. |
| TD-005 | medium | ingest-storage | 🔴 OPEN | N/A | A ingestão defensiva valida estabilidade de size/mtime e SHA-256, mas ainda não foi testada empiricamente contra arquivos online-only/placeholders do Google Drive Desktop sob sincronização ativa. |
| TD-006 | low | api-ui | 🟡 IN_PROGRESS | N/A | Implementação da API HTTP loopback mínima (ADR-011 / DEC-012: FastAPI + Uvicorn em extra opcional [web]) e GUI Web Standalone MVP. Explicitamente excluídos: comparação visual A/B, Purge Queue destrutiva, exposição em LAN e alterações no Host Adapter CLI JSON do image-rotation. |
| TD-007 | medium | platform-durability | 🔴 ACCEPTED_RISK | N/A | POSIX suporta fsync(dir_fd) após rename atômico; no Windows NTFS, o flush de metadados de diretório não possui equivalente idêntico garantido via Python stdlib. A promoção atômica usa os.replace() no mesmo volume e reconciliação via journal. |
| TD-008 | low | governance | 🔴 ACCEPTED_RISK | N/A | Defeito do gerador algorítmico adr-archive/audit.py (template v2.1.0 empacotado com skill v3.1.0): ADR-002-ER.md, ADR-003-ER.md, ADR-005-ER.md e o recém-gerado ADR-007-ER.md contêm links ./ADR-00X.md (em vez de ./archive/ADR-00X.md) e, nos casos 002/003/005, links para ./archive/ADR-00X-{BP,PI}.md inexistentes. Adicionalmente, ADRs em docs/adr/archive/ preservam slugs/caminhos históricos. Responsável upstream no SynPraxis ainda não confirmado; project-maintainers coordena o acompanhamento. |
| TD-009 | low | calibration-provenance | 🔴 OPEN | N/A | docs/reports/calibration/sdr-calibration-report.json foi gerado com git_dirty=True durante a execução da Fase 5B Rev. 3 (embora script_sha256 e corpus_id estejam gravados). Para proveniência estrita em eventual calibração oficial, uma reprodução em árvore limpa é necessária. |
| TD-010 | low | cold-archive | 🔴 DEFERRED | N/A | O image-encoder gera, verifica e reconcilia shards ZIP (STORE, ZIP64) e archive-manifest.jsonl localmente; o upload/download na nuvem TeraBox permanece manual. |
| TD-011 | low | ci-automation | 🔴 OPEN | N/A | O repositório não possui pipeline remoto automatizado para executar ruff check, mypy --strict e pytest em pull requests ou pushes. |


## 3. Débitos Técnicos Consolidados dos TODOs

> Tarefas pendentes extraídas dos TODOs (desduplicadas por similaridade, excluindo rascunhos e congeladas).

- **ADR-011**: Conectar `ProgressCallback` nos demais serviços longos (`ingest`, `dedup`, `archive`, `catalog`) e no `cli/main.py` (`stderr`).
- **ADR-011**: Estender `CancellationToken` aos demais serviços de lote (`ingest`, `dedup`, `archive`) quando necessário para `GUI-5`.
- **ADR-011**: Encerrar e arquivar via `spx adr archive ADR-011 --workspace .` (aguarda decisão sobre os 2 itens abertos da Fase 1 e adjudicação independente; proibido gerar `ADR-011-ER.md` manualmente).
