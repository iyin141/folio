"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import Chip from "@/components/ui/Chip";
import DataTable from "@/components/ui/DataTable";
import EmptyState from "@/components/ui/EmptyState";
import ErrorNote from "@/components/ui/ErrorNote";
import OrbStatus, { type OrbPhase } from "@/components/ui/OrbStatus";
import PageHeader from "@/components/ui/PageHeader";
import Panel from "@/components/ui/Panel";
import { api } from "@/lib/api";
import type { Upload, UploadStatus } from "@/lib/types";

const PROGRESS: Partial<Record<UploadStatus, [OrbPhase, string]>> = {
  queued: ["routing", "Waiting in line"], fetching: ["retrieval", "Fetching the page"], reading: ["rerank", "Reading the text"], indexing: ["composing", "Indexing"],
};
const busy = (u: Upload) => u.status in PROGRESS;
const mb = (n: number) => `${(n / 1048576).toFixed(n < 10485760 ? 1 : 0)} MB`;

function expiry(iso: string) {
  const h = (Date.parse(iso) - Date.now()) / 3_600_000;
  if (h <= 0) return "expired";
  if (h < 1) return "in under an hour";
  return h < 36 ? `in ${Math.round(h)} hours` : `in ${Math.round(h / 24)} days`;
}

export default function UploadsPage() {
  const qc = useQueryClient();
  const session = useQuery({ queryKey: ["session"], queryFn: api.session });
  const uploads = useQuery({
    queryKey: ["uploads"], queryFn: api.uploads,
    refetchInterval: (q) => (q.state.data?.some(busy) ? 2000 : false),   // poll only while something is in progress
  });
  const [err, setErr] = useState<unknown>(null);
  const [url, setUrl] = useState("");
  const [over, setOver] = useState(false);
  const [confirm, setConfirm] = useState<string | null>(null);
  const lim = session.data?.limits;
  const rows = uploads.data ?? [];
  const nBusy = rows.filter(busy).length;

  const refresh = () => { for (const k of ["uploads", "session", "books"]) qc.invalidateQueries({ queryKey: [k] }); };
  // counts and the book list change when processing finishes
  const prev = useRef(nBusy);
  useEffect(() => { if (prev.current > 0 && nBusy === 0) refresh(); prev.current = nBusy; });   // eslint-disable-line react-hooks/exhaustive-deps

  const add = useMutation({
    mutationFn: (v: File | string) => (typeof v === "string" ? api.uploadUrl(v) : api.uploadFile(v)),
    onSuccess: (_d, v) => { setErr(null); if (typeof v === "string") setUrl(""); refresh(); },
    onError: setErr,
  });
  const del = useMutation({ mutationFn: api.deleteUpload, onSuccess: () => { setErr(null); setConfirm(null); refresh(); }, onError: setErr });

  const pick = (f: File | undefined) => {
    if (!f) return;
    if (lim && f.size > lim.max_bytes) { setErr(new Error(`413 That file is ${mb(f.size)}; the limit is ${mb(lim.max_bytes)}. Choose a smaller file.`)); return; }
    add.mutate(f);
  };

  return (
    <div className="stack">
      <PageHeader title="My uploads" description={`Only this browser can see them. ${lim ? `They are deleted after ${lim.ttl_days} days.` : ""}`} />
      {session.isError && <ErrorNote error={session.error} what="Upload limits did not load" plain />}
      {err != null && <ErrorNote error={err} what="That did not work" plain />}

      <Panel label="Add">
        <div className="stack">
          <div className={`dz${over ? " over" : ""}`} data-testid="dropzone"
            onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files[0]); }}>
            <input id="file" type="file" className="sr-only" accept={lim?.accepted.join(",")} disabled={!lim || add.isPending}
              onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
            <label htmlFor="file">Choose a file</label>
            <span className="muted">or drop it here. {lim ? `${lim.accepted.join(", ")}, up to ${mb(lim.max_bytes)}.` : ""}</span>
          </div>
          {lim?.links_enabled === false ? (
            <p className="muted" style={{ margin: 0 }} data-testid="links-off">Adding links is switched off on this server. Files still work.</p>
          ) : (
            <form className="row" style={{ alignItems: "flex-end" }} onSubmit={(e) => { e.preventDefault(); if (url.trim()) add.mutate(url.trim()); }} aria-label="Add a link">
              <div style={{ flex: 1, minWidth: 200 }}>
                <label className="label-mono lbl" htmlFor="url">Or a link to a page</label>
                <input id="url" className="input" type="url" inputMode="url" placeholder="https://example.org/some-text" value={url} onChange={(e) => setUrl(e.target.value)} />
              </div>
              <button className="btn primary" type="submit" disabled={!url.trim() || add.isPending || !lim}>Add link</button>
            </form>
          )}
          {session.data && lim && (
            <div className="label-mono" data-testid="limits">
              {`${session.data.uploads} of ${lim.max_uploads} uploads · ${session.data.uploads_today} of ${lim.uploads_per_day} today · ${session.data.asks_left_today} answers left today`}
            </div>
          )}
        </div>
      </Panel>

      {uploads.isError && <ErrorNote error={uploads.error} what="Your uploads did not load" plain />}
      {uploads.isSuccess && rows.length === 0 && (
        <EmptyState label="Nothing here yet">Add a file or a link above. Once it is ready you can read it and ask questions about it.</EmptyState>
      )}
      {rows.length > 0 && (
        <Panel label="Uploads" flush action={<span className="label-mono">{rows.length}</span>}>
          <DataTable caption="Your uploads" testId="uploads-table">
            <thead><tr><th scope="col">Source</th><th scope="col">Type</th><th scope="col">Status</th><th scope="col">Expires</th><th scope="col">Actions</th></tr></thead>
            <tbody>
              {rows.map((u) => {
                const p = PROGRESS[u.status];
                return (
                  <tr key={u.id} data-status={u.status}>
                    <td style={{ overflowWrap: "anywhere", minWidth: 160 }}>{u.source}</td>
                    <td><Chip>{u.kind === "url" ? "link" : "file"}</Chip></td>
                    <td style={{ minWidth: 180 }}>
                      {p ? <OrbStatus phase={p[0]} message={p[1]} />
                        : u.status === "ready" ? <span className="tag live">Ready</span>
                        : <span className="bad">{u.error ?? "Failed."}</span>}
                    </td>
                    <td>{expiry(u.expires_at)}</td>
                    <td>
                      {confirm === u.id ? (
                        <div className="row" style={{ gap: 6 }}>
                          <span>Delete this?</span>
                          <button className="btn sm" onClick={() => del.mutate(u.id)} disabled={del.isPending}>Yes, delete</button>
                          <button className="btn sm" onClick={() => setConfirm(null)}>Keep it</button>
                        </div>
                      ) : (
                        <div className="row" style={{ gap: 6 }}>
                          {u.status === "ready" && u.book_id != null && <Link className="btn sm" href={`/books/${u.book_id}`}>Open</Link>}
                          {u.status === "ready" && u.book_id != null && <Link className="btn sm" href={`/?book=${u.book_id}`}>Ask</Link>}
                          <button className="btn sm" onClick={() => setConfirm(u.id)}>Delete</button>
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </DataTable>
        </Panel>
      )}
    </div>
  );
}
