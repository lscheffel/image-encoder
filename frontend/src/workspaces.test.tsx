import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LoopbackApiClient } from "./api/client";
import type { RootEntry } from "./api/contracts";
import { App } from "./App";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeMockFetch(handlers: {
  roots?: RootEntry[];
  pick?: () => Response;
  addRoot?: (body: { path: string; label?: string }) => Response;
  removeRoot?: (rootId: string) => Response;
  doctor?: () => Response;
  profiles?: () => Response;
  reviewQueue?: () => Response;
  catalogStatus?: () => Response;
}) {
  let currentRoots = [...(handlers.roots ?? [])];
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();

    if (url.endsWith("/api/v1/session/bootstrap-info")) {
      return jsonResponse({ nonce: "test-nonce" });
    }
    if (url.endsWith("/api/v1/session/bootstrap")) {
      return jsonResponse({
        session_token: "mem-only-token",
        expires_in_seconds: 3600,
        assurance_scope: "structural_only",
      });
    }
    if (url.endsWith("/api/v1/roots") && method === "GET") {
      return jsonResponse({ roots: currentRoots });
    }
    if (url.endsWith("/api/v1/roots/pick") && method === "POST") {
      if (handlers.pick) return handlers.pick();
      return jsonResponse({ status: "cancelled", picker_mode: "native" });
    }
    if (url.endsWith("/api/v1/roots") && method === "POST") {
      const parsed = JSON.parse(String(init?.body ?? "{}")) as { path: string; label?: string };
      if (handlers.addRoot) return handlers.addRoot(parsed);
      const created: RootEntry = {
        root_id: "r-new",
        path: parsed.path,
        label: parsed.label ?? "Nova",
        source: "gui",
        accessible: true,
        removable: true,
        active_leases: 0,
        resolved_from_symlink: false,
        redundant_under: null,
      };
      currentRoots = [...currentRoots, created];
      return jsonResponse({ root: created, already_registered: false }, 201);
    }
    if (url.includes("/api/v1/roots/") && method === "DELETE") {
      const rid = decodeURIComponent(url.split("/api/v1/roots/")[1] ?? "");
      if (handlers.removeRoot) return handlers.removeRoot(rid);
      currentRoots = currentRoots.filter((r) => r.root_id !== rid);
      return jsonResponse({ removed: true, root_id: rid });
    }
    if (url.endsWith("/api/v1/catalog/status")) {
      if (handlers.catalogStatus) return handlers.catalogStatus();
      return jsonResponse({
        schema_version: "1.0",
        command: "catalog.status",
        ok: true,
        exit_code: 0,
        dry_run: false,
        summary: {},
        data: { catalog_path: "/tmp/catalog.sqlite", schema_version: 4, counts: { assets: 12 } },
        warnings: [],
        errors: [],
      });
    }
    if (url.includes("/api/v1/inspection/review-queue")) {
      if (handlers.reviewQueue) return handlers.reviewQueue();
      return jsonResponse({
        schema_version: "1.0",
        command: "gate.review_queue",
        ok: true,
        exit_code: 0,
        dry_run: false,
        summary: {},
        data: {
          items: [],
          next_cursor: null,
          total_estimate: 5,
          snapshot_ts: "2026-12-25T00:00:00Z",
          consistency: "per_page_read_snapshot",
          query_fingerprint_sha256: "abc",
          assurance_scope: "structural_only",
        },
        warnings: [],
        errors: [],
      });
    }
    if (url.endsWith("/api/v1/system/doctor")) {
      if (handlers.doctor) return handlers.doctor();
      return jsonResponse({
        schema_version: "1.0",
        command: "doctor",
        ok: true,
        exit_code: 0,
        dry_run: false,
        summary: {},
        data: {
          tools: { ffmpeg: { available: true }, exiftool: { available: false } },
          feature_availability: { avif_icc_preservation: { available: false } },
        },
        warnings: [],
        errors: [],
      });
    }
    if (url.endsWith("/api/v1/inspection/profiles")) {
      if (handlers.profiles) return handlers.profiles();
      return jsonResponse({
        schema_version: "1.0",
        command: "gate.profiles",
        ok: true,
        exit_code: 0,
        dry_run: false,
        summary: {},
        data: {
          profiles: [
            { profile_id: "sdr_default", version: "1.0", parameters_calibrated: false },
            { profile_id: "hdr_strict", version: "1.0", parameters_calibrated: false },
          ],
        },
        warnings: [],
        errors: [],
      });
    }
    return jsonResponse({ errors: [{ code: "not_found", message: url }] }, 404);
  });
  return fn;
}

describe("GUI-4 Acervo and System workspaces", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "/");
    localStorage.clear();
    sessionStorage.clear();
  });

  it("renders Acervo zero-root state and keeps session token strictly in memory", async () => {
    const fetchMock = makeMockFetch({ roots: [] });
    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<App apiClient={client} />);

    expect(await screen.findByTestId("acervo-empty-roots")).toBeInTheDocument();
    expect(screen.getByText("no_authorized_roots")).toBeInTheDocument();
    expect(screen.getByText("/tmp/catalog.sqlite")).toBeInTheDocument();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("supports manual fallback registration and removal success", async () => {
    const fetchMock = makeMockFetch({ roots: [] });
    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<App apiClient={client} />);

    await screen.findByTestId("acervo-empty-roots");
    fireEvent.change(screen.getByLabelText("Caminho absoluto da raiz"), {
      target: { value: "/home/u/fotos" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Adicionar caminho" }));

    expect(await screen.findByTestId("acervo-roots-list")).toHaveTextContent("/home/u/fotos");
    fireEvent.click(screen.getByRole("button", { name: /Remover raiz/i }));
    expect(await screen.findByTestId("acervo-empty-roots")).toBeInTheDocument();
  });

  it("handles native picker selection, cancellation, unavailable, and busy states", async () => {
    let call = 0;
    const fetchMock = makeMockFetch({
      roots: [],
      pick: () => {
        call += 1;
        if (call === 1) return jsonResponse({ status: "cancelled", picker_mode: "native" });
        if (call === 2) {
          return jsonResponse(
            { errors: [{ code: "picker_unavailable", message: "headless" }] },
            503
          );
        }
        return jsonResponse(
          { errors: [{ code: "picker_busy", message: "already open" }] },
          409
        );
      },
    });
    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<App apiClient={client} />);
    await screen.findByTestId("acervo-empty-roots");

    const btn = screen.getByRole("button", { name: "Selecionar pasta nativa" });
    fireEvent.click(btn);
    expect(await screen.findByTestId("acervo-feedback")).toHaveTextContent("Seleção cancelada");

    fireEvent.click(btn);
    await waitFor(() =>
      expect(screen.getByTestId("acervo-feedback")).toHaveTextContent("Seletor nativo indisponível")
    );

    fireEvent.click(btn);
    await waitFor(() =>
      expect(screen.getByTestId("acervo-feedback")).toHaveTextContent("Seletor já aberto")
    );
  });

  it("retains root on 409 root_in_use without implying removal succeeded", async () => {
    const seeded: RootEntry = {
      root_id: "r-busy",
      path: "/home/u/busy",
      label: "Busy",
      source: "gui",
      accessible: true,
      removable: true,
      active_leases: 1,
      resolved_from_symlink: false,
      redundant_under: null,
    };
    const fetchMock = makeMockFetch({
      roots: [seeded],
      removeRoot: () =>
        jsonResponse(
          {
            data: { active_operations_count: 1 },
            errors: [{ code: "root_in_use", message: "Active lease" }],
          },
          409
        ),
    });
    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<App apiClient={client} />);

    await screen.findByTestId("acervo-roots-list");
    fireEvent.click(screen.getByRole("button", { name: "Remover raiz Busy" }));
    expect(await screen.findByTestId("acervo-feedback")).toHaveTextContent(
      "Raiz em uso — remoção bloqueada"
    );
    expect(screen.getByTestId("acervo-roots-list")).toHaveTextContent("/home/u/busy");
  });

  it("renders System workspace with doctor, profiles, structural_only, and hdr_strict non_operational", async () => {
    const fetchMock = makeMockFetch({});
    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<App apiClient={client} />);

    fireEvent.click(screen.getByRole("button", { name: "Sistema" }));
    expect(await screen.findByTestId("system-profiles-list")).toHaveTextContent("sdr_default");
    expect(screen.getByTestId("system-profiles-list")).toHaveTextContent("hdr_strict");
    expect(screen.getByText("ffmpeg")).toBeInTheDocument();
    expect(screen.getByText("exiftool")).toBeInTheDocument();
    expect(screen.getByTestId("slot-workspace-viewport")).toHaveTextContent("structural_only");
    expect(screen.getByTestId("slot-workspace-viewport")).toHaveTextContent("non_operational");
    expect(screen.getByTestId("slot-workspace-viewport")).toHaveTextContent("parameters_calibrated = false");
  });

  it("renders Acervo overview KPIs with explicit estimate label, null handling, and accessible/inaccessible roots", async () => {
    const roots: RootEntry[] = [
      {
        root_id: "r-ok",
        path: "/home/u/ok",
        label: "OK",
        source: "gui",
        accessible: true,
        removable: true,
        active_leases: 0,
        resolved_from_symlink: false,
        redundant_under: null,
      },
      {
        root_id: "r-bad",
        path: "/home/u/offline",
        label: "Offline",
        source: "cli",
        accessible: false,
        removable: false,
        active_leases: 0,
        resolved_from_symlink: false,
        redundant_under: null,
      },
    ];
    const fetchMock = makeMockFetch({
      roots,
      reviewQueue: () =>
        jsonResponse({
          schema_version: "1.0",
          command: "gate.review_queue",
          ok: true,
          exit_code: 0,
          dry_run: false,
          summary: {},
          data: {
            items: [],
            next_cursor: null,
            total_estimate: null,
            snapshot_ts: "2026-12-25T00:00:00Z",
            consistency: "per_page_read_snapshot",
            query_fingerprint_sha256: "abc",
            assurance_scope: "structural_only",
          },
          warnings: [],
          errors: [],
        }),
    });
    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<App apiClient={client} />);

    expect(await screen.findByTestId("kpi-catalog-value")).toHaveTextContent("12");
    expect(screen.getByTestId("kpi-roots-value")).toHaveTextContent("2");
    expect(screen.getByTestId("acervo-overview-kpis")).toHaveTextContent("1 acessível(is) · 1 inacessível(is)");
    expect(screen.getByTestId("kpi-review-value")).toHaveTextContent("Indisponível");

    // Navigation-only next steps do not submit operations.
    const opsButtons = screen.getAllByRole("button", { name: /Ir para Operações/i });
    fireEvent.click(opsButtons[0]!);
    expect(screen.getByRole("heading", { name: "Operações" })).toBeInTheDocument();
  });

  it("handles partial catalog error honestly without showing zero", async () => {
    const fetchMock = makeMockFetch({
      roots: [],
      catalogStatus: () =>
        jsonResponse({ errors: [{ code: "catalog_unavailable", message: "offline" }] }, 503),
    });
    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<App apiClient={client} />);

    await screen.findByTestId("acervo-empty-roots");
    expect(screen.getByTestId("kpi-catalog-value")).toHaveTextContent("—");
    expect(screen.getByTestId("kpi-review-value")).toHaveTextContent("5");
    expect(screen.getByTestId("acervo-overview-kpis")).toHaveTextContent("estimativa");
  });

  it("shows Indisponível when counts.assets is absent while preserving other counts in detail panel", async () => {
    const fetchMock = makeMockFetch({
      roots: [],
      catalogStatus: () =>
        jsonResponse({
          schema_version: "1.0",
          command: "catalog.status",
          ok: true,
          exit_code: 0,
          dry_run: false,
          summary: {},
          data: { catalog_path: "/tmp/catalog.sqlite", schema_version: 4, counts: { blobs: 99 } },
          warnings: [],
          errors: [],
        }),
    });
    const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
    render(<App apiClient={client} />);

    await screen.findByTestId("acervo-empty-roots");
    expect(screen.getByTestId("kpi-catalog-value")).toHaveTextContent("Indisponível");
    expect(screen.getByTestId("slot-workspace-viewport")).toHaveTextContent("blobs");
    expect(screen.getByTestId("slot-workspace-viewport")).toHaveTextContent("99");
  });

  it("shows Indisponível when counts.assets is null, non-numeric, or non-finite and sanitizes detail values", async () => {
    const cases: Array<unknown> = [
      null,
      "12",
      Number.NaN,
      Number.POSITIVE_INFINITY,
      Number.NEGATIVE_INFINITY,
    ];
    for (const invalidValue of cases) {
      const fetchMock = makeMockFetch({
        roots: [],
        catalogStatus: () => {
          const resp = jsonResponse({
            schema_version: "1.0",
            command: "catalog.status",
            ok: true,
            exit_code: 0,
            dry_run: false,
            summary: {},
            data: { catalog_path: "/tmp/catalog.sqlite", counts: { blobs: 7 } },
            warnings: [],
            errors: [],
          });
          // Inject non-JSON-serializable values (NaN/Infinity/-Infinity) as runtime objects.
          Object.defineProperty(resp, "json", {
            value: async () => ({
              schema_version: "1.0",
              command: "catalog.status",
              ok: true,
              exit_code: 0,
              dry_run: false,
              summary: {},
              data: {
                catalog_path: "/tmp/catalog.sqlite",
                counts: { assets: invalidValue, blobs: 7 },
              },
              warnings: [],
              errors: [],
            }),
          });
          return resp;
        },
      });
      const client = new LoopbackApiClient({ fetchImpl: fetchMock as unknown as typeof fetch });
      const { unmount } = render(<App apiClient={client} />);

      await screen.findByTestId("acervo-empty-roots");
      expect(screen.getByTestId("kpi-catalog-value")).toHaveTextContent("Indisponível");
      const details = screen.getByTestId("catalog-detail-counts");
      expect(details).toHaveTextContent("assets");
      expect(details).toHaveTextContent("Indisponível");
      expect(details).toHaveTextContent("blobs");
      expect(details).toHaveTextContent("7");
      expect(details.textContent).not.toMatch(/NaN|Infinity/);
      unmount();
    }
  });
});
