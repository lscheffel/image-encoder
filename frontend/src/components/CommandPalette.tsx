import * as Dialog from "@radix-ui/react-dialog";
import { Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Input, cn } from "./ui/primitives";

export interface PaletteAction {
  id: string;
  label: string;
  group: string;
  hint?: string;
  onSelect: () => void;
}

export interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  actions: PaletteAction[];
}

export function CommandPalette({ open, onOpenChange, actions }: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return actions;
    return actions.filter(
      (a) =>
        a.label.toLowerCase().includes(q) ||
        a.group.toLowerCase().includes(q) ||
        (a.hint ?? "").toLowerCase().includes(q)
    );
  }, [actions, query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setSelectedIndex(0);
    }
  }, [open]);

  useEffect(() => {
    if (selectedIndex >= filtered.length) {
      setSelectedIndex(0);
    }
  }, [filtered.length, selectedIndex]);

  const execute = (action: PaletteAction | undefined) => {
    if (!action) return;
    onOpenChange(false);
    action.onSelect();
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-[1px]" />
        <Dialog.Content
          aria-label="Paleta de comandos"
          className="fixed left-1/2 top-[18%] z-50 w-[min(92vw,520px)] -translate-x-1/2 overflow-hidden rounded-[var(--radius-lg)] border border-[var(--border-strong)] bg-[var(--surface-panel)] shadow-[var(--shadow-overlay)]"
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setSelectedIndex((idx) => (filtered.length ? (idx + 1) % filtered.length : 0));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setSelectedIndex((idx) =>
                filtered.length ? (idx - 1 + filtered.length) % filtered.length : 0
              );
            } else if (e.key === "Enter") {
              e.preventDefault();
              execute(filtered[selectedIndex]);
            }
          }}
        >
          <Dialog.Title className="sr-only">Paleta de comandos</Dialog.Title>
          <Dialog.Description className="sr-only">
            Navegue pelos workspaces, alterne temas ou ajuste o painel contextual usando o teclado.
          </Dialog.Description>
          <div className="flex items-center gap-2 border-b border-[var(--border-subtle)] px-3 py-2.5">
            <Search className="h-4 w-4 shrink-0 text-[var(--text-muted)]" aria-hidden="true" />
            <Input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Buscar workspace, tema ou ação..."
              aria-label="Filtrar comandos"
              className="border-transparent bg-transparent px-1 focus:border-transparent focus:outline-none"
            />
          </div>
          <ul role="listbox" aria-label="Comandos disponíveis" className="max-h-72 overflow-y-auto p-1.5">
            {filtered.length === 0 ? (
              <li className="px-3 py-4 text-center text-xs text-[var(--text-muted)]">
                Nenhum comando encontrado.
              </li>
            ) : (
              filtered.map((action, idx) => {
                const active = idx === selectedIndex;
                return (
                  <li
                    key={action.id}
                    role="option"
                    aria-selected={active}
                    onMouseEnter={() => setSelectedIndex(idx)}
                    onClick={() => execute(action)}
                    className={cn(
                      "flex cursor-pointer items-center justify-between gap-2 rounded-[var(--radius-sm)] px-3 py-2 text-sm transition-colors",
                      active
                        ? "bg-[var(--accent-soft)] text-[var(--text-primary)]"
                        : "text-[var(--text-secondary)] hover:bg-[var(--surface-hover)]"
                    )}
                  >
                    <span className="truncate">
                      <span className="mr-2 font-mono text-[10px] uppercase text-[var(--text-muted)]">
                        {action.group}
                      </span>
                      {action.label}
                    </span>
                    {action.hint && (
                      <kbd className="rounded bg-[var(--surface-canvas)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-muted)]">
                        {action.hint}
                      </kbd>
                    )}
                  </li>
                );
              })
            )}
          </ul>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
