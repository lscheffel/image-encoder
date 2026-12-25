import { GitBranch, RefreshCw, Search, Send } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiClientError, type LoopbackApiClient } from "../../api/client";
import type {
  DerivationItem,
  HandoffStatusData,
  ReviewQueueItem,
  RootEntry,
} from "../../api/contracts";
import { Button, Input, Panel, StatusBadge, type StatusTone } from "../ui/primitives";

interface FeedbackState {
  tone: StatusTone;
  label: string;
  detail: string;
}

function formatApiError(err: unknown, fallback: string): string {
  if (err instanceof ApiClientError) {
    return `${err.code}: ${err.message}`;
  }
  return err instanceof Error ? err.message : fallback;
}

export function InspectionWorkspace({ apiClient }: { apiClient: LoopbackApiClient }) {
  const [roots, setRoots] = useState<RootEntry[]>([]);

  // --- A. Review queue state ---
  const [rqItems, setRqItems] = useState<ReviewQueueItem[]>([]);
  const [rqNextCursor, setRqNextCursor] = useState<string | null>(null);
  const [rqTotalEstimate, setRqTotalEstimate] = useState<number | null>(null);
  const [rqLoading, setRqLoading] = useState(true);
  const [rqError, setRqError] = useState<string | null>(null);
  const [rqProfileFilter, setRqProfileFilter] = useState("");
  const [rqReasonFilter, setRqReasonFilter] = useState("");

  // --- B. Derivations state ---
  const [drvItems, setDrvItems] = useState<DerivationItem[]>([]);
  const [drvNextCursor, setDrvNextCursor] = useState<string | null>(null);
  const [drvTotalEstimate, setDrvTotalEstimate] = useState<number | null>(null);
  const [drvLoading, setDrvLoading] = useState(false);
  const [drvError, setDrvError] = useState<string | null>(null);
  const [drvAssetFilter, setDrvAssetFilter] = useState("");

  // --- C. Handoff state (explicit user action only; no auto-creation on mount) ---
  const [handoffRoot, setHandoffRoot] = useState("");
  const [requestIdInput, setRequestIdInput] = useState("");
  const [assetIdInput, setAssetIdInput] = useState("");
  const [sourcePathInput, setSourcePathInput] = useState("");
  const [sourceShaInput, setSourceShaInput] = useState("");
  const [requestedOpsInput, setRequestedOpsInput] = useState("rotate_check");
  const [dryRun, setDryRun] = useState(true);
  const [handoffSubmitting, setHandoffSubmitting] = useState(false);
  const [handoffResult, setHandoffResult] = useState<{
    data: HandoffStatusData;
    summary: Record<string, unknown>;
    dry_run: boolean;
  } | null>(null);
  const [handoffFeedback, setHandoffFeedback] = useState<FeedbackState | null>(null);

  const [lookupRequestId, setLookupRequestId] = useState("");
  const [lookupRoot, setLookupRoot] = useState("");
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupResult, setLookupResult] = useState<{
    data: HandoffStatusData;
    summary: Record<string, unknown>;
  } | null>(null);
  const [lookupError, setLookupError] = useState<string | null>(null);

  const loadReviewQueue = useCallback(
    async (options?: { cursor?: string; append?: boolean; profile_id?: string; reason?: string }) => {
      setRqLoading(true);
      setRqError(null);
      try {
        const res = await apiClient.getReviewQueue({
          profile_id: (options?.profile_id ?? rqProfileFilter).trim() || undefined,
          reason: (options?.reason ?? rqReasonFilter).trim() || undefined,
          cursor: options?.cursor,
        });
        const page = res.data;
        setRqItems((prev) => (options?.append ? [...prev, ...page.items] : page.items));
        setRqNextCursor(page.next_cursor ?? null);
        setRqTotalEstimate(page.total_estimate ?? null);
      } catch (err) {
        setRqError(formatApiError(err, "Falha ao carregar fila review_required."));
      } finally {
        setRqLoading(false);
      }
    },
    [apiClient, rqProfileFilter, rqReasonFilter]
  );

  const loadDerivations = useCallback(
    async (options?: { cursor?: string; append?: boolean; asset_id?: string }) => {
      setDrvLoading(true);
      setDrvError(null);
      try {
        const res = await apiClient.getDerivations({
          asset_id: (options?.asset_id ?? drvAssetFilter).trim() || undefined,
          cursor: options?.cursor,
        });
        const page = res.data;
        setDrvItems((prev) => (options?.append ? [...prev, ...page.items] : page.items));
        setDrvNextCursor(page.next_cursor ?? null);
        setDrvTotalEstimate(page.total_estimate ?? null);
      } catch (err) {
        setDrvError(formatApiError(err, "Falha ao consultar derivações."));
      } finally {
        setDrvLoading(false);
      }
    },
    [apiClient, drvAssetFilter]
  );

  // Initial read-only loads only (zero mutations on mount).
  useEffect(() => {
    void loadReviewQueue({ append: false });
    let active = true;
    apiClient
      .listRoots()
      .then((res) => {
        if (active) setRoots(res.roots);
      })
      .catch(() => {
        // Non-fatal: manual entry remains available and backend PathGuard validates authoritatively.
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiClient]);

  const handleInspectAssetDerivations = (assetId: string) => {
    setDrvAssetFilter(assetId);
    setAssetIdInput(assetId);
    void loadDerivations({ asset_id: assetId, append: false });
  };

  const handleCreateHandoff = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (handoffSubmitting) return;
    setHandoffFeedback(null);
    setHandoffResult(null);

    const ops = requestedOpsInput
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    if (!handoffRoot.trim()) {
      setHandoffFeedback({
        tone: "non_operational",
        label: "Validação",
        detail: "handoff_root é obrigatório.",
      });
      return;
    }
    if (!sourcePathInput.trim()) {
      setHandoffFeedback({
        tone: "non_operational",
        label: "Validação",
        detail: "source_path é obrigatório.",
      });
      return;
    }
    if (!assetIdInput.trim()) {
      setHandoffFeedback({
        tone: "non_operational",
        label: "Validação",
        detail: "image_encoder_asset_id é obrigatório.",
      });
      return;
    }
    if (!sourceShaInput.trim()) {
      setHandoffFeedback({
        tone: "non_operational",
        label: "Validação",
        detail: "source_blob_sha256 é obrigatório.",
      });
      return;
    }
    if (ops.length === 0) {
      setHandoffFeedback({
        tone: "non_operational",
        label: "Validação",
        detail: "Informe ao menos uma operação em requested_ops.",
      });
      return;
    }

    setHandoffSubmitting(true);
    try {
      const res = await apiClient.createHandoff({
        handoff_root: handoffRoot.trim(),
        ...(requestIdInput.trim() ? { request_id: requestIdInput.trim() } : {}),
        image_encoder_asset_id: assetIdInput.trim(),
        source_path: sourcePathInput.trim(),
        source_blob_sha256: sourceShaInput.trim(),
        requested_ops: ops,
        dry_run: dryRun,
      });
      setHandoffResult({ data: res.data, summary: res.summary, dry_run: res.dry_run });
      const createdId =
        typeof res.summary.request_id === "string"
          ? res.summary.request_id
          : typeof res.data.request_id === "string"
            ? res.data.request_id
            : "";
      const isEffectiveCreate = !res.dry_run && res.ok;
      if (isEffectiveCreate && createdId) {
        setLookupRequestId(createdId);
        setLookupRoot(handoffRoot.trim());
      }
      setHandoffFeedback({
        tone: res.ok ? (res.dry_run ? "info" : "operational") : "blocked",
        label: res.dry_run
          ? "Simulação concluída (não persistida)"
          : "Handoff criado",
        detail: createdId
          ? res.dry_run
            ? `Prévia request_id=${createdId} (nenhum manifesto handoff.json foi gravado).`
            : `request_id=${createdId}`
          : `exit_code=${res.exit_code}`,
      });
    } catch (err) {
      setHandoffFeedback({
        tone: "blocked",
        label: "Falha no handoff",
        detail: formatApiError(err, "Erro ao criar handoff."),
      });
    } finally {
      setHandoffSubmitting(false);
    }
  };

  const handleLookupStatus = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setLookupError(null);
    setLookupResult(null);
    if (!lookupRequestId.trim() || !lookupRoot.trim()) {
      setLookupError("request_id e handoff_root são obrigatórios.");
      return;
    }
    setLookupLoading(true);
    try {
      const res = await apiClient.getHandoffStatus(lookupRequestId.trim(), lookupRoot.trim());
      setLookupResult({ data: res.data, summary: res.summary });
    } catch (err) {
      setLookupError(formatApiError(err, "Falha ao consultar status do handoff."));
    } finally {
      setLookupLoading(false);
    }
  };

  const parsedOpsPreview = requestedOpsInput
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[var(--text-primary)]">
            Inspeção
          </h1>
          <p className="mt-0.5 text-sm text-[var(--text-secondary)]">
            Fila review_required, consulta de derivações e handoff explícito (sem dispatch/cancel/return).
          </p>
        </div>
        <Button
          type="button"
          size="sm"
          onClick={() => void loadReviewQueue({ append: false })}
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Atualizar fila
        </Button>
      </div>

      {/* A. Review Queue */}
      <Panel
        title="Fila de Revisão (review_required)"
        subtitle="GET /api/v1/inspection/review-queue"
        actions={
          rqTotalEstimate !== null ? (
            <StatusBadge tone="uncalibrated" label={`total_estimate: ${rqTotalEstimate}`} />
          ) : undefined
        }
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void loadReviewQueue({ append: false });
          }}
          className="mb-3 flex flex-wrap gap-2 text-xs"
        >
          <Input
            aria-label="Filtrar por profile_id"
            className="max-w-[180px]"
            value={rqProfileFilter}
            onChange={(e) => setRqProfileFilter(e.target.value)}
            placeholder="profile_id (ex.: sdr_default)"
          />
          <Input
            aria-label="Filtrar por reason"
            className="max-w-[220px]"
            value={rqReasonFilter}
            onChange={(e) => setRqReasonFilter(e.target.value)}
            placeholder="reason code exato"
          />
          <Button type="submit" size="sm">
            <Search className="h-3.5 w-3.5" aria-hidden="true" />
            Filtrar
          </Button>
        </form>

        {rqError ? (
          <div
            data-testid="review-queue-error"
            className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--status-blocked-bg)] px-2.5 py-2 text-xs text-[var(--status-blocked-fg)]"
          >
            {rqError}
          </div>
        ) : rqLoading && rqItems.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]" data-testid="review-queue-loading">
            Carregando fila de revisão…
          </p>
        ) : rqItems.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]" data-testid="review-queue-empty">
            Nenhum item retornado para os filtros informados.
          </p>
        ) : (
          <div className="flex flex-col gap-2">
            <ul
              data-testid="review-queue-list"
              className="divide-y divide-[var(--border-subtle)] text-xs"
            >
              {rqItems.map((item) => (
                <li key={item.evaluation_id} className="flex flex-col gap-1.5 py-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono font-medium text-[var(--text-primary)]">
                        {item.evaluation_id}
                      </span>
                      <span className="font-mono text-[11px] text-[var(--text-muted)]">
                        asset: {item.asset_id}
                      </span>
                      <StatusBadge tone="info" label={item.profile_id} />
                      {item.assurance_scope && (
                        <StatusBadge tone="uncalibrated" label={item.assurance_scope} />
                      )}
                      {item.parameters_calibrated === false && (
                        <StatusBadge tone="uncalibrated" label="calibrated: false" />
                      )}
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => handleInspectAssetDerivations(item.asset_id)}
                    >
                      <GitBranch className="h-3 w-3" aria-hidden="true" />
                      Ver derivações
                    </Button>
                  </div>

                  {item.reason_codes && item.reason_codes.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1">
                      <span className="text-[10px] text-[var(--text-muted)]">reason_codes:</span>
                      {item.reason_codes.map((code) => (
                        <code
                          key={code}
                          className="rounded bg-[var(--surface-canvas)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-primary)]"
                        >
                          {code}
                        </code>
                      ))}
                    </div>
                  )}

                  {item.warnings && item.warnings.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1">
                      <span className="text-[10px] text-[var(--text-muted)]">warnings:</span>
                      {item.warnings.map((w, idx) => (
                        <code
                          key={`${item.evaluation_id}-w-${idx}`}
                          className="rounded bg-[var(--status-uncalibrated-bg)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--status-uncalibrated-fg)]"
                        >
                          {w}
                        </code>
                      ))}
                    </div>
                  )}

                  {item.evaluated_at && (
                    <div className="font-mono text-[10px] text-[var(--text-muted)]">
                      evaluated_at: {item.evaluated_at}
                    </div>
                  )}
                </li>
              ))}
            </ul>
            {rqNextCursor && (
              <div>
                <Button
                  type="button"
                  size="sm"
                  disabled={rqLoading}
                  onClick={() => void loadReviewQueue({ cursor: rqNextCursor, append: true })}
                >
                  Carregar mais (review_queue)
                </Button>
              </div>
            )}
          </div>
        )}
      </Panel>

      {/* B. Derivations */}
      <Panel
        title="Derivações"
        subtitle="GET /api/v1/catalog/derivations (lista cronológica; sem arestas fabricadas)"
        actions={
          drvTotalEstimate !== null ? (
            <StatusBadge tone="info" label={`total_estimate: ${drvTotalEstimate}`} />
          ) : undefined
        }
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void loadDerivations({ append: false });
          }}
          className="mb-3 flex flex-wrap gap-2 text-xs"
        >
          <Input
            aria-label="Filtrar derivações por asset_id"
            className="max-w-xs font-mono text-xs"
            value={drvAssetFilter}
            onChange={(e) => setDrvAssetFilter(e.target.value)}
            placeholder="asset_id"
          />
          <Button type="submit" size="sm">
            <Search className="h-3.5 w-3.5" aria-hidden="true" />
            Consultar derivações
          </Button>
        </form>

        {drvError ? (
          <div
            data-testid="derivations-error"
            className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--status-blocked-bg)] px-2.5 py-2 text-xs text-[var(--status-blocked-fg)]"
          >
            {drvError}
          </div>
        ) : drvLoading && drvItems.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]">Consultando derivações…</p>
        ) : drvItems.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]" data-testid="derivations-empty">
            Nenhuma derivação carregada. Informe um asset_id ou clique em Consultar derivações.
          </p>
        ) : (
          <div className="flex flex-col gap-2">
            <ul
              data-testid="derivations-list"
              className="divide-y divide-[var(--border-subtle)] font-mono text-[11px]"
            >
              {drvItems.map((drv) => (
                <li key={drv.derivation_id} className="flex flex-col gap-1 py-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-medium text-[var(--text-primary)]">
                      {drv.derivation_id}
                    </span>
                    <span className="text-[var(--text-muted)]">asset: {drv.asset_id}</span>
                    {drv.kind && <StatusBadge tone="info" label={drv.kind} />}
                    {drv.tool && (
                      <StatusBadge
                        tone="operational"
                        label={drv.tool_version ? `${drv.tool} ${drv.tool_version}` : drv.tool}
                      />
                    )}
                  </div>
                  {drv.fallback_reason && (
                    <div className="text-[var(--status-uncalibrated-fg)]">
                      fallback_reason: {drv.fallback_reason}
                    </div>
                  )}
                  {drv.created_at && (
                    <div className="text-[10px] text-[var(--text-muted)]">
                      created_at: {drv.created_at}
                    </div>
                  )}
                </li>
              ))}
            </ul>
            {drvNextCursor && (
              <div>
                <Button
                  type="button"
                  size="sm"
                  disabled={drvLoading}
                  onClick={() => void loadDerivations({ cursor: drvNextCursor, append: true })}
                >
                  Carregar mais (derivações)
                </Button>
              </div>
            )}
          </div>
        )}
      </Panel>

      {/* C. Explicit Handoff (create + status only) */}
      <Panel
        title="Handoff Contextual"
        subtitle="POST /api/v1/handoff · GET /api/v1/handoff/{request_id} (sem dispatch/cancel/return)"
      >
        {roots.length > 0 && (
          <div className="mb-3 flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
            <span>Raízes autorizadas (PathGuard valida no backend):</span>
            {roots.map((r) => (
              <button
                key={r.root_id}
                type="button"
                onClick={() => {
                  setHandoffRoot(r.path);
                  if (!lookupRoot) setLookupRoot(r.path);
                }}
                className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              >
                {r.path}
              </button>
            ))}
          </div>
        )}

        <form onSubmit={(e) => void handleCreateHandoff(e)} className="flex flex-col gap-2 text-xs">
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">handoff_root</span>
              <Input
                aria-label="handoff_root"
                value={handoffRoot}
                onChange={(e) => setHandoffRoot(e.target.value)}
                placeholder="/raiz/handoff"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">request_id (opcional)</span>
              <Input
                aria-label="request_id"
                value={requestIdInput}
                onChange={(e) => setRequestIdInput(e.target.value)}
                placeholder="auto (UUIDv7)"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">image_encoder_asset_id</span>
              <Input
                aria-label="image_encoder_asset_id"
                value={assetIdInput}
                onChange={(e) => setAssetIdInput(e.target.value)}
                placeholder="asset_id"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">source_path</span>
              <Input
                aria-label="source_path"
                value={sourcePathInput}
                onChange={(e) => setSourcePathInput(e.target.value)}
                placeholder="/raiz/source/imagem.jpg"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">source_blob_sha256</span>
              <Input
                aria-label="source_blob_sha256"
                value={sourceShaInput}
                onChange={(e) => setSourceShaInput(e.target.value)}
                placeholder="sha256 hex"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">requested_ops (separadas por vírgula)</span>
              <Input
                aria-label="requested_ops"
                value={requestedOpsInput}
                onChange={(e) => setRequestedOpsInput(e.target.value)}
                placeholder="rotate_check"
              />
            </label>
          </div>

          <label className="inline-flex items-center gap-2 text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={dryRun}
              onChange={(e) => setDryRun(e.target.checked)}
            />
            <span>dry_run (simulação sem gravação de staging)</span>
          </label>

          <div
            data-testid="handoff-preflight"
            className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-2.5 py-2"
          >
            <span className="text-[11px] text-[var(--text-secondary)]">
              {dryRun ? "Simulação (dry_run=true)" : "Criação efetiva"} · ops:{" "}
              {parsedOpsPreview.join(", ") || "nenhuma"}
            </span>
            <Button type="submit" variant="primary" size="sm" disabled={handoffSubmitting}>
              <Send className="h-3.5 w-3.5" aria-hidden="true" />
              {handoffSubmitting ? "Enviando…" : "Criar handoff"}
            </Button>
          </div>
        </form>

        {handoffFeedback && (
          <div
            data-testid="handoff-feedback"
            className="mt-2 flex flex-wrap items-center gap-2 text-xs"
          >
            <StatusBadge tone={handoffFeedback.tone} label={handoffFeedback.label} />
            <span className="text-[var(--text-secondary)]">{handoffFeedback.detail}</span>
          </div>
        )}

        {handoffResult && (
          <div
            data-testid="handoff-result"
            className="mt-2 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] p-2.5 font-mono text-[11px] text-[var(--text-secondary)]"
          >
            {typeof handoffResult.summary.request_id === "string" && (
              <div>request_id: {handoffResult.summary.request_id}</div>
            )}
            {typeof handoffResult.summary.state === "string" && (
              <div>state: {handoffResult.summary.state}</div>
            )}
            <div>dry_run: {String(handoffResult.dry_run)}</div>
            {handoffResult.dry_run && (
              <div className="text-[var(--text-muted)]">
                Simulação não persistida — nenhum handoff.json foi gravado.
              </div>
            )}
          </div>
        )}

        <form
          onSubmit={(e) => void handleLookupStatus(e)}
          className="mt-4 flex flex-wrap gap-2 border-t border-[var(--border-subtle)] pt-3 text-xs"
        >
          <Input
            aria-label="request_id para consulta"
            className="max-w-xs font-mono text-xs"
            value={lookupRequestId}
            onChange={(e) => setLookupRequestId(e.target.value)}
            placeholder="request_id"
          />
          <Input
            aria-label="handoff_root para consulta"
            className="max-w-xs font-mono text-xs"
            value={lookupRoot}
            onChange={(e) => setLookupRoot(e.target.value)}
            placeholder="handoff_root"
          />
          <Button type="submit" size="sm" disabled={lookupLoading}>
            <Search className="h-3.5 w-3.5" aria-hidden="true" />
            Consultar status
          </Button>
        </form>

        {lookupError && (
          <div
            data-testid="handoff-lookup-error"
            className="mt-2 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--status-blocked-bg)] px-2.5 py-1.5 text-xs text-[var(--status-blocked-fg)]"
          >
            {lookupError}
          </div>
        )}

        {lookupResult && (
          <div
            data-testid="handoff-lookup-result"
            className="mt-2 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] p-2.5 font-mono text-[11px] text-[var(--text-secondary)]"
          >
            {typeof lookupResult.summary.request_id === "string" && (
              <div>request_id: {lookupResult.summary.request_id}</div>
            )}
            {typeof lookupResult.summary.state === "string" && (
              <div>state: {lookupResult.summary.state}</div>
            )}
          </div>
        )}
      </Panel>
    </div>
  );
}
