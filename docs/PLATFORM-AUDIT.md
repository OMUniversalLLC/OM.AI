# OM.AI platform audit — December 5, 2026

## Scope and limits

Reviewed current website code, both repository workflows, and the two owner-supplied Apps Script sources. Tested all 28 current dashboard routes using synthetic missing-source responses. Desktop checks passed; CI exposed mobile traffic-button overflow, also reproduced locally at 320px, and a fix was added. Checks now cover 1440px, 390px and 320px. They do not prove live data correctness, populated-chart layout, authenticated response speed, or device connectivity.

Baseline source-analysis/sanitization, Wi-Fi ingest, external-feed status, gateway privacy, import validation and six Python monitoring/scheduling tests passed. Existing loading and mocked authenticated-overview tests also pass. Recent GitHub workflow checks were successful when inspected; workflow success alone is not business-data verification.

## Confirmed bugs addressed in this audit

1. **Misleading Elistars error state:** a failed source read was displayed as no imported settlement records. Preserve the error and explicitly mark availability unverified. Regression reproduced the failure before the fix.
2. **Overlapping report loading state:** an older request cleared the busy flag while a newer request was active. Only the latest request may clear that flag. Regression reproduced the failure before the fix.
3. **Production route-test gap:** older broad browser tests target the demo preview. Add desktop/mobile route checks against the current index.html to CI. Existing demo tests remain separate.
4. **Mobile traffic overflow:** the related-view button's non-wrapping text overflowed its card. Module-card buttons now wrap within their available width; the test includes 320px screens and reports overflowing elements.

## Remaining problems / unverified integrations

Priority indicates business impact and repair order, not proof that missing data is lost.

| Priority | Problem | Root cause / evidence | Required completion evidence |
|---|---|---|---|
| P1 | Apps Script changes not verified live | Repository merges do not update either web-app deployment; editor automation was unavailable. | Record and compare both active deployment versions; deploy the correct separate sources, preserve URLs/settings, then test privacy and authenticated reads. |
| P1 | Month-end sales coverage | Extractor and gateway accept current-month snapshots; first-day no-op now fails visibly but does not recover previous-month days. | Verified prior-month selection, fresh report results, coordinated client/server validation and idempotent staging readback. |
| P1 | Sales reconciliation differences | Arithmetic residuals remain provisional; their cause is not established by staging success. | Source-supported explanation or corrections; retain unresolved differences without forcing balance. |
| P1 | Data freshness not monitored | Current health job measures workflow execution; database health is explicitly unverified. | Authenticated source timestamps, latest business dates, row counts and validation states; test stale/empty/failure cases. |
| P1 | Purchase ledger incomplete | Report account-layout failure is fixed; invoice schema and report store/period scope remain unverified. | Verified invoice/vendor export and line-level identities; completeness, duplicate and reconciliation checks. |
| P1 | UPC sales coverage incomplete | Approved CSV validators exist; complete received/scanned/return/void coverage is not established. | Matched source exports with preserved UPC strings, units, transaction identities and coverage evidence. |
| P1 | Inventory quantities unverified | Product catalog records are not proof of store stock quantities. | Store-specific stock report with quantity, cost and observation time. |
| P1 | Bank feed / reconciliation incomplete | The earlier database audit found no imported records; code supports imports but does not supply source data. | Verified bank and safe-drop exports, timing/fee handling, unmatched-item review and readback. |
| P1 | Elistars settlements unavailable | Import schema exists; a live settlement feed/export history was not verified. | Actual settlement exports with dates and IDs, expected totals and duplicate checks. |
| P2 | AAA/GasBuddy freshness | Static/approved import support is not a running price feed. | Verified provider data, observation timestamps, grade/payment basis, ZIP 33565 scope and own-station exclusion. |
| P2 | Historical weather/traffic/news absent | Collector code exists separately; matching deployed schemas/triggers and historical records are unverified. | Persisted observations plus source-health receipts; no forecast-as-history or road-speed-as-count substitutions. |
| P2 | V15 package/version unverified | Supplied sources are staging V7C/V10A and cloud V12B/V13; neither contains the previously described V15 environment functions. | Locate any actual V15 source or define/test the missing functionality explicitly; do not label V13 as V15. |
| P2 | On-site PC/network/camera services unverified | Repository agents and synthetic tests do not prove store installation, permissions or connectivity. | On-site health receipts, device inventory, camera-by-camera checks and private network verification. |

## Recent completed work

- Website loading: recent-period default, deferred hidden reports, larger bounded reads, a three-job queue, used-row Sales Review reads and shared overlapping loads.
- Report access: nested account labels accepted; all six report inspections passed. Report business scope remains a separate check.
- Monitoring and diagnostics: failures preserved; no-op month-start staging is not reported as success.
- Source health: incomplete/malformed external responses no longer receive a false healthy status in repository code.
- Apps Script source reconciliation: separate projects tracked, privacy protections retained, existing companion tabs permitted and import write readback tested. Live deployment remains outstanding.

This is a bounded audit and repair backlog, not a claim that every possible defect has been found or that every integration is operational.
