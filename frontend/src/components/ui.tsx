import { AlertTriangle, CheckCircle2, ChevronDown, XCircle } from "lucide-react";
import { Collapsible } from "radix-ui";
import type { ButtonHTMLAttributes, ReactNode } from "react";

export function Button({
  tone = "quiet", className = "", ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: "main" | "quiet" }) {
  return <button type="button" {...props} className={`${buttonClass(tone)} ${className}`} />;
}

export function buttonClass(tone: "main" | "quiet") {
  const look =
    tone === "main"
      ? "bg-amber text-on-amber hover:brightness-110"
      : "border border-line text-ink hover:bg-raised";
  return `inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 font-semibold transition disabled:opacity-50 ${look}`;
}

export function Page({ title, intro, children }: { title: string; intro?: string; children: ReactNode }) {
  return (
    <div>
      <h1 className="text-3xl font-bold tracking-tight">{title}</h1>
      {intro && <p className="mt-2 max-w-[62ch] text-lg text-soft">{intro}</p>}
      <div className="mt-8">{children}</div>
    </div>
  );
}

export function StatusIcon({ status }: { status: "ok" | "attention" | "problem" }) {
  if (status === "ok") return <CheckCircle2 className="size-5 shrink-0 text-good" aria-label="Working" />;
  if (status === "attention")
    return <AlertTriangle className="size-5 shrink-0 text-amber" aria-label="Needs attention" />;
  return <XCircle className="size-5 shrink-0 text-bad" aria-label="Problem" />;
}

export function Problem({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="flex gap-2 py-2 text-bad">
      <XCircle className="mt-0.5 size-5 shrink-0" aria-hidden="true" />
      {error instanceof Error ? error.message : "Something went wrong."}
    </p>
  );
}

export const Loading = () => <p role="status" className="py-4 text-soft">Loading</p>;

export function Advanced({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Collapsible.Root className="mt-8 border-t border-line pt-3">
      <Collapsible.Trigger className="group flex min-h-11 items-center gap-2 font-semibold">
        <ChevronDown className="size-5 transition group-data-[state=closed]:-rotate-90" aria-hidden="true" />
        {label}
      </Collapsible.Trigger>
      <Collapsible.Content className="pt-3">{children}</Collapsible.Content>
    </Collapsible.Root>
  );
}

/** A label and explanation on the left, its control on the right. */
export function Field({ id, label, help, children }: { id: string; label: string; help: string; children: ReactNode }) {
  return (
    <div className="grid gap-x-8 gap-y-2 py-4 sm:grid-cols-[1fr_15rem] sm:items-center">
      <div>
        <label htmlFor={id} className="font-semibold">{label}</label>
        <p id={`${id}-help`} className="text-soft">{help}</p>
      </div>
      {children}
    </div>
  );
}

export const inputClass =
  "min-h-11 w-full rounded-lg border border-line bg-panel px-3 text-ink aria-invalid:border-bad";

export const gigabytes = (bytes: number) => `${(bytes / 1e9).toFixed(1)} GB`;
