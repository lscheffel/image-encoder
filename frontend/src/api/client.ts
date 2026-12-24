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
  DoctorData,
  InspectionProfile,
  PickRootResponse,
  RemoveRootResponse,
  RootsListResponse,
} from "./contracts";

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
      throw await this.parseError(resp);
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
