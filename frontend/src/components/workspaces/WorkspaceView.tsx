import type { WorkspaceId } from "../../api/contracts";
import { CURRENT_GOVERNANCE_SNAPSHOT } from "../../api/contracts";
import { Panel, StatusBadge } from "../ui/primitives";

interface WorkspaceMeta {
  heading: string;
  tagline: string;
  milestone: string;
  cards: Array<{
    title: string;
    subtitle: string;
    badge: { tone: "operational" | "uncalibrated" | "non_operational" | "info"; label: string };
    details: string;
  }>;
}

const WORKSPACE_CONTENT: Record<WorkspaceId, WorkspaceMeta> = {
  acervo: {
    heading: "Acervo",
    tagline: "Inventário read-only, ativos paginados e linhagem de derivações (DAG).",
    milestone: "Integração de dados programada para GUI-4",
    cards: [
      {
        title: "Catálogo Local",
        subtitle: "GET /api/v1/catalog/status & /assets",
        badge: { tone: "info", label: "GUI-4" },
        details:
          "Paginação keyset read-only (per_page_read_snapshot) sobre SQLite WAL. Nenhuma consulta de dados foi conectada neste marco GUI-3.",
      },
      {
        title: "Derivações & Originais",
        subtitle: "GET /api/v1/catalog/derivations",
        badge: { tone: "operational", label: "imutável" },
        details:
          "Originais (SHA-256) nunca são sobrescritos. Edições e otimizações geram novos blobs ligados por arestas de derivação.",
      },
    ],
  },
  operacoes: {
    heading: "Operações",
    tagline: "Orquestração de lotes com progresso SSE e cancelamento cooperativo.",
    milestone: "Execução ao vivo programada para GUI-5",
    cards: [
      {
        title: "Batch Encode",
        subtitle: "POST /api/v1/operations/encode",
        badge: { tone: "uncalibrated", label: "uncalibrated" },
        details:
          "Suporta cancelamento cooperativo antes de promotion_intent e progresso granular por item (per_item). Após promotion_intent, a promoção conclui atomicamente.",
      },
      {
        title: "Scan · Ingest · Dedup · Archive",
        subtitle: "Operações não canceláveis no estágio atual",
        badge: { tone: "non_operational", label: "terminal_only" },
        details:
          "Cancelamento retorna HTTP 409 (cancellation_not_supported) e progresso é emitido apenas no evento terminal até evolução em GUI-5.",
      },
    ],
  },
  inspecao: {
    heading: "Inspeção",
    tagline: "Fila de revisão (review_required), avisos explícitos e handoff.",
    milestone: "Fluxos interativos programados para GUI-6",
    cards: [
      {
        title: "Fila review_required",
        subtitle: "GET /api/v1/inspection/review-queue",
        badge: { tone: "uncalibrated", label: "structural_only" },
        details:
          "Itens com warnings[] ou review_required nunca são apresentados como sucesso genérico. Sem comparação visual A/B ou Purge Queue neste MVP.",
      },
      {
        title: "Handoff Contextual",
        subtitle: "POST /api/v1/handoff",
        badge: { tone: "info", label: "GUI-6" },
        details:
          "Integração desacoplada sem compartilhamento de SQLite ou credenciais de sessão com o image-rotation.",
      },
    ],
  },
  sistema: {
    heading: "Sistema",
    tagline: "Diagnóstico local (doctor), perfis declarativos e invariantes de governança.",
    milestone: "Leitura ao vivo programada para GUI-4",
    cards: [
      {
        title: "Escopo de Garantia",
        subtitle: `assurance_scope = "${CURRENT_GOVERNANCE_SNAPSHOT.assurance_scope}"`,
        badge: { tone: "uncalibrated", label: "não calibrado" },
        details:
          "parameters_calibrated = false e min_savings_pct = null. Nenhuma promoção automática de limiares ou controles de calibração estão ativos.",
      },
      {
        title: "Perfil hdr_strict",
        subtitle: "HEIC 10-bit PQ/HLG / Display P3",
        badge: { tone: "non_operational", label: "non_operational" },
        details:
          "Bloqueado fail-closed até validação empírica com corpus real (TD-002 / ADR-009 DEC-011 abertos).",
      },
    ],
  },
};

export function WorkspaceView({ workspace }: { workspace: WorkspaceId }) {
  const meta = WORKSPACE_CONTENT[workspace];
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[var(--text-primary)]">
            {meta.heading}
          </h1>
          <p className="mt-0.5 text-sm text-[var(--text-secondary)]">{meta.tagline}</p>
        </div>
        <StatusBadge tone="info" label={meta.milestone} />
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        {meta.cards.map((card) => (
          <Panel
            key={card.title}
            title={card.title}
            subtitle={card.subtitle}
            actions={<StatusBadge tone={card.badge.tone} label={card.badge.label} />}
          >
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">{card.details}</p>
          </Panel>
        ))}
      </div>
    </div>
  );
}

export function ContextSummaryPanel({ workspace }: { workspace: WorkspaceId }) {
  return (
    <div className="flex flex-col gap-3">
      <h2 className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
        Contexto
      </h2>
      <div className="rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] p-2.5 text-xs">
        <div className="flex items-center justify-between">
          <span className="text-[var(--text-muted)]">Workspace</span>
          <span className="font-mono text-[var(--text-primary)]">{workspace}</span>
        </div>
        <div className="mt-1.5 flex items-center justify-between">
          <span className="text-[var(--text-muted)]">Sessão</span>
          <span className="font-mono text-[var(--text-secondary)]">memória JS (GUI-4+)</span>
        </div>
      </div>

      <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
        <h3 className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
          Invariantes Ativos
        </h3>
        <div className="flex flex-wrap gap-1.5">
          <StatusBadge tone="uncalibrated" label="structural_only" />
          <StatusBadge tone="uncalibrated" label="calibrated: false" />
          <StatusBadge tone="non_operational" label="hdr_strict: off" />
        </div>
        <p className="text-[11px] leading-relaxed text-[var(--text-muted)]">
          Use <kbd className="rounded bg-[var(--surface-canvas)] px-1 font-mono">Ctrl+K</kbd> ou
          as teclas <kbd className="rounded bg-[var(--surface-canvas)] px-1 font-mono">1</kbd>–
          <kbd className="rounded bg-[var(--surface-canvas)] px-1 font-mono">4</kbd> para navegar
          entre os workspaces.
        </p>
      </div>
    </div>
  );
}
