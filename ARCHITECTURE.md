# Architecture

[System diagram](README.md#architecture) · [Runtime and source integrity](docs/TECHNICAL_DOCUMENTATION.md)

Next.js App Router serves one React dashboard. Hash navigation selects Documents, Search, Q&A, Comparison, Findings, Evidence viewer, Analytics or Evaluation without server route changes. The shell owns uploads, the document list, selected revisions and citation target. Search and Q&A stay mounted across navigation and reset when indexed IDs change. Review views share revision selection.

The same-origin proxy streams requests to FastAPI. The existing API owns ingestion, retrieval, calculations, reports and deletion. The browser sorts and paginates the filtered document list locally. Original API ordering represents newest first. Preview zoom changes the image container width. Percentage-based evidence boxes remain relative to the original image.

SQLite stores document records and evaluation results. Chroma stores indexed vectors. Neither database is accessed directly by the browser.
