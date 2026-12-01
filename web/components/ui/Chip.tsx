import Link from "next/link";
import type { ButtonHTMLAttributes, ReactNode } from "react";

type Base = { active?: boolean; mono?: boolean; tone?: "up" | "down"; children: ReactNode; className?: string };
const cls = ({ active, mono, tone, className }: Base) => `chip${active ? " active" : ""}${mono ? " mono" : ""}${tone ? ` ${tone}` : ""}${className ? ` ${className}` : ""}`;

/** Pill. Plain `<span>` by default, a button with `onClick`, a link with `href`. Active = the cited one (accent). */
export default function Chip(p: Base & { href?: string } & Omit<ButtonHTMLAttributes<HTMLButtonElement>, "className" | "children">) {
  const { active, mono, tone, className, children, href, ...rest } = p;
  const c = cls({ active, mono, tone, className, children });
  if (href) return <Link href={href} className={c}>{children}</Link>;
  if (rest.onClick) return <button type="button" className={c} {...rest}>{children}</button>;
  return <span className={c} {...(rest as object)}>{children}</span>;
}
