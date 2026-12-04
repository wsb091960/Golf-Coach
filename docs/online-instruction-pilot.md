# Online instruction pilot — GCDevLog #21

This pilot supports an invite-only asynchronous lesson cycle and an email-first
inquiry path. Portal access remains disabled by default in unconfigured
environments. The inquiry page opens a mail draft; it does not add automated
email delivery, billing, automatic AI advice, or student access to the owner workspace.

## Email-first inquiries — November 26, 2026

The invite-only pilot is enabled on the existing live service. The new public
`/send-your-swing` page lets a golfer begin with an email, without signing in or
having a code. The homepage links to it. The button opens an email draft with
name, goal and optional club prompts; the golfer attaches media in their email
app and presses Send. The page also displays the destination for manual email.
`GOLF_INQUIRY_EMAIL` optionally overrides the existing owner email. No mailbox
connection, automatic email processing or automatic outbound message is added.

Coach workflow:

1. In **Online Instruction**, choose **Add email inquiry**. Select the confirmed
   existing golfer or enter a new golfer's name and sender email. Save the goal
   and optional club. A separate private source note can reference the email.
   Matching email addresses require explicit selection rather than silent linking.
2. Save each emailed attachment with its camera view, then choose **Add swing to
   review queue**. Existing private storage, format/size limits and checksum retry
   handling apply. No student portal access is created by this action.
3. Review and publish the lesson, or invite the golfer earlier if more footage
   is needed. **Create this golfer's private access link** uses the existing
   one-use, seven-day invitation mechanism. **Open invitation email draft** opens
   a prefilled message; the coach checks and sends it manually.
4. Once invited, the golfer sees the original evidence and any published lesson
   in the existing student portal, without re-uploading. Private email notes and
   unpublished coach drafts remain owner-only.

For a video that cannot be emailed, the public page asks the golfer to email
name and goal first so William can provide a private portal upload link. There
is no public anonymous upload endpoint or promise of a free lesson, turnaround
time, price, or automatic reply.

The provenance table is additive; existing Student and OnlineSubmission columns
are unchanged. Inquiry creation uses a unique request key so retries do not
create duplicate coaching sessions. No real student records, emails or
invitations are needed for the isolated tests.

## First lesson

1. The owner opens **Online Instruction**, selects an existing student, and
   copies a one-use private access link. Share it privately with that student.
   Creating a link does not send a message. Links expire in seven days.
2. The student opens the link on their own device and explicitly accepts it.
   Their secure session lasts up to 14 days. The coach issues a fresh link for
   another device or lost access. This is invitation access, not email verification.
3. The student provides a goal, club, handedness, typical miss, practice access,
   and optional movement considerations. A linked coaching session is created.
4. The student uploads individual swings or screenshots, labels the camera
   view, and submits. Onform, Google login, and a launch monitor are optional.
5. The coach reviews evidence in the queue, opens the associated coaching
   session if needed, saves private notes and a lesson draft, attaches a recorded
   analysis, and explicitly publishes the student summary, priority, drills, and
   practice test. Text-only delivery is also supported.
6. The student opens the published lesson and sends questions/practice results.
   A follow-up creates a separate submission linked to the earlier lesson.

Published lessons are snapshots: later draft changes do not alter what a student
sees. Earlier published versions remain available. Only published recordings are
student-accessible. The owner can revoke all invitations/sessions for a student.

## Configuration before any real invitations

- Keep `ONLINE_INSTRUCTION_ENABLED` unset for the live app until the isolated
  development pilot and storage/restore checks pass. Set it to `1` on a test
  service to enable both routes and the owner navigation item.
- Set `ONLINE_INSTRUCTION_MEDIA_DIR` to an absolute directory on verified
  private persistent storage, e.g. `/var/data/online-instruction`. No upload
  fallback into the repository or ephemeral app directory exists. The code
  requires an absolute path; operators must verify that it is actually on a
  persistent disk, has enough space, and is included in backups.
- Keep the SQLite database on the same approved durable data setup using the
  existing `DATABASE_URL` setting. The new tables use additive `create_all` and
  do not change existing Student or CoachingSession columns.
- Set `GOLF_PUBLIC_URL` to the exact HTTPS origin students and the coach will
  use. Existing same-origin mutation checks also apply to student forms and
  invitation redemption. Secure cookies require HTTPS.
- Confirm original files and database references survive redeploy/restart and
  restore together before enrolling actual students. This branch does not merge,
  activate, or resolve the older R2 storage PR #31. Persistent disk is a bounded
  pilot option; R2 integration remains separate work.
- Agree on a response target and media retention/deletion procedure before
  opening the service. No turnaround promise, prices, or automatic expiry of
  lesson evidence is presented to students.

## Boundaries and validation

Student sessions authorize only `/learn` and never authorize existing coach,
session, or legacy media routes. Student record ownership is checked on every
submission, message, follow-up, and media request. Invitation redemption is
atomic and one-use. Authenticated mutations require the existing same-origin
check. Sensitive responses are not cached and send no referrer.

Files stream in bounded reads, use server-generated names, keep SHA-256/size
provenance, and are delivered through authorized routes. Basic file signatures
and extensions are checked; no arbitrary active formats are accepted. Videos
are limited to 100 MB, images to 10 MB, and evidence to six files per review.
Retrying an identical file/view reuses evidence rather than duplicating it.
Interrupted uploads restart that file; there is no resumable chunk protocol.

Run from the repository root:

```bash
python -m pytest -q tests/test_online_instruction.py tests/test_online_storage_check.py
node --check app/static/js/online_instruction.js
git diff --check
```

For the full browser walkthrough, install the optional development dependencies
`playwright` and `httpx`, Playwright Chromium, and system tools `ffmpeg`/`openssl`:

```bash
python tests/online_instruction_browser.py
```

`PLAYWRIGHT_EXECUTABLE_PATH` selects an available Chromium binary.
`ONLINE_QA_OUTPUT` optionally retains synthetic test screenshots outside the
repository. The script starts a local HTTPS app with its own database and
synthetic students, drives the actual forms, previews/uploads a generated WebM,
saves and publishes a lesson, tests playback/seek, questions and follow-up, then
checks generated MOV MIME/range delivery and cross-student denial. It checks
390px phone, 820px tablet and 1440px desktop layout widths. It creates no live
student data and sends no invitations.

The browser walkthrough passed locally on November 26, 2026 after correcting a
draft-save button target issue revealed by the browser. It also verifies draft
edits are kept private and unsaved coach text is not discarded by another form.
Physical iPad/iPhone Safari and real camera codec combinations still need a
device check; Chromium viewport emulation does not establish those results.
Unsupported playback offers an authorized original download or MP4-copy path.

## Paired storage recovery check

The live Golf-Coach service in William's confirmed Render workspace reports an
existing 1 GB disk at `/var/data` (read-only configuration inspection November
26). That establishes an available candidate location; it does not establish
which directory holds the active database, available disk space, or successful
portal media persistence. No production settings were changed.

With `DATABASE_URL` and `ONLINE_INSTRUCTION_MEDIA_DIR` configured for the intended
test service, initialize one non-student probe and retain its returned marker:

```bash
python scripts/check_online_instruction_storage.py --initialize
```

After a restart/redeploy or backup restore, verify the same recorded marker:

```bash
python scripts/check_online_instruction_storage.py --expected-marker RECORDED_MARKER
```

Initialization writes one private marker and its checksum in a dedicated database
table. Verification checks both without repairing/replacing missing data. A
missing database, missing file or changed marker fails. Do not reinitialize to
make a failed recovery check pass. The local cross-process probe test passed;
an actual Render redeploy/restore cycle remains unverified. Uploads reject an
application/repository directory and preserve 64 MB of disk space for the app
and database, returning a useful error when space runs low.

## Remaining work

- Integrated annotation/recording, automatic P-position/OCR processing of portal
  uploads, and embedding this evidence in the existing analysis/report pipeline.
  Evidence currently plays in the online review page with a linked coaching
  session; it is not silently inserted into legacy video-storage paths.
- Email/lesson-ready notifications, scheduling, due dates, memberships, checkout,
  credit accounting, independent account recovery, and self-service export/deletion.
- A storage quota/retention interface, orphan reconciliation after deletion of
  legacy students/sessions, and media migration/object-storage integration.
- Back up portal evidence before deleting legacy student/session records; this
  pilot denies access after student deletion but does not automatically delete
  its private files. Do not turn it into a public paid service before the
  required lifecycle and storage controls are ready.

## December 3, 2026 (Pacific) — GOLF-CRM-01F-01B database preparation

Status: Chat-only draft prepared; no implementation, migration execution, tests or deployment claimed. Preserve the existing pilot and CRM #12. Source inspection confirmed CRM Lead, GolfProfile, GolfInquiryReceipt, /golf/inquiries and explicit student conversion; Coach Student, CRMStudentLink, CoachingSession, SessionVideo, SwingAnalysis, SwingCheckpoint and the online instruction models above. Existing CRM phone validation conflicts with optional campaign phone; repeat submissions with different response IDs currently create new leads. Correct both while preserving insurance records and explicit identity-conflict review.

Proposed additive models: CRM golf_lesson_requests (unique form receipt, lead, lesson type, consent, Coach submission link) and golf_email_outbox (idempotency, retry, delivery status); Coach online_lesson_links (unique CRM lesson to existing submission), online_uploads (slot/version, private object key, expected/actual size, state, media/video links), online_upload_parts (composite upload/part key, ETag, size), online_upload_grants (hashed lesson-scoped expiring/revocable token). Reuse existing portal, identities, media and analysis; do not replace tables. Four initial clips, two FO and two DTL, 500 MB each and 2 GB total, sequential resumable direct-to-R2 multipart uploads, seven-day lesson-scoped link. Existing pilot 100 MB/non-resumable local storage is not yet compatible; retain it until adapter and access tests pass.

Migration preparation: additive table creation in dependency order; import model modules before creation, verify actual schema/types/indexes/constraints/FKs, backup and restore, repeat-run and existing-data tests. Enforce aggregate quota transactionally, reconcile R2 parts, validate media before linking, deny cross-golfer access, prevent duplicate registration/lesson/email, test expired/revoked grants and preserve insurance and existing portal behavior. Draft code remains in Chat; live database and R2/email configuration unverified. Next: GOLF-CRM-01F-01C FastAPI endpoint development in Chat, then security/R2/retention/test preparation before consolidated Work integration. No Work session used.

## December 3, 2026 (Pacific) — GOLF-CRM-01F-01C / 01D checkpoint

Chat-only prototypes prepared; reran both archived packages: golf_api_01c.zip 21/21 (0.29s), golf_security_01d.zip 21/21 (0.52s), total 42 passed, zero failed. No production deployment or application integration. 01C preserves existing /golf/inquiries and CRM student sync, proposes separate campaign registration, lesson provisioning and /learn upload APIs; validates optional phone, consent, four slots, 500 MB per file, 2 GB aggregate design, 10 MiB parts, multipart reconciliation contract and fail-closed adapters. 01D preserves existing owner/student authentication, separate lesson-scoped 256-bit hashed one-use seven-day grant, atomic redemption, expiry-bound secure HttpOnly Strict cookie, renewal/revocation, logout, same-origin checks and default-disabled flag. SQLite reference store and isolated FastAPI routes only.

Remaining: SQLAlchemy migrations/adapters, transactional deduplication and quota, identity conflict review, durable provisioning/email queue, exact middleware allowlist and lesson status checks, rate limits, secure token landing/POST, actual R2 reconciliation and full integrity/media validation before linking, authorized reads, four validated slots before submission, coach approval, actual DB/browser/owner/student regression and end-to-end tests. Short-lived signed URLs cannot be revoked immediately; deny completion after revocation. Form URL/flyer and live R2/email configuration unverified. No Work session used. Next 01F-01E Cloudflare R2 Storage and Multipart Upload Development in Chat: inspect existing adapter, prepare signed part URLs, resume/reconcile/complete/abort and integrity tests. Then retention, acceptance, mobile UI and consolidated Work integration. Prototype packages not committed to application source.
