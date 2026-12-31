"use client";

import clsx from "clsx";
import { Loader, X } from "lucide-react";
import { type ButtonSize, type ButtonTone, buttonClass } from "@/lib/button";
import { useEffect, useId, useRef, useState } from "react";

export { buttonClass };

type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  tone?: ButtonTone;
  size?: ButtonSize;
  busy?: boolean;
};

export function Button({ tone, size, busy, className, children, disabled, ...rest }: ButtonProps) {
  return (
    <button type="button" {...rest} disabled={disabled || busy} className={clsx(buttonClass(tone, size), className)}>
      {busy && <Loader className="animate-spin" />}
      {children}
    </button>
  );
}

export function IconButton({ label, className, ...rest }: ButtonProps & { label: string }) {
  return (
    <Button {...rest} aria-label={label} title={label} tone={rest.tone ?? "ghost"} className={clsx("aspect-square px-0!", className)} />
  );
}

export const Card = ({ className, ...rest }: React.HTMLAttributes<HTMLDivElement>) => (
  <div {...rest} className={clsx("rounded-2xl border border-line bg-surface", className)} />
);

export function PageHeader({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3 lg:mb-8">
      <h1 className="text-3xl font-semibold lg:text-4xl">{title}</h1>
      {children}
    </header>
  );
}

export function Toggle({ label, hint, checked, onChange }: {
  label: string; hint?: string; checked: boolean; onChange: (value: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-4 py-2">
      <span>
        <span className="block text-[0.9375rem]">{label}</span>
        {hint && <span className="mt-0.5 block text-sm text-muted">{hint}</span>}
      </span>
      <input type="checkbox" role="switch" checked={checked} onChange={(e) => onChange(e.target.checked)} className="peer sr-only" />
      <span
        aria-hidden
        className="relative h-6 w-11 shrink-0 rounded-full bg-line transition-colors after:absolute after:left-0.5 after:top-0.5 after:size-5 after:rounded-full after:bg-ink after:transition-transform peer-checked:bg-accent peer-checked:after:translate-x-5 peer-checked:after:bg-accent-ink peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent"
      />
    </label>
  );
}

export function NumberField({ label, hint, value, onChange, min, max, step = 1, unit }: {
  label: string; hint?: string; value: number; onChange: (value: number) => void;
  min: number; max: number; step?: number; unit?: string;
}) {
  const id = useId();
  // Keep what is being typed, so the box can be empty for a moment.
  const [draft, setDraft] = useState<string | null>(null);
  const commit = () => {
    if (draft !== null && draft.trim() !== "" && Number.isFinite(Number(draft))) {
      const next = Math.min(max, Math.max(min, Number(draft)));
      onChange(step === 1 ? Math.round(next) : next);
    }
    setDraft(null);
  };
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-medium">{label}</label>
      <div className="relative">
        <input
          id={id} type="number" inputMode={step === 1 ? "numeric" : "decimal"} min={min} max={max} step={step}
          value={draft ?? value} onChange={(e) => setDraft(e.target.value)} onBlur={commit}
          onKeyDown={(e) => e.key === "Enter" && commit()}
          className={clsx("field font-mono", unit && "pr-20")}
        />
        {unit && <span className="pointer-events-none absolute inset-y-0 right-9 flex items-center text-sm text-muted">{unit}</span>}
      </div>
      {hint && <p className="mt-1.5 text-sm text-muted">{hint}</p>}
    </div>
  );
}

export function SelectField({ label, hint, value, onChange, options, hideLabel, className }: {
  label: string; hint?: string; value: string; onChange: (value: string) => void;
  options: { value: string; label: string }[]; hideLabel?: boolean; className?: string;
}) {
  const id = useId();
  return (
    <div className={className}>
      <label htmlFor={id} className={hideLabel ? "sr-only" : "mb-1.5 block text-sm font-medium"}>{label}</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)} className="field pr-2">
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      {hint && <p className="mt-1.5 text-sm text-muted">{hint}</p>}
    </div>
  );
}

const statusStyle: Record<string, [string, string]> = {
  pending: ["Waiting", "text-muted"],
  running: ["Scanning", "text-warn"],
  processing: ["Processing", "text-warn"],
  completed: ["Completed", "text-good"],
  stopped: ["Stopped", "text-muted"],
  failed: ["Failed", "text-bad"],
};

export function StatusBadge({ status }: { status: string }) {
  const [label, color] = statusStyle[status] ?? [status, "text-muted"];
  const live = status === "running" || status === "processing";
  return (
    <span className={clsx("inline-flex items-center gap-1.5 whitespace-nowrap text-sm font-medium", color)}>
      <span className={clsx("size-2 rounded-full bg-current", live && "animate-pulse")} />
      {label}
    </span>
  );
}

/** Native <dialog>: focus trapping, Escape and inert background come from the browser. */
export function Dialog({ title, onClose, children, wide }: {
  title: string; onClose: () => void; children: React.ReactNode; wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onMouseDown={(e) => e.target === ref.current && onClose()}
      className={clsx(
        "m-auto max-h-[92dvh] w-[calc(100%-1.5rem)] overflow-hidden rounded-2xl border border-line bg-surface p-0 opacity-100 transition-[opacity,transform] duration-200 starting:translate-y-3 starting:opacity-0",
        wide ? "max-w-6xl" : "max-w-lg",
      )}
    >
      <div className="flex max-h-[92dvh] flex-col">
        <div className="flex items-center justify-between gap-4 border-b border-line py-2.5 pl-5 pr-2.5">
          <h2 id={titleId} className="min-w-0 truncate text-lg font-semibold">{title}</h2>
          <IconButton label="Close" onClick={onClose}><X /></IconButton>
        </div>
        <div className="min-h-0 overflow-y-auto overscroll-contain">{children}</div>
      </div>
    </dialog>
  );
}

export function ConfirmDialog({ title, text, action, onConfirm, onClose }: {
  title: string; text: string; action: string; onConfirm: () => Promise<unknown>; onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);
  return (
    <Dialog title={title} onClose={onClose}>
      <p className="px-5 pt-4 text-muted">{text}</p>
      <div className="flex justify-end gap-2 p-5">
        <Button onClick={onClose}>Cancel</Button>
        <Button
          tone="danger" busy={busy}
          onClick={async () => { setBusy(true); await onConfirm(); onClose(); }}
        >
          {action}
        </Button>
      </div>
    </Dialog>
  );
}

export function EmptyState({ icon, title, text, children }: {
  icon: React.ReactNode; title: string; text: string; children?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center [&>svg]:mb-4 [&>svg]:size-9 [&>svg]:text-muted">
      {icon}
      <h2 className="text-lg font-semibold">{title}</h2>
      <p className="mb-5 mt-1 max-w-sm text-muted">{text}</p>
      {children}
    </div>
  );
}

export const Skeleton = ({ className }: { className?: string }) => (
  <div className={clsx("animate-pulse rounded-lg bg-raised", className)} />
);

export function ErrorNote({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  return (
    <Card role="alert" className="flex flex-wrap items-center justify-between gap-3 p-4">
      <p className="text-bad">{error.message}</p>
      {onRetry && <Button size="sm" onClick={onRetry}>Try again</Button>}
    </Card>
  );
}

export function Pager({ page, size, total, onPage }: {
  page: number; size: number; total: number; onPage: (page: number) => void;
}) {
  const pages = Math.ceil(total / size);
  if (pages < 2) return null;
  return (
    <nav aria-label="Pages" className="mt-4 flex items-center justify-between gap-3">
      <Button size="sm" disabled={page === 0} onClick={() => onPage(page - 1)}>Previous</Button>
      <span className="font-mono text-sm text-muted">{page + 1} / {pages}</span>
      <Button size="sm" disabled={page + 1 >= pages} onClick={() => onPage(page + 1)}>Next</Button>
    </nav>
  );
}

export function ProgressBar({ value, label }: { value: number; label: string }) {
  return (
    <div
      role="progressbar" aria-label={label} aria-valuenow={Math.round(value)} aria-valuemin={0} aria-valuemax={100}
      className="h-2 overflow-hidden rounded-full bg-raised"
    >
      <div className="h-full rounded-full bg-accent transition-[width] duration-700 ease-out" style={{ width: `${value}%` }} />
    </div>
  );
}
