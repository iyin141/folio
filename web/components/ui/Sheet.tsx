"use client";
import { useEffect, useRef, type ReactNode } from "react";

/** Right drawer for details. Esc or the overlay closes it; focus moves in and returns to the opener. */
export default function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const closeBtn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement as HTMLElement | null;
    closeBtn.current?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("keydown", key); opener?.focus?.(); };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <>
      <div className="sheet-overlay" onClick={onClose} aria-hidden />
      <div className="sheet" role="dialog" aria-modal="true" aria-label={title} data-testid="sheet">
        <div className="sheet-head">
          <h2 style={{ margin: 0 }}>{title}</h2>
          <button ref={closeBtn} className="btn sm" onClick={onClose} aria-label="Close">Close</button>
        </div>
        {children}
      </div>
    </>
  );
}
