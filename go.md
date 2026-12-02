# go

PC work is done. The VM agent may start now.

- Written: 2026-12-02T19:53:27Z (UTC)
- Branch: `folio/integration`, head `72007ca` (the commit before this file)
- Get the code: git clone -b folio/integration https://github.com/iyin141/folio.git (or git pull)
- Read first: `docs/VM_TAKEOVER.md`, then `docs/VM_RUNBOOK.md`
- Running on the PC for reference: http://localhost:8180 (latest UI, uploads, beta banner; local data only)
- Checks at hand-off: Python suite, contract test, typecheck and the full web e2e suite pass; Lighthouse in `docs/LIGHTHOUSE_2026-12-02.md`
- Needs the user before those steps: ARXIV_USER_AGENT contact (PaperLens PDFs), Kaggle or Colab credentials (GPU steps), the QASPER test-split budget (PaperLens), and whether to go public
