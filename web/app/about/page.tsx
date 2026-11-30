export const metadata = { title: "About Folio" };

export default function About() {
  return (
    <div style={{ paddingTop: 24 }}>
      <h1>About Folio</h1>
      <div className="prose">
        <p>Folio answers questions over a library of public-domain books. A question is routed to the likeliest books, passages are retrieved and reranked inside them, and a reader model writes an answer that cites the passages it used.</p>
      </div>

      <h2 style={{ marginTop: 28 }}>Architecture</h2>
      <div className="diagram-ph" id="archify-diagram" role="img" aria-label="Placeholder for the architecture diagram">
        <div><strong>Archify diagram goes here.</strong><br />The HTML export will be embedded in this frame (an iframe pointing at <code>/about/architecture.html</code>).</div>
      </div>

      <h2 style={{ marginTop: 28 }}>Method</h2>
      <div className="prose">
        <p>Retrieval methods are configurations, not code forks: BM25, dense, hybrid fusion, a cross-encoder rerank, two-stage book routing, document-order packing and RAPTOR. They are compared at equal token budgets (2k, 4k, 8k). The simple baselines ship and are reported next to the elaborate ones.</p>
        <p>Cost is the equivalent cost reported by the reader CLI. The subscription is not billed per call.</p>
      </div>

      <h2 style={{ marginTop: 28 }}>What didn&apos;t work</h2>
      <div className="prose"><p><em>To be written once the real evaluation has run.</em></p></div>

      <h2 style={{ marginTop: 28 }}>Code and licences</h2>
      <ul className="prose">
        <li>Code: the Folio repository (link to be added).</li>
        <li>Books: Project Gutenberg, public domain in the United States.</li>
        <li>NarrativeQA: Apache-2.0 for the annotations. QuALITY: CC BY 4.0.</li>
        <li>Interface libraries: Next.js, TanStack Query and Table, Apache ECharts, deck.gl, thinking-orbs (all MIT or Apache-2.0).</li>
      </ul>
    </div>
  );
}
