import { ArrowRight } from "lucide-react";
import type { LoopbackApiClient } from "../../api/client";
import type { WorkspaceId } from "../../api/contracts";
import { Button } from "../ui/primitives";
import { AcervoWorkspace } from "./AcervoWorkspace";
import { InspectionWorkspace } from "./InspectionWorkspace";
import { OperationsWorkspace } from "./OperationsWorkspace";
import { SystemWorkspace } from "./SystemWorkspace";

interface WorkspaceGuidance {
  title: string;
  summary: string;
  tips: string[];
  nextAction?: {
    label: string;
    target: WorkspaceId;
  };
}

const WORKSPACE_GUIDANCE: Record<WorkspaceId, WorkspaceGuidance> = {
  acervo: {
    title: "Acervo e pastas",
    summary:
      "Acompanhe o resumo do catálogo local e gerencie as pastas autorizadas apenas para esta sessão.",
    tips: [
      "Autorizar uma pasta não inicia varreduras automaticamente.",
      "Remover uma raiz retira o acesso da sessão sem apagar arquivos em disco.",
    ],
    nextAction: { label: "Ir para Operações", target: "operacoes" },
  },
  operacoes: {
    title: "Execução e progresso",
    summary:
      "Submeta varreduras, ingestão, deduplicação, conversão ou arquivamento e acompanhe o status ao vivo.",
    tips: [
      "Use dry-run para simular antes de executar alterações em lote.",
      "O cancelamento cooperativo só é exibido quando suportado pela operação e antes da promoção final.",
    ],
    nextAction: { label: "Ir para Inspeção", target: "inspecao" },
  },
  inspecao: {
    title: "Revisão e handoffs",
    summary:
      "Analise itens que exigem revisão manual, consulte derivações paginadas e crie handoffs explícitos.",
    tips: [
      "Alertas de integridade e reason codes são exibidos de forma literal.",
      "Simulações de handoff (dry-run) não gravam manifestos nem criam registros para consulta posterior.",
    ],
    nextAction: { label: "Voltar ao Acervo", target: "acervo" },
  },
  sistema: {
    title: "Diagnóstico e governança",
    summary:
      "Verifique ferramentas externas instaladas, capacidades do ambiente e perfis declarativos de inspeção.",
    tips: [
      "Os detalhes técnicos completos de calibração e escopo permanecem disponíveis nesta área.",
      "O perfil HDR permanece não operacional até validação com corpus real.",
    ],
    nextAction: { label: "Voltar ao Acervo", target: "acervo" },
  },
};

export function WorkspaceView({
  workspace,
  apiClient,
  onNavigate,
}: {
  workspace: WorkspaceId;
  apiClient: LoopbackApiClient;
  onNavigate?: (workspace: WorkspaceId) => void;
}) {
  if (workspace === "acervo") {
    return <AcervoWorkspace apiClient={apiClient} onNavigate={onNavigate} />;
  }
  if (workspace === "operacoes") {
    return <OperationsWorkspace apiClient={apiClient} />;
  }
  if (workspace === "inspecao") {
    return <InspectionWorkspace apiClient={apiClient} />;
  }
  return <SystemWorkspace apiClient={apiClient} />;
}

export function ContextSummaryPanel({
  workspace,
  onNavigate,
}: {
  workspace: WorkspaceId;
  onNavigate?: (workspace: WorkspaceId) => void;
}) {
  const guidance = WORKSPACE_GUIDANCE[workspace];
  return (
    <div className="flex flex-col gap-3.5" data-testid="context-guidance">
      <div>
        <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
          Guia rápido
        </h2>
        <p className="mt-1.5 text-sm font-medium text-[var(--text-primary)]">{guidance.title}</p>
        <p className="mt-1 text-xs leading-relaxed text-[var(--text-secondary)]">
          {guidance.summary}
        </p>
      </div>

      <ul className="space-y-2 border-t border-[var(--border-subtle)] pt-3 text-xs leading-relaxed text-[var(--text-secondary)]">
        {guidance.tips.map((tip) => (
          <li key={tip} className="rounded-[var(--radius-sm)] bg-[var(--surface-canvas)] px-2.5 py-2">
            {tip}
          </li>
        ))}
      </ul>

      {guidance.nextAction && onNavigate && (
        <div className="border-t border-[var(--border-subtle)] pt-3">
          <Button
            variant="secondary"
            size="sm"
            className="w-full justify-between"
            onClick={() => onNavigate(guidance.nextAction!.target)}
          >
            <span>{guidance.nextAction.label}</span>
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
        </div>
      )}

      <p className="border-t border-[var(--border-subtle)] pt-3 text-[11px] leading-relaxed text-[var(--text-muted)]">
        Atalhos: <kbd className="rounded bg-[var(--surface-canvas)] px-1 font-mono">Ctrl+K</kbd>{" "}
        para comandos ou <kbd className="rounded bg-[var(--surface-canvas)] px-1 font-mono">1</kbd>–
        <kbd className="rounded bg-[var(--surface-canvas)] px-1 font-mono">4</kbd> entre áreas.
      </p>
    </div>
  );
}
