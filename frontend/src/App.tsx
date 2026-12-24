import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import { useEffect, useMemo, useState } from "react";
import { LoopbackApiClient } from "./api/client";
import type { ThemeId, WorkspaceId } from "./api/contracts";
import { CommandPalette, type PaletteAction } from "./components/CommandPalette";
import { AppShell, WORKSPACE_ITEMS } from "./components/shell/AppShell";
import { ContextSummaryPanel, WorkspaceView } from "./components/workspaces/WorkspaceView";

export function App({ apiClient }: { apiClient?: LoopbackApiClient }) {
  const client = useMemo(() => apiClient ?? new LoopbackApiClient(), [apiClient]);
  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceId>("acervo");
  const [theme, setTheme] = useState<ThemeId>("darkroom");
  const [contextOpen, setContextOpen] = useState(true);
  const [paletteOpen, setPaletteOpen] = useState(false);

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
        setActiveWorkspace(match.id);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [paletteOpen]);

  const actions = useMemo<PaletteAction[]>(
    () => [
      ...WORKSPACE_ITEMS.map((item) => ({
        id: `ws-${item.id}`,
        group: "Workspace",
        label: `Ir para ${item.label}`,
        hint: item.shortcut,
        onSelect: () => setActiveWorkspace(item.id),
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
    [contextOpen]
  );

  return (
    <TooltipPrimitive.Provider delayDuration={250}>
      <AppShell
        activeWorkspace={activeWorkspace}
        onSelectWorkspace={setActiveWorkspace}
        theme={theme}
        onChangeTheme={setTheme}
        contextOpen={contextOpen}
        onToggleContext={() => setContextOpen((prev) => !prev)}
        onOpenPalette={() => setPaletteOpen(true)}
        contextPanel={<ContextSummaryPanel workspace={activeWorkspace} />}
      >
        <WorkspaceView workspace={activeWorkspace} apiClient={client} />
      </AppShell>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} actions={actions} />
    </TooltipPrimitive.Provider>
  );
}

export default App;
