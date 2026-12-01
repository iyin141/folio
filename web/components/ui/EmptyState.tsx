import type { ReactNode } from "react";

/** Mono label, one sentence, a next action. The real stack starts with no books, so every page must render this, not blank space. */
export default function EmptyState({ label, children, action }: { label: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty" data-testid="empty">
      <span className="label-mono">{label}</span>
      <p>{children}</p>
      {action}
    </div>
  );
}
