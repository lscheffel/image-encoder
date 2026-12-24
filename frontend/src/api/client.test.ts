import { describe, expect, it, vi } from "vitest";
import { ApiClientError, LoopbackApiClient } from "./client";

describe("LoopbackApiClient (GUI-3 W5)", () => {
  it("performs two-step same-origin bootstrap and keeps X-Session-Token only in memory", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const mockFetch: typeof fetch = vi.fn(async (input, init) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.endsWith("/api/v1/session/bootstrap-info")) {
        return new Response(JSON.stringify({ nonce: "nonce-123" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return new Response(
          JSON.stringify({
            session_token: "csrf-xyz",
            expires_in_seconds: 86400,
            assurance_scope: "structural_only",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response("not found", { status: 404 });
    });

    const client = new LoopbackApiClient({ fetchImpl: mockFetch });
    expect(client.hasSession()).toBe(false);

    const res = await client.bootstrapSession();
    expect(res.session_token).toBe("csrf-xyz");
    expect(client.hasSession()).toBe(true);

    // Must never persist credentials in Web Storage.
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);

    // Must use same-origin credentials and no-store cache, never query-string tokens.
    expect(calls[0]?.url).toBe("/api/v1/session/bootstrap-info");
    expect(calls[0]?.init?.credentials).toBe("same-origin");
    expect(calls[0]?.init?.cache).toBe("no-store");
    expect(calls[1]?.url).toBe("/api/v1/session/bootstrap");
    expect(calls[1]?.init?.credentials).toBe("same-origin");
    expect(calls[1]?.init?.body).toBe(JSON.stringify({ nonce: "nonce-123" }));

    const mutHeaders = client.buildHeaders({ mutating: true }) as Record<string, string>;
    expect(mutHeaders["X-Session-Token"]).toBe("csrf-xyz");

    const readHeaders = client.buildHeaders({ mutating: false }) as Record<string, string>;
    expect(readHeaders["X-Session-Token"]).toBeUndefined();

    client.clearSession();
    expect(client.hasSession()).toBe(false);
  });

  it("throws typed ApiClientError on bootstrap failure", async () => {
    const mockFetch: typeof fetch = vi.fn(async () => {
      return new Response(
        JSON.stringify({
          errors: [{ code: "cross_origin_rejected", message: "Forbidden" }],
        }),
        { status: 403, headers: { "Content-Type": "application/json" } }
      );
    });
    const client = new LoopbackApiClient({ fetchImpl: mockFetch });
    await expect(client.bootstrapSession()).rejects.toMatchObject({
      name: "ApiClientError",
      status: 403,
      code: "cross_origin_rejected",
    } satisfies Partial<ApiClientError>);
  });
});
