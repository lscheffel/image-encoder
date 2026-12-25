import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LoopbackApiClient, parseSseFrame } from "./api/client";
import type { OperationStatus } from "./api/contracts";
import { OperationsWorkspace } from "./components/workspaces/OperationsWorkspace";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function sseResponse(frames: string[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const frame of frames) {
        controller.enqueue(encoder.encode(frame));
      }
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

function makeBaseStatus(overrides: Partial<OperationStatus> = {}): OperationStatus {
  return {
    operation_id: "op-1",
    kind: "encode",
    cancellable: true,
    progress_granularity: "per_item",
    state: "running",
    created_at: "2026-12-24T00:00:00Z",
    started_at: "2026-12-24T00:00:01Z",
    finished_at: null,
    cancellation_requested: false,
    promotion_active: false,
    result: null,
    error: null,
    ...overrides,
  };
}

describe("GUI-5 SSE frame parser", () => {
  it("parses progress, truncated, session_expired, shutdown, and malformed frames", () => {
    const prog = parseSseFrame(
      'id: 4\nevent: progress\ndata: {"command":"encode","message":"item 2","operation_id":"op-1","stage":"encode","state":"running","current":2,"total":4,"determinate":true,"warnings_count":0}'
    );
    expect(prog).toMatchObject({ type: "progress", seq: 4 });

    const trunc = parseSseFrame('event: truncated\ndata: {"truncated_before_seq":10}');
    expect(trunc).toEqual({ type: "truncated", truncated_before_seq: 10 });

    const exp = parseSseFrame(
      'event: session_expired\ndata: {"code":"session_expired","message":"expired"}'
    );
    expect(exp).toEqual({ type: "session_expired", code: "session_expired", message: "expired" });

    const sd = parseSseFrame('event: shutdown\ndata: {"reason":"server_shutting_down"}');
    expect(sd).toEqual({ type: "shutdown", reason: "server_shutting_down" });

    const bad = parseSseFrame("event: progress\ndata: {not-json");
    expect(bad?.type).toBe("malformed");
  });
});

describe("GUI-5 OperationsWorkspace", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it("performs zero automatic operation submissions on mount", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/session/bootstrap-info")) return jsonResponse({ nonce: "n1" });
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return jsonResponse({
          session_token: "tok",
          expires_in_seconds: 3600,
          assurance_scope: "structural_only",
        });
      }
      if (url.endsWith("/api/v1/roots")) return jsonResponse({ roots: [] });
      return jsonResponse({}, 404);
    });
    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<OperationsWorkspace apiClient={client} />);

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const opsCalls = fetchMock.mock.calls.filter(([u]) => String(u).includes("/api/v1/operations/"));
    expect(opsCalls).toHaveLength(0);
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("validates required fields and submits terminal_only scan without fake progress or cancel button", async () => {
    const submittedBodies: Array<Record<string, unknown>> = [];
    const seenEventUrls: string[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/api/v1/session/bootstrap-info")) return jsonResponse({ nonce: "n1" });
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return jsonResponse({
          session_token: "tok-mem",
          expires_in_seconds: 3600,
          assurance_scope: "structural_only",
        });
      }
      if (url.endsWith("/api/v1/roots")) return jsonResponse({ roots: [] });
      if (url.endsWith("/api/v1/operations/scan") && method === "POST") {
        submittedBodies.push(JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>);
        return jsonResponse(
          {
            operation_id: "op-scan-1",
            kind: "scan",
            state: "queued",
            cancellable: false,
            progress_granularity: "terminal_only",
          },
          202
        );
      }
      if (url.includes("/api/v1/operations/op-scan-1/events")) {
        seenEventUrls.push(url);
        return sseResponse([
          'id: 1\nevent: progress\ndata: {"command":"scan","message":"Operation completed.","operation_id":"op-scan-1","stage":"scan","state":"completed","current":null,"total":null,"determinate":false,"warnings_count":0}\n\n',
        ]);
      }
      if (url.endsWith("/api/v1/operations/op-scan-1") && method === "GET") {
        return jsonResponse(
          makeBaseStatus({
            operation_id: "op-scan-1",
            kind: "scan",
            cancellable: false,
            progress_granularity: "terminal_only",
            state: "completed",
            result: {
              schema_version: "1.0",
              command: "catalog.scan",
              ok: true,
              exit_code: 0,
              dry_run: true,
              summary: {},
              data: {},
              warnings: [],
              errors: [],
            },
          })
        );
      }
      return jsonResponse({}, 404);
    });

    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<OperationsWorkspace apiClient={client} />);

    // Missing root_dir triggers validation error instead of submitting.
    fireEvent.click(screen.getByRole("button", { name: "Submeter operação" }));
    expect(await screen.findByTestId("operations-feedback")).toHaveTextContent(
      "root_dir é obrigatório"
    );
    expect(submittedBodies).toHaveLength(0);

    fireEvent.change(screen.getByLabelText("root_dir"), { target: { value: "/mnt/fotos" } });
    fireEvent.click(screen.getByRole("button", { name: "Submeter operação" }));

    expect(await screen.findByTestId("operations-result")).toHaveTextContent("ok=true");
    expect(submittedBodies).toEqual([{ root_dir: "/mnt/fotos", dry_run: true }]);
    // No token in SSE URL, no fake percentage bar, no cancel button on terminal_only.
    expect(seenEventUrls[0]).toBe("/api/v1/operations/op-scan-1/events");
    expect(screen.queryByTestId("operations-progress-determinate")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancelar" })).not.toBeInTheDocument();
  });

  it("renders determinate progress, handles 409 promotion-active cancel refusal, and deduplicates replay", async () => {
    let streamCount = 0;
    let lastEventIdHeader: string | null = null;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/api/v1/session/bootstrap-info")) return jsonResponse({ nonce: "n1" });
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return jsonResponse({
          session_token: "tok-mem",
          expires_in_seconds: 3600,
          assurance_scope: "structural_only",
        });
      }
      if (url.endsWith("/api/v1/roots")) return jsonResponse({ roots: [] });
      if (url.endsWith("/api/v1/operations/encode") && method === "POST") {
        return jsonResponse(
          {
            operation_id: "op-enc-1",
            kind: "encode",
            state: "running",
            cancellable: true,
            progress_granularity: "per_item",
          },
          202
        );
      }
      if (url.includes("/api/v1/operations/op-enc-1/events")) {
        streamCount += 1;
        const hdrs = init?.headers as Record<string, string> | undefined;
        lastEventIdHeader = hdrs?.["Last-Event-ID"] ?? null;
        if (streamCount === 1) {
          return sseResponse([
            'id: 1\nevent: progress\ndata: {"command":"encode","message":"item 1","operation_id":"op-enc-1","stage":"encode","state":"running","current":1,"total":2,"determinate":true,"warnings_count":0}\n\n',
          ]);
        }
        return sseResponse([
          // Duplicate seq 1 must be ignored; seq 2 must be appended.
          'id: 1\nevent: progress\ndata: {"command":"encode","message":"item 1","operation_id":"op-enc-1","stage":"encode","state":"running","current":1,"total":2,"determinate":true,"warnings_count":0}\n\n',
          'id: 2\nevent: progress\ndata: {"command":"encode","message":"item 2","operation_id":"op-enc-1","stage":"encode","state":"running","current":2,"total":2,"determinate":true,"warnings_count":0}\n\n',
        ]);
      }
      if (url.endsWith("/api/v1/operations/op-enc-1/cancel") && method === "POST") {
        return jsonResponse(
          {
            errors: [
              {
                code: "cancellation_deferred_promotion_active",
                message: "Durable promotion is active; cancellation cannot interrupt it.",
              },
            ],
            data: makeBaseStatus({ operation_id: "op-enc-1", promotion_active: true }),
          },
          409
        );
      }
      if (url.endsWith("/api/v1/operations/op-enc-1") && method === "GET") {
        return jsonResponse(makeBaseStatus({ operation_id: "op-enc-1", promotion_active: true }));
      }
      return jsonResponse({}, 404);
    });

    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<OperationsWorkspace apiClient={client} />);

    fireEvent.click(screen.getByRole("tab", { name: "Encode" }));
    fireEvent.change(screen.getByLabelText("plan_path"), { target: { value: "/r/plan.json" } });
    fireEvent.change(screen.getByLabelText("source_root"), { target: { value: "/r/src" } });
    fireEvent.change(screen.getByLabelText("work_root"), { target: { value: "/r/work" } });
    fireEvent.change(screen.getByLabelText("dest_root"), { target: { value: "/r/dst" } });
    fireEvent.change(screen.getByLabelText("journal_dir"), { target: { value: "/r/j" } });
    fireEvent.click(screen.getByRole("button", { name: "Submeter operação" }));

    expect(await screen.findByTestId("operations-progress-determinate")).toHaveTextContent(
      "1/2 (50%)"
    );
    // Stream closed while backend still says running -> NOT falsely marked completed.
    expect(screen.getByTestId("operations-status-panel")).toHaveTextContent("running");

    // Reconnect replays with Last-Event-ID: 1 and deduplicates seq 1.
    fireEvent.click(screen.getByRole("button", { name: "Consultar / Reconectar" }));
    await waitFor(() =>
      expect(screen.getByTestId("operations-progress-determinate")).toHaveTextContent("2/2 (100%)")
    );
    expect(lastEventIdHeader).toBe("1");
    expect(screen.getAllByText(/item 1/)).toHaveLength(1);

    // Cancel returns 409 cancellation_deferred_promotion_active.
    fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(await screen.findByTestId("operations-feedback")).toHaveTextContent(
      "Promoção ativa — não interrompível"
    );
  });

  it("handles session_expired and shutdown SSE events explicitly", async () => {
    let call = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/api/v1/session/bootstrap-info")) return jsonResponse({ nonce: "n1" });
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return jsonResponse({
          session_token: "tok-mem",
          expires_in_seconds: 3600,
          assurance_scope: "structural_only",
        });
      }
      if (url.endsWith("/api/v1/roots")) return jsonResponse({ roots: [] });
      if (url.endsWith("/api/v1/operations/dedup") && method === "POST") {
        call += 1;
        return jsonResponse(
          {
            operation_id: `op-d-${call}`,
            kind: "dedup",
            state: "running",
            cancellable: false,
            progress_granularity: "terminal_only",
          },
          202
        );
      }
      if (url.includes("/api/v1/operations/op-d-1/events")) {
        return sseResponse([
          'event: session_expired\ndata: {"code":"session_expired","message":"TTL reached"}\n\n',
        ]);
      }
      if (url.includes("/api/v1/operations/op-d-2/events")) {
        return sseResponse([
          'event: shutdown\ndata: {"reason":"server_shutting_down"}\n\n',
        ]);
      }
      return jsonResponse({}, 404);
    });

    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<OperationsWorkspace apiClient={client} />);

    fireEvent.click(screen.getByRole("tab", { name: "Dedup" }));
    fireEvent.click(screen.getByRole("button", { name: "Submeter operação" }));
    expect(await screen.findByTestId("operations-stream-notice")).toHaveTextContent(
      "Sessão expirada"
    );

    fireEvent.click(screen.getByRole("button", { name: "Submeter operação" }));
    expect(await screen.findByTestId("operations-stream-notice")).toHaveTextContent(
      "Servidor em encerramento"
    );
  });

  it("clears in-memory session on SSE session_expired and re-bootstraps on next request without auto-cancel/resubmit", async () => {
    let bootstrapCount = 0;
    let cancelCalls = 0;
    let submitCalls = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/api/v1/session/bootstrap-info")) {
        bootstrapCount += 1;
        return jsonResponse({ nonce: `nonce-${bootstrapCount}` });
      }
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return jsonResponse({
          session_token: `tok-${bootstrapCount}`,
          expires_in_seconds: 3600,
          assurance_scope: "structural_only",
        });
      }
      if (url.endsWith("/api/v1/roots")) return jsonResponse({ roots: [] });
      if (url.endsWith("/api/v1/operations/dedup") && method === "POST") {
        submitCalls += 1;
        return jsonResponse(
          {
            operation_id: "op-exp-1",
            kind: "dedup",
            state: "running",
            cancellable: false,
            progress_granularity: "terminal_only",
          },
          202
        );
      }
      if (url.includes("/api/v1/operations/op-exp-1/cancel")) {
        cancelCalls += 1;
        return jsonResponse({}, 409);
      }
      if (url.includes("/api/v1/operations/op-exp-1/events")) {
        return sseResponse([
          'event: session_expired\ndata: {"code":"session_expired","message":"TTL reached"}\n\n',
        ]);
      }
      if (url.endsWith("/api/v1/operations/op-exp-1") && method === "GET") {
        return jsonResponse(
          makeBaseStatus({
            operation_id: "op-exp-1",
            kind: "dedup",
            cancellable: false,
            progress_granularity: "terminal_only",
            state: "completed",
          })
        );
      }
      return jsonResponse({}, 404);
    });

    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<OperationsWorkspace apiClient={client} />);

    fireEvent.click(screen.getByRole("tab", { name: "Dedup" }));
    fireEvent.click(screen.getByRole("button", { name: "Submeter operação" }));
    expect(await screen.findByTestId("operations-stream-notice")).toHaveTextContent(
      "Sessão expirada"
    );
    // Session MUST be cleared in memory immediately; operation_id remains visible.
    expect(client.hasSession()).toBe(false);
    expect(cancelCalls).toBe(0);
    expect(submitCalls).toBe(1);
    expect(screen.getByTestId("operations-status-panel")).toHaveTextContent("op-exp-1");

    // Next explicit user action re-bootstraps a fresh session.
    fireEvent.click(screen.getByRole("button", { name: "Status" }));
    await waitFor(() => expect(bootstrapCount).toBe(2));
    expect(client.hasSession()).toBe(true);
    expect(cancelCalls).toBe(0);
    expect(submitCalls).toBe(1);
  });

  it("clears session on HTTP session_expired and preserves session on unrelated 403 errors", async () => {
    let mode: "permission_denied" | "session_expired" = "permission_denied";
    let bootstrapCount = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/session/bootstrap-info")) {
        bootstrapCount += 1;
        return jsonResponse({ nonce: `n-${bootstrapCount}` });
      }
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return jsonResponse({
          session_token: `tok-${bootstrapCount}`,
          expires_in_seconds: 3600,
          assurance_scope: "structural_only",
        });
      }
      if (url.endsWith("/api/v1/roots")) {
        if (mode === "permission_denied") {
          return jsonResponse(
            { errors: [{ code: "permission_denied", message: "Forbidden directory" }] },
            403
          );
        }
        return jsonResponse(
          { errors: [{ code: "session_expired", message: "Session expired" }] },
          401
        );
      }
      return jsonResponse({}, 404);
    });

    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    await expect(client.listRoots()).rejects.toMatchObject({
      status: 403,
      code: "permission_denied",
    });
    // Unrelated 403 MUST NOT clear a valid session.
    expect(client.hasSession()).toBe(true);

    mode = "session_expired";
    await expect(client.listRoots()).rejects.toMatchObject({
      status: 401,
      code: "session_expired",
    });
    // Auth/session 401 MUST clear cached session immediately.
    expect(client.hasSession()).toBe(false);
  });
});
