# Workspace handoff

Start with [PROJECT_MASTER.md](PROJECT_MASTER.md). Check Git status before editing. The session began with most application files untracked. No staging or commits were performed.

Changed frontend/app files include page.jsx, globals.css, shared.jsx, documents.jsx, explore.jsx, review.jsx and evaluation.jsx. The updated frontend/smoke.py uses the existing production server setup. No dependency, API, database, calculation or server route changes were made. Client sorting and pagination operate on the existing full document list. Keep the hash links and citation geometry intact.

Use the [README commands](README.md#run-the-dashboard) to build and run the Chrome checks. Set SMOKE_SCREENSHOTS=1 for local viewport captures under storage. Set SMOKE_MODEL to a cached Sentence Transformers directory for offline testing. Run python -m pytest -q for backend coverage.

[Design tokens](UI_DESIGN_SYSTEM.md) · [Verification and remaining checks](IMPLEMENTATION_STATUS.md) · [Changelog](CHANGELOG.md)
