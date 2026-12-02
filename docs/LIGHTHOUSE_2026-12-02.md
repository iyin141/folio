# Lighthouse, 2026-12-02 (PC, local stack)

Lighthouse 12.6.1, `--preset=desktop`, headless Edge, against the running Docker stack at http://localhost:8180
(14-book library, real API). The PC was busy with other work, so performance is a floor, not a final number;
re-run on the VM after the full data load.

| Page | Performance | Accessibility | Best practices | SEO |
|---|---|---|---|---|
| `/` (Ask) | 87 | 100 | 100 | 100 |
| `/books` | 96 | 98 | 100 | 100 |
| `/galaxy` | 98 | 100 | 100 | 100 |
| `/eval` | 94 | 100 | 100 | 100 |
