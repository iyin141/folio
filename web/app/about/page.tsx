import Link from "next/link";
import { Faq, FeatureGrid, LinkList, Section, SectionHero } from "@/components/sections/Sections";

export const metadata = { title: "About Folio" };

export default function About() {
  return (
    <article className="article">
      <SectionHero eyebrow="About" title="About Folio" lede="Library-scale question answering, with the retrieval trace in plain sight. Folio answers questions over a library of public-domain books and shows how it found each answer.">
        <div className="row">
          <Link href="/" className="btn primary">Ask a question</Link>
          <Link href="/eval" className="btn">See the leaderboard</Link>
        </div>
      </SectionHero>

      <Section id="how" title="How an answer is made" intro="A question is routed to the likeliest books, passages are retrieved and reranked inside them, and a reader model writes an answer that cites the passages it used.">
        <FeatureGrid items={[
          { title: "Route", text: "Score every book against the question and keep the few most likely ones." },
          { title: "Retrieve", text: "Find passages inside those books with keyword and vector search, fused into one ranking." },
          { title: "Rerank", text: "A cross-encoder reorders the candidates so the best evidence comes first." },
          { title: "Answer", text: "The reader writes an answer from the passages and cites them, or says the books do not contain it." },
        ]} />
      </Section>

      <Section id="arch" title="Architecture">
        <div className="diagram-ph" id="archify-diagram" role="img" aria-label="Placeholder for the architecture diagram">
          <div><strong>Archify diagram goes here.</strong><br />The HTML export will be embedded in this frame (an iframe pointing at <code>/about/architecture.html</code>).</div>
        </div>
      </Section>

      <Section id="method" title="Method">
        <div className="prose">
          <p>Retrieval methods are configurations, not code forks: BM25, dense, hybrid fusion, a cross-encoder rerank, two-stage book routing, document-order packing and RAPTOR. They are compared at equal token budgets (2k, 4k, 8k). The simple baselines ship and are reported next to the elaborate ones.</p>
          <p style={{ margin: 0 }}>Cost is the equivalent cost reported by the reader CLI. The subscription is not billed per call.</p>
        </div>
      </Section>

      <Section id="failed" title="What didn't work">
        <div className="prose"><p style={{ margin: 0 }}><em>To be written once the real evaluation has run.</em></p></div>
      </Section>

      <Section id="faq" title="Questions">
        <Faq items={[
          { q: "Is every answer checked against the book?", a: <p>Every answer carries numbered citations. Open one to read the passage in context, highlighted. If the books do not hold the answer, Folio says so.</p> },
          { q: "Why does the leaderboard show equivalent cost?", a: <p>The reader runs through a subscription CLI, so there is no per-call bill. The figure is what the same tokens would cost at list price, so methods can be compared.</p> },
          { q: "What is the galaxy?", a: <p>Every book as a point, placed by a UMAP of its vector and coloured by subject. Benchmark books can be highlighted to see how they sit among the distractors.</p> },
        ]} />
      </Section>

      <Section id="licences" title="Code and licences">
        <LinkList items={[
          "Code: the Folio repository (link to be added).",
          "Books: Project Gutenberg, public domain in the United States.",
          "NarrativeQA: Apache-2.0 for the annotations. QuALITY: CC BY 4.0.",
          "Interface libraries: Next.js, TanStack Query and Table, Apache ECharts, deck.gl, thinking-orbs (all MIT or Apache-2.0).",
          "Type: Barlow Condensed, copyright The Barlow Project Authors, licensed under the SIL Open Font License 1.1.",
        ]} />
      </Section>
    </article>
  );
}
