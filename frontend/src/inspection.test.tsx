import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LoopbackApiClient } from "./api/client";
import { InspectionWorkspace } from "./components/workspaces/InspectionWorkspace";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makePage(items: unknown[], nextCursor: string | null = null, total: number | null = null) {
  return {
    schema_version: "1.0",
    command: "test",
    ok: true,
    exit_code: 0,
    dry_run: false,
    summary: { returned: items.length },
    data: {
      items,
      next_cursor: nextCursor,
      total_estimate: total ?? items.length,
      snapshot_ts: "2026-12-24T00:00:00Z",
      consistency: "per_page_read_snapshot",
      query_fingerprint_sha256: "abc",
      assurance_scope: "structural_only",
    },
    warnings: [],
    errors: [],
  };
}

describe("GUI-6 InspectionWorkspace", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it("renders review queue loading, populated, literal warnings/reasons, filters, and cursor pagination", async () => {
    const requestedUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      requestedUrls.push(url);
      if (url.endsWith("/api/v1/session/bootstrap-info")) return jsonResponse({ nonce: "n1" });
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return jsonResponse({
          session_token: "mem-tok",
          expires_in_seconds: 3600,
          assurance_scope: "structural_only",
        });
      }
      if (url.endsWith("/api/v1/roots")) return jsonResponse({ roots: [] });
      if (url.includes("/api/v1/inspection/review-queue")) {
        if (url.includes("cursor=cur-1")) {
          return jsonResponse(
            makePage(
              [
                {
                  evaluation_id: "ev-2",
                  asset_id: "asset-2",
                  profile_id: "sdr_default",
                  reason_codes: ["perceptual_missing"],
                  warnings: ["perceptual_icc:unavailable_exiftool"],
                  evaluated_at: "2026-12-24T00:02:00Z",
                  assurance_scope: "structural_only",
                  parameters_calibrated: false,
                },
              ],
              null,
              2
            )
          );
        }
        return jsonResponse(
          makePage(
            [
              {
                evaluation_id: "ev-1",
                asset_id: "asset-1",
                profile_id: "sdr_default",
                reason_codes: ["original_uninspectable"],
                warnings: ["missing_color_space_one_side"],
                evaluated_at: "2026-12-24T00:01:00Z",
                assurance_scope: "structural_only",
                parameters_calibrated: false,
              },
            ],
            "cur-1",
            2
          )
        );
      }
      return jsonResponse({}, 404);
    });

    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<InspectionWorkspace apiClient={client} />);

    // Initial populated state with literal reason_codes & warnings
    expect(await screen.findByTestId("review-queue-list")).toHaveTextContent("ev-1");
    expect(screen.getByText("original_uninspectable")).toBeInTheDocument();
    expect(screen.getByText("missing_color_space_one_side")).toBeInTheDocument();

    // Cursor pagination appends second page
    fireEvent.click(screen.getByRole("button", { name: "Carregar mais (review_queue)" }));
    await waitFor(() =>
      expect(screen.getByTestId("review-queue-list")).toHaveTextContent("ev-2")
    );
    expect(screen.getByText("perceptual_icc:unavailable_exiftool")).toBeInTheDocument();

    // Filters pass profile_id and reason query params
    fireEvent.change(screen.getByLabelText("Filtrar por profile_id"), {
      target: { value: "sdr_default" },
    });
    fireEvent.change(screen.getByLabelText("Filtrar por reason"), {
      target: { value: "original_uninspectable" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Filtrar" }));
    await waitFor(() =>
      expect(
        requestedUrls.some(
          (u) =>
            u.includes("profile_id=sdr_default") &&
            u.includes("reason=original_uninspectable")
        )
      ).toBe(true)
    );
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("handles review queue empty and error states without fabricating approval", async () => {
    let fail = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/session/bootstrap-info")) return jsonResponse({ nonce: "n1" });
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return jsonResponse({
          session_token: "mem-tok",
          expires_in_seconds: 3600,
          assurance_scope: "structural_only",
        });
      }
      if (url.endsWith("/api/v1/roots")) return jsonResponse({ roots: [] });
      if (url.includes("/api/v1/inspection/review-queue")) {
        if (fail) {
          return jsonResponse(
            { errors: [{ code: "catalog_not_found", message: "Missing catalog" }] },
            503
          );
        }
        return jsonResponse(makePage([], null, 0));
      }
      return jsonResponse({}, 404);
    });

    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<InspectionWorkspace apiClient={client} />);

    expect(await screen.findByTestId("review-queue-empty")).toBeInTheDocument();
    fail = true;
    fireEvent.click(screen.getByRole("button", { name: "Atualizar fila" }));
    expect(await screen.findByTestId("review-queue-error")).toHaveTextContent("catalog_not_found");
  });

  it("loads derivations contextually by asset_id with cursor pagination and no fabricated edges", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/session/bootstrap-info")) return jsonResponse({ nonce: "n1" });
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return jsonResponse({
          session_token: "mem-tok",
          expires_in_seconds: 3600,
          assurance_scope: "structural_only",
        });
      }
      if (url.endsWith("/api/v1/roots")) return jsonResponse({ roots: [] });
      if (url.includes("/api/v1/inspection/review-queue")) {
        return jsonResponse(
          makePage([
            {
              evaluation_id: "ev-1",
              asset_id: "asset-ctx",
              profile_id: "sdr_default",
              reason_codes: [],
              warnings: [],
            },
          ])
        );
      }
      if (url.includes("/api/v1/catalog/derivations")) {
        if (url.includes("cursor=d-cur")) {
          return jsonResponse(
            makePage([
              {
                derivation_id: "drv-2",
                asset_id: "asset-ctx",
                kind: "encode",
                tool: "avifenc",
                created_at: "2026-12-24T00:02:00Z",
              },
            ])
          );
        }
        expect(url).toContain("asset_id=asset-ctx");
        return jsonResponse(
          makePage(
            [
              {
                derivation_id: "drv-1",
                asset_id: "asset-ctx",
                kind: "ingest",
                tool: "copy",
                created_at: "2026-12-24T00:01:00Z",
              },
            ],
            "d-cur",
            2
          )
        );
      }
      return jsonResponse({}, 404);
    });

    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<InspectionWorkspace apiClient={client} />);

    await screen.findByTestId("review-queue-list");
    fireEvent.click(screen.getByRole("button", { name: "Ver derivações" }));
    expect(await screen.findByTestId("derivations-list")).toHaveTextContent("drv-1");
    fireEvent.click(screen.getByRole("button", { name: "Carregar mais (derivações)" }));
    await waitFor(() =>
      expect(screen.getByTestId("derivations-list")).toHaveTextContent("drv-2")
    );
  });

  it("creates handoff only on explicit user action, separates dry_run preview from persisted create, supports status lookup, and surfaces PathGuard errors without credential leakage", async () => {
    const handoffBodies: Array<Record<string, unknown>> = [];
    let handoffCalls = 0;
    let statusGetCalls = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/api/v1/session/bootstrap-info")) return jsonResponse({ nonce: "n1" });
      if (url.endsWith("/api/v1/session/bootstrap")) {
        return jsonResponse({
          session_token: "secret-session-tok",
          expires_in_seconds: 3600,
          assurance_scope: "structural_only",
        });
      }
      if (url.endsWith("/api/v1/roots")) return jsonResponse({ roots: [] });
      if (url.includes("/api/v1/inspection/review-queue")) return jsonResponse(makePage([]));
      if (url.endsWith("/api/v1/handoff") && method === "POST") {
        handoffCalls += 1;
        const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        handoffBodies.push(body);
        if (body.handoff_root === "/outside") {
          return jsonResponse(
            {
              errors: [
                { code: "outside_allowed_roots", message: "Path is outside configured allowed roots." },
              ],
            },
            400
          );
        }
        const rid = body.dry_run ? "req-dry-1" : "req-real-1";
        return jsonResponse({
          schema_version: "1.0",
          command: "handoff.create",
          ok: true,
          exit_code: 0,
          dry_run: Boolean(body.dry_run),
          summary: { request_id: rid, state: "pending" },
          data: { request_id: rid, state: "pending" },
          warnings: [],
          errors: [],
        });
      }
      if (url.includes("/api/v1/handoff/req-real-1") && method === "GET") {
        statusGetCalls += 1;
        expect(url).toContain("handoff_root=%2Fallowed%2Fhandoff");
        return jsonResponse({
          schema_version: "1.0",
          command: "handoff.status",
          ok: true,
          exit_code: 0,
          dry_run: false,
          summary: { request_id: "req-real-1", state: "pending" },
          data: { request_id: "req-real-1", state: "pending" },
          warnings: [],
          errors: [],
        });
      }
      return jsonResponse({}, 404);
    });

    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<InspectionWorkspace apiClient={client} />);
    await screen.findByTestId("review-queue-empty");

    // Zero automatic handoff creation on mount
    expect(handoffCalls).toBe(0);

    // PathGuard error surfaced faithfully
    fireEvent.change(screen.getByLabelText("handoff_root"), { target: { value: "/outside" } });
    fireEvent.change(screen.getByLabelText("source_path"), {
      target: { value: "/allowed/src/a.jpg" },
    });
    fireEvent.change(screen.getByLabelText("image_encoder_asset_id"), {
      target: { value: "asset-1" },
    });
    fireEvent.change(screen.getByLabelText("source_blob_sha256"), {
      target: { value: "deadbeef" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Criar handoff" }));
    expect(await screen.findByTestId("handoff-feedback")).toHaveTextContent(
      "outside_allowed_roots"
    );

    // 1. dry_run=true shows preview, does NOT populate lookup fields, does NOT trigger status GET.
    fireEvent.change(screen.getByLabelText("handoff_root"), {
      target: { value: "/allowed/handoff" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Criar handoff" }));
    expect(await screen.findByTestId("handoff-result")).toHaveTextContent("req-dry-1");
    expect(screen.getByTestId("handoff-result")).toHaveTextContent("não persistida");
    expect(screen.getByTestId("handoff-feedback")).toHaveTextContent(
      "Simulação concluída (não persistida)"
    );
    expect(screen.getByLabelText("request_id para consulta")).toHaveValue("");
    expect(screen.getByLabelText("handoff_root para consulta")).toHaveValue("");
    expect(statusGetCalls).toBe(0);
    expect(handoffBodies[1]).toEqual({
      handoff_root: "/allowed/handoff",
      source_path: "/allowed/src/a.jpg",
      image_encoder_asset_id: "asset-1",
      source_blob_sha256: "deadbeef",
      requested_ops: ["rotate_check"],
      dry_run: true,
    });
    expect(JSON.stringify(handoffBodies[1])).not.toContain("secret-session-tok");

    // 2. Effective create (dry_run=false) populates lookup fields and status GET works.
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Criar handoff" }));
    expect(await screen.findByTestId("handoff-result")).toHaveTextContent("req-real-1");
    expect(screen.getByLabelText("request_id para consulta")).toHaveValue("req-real-1");
    expect(screen.getByLabelText("handoff_root para consulta")).toHaveValue("/allowed/handoff");
    expect(JSON.stringify(handoffBodies[2])).not.toContain("secret-session-tok");

    fireEvent.click(screen.getByRole("button", { name: "Consultar status" }));
    expect(await screen.findByTestId("handoff-lookup-result")).toHaveTextContent("pending");
    expect(statusGetCalls).toBe(1);
  });
});
