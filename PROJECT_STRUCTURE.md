# File map

| Path | Responsibility |
| --- | --- |
| frontend/app/layout.jsx, globals.css | Root font, style tokens, layout and responsive rules |
| frontend/app/page.jsx | Sidebar, keyboard shortcuts, header, uploads and hash navigation |
| frontend/app/shared.jsx | Requests, data hook, scope, badges, notices, empty states and citations |
| frontend/app/documents.jsx | Library filters, sort, pagination, metadata and actions |
| frontend/app/explore.jsx | Search and question forms, results and evidence preview |
| frontend/app/review.jsx | Revision selection, changes, findings, terms and analytics |
| frontend/app/evaluation.jsx | Run history and paired metric table |
| frontend/app/api/[...path]/route.js | FastAPI proxy |
| frontend/smoke.py | Isolated production Chrome checks |
| backend/, tests/ | Python API, analysis pipeline and pytest suite |
| data/demo/, eval/ | Fixtures, gold questions, benchmark and reports |
| docs/, CHANGELOG.md | Technical reference, historical results and decisions |
| storage/ | Ignored originals, derived files, databases, caches and optional local screenshots |
