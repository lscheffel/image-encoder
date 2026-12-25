import type { LoopbackApiClient } from "../../api/client";
import type { WorkspaceId } from "../../api/contracts";
import { StatusBadge } from "../ui/primitives";
import { AcervoWorkspace } from "./AcervoWorkspace";
import { InspectionWorkspace } from "./InspectionWorkspace";
import { OperationsWorkspace } from "./OperationsWorkspace";
import { SystemWorkspace } from "./SystemWorkspace";

export function WorkspaceView({
  workspace,
  apiClient,
}: {
  workspace: WorkspaceId;
  apiClient: LoopbackApiClient;
}) {
  if (workspace === "acervo") {
    return <AcervoWorkspace apiClient={apiClient} />;
  }
  if (workspace === "operacoes") {
    return <OperationsWorkspace apiClient={apiClient} />;
  }
  if (workspace === "inspecao") {
    return <InspectionWorkspace apiClient={apiClient} />;
  }
  return <SystemWorkspace apiClient={apiClient} />;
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
          <span className="font-mono text-[var(--text-secondary)]">memória JS (loopback)</span>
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
