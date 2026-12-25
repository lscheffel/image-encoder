import { FolderOpen, FolderPlus, RefreshCw, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiClientError, type LoopbackApiClient } from "../../api/client";
import type { CatalogStatusData, RootEntry } from "../../api/contracts";
import { Panel, StatusBadge } from "../ui/primitives";

interface FeedbackState {
  tone: "operational" | "uncalibrated" | "non_operational" | "info";
  title: string;
  detail: string;
}

function describeApiError(err: unknown, fallback: string): FeedbackState {
  if (err instanceof ApiClientError) {
    if (err.code === "picker_unavailable") {
      return {
        tone: "uncalibrated",
        title: "Seletor nativo indisponível",
        detail: "Use o campo de caminho absoluto manual abaixo para autorizar uma pasta.",
      };
    }
    if (err.code === "picker_busy") {
      return {
        tone: "info",
        title: "Seletor já aberto",
        detail: "Conclua ou cancele o diálogo de seleção do sistema operacional antes de abrir outro.",
      };
    }
    if (err.code === "root_in_use") {
      const count = err.data?.active_operations_count;
      return {
        tone: "uncalibrated",
        title: "Raiz em uso — remoção bloqueada",
        detail:
          typeof count === "number"
            ? `Existem ${count} operação(ões) ativa(s) utilizando esta raiz. Aguarde a conclusão para removê-la.`
            : "Existem operações ativas utilizando esta raiz. Ela permanece registrada.",
      };
    }
    if (err.code === "permission_denied") {
      return {
        tone: "non_operational",
        title: "Permissão negada",
        detail: err.message,
      };
    }
    if (
      err.code === "relative_root_rejected" ||
      err.code === "path_not_found" ||
      err.code === "not_a_directory" ||
      err.code === "invalid_root" ||
      err.code === "unc_path_rejected" ||
      err.code === "drive_path_rejected" ||
      err.code === "path_traversal" ||
      err.code === "invalid_picker_output"
    ) {
      return {
        tone: "non_operational",
        title: `Caminho inválido (${err.code})`,
        detail: err.message,
      };
    }
    return {
      tone: "non_operational",
      title: `Erro (${err.code})`,
      detail: err.message,
    };
  }
  return {
    tone: "non_operational",
    title: fallback,
    detail: err instanceof Error ? err.message : "Falha inesperada de comunicação com o backend.",
  };
}

export function AcervoWorkspace({ apiClient }: { apiClient: LoopbackApiClient }) {
  const [roots, setRoots] = useState<RootEntry[]>([]);
  const [catalogStatus, setCatalogStatus] = useState<CatalogStatusData | null>(null);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [picking, setPicking] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [manualPath, setManualPath] = useState("");
  const [manualLabel, setManualLabel] = useState("");
  const [feedback, setFeedback] = useState<FeedbackState | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setCatalogError(null);
    const [rootsRes, statusRes] = await Promise.allSettled([
      apiClient.listRoots(),
      apiClient.getCatalogStatus(),
    ]);

    if (rootsRes.status === "fulfilled") {
      setRoots(rootsRes.value.roots);
    } else {
      setFeedback(describeApiError(rootsRes.reason, "Falha ao carregar raízes autorizadas"));
    }

    if (statusRes.status === "fulfilled") {
      setCatalogStatus(statusRes.value.data);
    } else {
      const err = statusRes.reason;
      setCatalogError(err instanceof Error ? err.message : "Falha ao consultar o catálogo.");
    }
    setLoading(false);
  }, [apiClient]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handlePickNative = async () => {
    setPicking(true);
    setFeedback(null);
    try {
      const result = await apiClient.pickRoot();
      if (result.status === "cancelled") {
        setFeedback({
          tone: "info",
          title: "Seleção cancelada",
          detail: "Nenhuma nova raiz foi adicionada.",
        });
      } else if (result.root) {
        await loadData();
        setFeedback({
          tone: "operational",
          title: result.already_registered ? "Raiz já autorizada" : "Raiz adicionada",
          detail: result.root.path,
        });
      }
    } catch (err) {
      setFeedback(describeApiError(err, "Falha ao abrir seletor nativo"));
    } finally {
      setPicking(false);
    }
  };

  const handleAddManual = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = manualPath.trim();
    if (!trimmed) {
      setFeedback({
        tone: "non_operational",
        title: "Caminho obrigatório",
        detail: "Informe o caminho absoluto de um diretório existente.",
      });
      return;
    }
    setSubmitting(true);
    setFeedback(null);
    try {
      const result = await apiClient.addRoot(trimmed, manualLabel.trim() || undefined);
      setManualPath("");
      setManualLabel("");
      await loadData();
      setFeedback({
        tone: "operational",
        title: result.already_registered ? "Raiz já autorizada" : "Raiz autorizada",
        detail: result.root.path,
      });
    } catch (err) {
      setFeedback(describeApiError(err, "Falha ao registrar raiz"));
    } finally {
      setSubmitting(false);
    }
  };

  const handleRemove = async (root: RootEntry) => {
    setRemovingId(root.root_id);
    setFeedback(null);
    try {
      await apiClient.removeRoot(root.root_id);
      setRoots((prev) => prev.filter((item) => item.root_id !== root.root_id));
      setFeedback({
        tone: "info",
        title: "Raiz removida da sessão",
        detail: `${root.path} (nenhum arquivo em disco foi apagado).`,
      });
    } catch (err) {
      setFeedback(describeApiError(err, "Falha ao remover raiz"));
    } finally {
      setRemovingId(null);
    }
  };

  const counts = catalogStatus?.counts;

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[var(--text-primary)]">
            Acervo
          </h1>
          <p className="mt-0.5 text-sm text-[var(--text-secondary)]">
            Catálogo fixo local e gerenciamento de raízes de imagens autorizadas pelo backend.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadData()}
          className="inline-flex items-center gap-1.5 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] px-2.5 py-1.5 text-xs text-[var(--text-primary)] hover:bg-[var(--surface-hover)]"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Atualizar
        </button>
      </div>

      {feedback && (
        <div
          role="status"
          data-testid="acervo-feedback"
          className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] px-3 py-2 text-xs"
        >
          <div className="flex items-center gap-2">
            <StatusBadge tone={feedback.tone} label={feedback.title} />
            <span className="text-[var(--text-secondary)]">{feedback.detail}</span>
          </div>
        </div>
      )}

      <Panel
        title="Catálogo Local Fixo"
        subtitle="GET /api/v1/catalog/status"
        actions={<StatusBadge tone={catalogError ? "non_operational" : "operational"} label={catalogError ? "indisponível" : "somente leitura"} />}
      >
        {catalogError ? (
          <p className="text-xs text-[var(--text-secondary)]">{catalogError}</p>
        ) : loading && !catalogStatus ? (
          <p className="text-xs text-[var(--text-muted)]">Consultando catálogo…</p>
        ) : catalogStatus ? (
          <div className="flex flex-col gap-2 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[var(--text-muted)]">Arquivo SQLite</span>
              <span className="font-mono text-[var(--text-primary)]">
                {String(catalogStatus.catalog_path ?? "configurado na inicialização")}
              </span>
            </div>
            {counts && Object.keys(counts).length > 0 && (
              <div className="grid grid-cols-2 gap-2 pt-1 sm:grid-cols-4">
                {Object.entries(counts).map(([key, value]) => (
                  <div
                    key={key}
                    className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-2.5 py-1.5"
                  >
                    <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                      {key}
                    </div>
                    <div className="font-mono text-sm font-semibold text-[var(--text-primary)]">
                      {value}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          <p className="text-xs text-[var(--text-muted)]">Sem dados de catálogo disponíveis.</p>
        )}
      </Panel>

      <Panel
        title="Raízes de Imagens Autorizadas"
        subtitle="GET /api/v1/roots · Autorização em memória (sessão atual)"
        actions={
          <button
            type="button"
            onClick={() => void handlePickNative()}
            disabled={picking}
            className="inline-flex items-center gap-1.5 rounded-[var(--radius-sm)] bg-[var(--accent-primary)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-on-accent)] disabled:opacity-60"
          >
            <FolderOpen className="h-3.5 w-3.5" aria-hidden="true" />
            {picking ? "Abrindo seletor…" : "Selecionar pasta nativa"}
          </button>
        }
      >
        {loading && roots.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]">Carregando raízes…</p>
        ) : roots.length === 0 ? (
          <div
            data-testid="acervo-empty-roots"
            className="rounded-[var(--radius-sm)] border border-dashed border-[var(--border-subtle)] bg-[var(--surface-canvas)] p-3 text-xs"
          >
            <div className="flex items-center gap-2">
              <StatusBadge tone="uncalibrated" label="no_authorized_roots" />
              <span className="font-medium text-[var(--text-primary)]">
                Nenhuma raiz de imagens autorizada
              </span>
            </div>
            <p className="mt-1.5 text-[var(--text-secondary)]">
              Operações que dependem do catálogo (como <code>dedup</code> e{" "}
              <code>archive --dry-run</code>) continuam disponíveis. Para{" "}
              <code>scan</code>, <code>ingest</code>, <code>encode</code> ou <code>handoff</code>,
              selecione ao menos uma pasta.
            </p>
          </div>
        ) : (
          <ul className="divide-y divide-[var(--border-subtle)]" data-testid="acervo-roots-list">
            {roots.map((root) => (
              <li
                key={root.root_id}
                className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-xs"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-medium text-[var(--text-primary)]">{root.label}</span>
                    <StatusBadge
                      tone={root.accessible ? "operational" : "non_operational"}
                      label={root.accessible ? "acessível" : "inacessível"}
                    />
                    <StatusBadge
                      tone="info"
                      label={root.source === "cli" ? "CLI · fixa" : "GUI"}
                    />
                    {root.resolved_from_symlink && <StatusBadge tone="info" label="symlink" />}
                    {root.redundant_under && <StatusBadge tone="uncalibrated" label="aninhada" />}
                    {root.active_leases > 0 && (
                      <StatusBadge
                        tone="uncalibrated"
                        label={`em uso (${root.active_leases})`}
                      />
                    )}
                  </div>
                  <div className="mt-0.5 truncate font-mono text-[11px] text-[var(--text-muted)]">
                    {root.path}
                  </div>
                </div>
                {root.removable ? (
                  <button
                    type="button"
                    aria-label={`Remover raiz ${root.label}`}
                    onClick={() => void handleRemove(root)}
                    disabled={removingId === root.root_id}
                    className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] px-2 py-1 text-[11px] text-[var(--text-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--text-primary)] disabled:opacity-50"
                  >
                    <Trash2 className="h-3 w-3" aria-hidden="true" />
                    Remover
                  </button>
                ) : (
                  <span className="font-mono text-[10px] text-[var(--text-muted)]">
                    definida na inicialização
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}

        <form
          onSubmit={(e) => void handleAddManual(e)}
          className="mt-4 flex flex-col gap-2 border-t border-[var(--border-subtle)] pt-3"
        >
          <div className="text-[11px] font-medium text-[var(--text-secondary)]">
            Alternativa manual (caminho absoluto validado no backend)
          </div>
          <div className="flex flex-wrap gap-2">
            <input
              type="text"
              aria-label="Caminho absoluto da raiz"
              value={manualPath}
              onChange={(e) => setManualPath(e.target.value)}
              placeholder="/caminho/absoluto/para/fotos"
              className="min-w-[220px] flex-1 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-2.5 py-1.5 font-mono text-xs text-[var(--text-primary)]"
            />
            <input
              type="text"
              aria-label="Rótulo opcional da raiz"
              value={manualLabel}
              onChange={(e) => setManualLabel(e.target.value)}
              placeholder="Rótulo (opcional)"
              className="w-40 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            />
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1.5 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--surface-hover)] disabled:opacity-60"
            >
              <FolderPlus className="h-3.5 w-3.5" aria-hidden="true" />
              {submitting ? "Adicionando…" : "Adicionar caminho"}
            </button>
          </div>
        </form>
      </Panel>
    </div>
  );
}
