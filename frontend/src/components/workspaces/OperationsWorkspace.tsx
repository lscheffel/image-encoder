import { Ban, Play, RefreshCw, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiClientError, type LoopbackApiClient } from "../../api/client";
import {
  CURRENT_GOVERNANCE_SNAPSHOT,
  TERMINAL_JOB_STATES,
  type OperationKind,
  type OperationStatus,
  type ProgressEvent,
  type RootEntry,
} from "../../api/contracts";
import { Button, Input, Panel, StatusBadge, type StatusTone } from "../ui/primitives";

const OPERATION_KINDS: Array<{ id: OperationKind; label: string; summary: string }> = [
  { id: "scan", label: "Scan", summary: "Inventário read-only de uma raiz autorizada." },
  { id: "ingest", label: "Ingest", summary: "Ingestão defensiva IN → WORK → OUT." },
  { id: "dedup", label: "Dedup", summary: "Detecção exata SHA-256 (catalog-only)." },
  { id: "encode", label: "Encode", summary: "Batch encode declarativo (structural_only, não calibrado)." },
  { id: "archive", label: "Archive", summary: "Planejamento ou criação de shards ZIP STORE." },
];

interface StreamNotice {
  tone: StatusTone;
  label: string;
  detail: string;
}

interface EventLogEntry {
  key: string;
  seq: number | null;
  event: ProgressEvent;
}

function stateTone(state: OperationStatus["state"]): StatusTone {
  if (state === "completed") return "operational";
  if (state === "failed") return "blocked";
  if (state === "cancelled") return "uncalibrated";
  return "info";
}

function isDeterminateProgress(
  status: OperationStatus | null,
  event: ProgressEvent | null
): event is ProgressEvent & { current: number; total: number } {
  return (
    status !== null &&
    status.progress_granularity === "per_item" &&
    event !== null &&
    event.determinate === true &&
    typeof event.current === "number" &&
    typeof event.total === "number" &&
    event.total > 0 &&
    event.current >= 0
  );
}

export function OperationsWorkspace({ apiClient }: { apiClient: LoopbackApiClient }) {
  const [roots, setRoots] = useState<RootEntry[]>([]);
  const [kind, setKind] = useState<OperationKind>("scan");

  // Operation-specific form fields matching exact backend payloads (app.py::_build_operation_runner).
  const [dryRun, setDryRun] = useState(true);
  const [scanRootDir, setScanRootDir] = useState("");
  const [scanVolumeId, setScanVolumeId] = useState("");

  const [ingestInDir, setIngestInDir] = useState("");
  const [ingestWorkDir, setIngestWorkDir] = useState("");
  const [ingestOutDir, setIngestOutDir] = useState("");

  const [encodePlanPath, setEncodePlanPath] = useState("");
  const [encodeSourceRoot, setEncodeSourceRoot] = useState("");
  const [encodeWorkRoot, setEncodeWorkRoot] = useState("");
  const [encodeDestRoot, setEncodeDestRoot] = useState("");
  const [encodeJournalDir, setEncodeJournalDir] = useState("");
  const [encodeIsResume, setEncodeIsResume] = useState(false);

  const [archiveDir, setArchiveDir] = useState("");

  // Active / recovered operation state.
  const [activeStatus, setActiveStatus] = useState<OperationStatus | null>(null);
  const [eventLog, setEventLog] = useState<EventLogEntry[]>([]);
  const [latestProgress, setLatestProgress] = useState<ProgressEvent | null>(null);
  const [streamActive, setStreamActive] = useState(false);
  const [streamNotice, setStreamNotice] = useState<StreamNotice | null>(null);
  const [feedback, setFeedback] = useState<StreamNotice | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [recoverOpId, setRecoverOpId] = useState("");

  const abortRef = useRef<AbortController | null>(null);
  const seenSeqsRef = useRef<Set<number>>(new Set());
  const lastSeqRef = useRef<number>(0);

  const stopStream = useCallback(() => {
    if (abortRef.current !== null) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    setStreamActive(false);
  }, []);

  // Cleanup SSE stream on unmount without cancelling the backend job.
  useEffect(() => {
    return () => {
      if (abortRef.current !== null) {
        abortRef.current.abort();
        abortRef.current = null;
      }
    };
  }, []);

  // Load authorized roots purely for convenience/hints; backend PathGuard remains sole authority.
  useEffect(() => {
    let active = true;
    apiClient
      .listRoots()
      .then((res) => {
        if (!active) return;
        setRoots(res.roots);
      })
      .catch(() => {
        // Non-fatal: manual entry stays available and backend validates authoritatively.
      });
    return () => {
      active = false;
    };
  }, [apiClient]);

  const refreshAuthoritativeStatus = useCallback(
    async (operationId: string): Promise<OperationStatus | null> => {
      try {
        const status = await apiClient.getOperationStatus(operationId);
        setActiveStatus(status);
        return status;
      } catch (err) {
        const detail =
          err instanceof ApiClientError
            ? `${err.code}: ${err.message}`
            : err instanceof Error
              ? err.message
              : "Falha ao consultar status da operação.";
        setFeedback({ tone: "blocked", label: "Erro ao consultar status", detail });
        return null;
      }
    },
    [apiClient]
  );

  const attachStream = useCallback(
    async (operationId: string, options: { resetLog: boolean }) => {
      stopStream();
      if (options.resetLog) {
        seenSeqsRef.current = new Set();
        lastSeqRef.current = 0;
        setEventLog([]);
        setLatestProgress(null);
      }
      setStreamNotice(null);

      const controller = new AbortController();
      abortRef.current = controller;
      setStreamActive(true);

      let receivedSessionExpired = false;
      let receivedShutdown = false;

      try {
        await apiClient.streamOperationEvents(operationId, {
          lastEventId: lastSeqRef.current > 0 ? lastSeqRef.current : null,
          signal: controller.signal,
          onEvent: (ev) => {
            if (ev.type === "progress") {
              if (ev.seq !== null) {
                if (seenSeqsRef.current.has(ev.seq)) return;
                seenSeqsRef.current.add(ev.seq);
                if (ev.seq > lastSeqRef.current) lastSeqRef.current = ev.seq;
              }
              setLatestProgress(ev.event);
              setEventLog((prev) => [
                ...prev,
                {
                  key: ev.seq !== null ? `seq-${ev.seq}` : `unseq-${prev.length}`,
                  seq: ev.seq,
                  event: ev.event,
                },
              ]);
              return;
            }
            if (ev.type === "truncated") {
              setStreamNotice({
                tone: "uncalibrated",
                label: "Buffer SSE truncado",
                detail: `Eventos anteriores à sequência ${ev.truncated_before_seq} foram descartados pelo buffer.`,
              });
              return;
            }
            if (ev.type === "session_expired") {
              receivedSessionExpired = true;
              apiClient.clearSession();
              setStreamNotice({
                tone: "blocked",
                label: "Sessão expirada",
                detail: `${ev.code}: ${ev.message}`,
              });
              return;
            }
            if (ev.type === "shutdown") {
              receivedShutdown = true;
              setStreamNotice({
                tone: "uncalibrated",
                label: "Servidor em encerramento",
                detail: `Stream encerrado (${ev.reason}).`,
              });
              return;
            }
            setStreamNotice({
              tone: "uncalibrated",
              label: "Evento SSE malformado",
              detail: `Ignorado evento '${ev.rawEvent}'.`,
            });
          },
        });
      } catch (err) {
        if (controller.signal.aborted) {
          return;
        }
        const detail =
          err instanceof ApiClientError
            ? `${err.code}: ${err.message}`
            : err instanceof Error
              ? err.message
              : "Conexão SSE interrompida.";
        setStreamNotice({
          tone: "uncalibrated",
          label: "Stream SSE desconectado",
          detail: `${detail} Use Reconectar para retomar com Last-Event-ID.`,
        });
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null;
          setStreamActive(false);
        }
      }

      // Never infer terminal success from a closed SSE connection (GUI5-STATE-001).
      if (!receivedSessionExpired && !receivedShutdown && !controller.signal.aborted) {
        await refreshAuthoritativeStatus(operationId);
      }
    },
    [apiClient, refreshAuthoritativeStatus, stopStream]
  );

  const validateAndBuildPayload = (): { ok: true; submit: () => Promise<void> } | { ok: false; error: string } => {
    if (kind === "dedup") {
      return {
        ok: true,
        submit: async () => {
          const res = await apiClient.submitOperation("dedup", { dry_run: dryRun });
          await onSubmitted(res);
        },
      };
    }

    if (kind === "archive") {
      if (!dryRun && !archiveDir.trim()) {
        return { ok: false, error: "archive_dir é obrigatório quando dry_run está desativado." };
      }
      const payload = dryRun ? { dry_run: true } : { dry_run: false, archive_dir: archiveDir.trim() };
      return {
        ok: true,
        submit: async () => {
          const res = await apiClient.submitOperation("archive", payload);
          await onSubmitted(res);
        },
      };
    }

    if (kind === "scan") {
      if (!scanRootDir.trim()) {
        return { ok: false, error: "root_dir é obrigatório para scan." };
      }
      const payload = {
        root_dir: scanRootDir.trim(),
        dry_run: dryRun,
        ...(scanVolumeId.trim() ? { volume_id: scanVolumeId.trim() } : {}),
      };
      return {
        ok: true,
        submit: async () => {
          const res = await apiClient.submitOperation("scan", payload);
          await onSubmitted(res);
        },
      };
    }

    if (kind === "ingest") {
      if (!ingestInDir.trim() || !ingestWorkDir.trim() || !ingestOutDir.trim()) {
        return { ok: false, error: "in_dir, work_dir e out_dir são obrigatórios para ingest." };
      }
      const payload = {
        in_dir: ingestInDir.trim(),
        work_dir: ingestWorkDir.trim(),
        out_dir: ingestOutDir.trim(),
        dry_run: dryRun,
      };
      return {
        ok: true,
        submit: async () => {
          const res = await apiClient.submitOperation("ingest", payload);
          await onSubmitted(res);
        },
      };
    }

    if (
      !encodePlanPath.trim() ||
      !encodeSourceRoot.trim() ||
      !encodeWorkRoot.trim() ||
      !encodeDestRoot.trim() ||
      !encodeJournalDir.trim()
    ) {
      return {
        ok: false,
        error:
          "plan_path, source_root, work_root, dest_root e journal_dir são obrigatórios para encode.",
      };
    }
    const payload = {
      plan_path: encodePlanPath.trim(),
      source_root: encodeSourceRoot.trim(),
      work_root: encodeWorkRoot.trim(),
      dest_root: encodeDestRoot.trim(),
      journal_dir: encodeJournalDir.trim(),
      is_resume: encodeIsResume,
    };
    return {
      ok: true,
      submit: async () => {
        const res = await apiClient.submitOperation("encode", payload);
        await onSubmitted(res);
      },
    };
  };

  const onSubmitted = async (res: {
    operation_id: string;
    kind: OperationKind;
    state: OperationStatus["state"];
    cancellable: boolean;
    progress_granularity: OperationStatus["progress_granularity"];
  }) => {
    const initial: OperationStatus = {
      operation_id: res.operation_id,
      kind: res.kind,
      state: res.state,
      cancellable: res.cancellable,
      progress_granularity: res.progress_granularity,
      created_at: "",
      started_at: null,
      finished_at: null,
      cancellation_requested: false,
      promotion_active: false,
      result: null,
      error: null,
    };
    setActiveStatus(initial);
    setRecoverOpId(res.operation_id);
    setFeedback({
      tone: "info",
      label: "Operação submetida",
      detail: `${res.kind} (${res.operation_id}) · ${res.progress_granularity}`,
    });
    await attachStream(res.operation_id, { resetLog: true });
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) return;
    setFeedback(null);
    const built = validateAndBuildPayload();
    if (!built.ok) {
      setFeedback({ tone: "non_operational", label: "Validação", detail: built.error });
      return;
    }
    setSubmitting(true);
    try {
      await built.submit();
    } catch (err) {
      const detail =
        err instanceof ApiClientError
          ? `${err.code}: ${err.message}`
          : err instanceof Error
            ? err.message
            : "Falha ao submeter operação.";
      setFeedback({ tone: "blocked", label: "Falha na submissão", detail });
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancel = async () => {
    if (!activeStatus || cancelling) return;
    setCancelling(true);
    setFeedback(null);
    try {
      const res = await apiClient.cancelOperation(activeStatus.operation_id, "cancelled_via_gui");
      setActiveStatus(res);
      if (res.already_terminal) {
        setFeedback({
          tone: "info",
          label: "Operação já finalizada",
          detail: `Estado atual: ${res.state}.`,
        });
      } else if (res.cancellation_accepted) {
        setFeedback({
          tone: "uncalibrated",
          label: "Cancelamento solicitado",
          detail: "Aguardando encerramento cooperativo antes da promoção.",
        });
      }
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.code === "cancellation_deferred_promotion_active") {
          setFeedback({
            tone: "uncalibrated",
            label: "Promoção ativa — não interrompível",
            detail:
              "A promoção durável já foi iniciada; o cancelamento foi adiado e não pode interrompê-la.",
          });
          await refreshAuthoritativeStatus(activeStatus.operation_id);
        } else if (err.code === "cancellation_not_supported") {
          setFeedback({
            tone: "non_operational",
            label: "Cancelamento não suportado",
            detail: err.message,
          });
          await refreshAuthoritativeStatus(activeStatus.operation_id);
        } else {
          setFeedback({ tone: "blocked", label: err.code, detail: err.message });
        }
      } else {
        setFeedback({
          tone: "blocked",
          label: "Falha ao cancelar",
          detail: err instanceof Error ? err.message : "Erro inesperado.",
        });
      }
    } finally {
      setCancelling(false);
    }
  };

  const handleRecover = async () => {
    const trimmed = recoverOpId.trim();
    if (!trimmed) return;
    setFeedback(null);
    const status = await refreshAuthoritativeStatus(trimmed);
    if (status && !TERMINAL_JOB_STATES.has(status.state)) {
      await attachStream(trimmed, { resetLog: activeStatus?.operation_id !== trimmed });
    }
  };

  const isTerminal = activeStatus !== null && TERMINAL_JOB_STATES.has(activeStatus.state);
  const canShowCancel =
    activeStatus !== null && activeStatus.cancellable && !isTerminal;
  const determinate = isDeterminateProgress(activeStatus, latestProgress);
  const pct = determinate
    ? Math.min(100, Math.round((latestProgress.current / latestProgress.total) * 100))
    : null;
  const preflightConsequential = kind === "encode" || !dryRun;

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[var(--text-primary)]">
            Operações
          </h1>
          <p className="mt-0.5 text-sm text-[var(--text-secondary)]">
            Submissão explícita, progresso SSE ao vivo e cancelamento cooperativo.
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <StatusBadge tone="uncalibrated" label={CURRENT_GOVERNANCE_SNAPSHOT.assurance_scope} />
          <StatusBadge tone="uncalibrated" label="calibrated: false" />
          <StatusBadge tone="non_operational" label="hdr_strict: non_operational" />
        </div>
      </div>

      {feedback && (
        <div
          role="status"
          data-testid="operations-feedback"
          className="flex flex-wrap items-center gap-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] px-3 py-2 text-xs"
        >
          <StatusBadge tone={feedback.tone} label={feedback.label} />
          <span className="text-[var(--text-secondary)]">{feedback.detail}</span>
        </div>
      )}

      <Panel
        title="Nova Operação"
        subtitle="POST /api/v1/operations/{kind} · Autorização validada pelo PathGuard no backend"
      >
        <div className="mb-3 flex flex-wrap gap-1.5" role="tablist" aria-label="Tipo de operação">
          {OPERATION_KINDS.map((item) => (
            <Button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={kind === item.id}
              size="sm"
              variant={kind === item.id ? "primary" : "secondary"}
              onClick={() => setKind(item.id)}
            >
              {item.label}
            </Button>
          ))}
        </div>

        <p className="mb-3 text-xs text-[var(--text-muted)]">
          {OPERATION_KINDS.find((k) => k.id === kind)?.summary}
        </p>

        {roots.length > 0 && kind !== "dedup" && (
          <div className="mb-3 flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
            <span>Raízes autorizadas:</span>
            {roots.map((r) => (
              <button
                key={r.root_id}
                type="button"
                onClick={() => {
                  if (kind === "scan") setScanRootDir(r.path);
                  else if (kind === "archive") setArchiveDir(r.path);
                }}
                className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              >
                {r.path}
              </button>
            ))}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-2.5 text-xs">
          {kind === "scan" && (
            <div className="grid gap-2 sm:grid-cols-2">
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)]">root_dir</span>
                <Input
                  aria-label="root_dir"
                  value={scanRootDir}
                  onChange={(e) => setScanRootDir(e.target.value)}
                  placeholder="/caminho/raiz/autorizada"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)]">volume_id (opcional)</span>
                <Input
                  aria-label="volume_id"
                  value={scanVolumeId}
                  onChange={(e) => setScanVolumeId(e.target.value)}
                  placeholder="VOL_LOCAL"
                />
              </label>
            </div>
          )}

          {kind === "ingest" && (
            <div className="grid gap-2 sm:grid-cols-3">
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)]">in_dir</span>
                <Input
                  aria-label="in_dir"
                  value={ingestInDir}
                  onChange={(e) => setIngestInDir(e.target.value)}
                  placeholder="/raiz/in"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)]">work_dir</span>
                <Input
                  aria-label="work_dir"
                  value={ingestWorkDir}
                  onChange={(e) => setIngestWorkDir(e.target.value)}
                  placeholder="/raiz/work"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)]">out_dir</span>
                <Input
                  aria-label="out_dir"
                  value={ingestOutDir}
                  onChange={(e) => setIngestOutDir(e.target.value)}
                  placeholder="/raiz/out"
                />
              </label>
            </div>
          )}

          {kind === "archive" && !dryRun && (
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">archive_dir</span>
              <Input
                aria-label="archive_dir"
                value={archiveDir}
                onChange={(e) => setArchiveDir(e.target.value)}
                placeholder="/raiz/archive"
              />
            </label>
          )}

          {kind === "encode" && (
            <div className="flex flex-col gap-2">
              <div className="grid gap-2 sm:grid-cols-2">
                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)]">plan_path</span>
                  <Input
                    aria-label="plan_path"
                    value={encodePlanPath}
                    onChange={(e) => setEncodePlanPath(e.target.value)}
                    placeholder="/raiz/encode-plan.json"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)]">source_root</span>
                  <Input
                    aria-label="source_root"
                    value={encodeSourceRoot}
                    onChange={(e) => setEncodeSourceRoot(e.target.value)}
                    placeholder="/raiz/source"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)]">work_root</span>
                  <Input
                    aria-label="work_root"
                    value={encodeWorkRoot}
                    onChange={(e) => setEncodeWorkRoot(e.target.value)}
                    placeholder="/raiz/work"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)]">dest_root</span>
                  <Input
                    aria-label="dest_root"
                    value={encodeDestRoot}
                    onChange={(e) => setEncodeDestRoot(e.target.value)}
                    placeholder="/raiz/dest"
                  />
                </label>
                <label className="flex flex-col gap-1 sm:col-span-2">
                  <span className="text-[var(--text-secondary)]">journal_dir</span>
                  <Input
                    aria-label="journal_dir"
                    value={encodeJournalDir}
                    onChange={(e) => setEncodeJournalDir(e.target.value)}
                    placeholder="/raiz/journal"
                  />
                </label>
              </div>
              <label className="inline-flex items-center gap-2 text-[var(--text-secondary)]">
                <input
                  type="checkbox"
                  checked={encodeIsResume}
                  onChange={(e) => setEncodeIsResume(e.target.checked)}
                />
                <span>is_resume (retomar plano existente)</span>
              </label>
            </div>
          )}

          {kind !== "encode" && (
            <label className="inline-flex items-center gap-2 text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={dryRun}
                onChange={(e) => setDryRun(e.target.checked)}
              />
              <span>dry_run (simulação sem gravação)</span>
            </label>
          )}

          <div
            data-testid="operations-preflight"
            className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-2.5 py-2"
          >
            <span className="text-[11px] text-[var(--text-secondary)]">
              {preflightConsequential
                ? `Execução efetiva de "${kind}" (não é dry-run).`
                : `Modo simulação (dry_run=true) para "${kind}".`}
            </span>
            <Button type="submit" variant="primary" size="sm" disabled={submitting}>
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              {submitting ? "Submetendo…" : "Submeter operação"}
            </Button>
          </div>
        </form>
      </Panel>

      <Panel
        title="Acompanhamento e Recuperação"
        subtitle="GET /api/v1/operations/{op_id} · SSE /events (Last-Event-ID)"
      >
        <div className="mb-3 flex flex-wrap gap-2">
          <Input
            aria-label="operation_id para recuperação"
            className="max-w-xs font-mono text-xs"
            value={recoverOpId}
            onChange={(e) => setRecoverOpId(e.target.value)}
            placeholder="operation_id"
          />
          <Button type="button" size="sm" onClick={() => void handleRecover()}>
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            Consultar / Reconectar
          </Button>
        </div>

        {streamNotice && (
          <div
            data-testid="operations-stream-notice"
            className="mb-3 flex flex-wrap items-center gap-2 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-2.5 py-2 text-xs"
          >
            <StatusBadge tone={streamNotice.tone} label={streamNotice.label} />
            <span className="text-[var(--text-secondary)]">{streamNotice.detail}</span>
          </div>
        )}

        {activeStatus ? (
          <div className="flex flex-col gap-3 text-xs" data-testid="operations-status-panel">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-mono font-medium text-[var(--text-primary)]">
                  {activeStatus.kind}
                </span>
                <span className="font-mono text-[11px] text-[var(--text-muted)]">
                  {activeStatus.operation_id}
                </span>
                <StatusBadge tone={stateTone(activeStatus.state)} label={activeStatus.state} />
                <StatusBadge tone="info" label={activeStatus.progress_granularity} />
                {activeStatus.promotion_active && (
                  <StatusBadge tone="uncalibrated" label="promotion_active" />
                )}
                {activeStatus.cancellation_requested && (
                  <StatusBadge tone="uncalibrated" label="cancellation_requested" />
                )}
                {streamActive && <StatusBadge tone="operational" label="SSE conectado" />}
              </div>

              <div className="flex items-center gap-1.5">
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void refreshAuthoritativeStatus(activeStatus.operation_id)}
                >
                  <RefreshCw className="h-3 w-3" aria-hidden="true" />
                  Status
                </Button>
                {canShowCancel && (
                  <Button
                    type="button"
                    size="sm"
                    variant="danger"
                    disabled={cancelling}
                    onClick={() => void handleCancel()}
                  >
                    <Ban className="h-3 w-3" aria-hidden="true" />
                    {cancelling ? "Cancelando…" : "Cancelar"}
                  </Button>
                )}
              </div>
            </div>

            {determinate && pct !== null ? (
              <div data-testid="operations-progress-determinate" className="flex flex-col gap-1">
                <div className="flex justify-between text-[11px] text-[var(--text-secondary)]">
                  <span>{latestProgress.message}</span>
                  <span className="font-mono">
                    {latestProgress.current}/{latestProgress.total} ({pct}%)
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--surface-canvas)]">
                  <div
                    className="h-full bg-[var(--accent-primary)] transition-all"
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            ) : (
              <div
                data-testid="operations-progress-indeterminate"
                className="text-[11px] text-[var(--text-muted)]"
              >
                {latestProgress
                  ? `${latestProgress.stage}: ${latestProgress.message}`
                  : activeStatus.progress_granularity === "terminal_only"
                    ? "Progresso granular indisponível (terminal_only); aguardando estado terminal."
                    : "Aguardando eventos de progresso do backend…"}
              </div>
            )}

            {activeStatus.error && (
              <div className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--status-blocked-bg)] px-2.5 py-1.5 font-mono text-[11px] text-[var(--status-blocked-fg)]">
                {activeStatus.error}
              </div>
            )}

            {activeStatus.result && (
              <div
                data-testid="operations-result"
                className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] p-2.5 font-mono text-[11px] text-[var(--text-secondary)]"
              >
                <div>
                  ok={String(activeStatus.result.ok)} · exit_code=
                  {activeStatus.result.exit_code} · dry_run=
                  {String(activeStatus.result.dry_run)}
                </div>
                {activeStatus.result.warnings.length > 0 && (
                  <div className="mt-1 text-[var(--status-uncalibrated-fg)]">
                    warnings: {activeStatus.result.warnings.join("; ")}
                  </div>
                )}
              </div>
            )}

            {eventLog.length > 0 && (
              <ul
                data-testid="operations-event-log"
                className="max-h-40 divide-y divide-[var(--border-subtle)] overflow-y-auto rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-2.5 py-1 font-mono text-[11px]"
              >
                {eventLog.map((entry) => (
                  <li key={entry.key} className="flex items-center justify-between gap-2 py-1">
                    <span className="text-[var(--text-primary)]">
                      {entry.seq !== null ? `#${entry.seq} ` : ""}
                      [{entry.event.state}] {entry.event.message}
                    </span>
                    <span className="text-[var(--text-muted)]">{entry.event.stage}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          <p className="text-xs text-[var(--text-muted)]">
            Nenhuma operação ativa. Submeta uma operação ou informe um <code>operation_id</code>.
          </p>
        )}
      </Panel>
    </div>
  );
}
