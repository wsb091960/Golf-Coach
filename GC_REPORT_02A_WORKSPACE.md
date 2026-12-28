# GC-REPORT-02A — Student workspace and report data integration

## Implementation
Additive report workspace and asset tables associate an analysis with its
student, session and source video. Existing session videos and Onform
screenshots remain in their current storage. Existing screenshots can be
linked without copying them. New files use the private media adapter.
Report assets retain provenance, checksums, review timestamps and versions.

The coaching page includes a readiness panel, evidence review, explicit
unavailability decisions, editable analysis and five drills. Report PDFs
can be attached and approved after validation of three-page structure.
Changes to inputs invalidate approval and make older PDFs stale.

The owner-only report-workspace/data endpoint provides the versioned
wsbcoie.report-input.v1 contract for a future shared engine adapter.
It does not expose storage keys or public object URLs.

## Database and recovery
The existing startup create_all mechanism creates the two new tables.
No existing columns or records are rewritten. Writes use transactions and
scope validation. SQLite writers acquire an immediate transaction.
Take and verify a backup before running on an existing development database.

## Verification
47 related tests and 21 subtests passed in an isolated workspace. An
isolated full-app startup, authenticated coaching page, cross-origin write
rejection and SQLite backup integrity/readback were also verified.
Chromebook working-tree status, local login, actual backups and live R2
access remain unverified in this environment.

## Remaining
The automatic PDF renderer, automated frame extraction/composite creation,
and shared WSBCOIE execution integration remain separate work. Reference
files and measurements require coach verification. No production deployment
or production database modification was performed.
