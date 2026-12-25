import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import { useCallback, useEffect, useMemo, useState } from "react";
import { LoopbackApiClient } from "./api/client";
import type { ThemeId, WorkspaceId } from "./api/contracts";
import { CommandPalette, type PaletteAction } from "./components/CommandPalette";
import { AppShell, WORKSPACE_ITEMS } from "./components/shell/AppShell";
import { Button, Panel, StatusBadge } from "./components/ui/primitives";
import { ContextSummaryPanel, WorkspaceView } from "./components/workspaces/WorkspaceView";

export type RouteResolution = WorkspaceId | "not_found";

const WORKSPACE_PATHS: Record<WorkspaceId, string> = {
  acervo: "/acervo",
  operacoes: "/operacoes",
  inspecao: "/inspecao",
  sistema: "/sistema",
};

export function parseWorkspacePath(pathname: string): RouteResolution {
  const normalized = pathname.replace(/\/+$/, "") || "/";
  if (normalized === "/" || normalized === "/acervo") return "acervo";
  if (normalized === "/operacoes") return "operacoes";
  if (normalized === "/inspecao") return "inspecao";
  if (normalized === "/sistema") return "sistema";
  return "not_found";
}

export function workspaceToPath(workspace: WorkspaceId): string {
  return WORKSPACE_PATHS[workspace];
}

export function App({ apiClient }: { apiClient?: LoopbackApiClient }) {
  const client = useMemo(() => apiClient ?? new LoopbackApiClient(), [apiClient]);
  const [route, setRoute] = useState<RouteResolution>(() =>
    typeof window !== "undefined" ? parseWorkspacePath(window.location.pathname) : "acervo"
  );
  const [theme, setTheme] = useState<ThemeId>("darkroom");
  const [contextOpen, setContextOpen] = useState(true);
  const [paletteOpen, setPaletteOpen] = useState(false);

  const navigateTo = useCallback((workspace: WorkspaceId) => {
    setRoute(workspace);
    if (typeof window !== "undefined") {
      const target = workspaceToPath(workspace);
      const current = window.location.pathname.replace(/\/+$/, "") || "/";
      if (current !== target && !(workspace === "acervo" && current === "/")) {
        window.history.pushState(null, "", target);
      }
    }
  }, []);

  useEffect(() => {
    const onPopState = () => {
      setRoute(parseWorkspacePath(window.location.pathname));
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((prev) => !prev);
        return;
      }
      if (paletteOpen) return;
      const target = event.target as HTMLElement | null;
      const isInput =
        target?.tagName === "INPUT" ||
        target?.tagName === "TEXTAREA" ||
        target?.isContentEditable;
      if (isInput || event.ctrlKey || event.metaKey || event.altKey) return;

      const match = WORKSPACE_ITEMS.find((item) => item.shortcut === event.key);
      if (match) {
        event.preventDefault();
        navigateTo(match.id);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [navigateTo, paletteOpen]);

  const actions = useMemo<PaletteAction[]>(
    () => [
      ...WORKSPACE_ITEMS.map((item) => ({
        id: `ws-${item.id}`,
        group: "Workspace",
        label: `Ir para ${item.label}`,
        hint: item.shortcut,
        onSelect: () => navigateTo(item.id),
      })),
      {
        id: "theme-darkroom",
        group: "Tema",
        label: "Aplicar tema Darkroom",
        onSelect: () => setTheme("darkroom"),
      },
      {
        id: "theme-midnight",
        group: "Tema",
        label: "Aplicar tema Midnight",
        onSelect: () => setTheme("midnight"),
      },
      {
        id: "theme-light",
        group: "Tema",
        label: "Aplicar tema Light",
        onSelect: () => setTheme("light"),
      },
      {
        id: "toggle-context",
        group: "Layout",
        label: contextOpen ? "Recolher painel contextual" : "Expandir painel contextual",
        onSelect: () => setContextOpen((prev) => !prev),
      },
    ],
    [contextOpen, navigateTo]
  );

  const shellWorkspace: WorkspaceId = route === "not_found" ? "acervo" : route;

  return (
    <TooltipPrimitive.Provider delayDuration={250}>
      <AppShell
        activeWorkspace={shellWorkspace}
        onSelectWorkspace={navigateTo}
        theme={theme}
        onChangeTheme={setTheme}
        contextOpen={contextOpen}
        onToggleContext={() => setContextOpen((prev) => !prev)}
        onOpenPalette={() => setPaletteOpen(true)}
        contextPanel={<ContextSummaryPanel workspace={shellWorkspace} onNavigate={navigateTo} />}
      >
        {route === "not_found" ? (
          <div className="mx-auto max-w-2xl" data-testid="route-not-found">
            <Panel
              title="Rota não encontrada"
              subtitle="O caminho solicitado não corresponde a um workspace conhecido."
              actions={<StatusBadge tone="non_operational" label="404" />}
            >
              <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
                <span className="font-mono text-[var(--text-secondary)]">
                  {typeof window !== "undefined" ? window.location.pathname : ""}
                </span>
                <Button type="button" variant="primary" size="sm" onClick={() => navigateTo("acervo")}>
                  Ir para Acervo
                </Button>
              </div>
            </Panel>
          </div>
        ) : (
          <WorkspaceView workspace={route} apiClient={client} onNavigate={navigateTo} />
        )}
      </AppShell>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} actions={actions} />
    </TooltipPrimitive.Provider>
  );
}

export default App;
