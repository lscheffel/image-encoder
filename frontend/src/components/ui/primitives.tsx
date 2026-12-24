import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import { clsx } from "clsx";
import type { ButtonHTMLAttributes, HTMLAttributes, InputHTMLAttributes, ReactNode } from "react";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: Array<string | undefined | null | false>): string {
  return twMerge(clsx(inputs));
}

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: "sm" | "md";
}

export function Button({
  className,
  variant = "secondary",
  size = "md",
  type = "button",
  ...props
}: ButtonProps) {
  const variantClasses: Record<ButtonVariant, string> = {
    primary:
      "bg-[var(--accent-primary)] text-[var(--accent-on-primary)] hover:bg-[var(--accent-primary-hover)] border-transparent font-medium",
    secondary:
      "bg-[var(--surface-elevated)] text-[var(--text-primary)] border-[var(--border-subtle)] hover:bg-[var(--surface-hover)] hover:border-[var(--border-strong)]",
    ghost:
      "bg-transparent text-[var(--text-secondary)] border-transparent hover:bg-[var(--surface-hover)] hover:text-[var(--text-primary)]",
    danger:
      "bg-[var(--status-blocked-bg)] text-[var(--status-blocked-fg)] border-[var(--border-subtle)] hover:border-[var(--border-strong)]",
  };
  const sizeClasses = size === "sm" ? "h-7 px-2.5 text-xs gap-1.5" : "h-8 px-3 text-sm gap-2";
  return (
    <button
      type={type}
      className={cn(
        "inline-flex items-center justify-center rounded-[var(--radius-md)] border transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap",
        variantClasses[variant],
        sizeClasses,
        className
      )}
      {...props}
    />
  );
}

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "h-8 w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-2.5 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--focus-ring)]",
        className
      )}
      {...props}
    />
  );
}

export interface PanelProps extends HTMLAttributes<HTMLDivElement> {
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
}

export function Panel({ title, subtitle, actions, className, children, ...props }: PanelProps) {
  return (
    <section
      className={cn(
        "rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-panel)]",
        className
      )}
      {...props}
    >
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-3.5 py-2.5">
          <div className="min-w-0">
            {title && (
              <h2 className="truncate text-sm font-semibold text-[var(--text-primary)]">
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="truncate text-xs text-[var(--text-muted)]">{subtitle}</p>
            )}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className="p-3.5">{children}</div>
    </section>
  );
}

export type StatusTone =
  | "operational"
  | "uncalibrated"
  | "non_operational"
  | "blocked"
  | "info";

export interface StatusBadgeProps {
  tone: StatusTone;
  label: string;
  className?: string;
}

export function StatusBadge({ tone, label, className }: StatusBadgeProps) {
  const toneClasses: Record<StatusTone, string> = {
    operational: "bg-[var(--status-operational-bg)] text-[var(--status-operational-fg)]",
    uncalibrated: "bg-[var(--status-uncalibrated-bg)] text-[var(--status-uncalibrated-fg)]",
    non_operational:
      "bg-[var(--status-non-operational-bg)] text-[var(--status-non-operational-fg)]",
    blocked: "bg-[var(--status-blocked-bg)] text-[var(--status-blocked-fg)]",
    info: "bg-[var(--status-info-bg)] text-[var(--status-info-fg)]",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-[var(--radius-sm)] px-2 py-0.5 text-[11px] font-medium tracking-wide",
        toneClasses[tone],
        className
      )}
    >
      {label}
    </span>
  );
}

export function Tooltip({ content, children }: { content: string; children: ReactNode }) {
  return (
    <TooltipPrimitive.Tooltip>
      <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Content
          side="right"
          sideOffset={8}
          className="z-50 rounded-[var(--radius-sm)] border border-[var(--border-strong)] bg-[var(--surface-elevated)] px-2 py-1 text-xs text-[var(--text-primary)] shadow-[var(--shadow-overlay)]"
        >
          {content}
          <TooltipPrimitive.Arrow className="fill-[var(--surface-elevated)]" />
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Tooltip>
  );
}
