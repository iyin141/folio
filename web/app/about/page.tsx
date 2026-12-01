import PageHeader from "@/components/ui/PageHeader";
import Panel from "@/components/ui/Panel";

export const metadata = { title: "About Folio" };

export default function About() {
  return (
    <div className="stack">
      <PageHeader title="About Folio" description="Library-scale question answering, with the retrieval trace in plain sight." />
      <Panel label="What it does">
        <div className="prose">
          <p style={{ margin: 0 }}>Folio answers questions over a library of public-domain books. A question is routed to the likeliest books, passages are retrieved and reranked inside them, and a reader model writes an answer that cites the passages it used.</p>
        </div>
      </Panel>

      <Panel label="Architecture">
        <div className="diagram-ph" id="archify-diagram" role="img" aria-label="Placeholder for the architecture diagram">
          <div><strong>Archify diagram goes here.</strong><br />The HTML export will be embedded in this frame (an iframe pointing at <code>/about/architecture.html</code>).</div>
        </div>
      </Panel>

      <Panel label="Method">
        <div className="prose">
          <p>Retrieval methods are configurations, not code forks: BM25, dense, hybrid fusion, a cross-encoder rerank, two-stage book routing, document-order packing and RAPTOR. They are compared at equal token budgets (2k, 4k, 8k). The simple baselines ship and are reported next to the elaborate ones.</p>
          <p style={{ margin: 0 }}>Cost is the equivalent cost reported by the reader CLI. The subscription is not billed per call.</p>
        </div>
      </Panel>

      <Panel label="What didn't work">
        <div className="prose"><p style={{ margin: 0 }}><em>To be written once the real evaluation has run.</em></p></div>
      </Panel>

      <Panel label="Code and licences">
        <ul className="prose" style={{ margin: 0 }}>
          <li>Code: the Folio repository (link to be added).</li>
          <li>Books: Project Gutenberg, public domain in the United States.</li>
          <li>NarrativeQA: Apache-2.0 for the annotations. QuALITY: CC BY 4.0.</li>
          <li>Interface libraries: Next.js, TanStack Query and Table, Apache ECharts, deck.gl, thinking-orbs (all MIT or Apache-2.0).</li>
          <li>Type: Barlow Condensed, copyright The Barlow Project Authors, licensed under the SIL Open Font License 1.1.</li>
        </ul>
      </Panel>
    </div>
  );
}
