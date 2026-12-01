import Link from "next/link";
import type { ButtonHTMLAttributes, ReactNode } from "react";

type Props = { variant?: "primary" | "secondary" | "ghost"; sm?: boolean; href?: string; children: ReactNode; className?: string }
  & Omit<ButtonHTMLAttributes<HTMLButtonElement>, "className" | "children">;

/** The one button hierarchy: primary (accent), secondary (outline, default), ghost (text). A link when `href` is set. */
export default function Button({ variant = "secondary", sm, href, className = "", children, ...rest }: Props) {
  const c = `btn${variant === "secondary" ? "" : ` ${variant}`}${sm ? " sm" : ""}${className ? ` ${className}` : ""}`;
  if (href) return <Link href={href} className={c} style={rest.style} data-testid={(rest as Record<string, string>)["data-testid"]}>{children}</Link>;
  return <button type="button" className={c} {...rest}>{children}</button>;
}
