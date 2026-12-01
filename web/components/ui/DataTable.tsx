import type { ReactNode } from "react";

/** Table frame: scrolls sideways inside its panel, optional sticky first column, collapsed borders. Rows come from the caller. */
export default function DataTable({ caption, sticky, testId, children }: { caption: string; sticky?: boolean; testId?: string; children: ReactNode }) {
  return (
    <div className="scroll">
      <table className={`table${sticky ? " sticky" : ""}`} data-testid={testId}>
        <caption className="sr-only">{caption}</caption>
        {children}
      </table>
    </div>
  );
}
