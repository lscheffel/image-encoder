import {
  Activity,
  Command,
  FolderArchive,
  MonitorCog,
  Moon,
  PanelRightClose,
  PanelRightOpen,
  SearchCheck,
  Sun,
  Contrast,
} from "lucide-react";
import type { ReactNode } from "react";
import type { ThemeId, WorkspaceId } from "../../api/contracts";
import { CURRENT_GOVERNANCE_SNAPSHOT } from "../../api/contracts";
import { Button, StatusBadge, Tooltip, cn } from "../ui/primitives";

export interface WorkspaceNavItem {
  id: WorkspaceId;
  label: string;
  shortcut: string;
  description: string;
  icon: typeof FolderArchive;
}

export const WORKSPACE_ITEMS: WorkspaceNavItem[] = [
  {
    id: "acervo",
    label: "Acervo",
    shortcut: "1",
    description: "Visão geral do catálogo e pastas autorizadas",
    icon: FolderArchive,
  },
  {
    id: "operacoes",
    label: "Operações",
    shortcut: "2",
    description: "Executar varreduras, ingestão, dedup e conversão",
    icon: Activity,
  },
  {
    id: "inspecao",
    label: "Inspeção",
    shortcut: "3",
    description: "Revisar alertas de qualidade, derivações e handoffs",
    icon: SearchCheck,
  },
  {
    id: "sistema",
    label: "Sistema",
    shortcut: "4",
    description: "Diagnóstico local, ferramentas e perfis",
    icon: MonitorCog,
  },
];

const THEME_ORDER: ThemeId[] = ["darkroom", "midnight", "light"];

const THEME_META: Record<ThemeId, { label: string; icon: typeof Moon }> = {
  darkroom: { label: "Darkroom", icon: Contrast },
  midnight: { label: "Midnight", icon: Moon },
  light: { label: "Light", icon: Sun },
};

export interface AppShellProps {
  activeWorkspace: WorkspaceId;
  onSelectWorkspace: (workspace: WorkspaceId) => void;
  theme: ThemeId;
  onChangeTheme: (theme: ThemeId) => void;
  contextOpen: boolean;
  onToggleContext: () => void;
  onOpenPalette: () => void;
  contextPanel: ReactNode;
  children: ReactNode;
}

/**
 * Persistent five-slot Darkroom Studio application shell:
 * 1. GlobalHeader
 * 2. ActivityRail
 * 3. WorkspaceViewport
 * 4. ContextualPanel
 * 5. StatusFooter
 */
export function AppShell({
  activeWorkspace,
  onSelectWorkspace,
  theme,
  onChangeTheme,
  contextOpen,
  onToggleContext,
  onOpenPalette,
  contextPanel,
  children,
}: AppShellProps) {
  const currentMeta =
    WORKSPACE_ITEMS.find((item) => item.id === activeWorkspace) ?? WORKSPACE_ITEMS[0]!;
  const ThemeIcon = THEME_META[theme].icon;
  const nextTheme = THEME_ORDER[(THEME_ORDER.indexOf(theme) + 1) % THEME_ORDER.length]!;

  return (
    <div
      className="grid h-full w-full overflow-hidden bg-[var(--surface-canvas)] text-[var(--text-primary)]"
      style={{
        gridTemplateRows: "44px minmax(0, 1fr) 28px",
        gridTemplateColumns: contextOpen
          ? "56px minmax(0, 1fr) minmax(240px, 300px)"
          : "56px minmax(0, 1fr)",
      }}
      data-testid="app-shell"
    >
      {/* Slot 1: GlobalHeader */}
      <header
        data-testid="slot-global-header"
        className="col-span-full flex items-center justify-between gap-3 border-b border-[var(--border-subtle)] bg-[var(--surface-panel)] px-3"
      >
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex items-center gap-2">
            <span
              className="inline-block h-2.5 w-2.5 rounded-full bg-[var(--accent-primary)]"
              aria-hidden="true"
            />
            <span className="font-mono text-xs font-semibold tracking-tight text-[var(--text-primary)]">
              image-encoder
            </span>
          </div>
          <span className="text-[var(--border-strong)]" aria-hidden="true">
            /
          </span>
          <span className="truncate text-sm font-medium text-[var(--text-primary)]">
            {currentMeta.label}
          </span>
          <StatusBadge
            tone="uncalibrated"
            label="Garantia estrutural"
            className="whitespace-nowrap"
          />
          <span className="sr-only">
            Escopo {CURRENT_GOVERNANCE_SNAPSHOT.assurance_scope}, perfis não calibrados, HDR não operacional
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            size="sm"
            variant="secondary"
            onClick={onOpenPalette}
            aria-label="Abrir paleta de comandos"
          >
            <Command className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">Comandos</span>
            <kbd className="ml-1 rounded bg-[var(--surface-canvas)] px-1 font-mono text-[10px] text-[var(--text-muted)]">
              Ctrl+K
            </kbd>
          </Button>

          <Button
            size="sm"
            variant="ghost"
            onClick={() => onChangeTheme(nextTheme)}
            aria-label={`Alternar tema (atual: ${THEME_META[theme].label})`}
            title={`Tema: ${THEME_META[theme].label}`}
          >
            <ThemeIcon className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden md:inline">{THEME_META[theme].label}</span>
          </Button>

          <Button
            size="sm"
            variant="ghost"
            onClick={onToggleContext}
            aria-expanded={contextOpen}
            aria-label={contextOpen ? "Recolher painel contextual" : "Expandir painel contextual"}
          >
            {contextOpen ? (
              <PanelRightClose className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <PanelRightOpen className="h-3.5 w-3.5" aria-hidden="true" />
            )}
          </Button>
        </div>
      </header>

      {/* Slot 2: ActivityRail */}
      <nav
        data-testid="slot-activity-rail"
        aria-label="Workspaces principais"
        className="flex flex-col items-center gap-1.5 border-r border-[var(--border-subtle)] bg-[var(--surface-panel)] py-2.5"
      >
        {WORKSPACE_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = item.id === activeWorkspace;
          return (
            <Tooltip key={item.id} content={`${item.label} (${item.shortcut})`}>
              {/* Justified native button exception: icon-only ActivityRail slot requiring
                  aria-current="page" and Radix TooltipPrimitive.Trigger asChild forwarding. */}
              <button
                type="button"
                aria-label={item.label}
                aria-current={active ? "page" : undefined}
                onClick={() => onSelectWorkspace(item.id)}
                className={cn(
                  "relative flex h-10 w-10 items-center justify-center rounded-[var(--radius-md)] border transition-colors cursor-pointer",
                  active
                    ? "border-[var(--accent-primary)] bg-[var(--accent-soft)] text-[var(--accent-primary)]"
                    : "border-transparent text-[var(--text-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--text-primary)]"
                )}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
              </button>
            </Tooltip>
          );
        })}
      </nav>

      {/* Slot 3: WorkspaceViewport */}
      <main
        data-testid="slot-workspace-viewport"
        className="min-h-0 overflow-y-auto bg-[var(--surface-canvas)] p-4"
        aria-label={`Workspace ${currentMeta.label}`}
      >
        {children}
      </main>

      {/* Slot 4: Contextual panel */}
      {contextOpen && (
        <aside
          data-testid="slot-contextual-panel"
          aria-label="Painel contextual"
          className="hidden min-h-0 overflow-y-auto border-l border-[var(--border-subtle)] bg-[var(--surface-panel)] p-3.5 md:block"
        >
          {contextPanel}
        </aside>
      )}

      {/* Slot 5: StatusFooter */}
      <footer
        data-testid="slot-status-footer"
        className="col-span-full flex items-center justify-between gap-4 border-t border-[var(--border-subtle)] bg-[var(--surface-panel)] px-3 text-[11px] text-[var(--text-muted)]"
      >
        <div className="flex items-center gap-3 overflow-hidden">
          <span className="truncate">Sessão local isolada (sem persistência em navegador)</span>
        </div>
        <div className="flex shrink-0 items-center gap-3">
          <span>Tema: {THEME_META[theme].label}</span>
        </div>
      </footer>
    </div>
  );
}
