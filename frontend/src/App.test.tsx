import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App, parseWorkspacePath } from "./App";

describe("GUI-3 AppShell, workspaces, themes, and CommandPalette", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "/");
  });
  it("renders all five persistent structural slots and exposes operational invariants", () => {
    render(<App />);
    expect(screen.getByTestId("slot-global-header")).toBeInTheDocument();
    expect(screen.getByTestId("slot-activity-rail")).toBeInTheDocument();
    expect(screen.getByTestId("slot-workspace-viewport")).toBeInTheDocument();
    expect(screen.getByTestId("slot-contextual-panel")).toBeInTheDocument();
    expect(screen.getByTestId("slot-status-footer")).toBeInTheDocument();

    expect(screen.getByTestId("slot-global-header")).toHaveTextContent("Garantia estrutural");
    expect(screen.getByTestId("slot-status-footer")).toHaveTextContent("Sessão local isolada");
    expect(screen.getByTestId("slot-status-footer")).not.toHaveTextContent("calibrated: false");
    expect(screen.getByTestId("slot-status-footer")).not.toHaveTextContent("hdr_strict: non_operational");
    expect(screen.getByTestId("context-guidance")).toHaveTextContent("Acervo e pastas");
    expect(screen.getByTestId("context-guidance")).not.toHaveTextContent("structural_only");
  });

  it("navigates across all four workspaces via ActivityRail and keyboard shortcuts", () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: "Acervo" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Operações" }));
    expect(screen.getByRole("heading", { name: "Operações" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Operações" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByTestId("context-guidance")).toHaveTextContent("Execução e progresso");

    fireEvent.keyDown(window, { key: "3" });
    expect(screen.getByRole("heading", { name: "Inspeção" })).toBeInTheDocument();
    expect(screen.getByTestId("context-guidance")).toHaveTextContent("Revisão e handoffs");

    fireEvent.keyDown(window, { key: "4" });
    expect(screen.getByRole("heading", { name: "Sistema" })).toBeInTheDocument();
    expect(screen.getByTestId("context-guidance")).toHaveTextContent("Diagnóstico e governança");

    fireEvent.keyDown(window, { key: "1" });
    expect(screen.getByRole("heading", { name: "Acervo" })).toBeInTheDocument();
    expect(screen.getByTestId("context-guidance")).toHaveTextContent("Acervo e pastas");
  });

  it("cycles through darkroom, midnight, and light themes", () => {
    render(<App />);
    expect(document.documentElement.getAttribute("data-theme")).toBe("darkroom");

    fireEvent.click(screen.getByRole("button", { name: /Alternar tema/i }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("midnight");

    fireEvent.click(screen.getByRole("button", { name: /Alternar tema/i }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");

    fireEvent.click(screen.getByRole("button", { name: /Alternar tema/i }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("darkroom");
  });

  it("toggles the contextual panel cleanly", () => {
    render(<App />);
    expect(screen.getByTestId("slot-contextual-panel")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Recolher painel contextual" }));
    expect(screen.queryByTestId("slot-contextual-panel")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Expandir painel contextual" }));
    expect(screen.getByTestId("slot-contextual-panel")).toBeInTheDocument();
  });

  it("opens CommandPalette with Ctrl+K and executes filtered command via keyboard", () => {
    render(<App />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const input = screen.getByLabelText("Filtrar comandos");
    expect(input).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "Midnight" } });
    fireEvent.keyDown(input, { key: "Enter" });

    expect(document.documentElement.getAttribute("data-theme")).toBe("midnight");
    expect(screen.queryByLabelText("Filtrar comandos")).not.toBeInTheDocument();
  });

  it("synchronizes URL pathname with active workspace, unknown routes, and Back/Forward popstate", () => {
    expect(parseWorkspacePath("/")).toBe("acervo");
    expect(parseWorkspacePath("/acervo")).toBe("acervo");
    expect(parseWorkspacePath("/operacoes")).toBe("operacoes");
    expect(parseWorkspacePath("/inspecao")).toBe("inspecao");
    expect(parseWorkspacePath("/sistema")).toBe("sistema");
    expect(parseWorkspacePath("/nao-existe")).toBe("not_found");

    // Initial load at /operacoes restores Operações.
    window.history.replaceState(null, "", "/operacoes");
    const { unmount } = render(<App />);
    expect(screen.getByRole("heading", { name: "Operações" })).toBeInTheDocument();
    // Selecting another workspace updates pathname without reload.
    fireEvent.click(screen.getByRole("button", { name: "Sistema" }));
    expect(window.location.pathname).toBe("/sistema");
    expect(screen.getByRole("heading", { name: "Sistema" })).toBeInTheDocument();

    // Popstate Back/Forward restores workspace.
    window.history.replaceState(null, "", "/inspecao");
    fireEvent(window, new PopStateEvent("popstate"));
    expect(screen.getByRole("heading", { name: "Inspeção" })).toBeInTheDocument();
    unmount();

    // Unknown route does NOT silently select Acervo.
    window.history.replaceState(null, "", "/nao-existe");
    render(<App />);
    expect(screen.getByTestId("route-not-found")).toBeInTheDocument();
  });
});
