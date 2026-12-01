import type { HTMLAttributes, ReactNode } from "react";

/** The default container: 1px border, surface fill, optional 40px header with a mono label and an action slot. */
export default function Panel({ label, action, flush, className = "", children, ...rest }: { label?: string; action?: ReactNode; flush?: boolean } & HTMLAttributes<HTMLElement>) {
  return (
    <section {...rest} className={`panel${flush ? " flush" : ""}${className ? ` ${className}` : ""}`}>
      {(label || action) && (
        <header>
          <span className="label-mono">{label}</span>
          {action && <div className="act">{action}</div>}
        </header>
      )}
      <div className="body">{children}</div>
    </section>
  );
}
