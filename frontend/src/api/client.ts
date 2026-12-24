/**
 * Minimal loopback API client foundation (GUI-3 / W5).
 *
 * Security invariants:
 * - X-Session-Token lives EXCLUSIVELY in JS memory (never localStorage/sessionStorage/IndexedDB/URLs).
 * - HttpOnly session cookie is managed automatically by the browser (credentials: "same-origin").
 */

import type {
  BootstrapExchangeResponse,
  BootstrapInfoResponse,
} from "./contracts";

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
  }
}

export class LoopbackApiClient {
  private sessionToken: string | null = null;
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

  private async parseError(response: Response): Promise<ApiClientError> {
    try {
      const body = (await response.json()) as {
        errors?: Array<{ code?: string; message?: string }>;
      };
      const first = body.errors?.[0];
      return new ApiClientError(
        response.status,
        first?.code ?? "http_error",
        first?.message ?? response.statusText
      );
    } catch {
      return new ApiClientError(response.status, "http_error", response.statusText);
    }
  }
}
