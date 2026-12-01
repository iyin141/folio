# UI kits playbook (shared by all projects)

Use each kit for one job. If two kits could do the same job, pick the one named here.

| Kit | Job | How to add it | Rules |
| --- | --- | --- | --- |
| Astryx (Meta) | Page templates, layout, core components | `astryx build "<page purpose>"` then `astryx template`; pin exact versions (beta) | Do not use its charts. Start every page from a template, then adapt. |
| React Bits | Motion and effects: animated backgrounds, tilt cards, text and pixel effects | Copy components into `components/effects/` with the React Bits CLI (shadcn or jsrepo) | Max one hero effect per page. Lazy-load. Disable on mobile and for `prefers-reduced-motion`. Flat colours from the project tokens, no gradients. |
| Watermelon UI | Landing and section layouts | Copy the needed section blocks into `components/sections/` | Use for landing, About and marketing blocks only, not data screens. |
| Coconut UI | Cards and buttons | Copy into `components/ui/` and restyle with tokens | One card style and one button hierarchy per app (primary accent, secondary outline, ghost). |
| thinking-orbs | AI agent state: searching, connecting, solving, composing | `OrbStatus` wrapper component taking a `state` prop | Show only while the agent works. Respect reduced motion. |

I could not confirm the full list from the saved reel that names React Bits, Watermelon UI and Coconut UI together. If another kit appears in that reel, add a row here.

## Process for any page
1. Open the Stitch wireframe for the page (see the project's `SCREENS.md`). Keep its regions, order and labels.
2. Generate the Astryx template for the page purpose and map each wireframe region to a template slot.
3. Replace wireframe boxes with real components: cards from Coconut, sections from Watermelon, effects from React Bits, AI state from thinking-orbs.
4. Apply the project's design tokens (colours, type). Wireframe greys and the pastel wash Stitch adds are NOT final colours.
5. Add the interactivity, responsive and usability items from the project's guide.
6. Test: Playwright at 1440 px and 390 px, axe accessibility, Lighthouse.

## Cross-project rules
- Flat fills. No gradients, glow, or colour washes.
- One accent colour per project, used only on the primary action, links, focus and live states.
- Respect `prefers-reduced-motion`. Heavy visuals (3D, particles, WebGL) are lazy-loaded with a static fallback on mobile.
- WCAG AA contrast. Visible focus. Keyboard navigation for every interactive element.
- Never ship wireframe placeholder text, "NEW" tags or callout notes from Stitch.
- Commit messages: plain text, no co-author or generated-by trailer.
