import type { ChangeEvent, ReactNode } from "react";
import { Search } from "lucide-react";
import { Badge, Text } from "@botiverse/raft-ui";
import { Caption } from "@/ui/Text";

export function SearchField({
  value,
  onChange,
  placeholder = "搜索",
  className = "",
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  className?: string;
}) {
  return (
    <label
      className={`inline-flex h-control-small items-center gap-2 rounded-control border-[1.5px] border-line-field bg-layer-card px-2.5 text-foreground focus-within:shadow-focus ${className}`}
    >
      <Search className="size-4 shrink-0 text-foreground-hint" aria-hidden />
      <input
        type="search"
        value={value}
        onChange={(event: ChangeEvent<HTMLInputElement>) => onChange(event.target.value)}
        placeholder={placeholder}
        aria-label={placeholder}
        className="h-full min-w-0 flex-1 border-0 bg-transparent p-0 text-body text-foreground outline-none placeholder:text-foreground-hint"
      />
    </label>
  );
}

export function PageToolbar({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center gap-2">{children}</div>;
}

export function SectionLabel({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <Text.Sans size="group" render={<span />} className={className}>
      {children}
    </Text.Sans>
  );
}

export type Tone = "success" | "warning" | "danger" | "muted" | "information" | "accent";

const BADGE_TONE: Record<Tone, "success" | "warning" | "danger" | "muted" | "information" | "accent"> = {
  success: "success",
  warning: "warning",
  danger: "danger",
  muted: "muted",
  information: "information",
  accent: "accent",
};

export function ToneBadge({
  tone,
  children,
  className = "",
}: {
  tone: Tone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <Badge appearance="soft" variant={BADGE_TONE[tone]} className={className}>
      {children}
    </Badge>
  );
}

export function FieldRow({
  label,
  children,
  mono = false,
}: {
  label: string;
  children: ReactNode;
  mono?: boolean;
}) {
  return (
    <div className="grid grid-cols-[minmax(88px,max-content)_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-footnote">
      <dt>
        <Caption>{label}</Caption>
      </dt>
      <dd className={`m-0 min-w-0 ${mono ? "font-mono text-mono-meta" : ""}`}>{children}</dd>
    </div>
  );
}

export function FileDropHint({ children }: { children: ReactNode }) {
  return (
    <div className="grid place-items-center gap-1 rounded-container border border-dashed border-line-field bg-fill-subtle px-4 py-5 text-center">
      {children}
    </div>
  );
}
/** Summary / filter tile used at the top of full-width pages. */
export function StatTile({
  label,
  value,
  hint,
  active = false,
  onClick,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  active?: boolean;
  onClick?: () => void;
}) {
  const body = (
    <>
      <span className="flex items-center justify-between gap-2">
        <Caption className="font-medium">{label}</Caption>
        {onClick ? (
          <span
            aria-hidden
            className={`inline-flex size-3.5 items-center justify-center rounded-[3px] border-[1.5px] border-sticker-ink ${
              active ? "bg-attention-400" : "bg-layer-card"
            }`}
          />
        ) : null}
      </span>
      <span className="font-mono text-title leading-none font-bold tabular-nums text-foreground">{value}</span>
      {hint ? <Caption>{hint}</Caption> : null}
    </>
  );

  if (onClick) {
    return (
      <button
        type="button"
        aria-pressed={active}
        onClick={onClick}
        className={`grid content-start gap-1.5 rounded-container border-[1.5px] p-3.5 text-left transition-colors focus-visible:shadow-focus focus-visible:outline-none ${
          active
            ? "border-sticker-ink bg-fill-medium"
            : "border-line-hairline bg-layer-card hover:bg-fill-subtle"
        }`}
      >
        {body}
      </button>
    );
  }

  return (
    <div className="grid content-start gap-1.5 rounded-container border border-line-hairline bg-layer-card p-3.5">
      {body}
    </div>
  );
}