import type { ReactNode } from "react";
import { Text } from "@botiverse/raft-ui";

/** Mono meta line in the hint tier, e.g. timestamps, ids and counts. */
export function Meta({
  className = "",
  children,
}: {
  className?: string;
  children: ReactNode;
}) {
  return (
    <Text.Mono size="meta" render={<span />} className={`tabular-nums ${className}`}>
      {children}
    </Text.Mono>
  );
}

/** Secondary caption text in the hint tier for subtitles and data notes. */
export function Caption({
  className = "",
  children,
}: {
  className?: string;
  children: ReactNode;
}) {
  return (
    <Text.Sans size="caption" variant="note" render={<span />} className={`font-medium ${className}`}>
      {children}
    </Text.Sans>
  );
}

/** A small inline code token. */
export function Code({ className = "", children }: { className?: string; children: ReactNode }) {
  return (
    <code
      className={`rounded-[4px] border border-line-hairline bg-fill-subtle px-1 py-px font-mono text-mono-code text-foreground ${className}`}
    >
      {children}
    </code>
  );
}