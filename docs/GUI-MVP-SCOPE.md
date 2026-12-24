# GUI — Escopo Mínimo Viável (`MVP`) vs Funcionalidades Posteriores

- **Referências:** [`GUI-ARCHITECTURE-ADJUDICATION.md`](./GUI-ARCHITECTURE-ADJUDICATION.md) · [`GUI-IMPLEMENTATION-ROADMAP.md`](./GUI-IMPLEMENTATION-ROADMAP.md) · [`ADR-011`](./adr/ADR-011.md)
- **Propósito:** delimitar estritamente o que entra na primeira versão utilizável da GUI Web Standalone, evitando *scope creep* antes da estabilização operacional e de `M1`.

---

## 1. Dentro do Escopo do `MVP` (`GUI-1`..`GUI-6`)

### 1.1 Infraestrutura & Segurança
- Servidor loopback local (`127.0.0.1:0`, porta efêmera) iniciado via `image-encoder serve --catalog <path> --root <path>`.
- Proteção contra DNS rebinding (`Host` allowlist), `Origin` estrito, bootstrap único (`bootstrap_nonce`), cookie `ie_session_id` (`HttpOnly; SameSite=Strict`) + `X-Session-Token` em memória JS e `PathGuard`.
- Shutdown gracioso aguardando conclusão atômica caso exista `promotion_intent` ativo.

### 1.2 Workspaces Iniciais (4 áreas)
1. **Sistema:** saída real de `doctor`, disponibilidade de ferramentas (`ffmpeg`, `ffprobe`, `exiftool`, `avifenc`), perfis e fingerprints, status explícito de invariantes (`assurance_scope="structural_only"`, `parameters_calibrated=false`, `hdr_strict` `non_operational`).
2. **Acervo:** métricas agregadas (`catalog_status`) e listagem paginada read-only (`list_assets`) com filtros básicos e consulta de derivações (`list_derivations`).
3. **Operações:** disparo explícito de `catalog.scan`, `ingest`, `dedup`, `encode` e `archive`; progresso ao vivo via SSE (`ProgressEvent` honesto com `determinate`); cancelamento cooperativo com indicação clara de adiamento pós-`promotion_intent`.
4. **Inspeção:** fila `list_review_queue` (`review_required` + motivos + `warnings[]`) e leitura/criação básica de `handoff` (`create`/`status`), sem repasse de credenciais.

### 1.3 Shell & UX Mínima
- `AppShell` persistente de 5 slots alinhado ao *Darkroom Studio* (`image-rotation`).
- Temas `darkroom`, `midnight` e `light` via tokens semânticos OKLCH.
- `CommandPalette` e navegação acessível por teclado.

---

## 2. Explicitamente Fora do `MVP` (Fases Posteriores)

| Item | Justificativa de Adiamento |
| :--- | :--- |
| Revisão visual A/B lado a lado (split/loupe/histograma) | Complexidade gráfica alta; não exigida para validar fluxos operacionais e fila `review_required` |
| *Purge Queue* destrutiva / remoção de originais | Viola o princípio conservador enquanto `M1` e empacotamento final não estão estabilizados |
| Suporte operacional HDR 10-bit PQ/HLG (`hdr_strict`) | Bloqueado por `TD-002` e `ADR-009/DEC-011` (`OPEN`); manter fail-closed |
| Controles de calibração ou promoção automática de perfis | Proibido enquanto `parameters_calibrated=false` e `min_savings_pct=null` |
| Exposição em LAN / `0.0.0.0` / autenticação multi-usuário | Rejeitado por segurança (`ADR-011/DEC-011`) |
| Pacote UI compartilhado entre `image-encoder` e `image-rotation` | Alto custo de coordenação prematuro; manter repositórios desacoplados |
| Substituição do Host Adapter CLI JSON no `image-rotation` | Viola `ADR-009/DEC-014`; manter Modelo B intacto |

---

## 3. Regras de Apresentação de Estado (Anti-Falso-Verde)

- **`operational`:** recurso ativo e verificado (ex.: catálogo, dedup, preservação ICC seletiva SDR via `avifenc`).
- **`uncalibrated`:** executável com opt-in explícito, mas sem limiares oficiais calibrados (ex.: `sdr_default`, `screenshot_ui`, `assurance_scope="structural_only"`).
- **`non_operational`:** bloqueado fail-closed por falta de validação empírica (ex.: `hdr_strict`).
- **`blocked` / `review_required`:** requer atenção explícita do usuário; exibir `warnings[]` e `reason_codes[]` literais.
