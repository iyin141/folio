// A plain sentence per error code: what happened and whether trying again helps.
const HELP: Record<string, string> = {
  "400": "That request was not understood. Change the question and try again.",
  "404": "That item does not exist in the library. Retrying will not help; go back and pick another.",
  "422": "That input was not accepted. Check the question or range and try again.",
  "429": "The service is busy. Wait a moment and retry.",
  "500": "Something failed on the server. Retrying may help; if it keeps happening the run needs a look.",
  "502": "The service behind the API did not answer. Retrying in a minute may help.",
  "503": "The service is not ready yet. Retrying in a minute may help.",
  "504": "The service took too long. Retrying may help, a shorter question is faster.",
};

export function explain(message: string): { text: string; detail: string } {
  const m = /^(\d{3})\s*(.*)$/s.exec(message);
  if (m) return { text: HELP[m[1]] ?? (Number(m[1]) >= 500 ? HELP["500"] : "The request failed. Retrying may help."), detail: message };
  if (/failed to fetch|networkerror|load failed/i.test(message)) return { text: "Could not reach the API. Check your connection; retrying may help.", detail: message };
  return { text: "Something went wrong. Retrying may help.", detail: message };
}

/** `plain`: the API's own `detail` sentence (already says what happened and whether retrying helps) is the headline. */
export default function ErrorNote({ error, what, plain }: { error: unknown; what?: string; plain?: boolean }) {
  const raw = error instanceof Error ? error.message : String(error);
  const m = plain ? /^(\d{3})\s+(.+)$/s.exec(raw) : null;
  const { text, detail } = m ? { text: m[2], detail: `HTTP ${m[1]}` } : explain(raw);
  return (
    <div className="err" role="alert">
      <b>{what ? `${what}. ` : ""}{text}</b>
      <small>{detail}</small>
    </div>
  );
}
