/**
 * Minimal loopback API client foundation (GUI-3 / W5).
 *
 * Security invariants:
 * - X-Session-Token lives EXCLUSIVELY in JS memory (never localStorage/sessionStorage/IndexedDB/URLs).
 * - HttpOnly session cookie is managed automatically by the browser (credentials: "same-origin").
 */

import type {
  AddRootResponse,
  BootstrapExchangeResponse,
  BootstrapInfoResponse,
  CatalogStatusData,
  CommandResult,
  CreateHandoffPayload,
  DerivationItem,
  DerivationsQuery,
  DoctorData,
  HandoffStatusData,
  InspectionProfile,
  OperationCancelResponse,
  OperationKind,
  OperationPayloadMap,
  OperationStatus,
  OperationStreamEvent,
  OperationSubmitResponse,
  PageEnvelope,
  PickRootResponse,
  ProgressEvent,
  RemoveRootResponse,
  ReviewQueueItem,
  ReviewQueueQuery,
  RootsListResponse,
} from "./contracts";

export const SESSION_INVALIDATION_CODES: ReadonlySet<string> = new Set<string>([
  "missing_session",
  "invalid_session",
  "session_expired",
  "missing_csrf_token",
  "invalid_csrf_token",
]);

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly data?: Record<string, unknown>;

  constructor(
    status: number,
    code: string,
    message: string,
    data?: Record<string, unknown>
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

export class LoopbackApiClient {
  private sessionToken: string | null = null;
  private bootstrapPromise: Promise<BootstrapExchangeResponse> | null = null;
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;

  constructor(options?: { baseUrl?: string; fetchImpl?: typeof fetch }) {
    this.baseUrl = (options?.baseUrl ?? "").replace(/\/$/, "");
    this.fetchImpl = options?.fetchImpl ?? ((input, init) => fetch(input, init));
  }

  hasSession(): boolean {
    return this.sessionToken !== null;
  }

  clearSession(): void {
    this.sessionToken = null;
    this.bootstrapPromise = null;
  }

  /**
   * Perform the two-step same-origin bootstrap flow (ADR-011 / GUI-1.1):
   * 1. GET /api/v1/session/bootstrap-info -> single-use startup nonce (no-store)
   * 2. POST /api/v1/session/bootstrap -> sets HttpOnly cookie + returns X-Session-Token in JSON body
   */
  async bootstrapSession(): Promise<BootstrapExchangeResponse> {
    const infoResp = await this.fetchImpl(`${this.baseUrl}/api/v1/session/bootstrap-info`, {
      method: "GET",
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
    if (!infoResp.ok) {
      throw await this.parseError(infoResp);
    }
    const info = (await infoResp.json()) as BootstrapInfoResponse;
    if (!info.nonce) {
      throw new ApiClientError(500, "invalid_bootstrap_info", "Missing bootstrap nonce.");
    }

    const exchangeResp = await this.fetchImpl(`${this.baseUrl}/api/v1/session/bootstrap`, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ nonce: info.nonce }),
    });
    if (!exchangeResp.ok) {
      throw await this.parseError(exchangeResp);
    }
    const exchanged = (await exchangeResp.json()) as BootstrapExchangeResponse;
    this.sessionToken = exchanged.session_token;
    return exchanged;
  }

  async ensureSession(): Promise<void> {
    if (this.sessionToken !== null) return;
    if (this.bootstrapPromise === null) {
      this.bootstrapPromise = this.bootstrapSession().finally(() => {
        this.bootstrapPromise = null;
      });
    }
    await this.bootstrapPromise;
  }

  /**
   * Build headers for protected requests without ever placing credentials in query strings.
   */
  buildHeaders(options?: { mutating?: boolean }): HeadersInit {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (options?.mutating) {
      headers["Content-Type"] = "application/json";
      if (this.sessionToken !== null) {
        headers["X-Session-Token"] = this.sessionToken;
      }
    }
    return headers;
  }

  private async requestJson<T>(
    path: string,
    options?: { method?: "GET" | "POST" | "DELETE"; body?: unknown }
  ): Promise<T> {
    const method = options?.method ?? "GET";
    const mutating = method !== "GET";
    await this.ensureSession();

    const resp = await this.fetchImpl(`${this.baseUrl}${path}`, {
      method,
      credentials: "same-origin",
      cache: "no-store",
      headers: this.buildHeaders({ mutating }),
      body: mutating && options?.body !== undefined ? JSON.stringify(options.body) : undefined,
    });
    if (!resp.ok) {
      const err = await this.parseError(resp);
      if (SESSION_INVALIDATION_CODES.has(err.code)) {
        this.clearSession();
      }
      throw err;
    }
    return (await resp.json()) as T;
  }

  listRoots(): Promise<RootsListResponse> {
    return this.requestJson<RootsListResponse>("/api/v1/roots");
  }

  addRoot(path: string, label?: string): Promise<AddRootResponse> {
    return this.requestJson<AddRootResponse>("/api/v1/roots", {
      method: "POST",
      body: label ? { path, label } : { path },
    });
  }

  pickRoot(): Promise<PickRootResponse> {
    return this.requestJson<PickRootResponse>("/api/v1/roots/pick", {
      method: "POST",
      body: {},
    });
  }

  removeRoot(rootId: string): Promise<RemoveRootResponse> {
    return this.requestJson<RemoveRootResponse>(`/api/v1/roots/${encodeURIComponent(rootId)}`, {
      method: "DELETE",
    });
  }

  getCatalogStatus(): Promise<CommandResult<CatalogStatusData>> {
    return this.requestJson<CommandResult<CatalogStatusData>>("/api/v1/catalog/status");
  }

  getDoctor(): Promise<CommandResult<DoctorData>> {
    return this.requestJson<CommandResult<DoctorData>>("/api/v1/system/doctor");
  }

  getProfiles(): Promise<CommandResult<{ profiles?: InspectionProfile[] }>> {
    return this.requestJson<CommandResult<{ profiles?: InspectionProfile[] }>>(
      "/api/v1/inspection/profiles"
    );
  }

  submitOperation<K extends OperationKind>(
    kind: K,
    payload: OperationPayloadMap[K]
  ): Promise<OperationSubmitResponse> {
    return this.requestJson<OperationSubmitResponse>(`/api/v1/operations/${kind}`, {
      method: "POST",
      body: payload,
    });
  }

  getOperationStatus(operationId: string): Promise<OperationStatus> {
    return this.requestJson<OperationStatus>(
      `/api/v1/operations/${encodeURIComponent(operationId)}`
    );
  }

  cancelOperation(operationId: string, reason?: string): Promise<OperationCancelResponse> {
    return this.requestJson<OperationCancelResponse>(
      `/api/v1/operations/${encodeURIComponent(operationId)}/cancel`,
      {
        method: "POST",
        body: reason ? { reason } : {},
      }
    );
  }

  getReviewQueue(
    query?: ReviewQueueQuery
  ): Promise<CommandResult<PageEnvelope<ReviewQueueItem>>> {
    const params = new URLSearchParams();
    if (query?.profile_id) params.set("profile_id", query.profile_id);
    if (query?.reason) params.set("reason", query.reason);
    if (query?.limit !== undefined) params.set("limit", String(query.limit));
    if (query?.cursor) params.set("cursor", query.cursor);
    const qs = params.toString();
    return this.requestJson<CommandResult<PageEnvelope<ReviewQueueItem>>>(
      `/api/v1/inspection/review-queue${qs ? `?${qs}` : ""}`
    );
  }

  getDerivations(
    query?: DerivationsQuery
  ): Promise<CommandResult<PageEnvelope<DerivationItem>>> {
    const params = new URLSearchParams();
    if (query?.asset_id) params.set("asset_id", query.asset_id);
    if (query?.kind) params.set("kind", query.kind);
    if (query?.tool) params.set("tool", query.tool);
    if (query?.limit !== undefined) params.set("limit", String(query.limit));
    if (query?.cursor) params.set("cursor", query.cursor);
    const qs = params.toString();
    return this.requestJson<CommandResult<PageEnvelope<DerivationItem>>>(
      `/api/v1/catalog/derivations${qs ? `?${qs}` : ""}`
    );
  }

  createHandoff(payload: CreateHandoffPayload): Promise<CommandResult<HandoffStatusData>> {
    return this.requestJson<CommandResult<HandoffStatusData>>("/api/v1/handoff", {
      method: "POST",
      body: payload,
    });
  }

  getHandoffStatus(
    requestId: string,
    handoffRoot: string
  ): Promise<CommandResult<HandoffStatusData>> {
    const params = new URLSearchParams({ handoff_root: handoffRoot });
    return this.requestJson<CommandResult<HandoffStatusData>>(
      `/api/v1/handoff/${encodeURIComponent(requestId)}?${params.toString()}`
    );
  }

  /**
   * Consume the same-origin cookie-authenticated SSE stream for an operation.
   * Sends ``Last-Event-ID`` on reconnect; never places credentials in URL/query strings.
   */
  async streamOperationEvents(
    operationId: string,
    options: {
      lastEventId?: number | null;
      signal?: AbortSignal;
      onEvent: (event: OperationStreamEvent) => void;
    }
  ): Promise<void> {
    await this.ensureSession();
    const headers: Record<string, string> = { Accept: "text/event-stream" };
    if (options.lastEventId !== undefined && options.lastEventId !== null && options.lastEventId > 0) {
      headers["Last-Event-ID"] = String(options.lastEventId);
    }

    const resp = await this.fetchImpl(
      `${this.baseUrl}/api/v1/operations/${encodeURIComponent(operationId)}/events`,
      {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store",
        headers,
        signal: options.signal,
      }
    );
    if (!resp.ok) {
      const err = await this.parseError(resp);
      if (SESSION_INVALIDATION_CODES.has(err.code)) {
        this.clearSession();
      }
      throw err;
    }
    if (!resp.body) {
      return;
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");

        let boundary = buffer.indexOf("\n\n");
        while (boundary !== -1) {
          const frame = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const parsed = parseSseFrame(frame);
          if (parsed !== null) {
            options.onEvent(parsed);
          }
          boundary = buffer.indexOf("\n\n");
        }
      }
      const trailing = buffer.trim();
      if (trailing) {
        const parsed = parseSseFrame(trailing);
        if (parsed !== null) {
          options.onEvent(parsed);
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  private async parseError(response: Response): Promise<ApiClientError> {
    try {
      const body = (await response.json()) as {
        data?: Record<string, unknown>;
        errors?: Array<{ code?: string; message?: string }>;
      };
      const first = body.errors?.[0];
      return new ApiClientError(
        response.status,
        first?.code ?? "http_error",
        first?.message ?? response.statusText,
        body.data
      );
    } catch {
      return new ApiClientError(response.status, "http_error", response.statusText);
    }
  }
}

export function parseSseFrame(rawFrame: string): OperationStreamEvent | null {
  const lines = rawFrame.split("\n");
  let eventName = "message";
  let idValue: number | null = null;
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);

    if (field === "event") eventName = value;
    else if (field === "id") {
      const parsedId = Number.parseInt(value, 10);
      if (Number.isFinite(parsedId)) idValue = parsedId;
    } else if (field === "data") {
      dataLines.push(value);
    }
  }

  if (dataLines.length === 0) return null;
  const rawData = dataLines.join("\n");

  let json: unknown;
  try {
    json = JSON.parse(rawData);
  } catch {
    return { type: "malformed", rawEvent: eventName, rawData };
  }

  if (typeof json !== "object" || json === null) {
    return { type: "malformed", rawEvent: eventName, rawData };
  }
  const obj = json as Record<string, unknown>;

  if (eventName === "progress") {
    if (typeof obj.state !== "string" || typeof obj.message !== "string") {
      return { type: "malformed", rawEvent: eventName, rawData };
    }
    return {
      type: "progress",
      seq: idValue,
      event: json as ProgressEvent,
    };
  }
  if (eventName === "truncated") {
    const before = obj.truncated_before_seq;
    if (typeof before !== "number") {
      return { type: "malformed", rawEvent: eventName, rawData };
    }
    return { type: "truncated", truncated_before_seq: before };
  }
  if (eventName === "session_expired") {
    return {
      type: "session_expired",
      code: typeof obj.code === "string" ? obj.code : "session_expired",
      message: typeof obj.message === "string" ? obj.message : "Sessão expirada.",
    };
  }
  if (eventName === "shutdown") {
    return {
      type: "shutdown",
      reason: typeof obj.reason === "string" ? obj.reason : "server_shutting_down",
    };
  }
  return { type: "malformed", rawEvent: eventName, rawData };
}
