# GC-REPORT-02 implementation start

The historical two-page specification was superseded by GC-REPORT-01A and
01B. Use the approved three-page baseline and the 01B evidence workflow.

## Existing code audit

- SwingAnalysis links a student, session and original video. The workspace
  stores Onform evidence and review history in extra_metrics_json.
- The lesson-evidence endpoint checks coach authorization, origin, consent
  and lesson/video association. The review endpoint records coach approval.
- Existing Onform imports hold screenshot metadata and metrics. Existing
  reports in coach_assistant_report.html use browser printing.
- The new read-only readiness helper checks the latest review for evidence
  belonging to the specified lesson and source video. It is not yet wired
  into the UI or report generation.

## Remaining work

Verify stored media availability, source video and consent through the
existing private storage and database paths. Record verified P positions
or explicit absence, build the composite from actual frames, and validate
metric provenance. Implement the approved three-page deterministic PDF
renderer with original evidence and verified links. Use only actual
kinematic sequence data, and show unavailable when absent. Add coach
approval and private report storage before release.

Run local regression and visual acceptance against the approved private
reference. No production deployment or database migration is included.
