import type { HTMLAttributes } from "react";

/** A passage: 3px left rule, muted fill. Serif is allowed here (book text) and only here. */
export default function Quote({ serif = true, active, className = "", ...rest }: { serif?: boolean; active?: boolean } & HTMLAttributes<HTMLQuoteElement>) {
  return <blockquote {...rest} className={`quote${serif ? " serif" : ""}${active ? " active" : ""}${className ? ` ${className}` : ""}`} />;
}
