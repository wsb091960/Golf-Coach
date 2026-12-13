# GCDevLog — Design-to-Development Pipeline
Updated: 2026-11-12
Project: WSBCO Golf Coach / Golf Coaching Intelligence Engine (GCIE)

This is the numbered continuation of the GCDevLog beginning at #10. These are approved development-pipeline requirements, **not claims of implementation or deployment**. Preserve existing #1–9 numbering and statuses (most recently #4–5 In Progress; #9 Complete). Items begin as Planned; statuses reflect active development. Coaching cases are captured and reused automatically; coach corrections are feedback, not an approval gate.

| # | Workstream | Status | Priority | Dependencies |
|---|---|---|---|---|
| 10 | FO/DTL Video Viewer & P-Position Utility | In Progress | P0 | Existing #4–5 |
| 11 | Fixed and Dynamic Biomechanical Overlays | Planned — pipeline | P0 | #10 |
| 12 | High-FPS Kinematic Sequence & Biomechanics | Planned — pipeline | P1 | #10–11 |
| 13 | Golf Coaching Intelligence Engine (GCIE) | Planned — pipeline | P0 | Existing student/session workflow |
| 14 | GCIE Knowledge Acquisition Model (KAM) | Planned — pipeline | P0 | #13 |
| 15 | GCIE Structured Knowledge Model (KM) & Retrieval | Planned — pipeline | P0 | #13–14 |
| 16 | PGA Teaching Framework, Preferences & Professional Values | Planned — pipeline | P0 | #13–15 |
| 17 | TGM, TPI, P1–P10 & Ball-Flight Integration | Planned — pipeline | P0 | #16 |
| 18 | Automatic Case Learning & Outcome Analytics | Planned — pipeline | P1 | #14–17 |
| 19 | Interactive 3D Ball-Flight Simulator & Teaching Recommendations | Planned — pipeline | P1 | #16–17 |
| 20 | Student Lesson Report & Video Evidence Workflow | Planned — pipeline | P1 | #10–18 |
| 21 | One-Click P-Sheet Analyzer & X-Factor Approximation | In Progress | P1 | #10, #12 |
| 22 | STUMPY Swing Consistency & Pattern Analysis | Planned — pipeline | P1 | #10–12, #18, #21 |
| 23 | Student Session Comparison & Longitudinal Analysis | Planned — pipeline | P1 | #13–18, #20 |

## #10 — FO/DTL Video Viewer & P-Position Utility
- Chromebook-first workflow; import uploaded videos and accessible Onform shared links (fallback to uploads if access/download restricted).
- Trim/select start and end; correct orientation/mirroring; frame-by-frame navigation and timestamps; support 120/240-fps iPhone/iPad slow-motion recordings without inventing missing frames.
- Identify P1–P10 in both face-on and down-the-line views, including accurate P7 impact timing; manual adjustment and explicit coach approval; persist frame selections and export evidence.
- Coordinate with existing GCDevLog #4 (in-house video biomechanics) and #5 (automatic P-position detection), without duplicating their scope.
- Current increment: frame-by-frame controls and browser-side pose-assisted candidate timestamps. P2–P9 and P7 require coach review; validate exact P7 contact and shaft-aware accuracy on FO/DTL sample videos before calling automatic detection complete.

## #11 — Fixed and Dynamic Biomechanical Overlays
- Fixed reference lines (address spine angle, head, hip depth, posture) and tracking overlays following landmarks over time.
- Per-overlay Fixed/Tracking toggles, simultaneous modes, color controls, manual correction, save/reload and report export.
- FO and DTL support across P1–P10.

## #12 — High-FPS Kinematic Sequence & Biomechanics
- Use quality FO/DTL 120/240-fps videos for pelvis/torso sequencing, turns, tilts, X-Factor and X-Factor Stretch, and relevant landmark trajectories.
- Show measurement confidence and camera/2D limitations; avoid claiming force-plate ground reaction forces or precise 3D joint angles from ordinary video.
- Reference views inspired by useful Onform/TPI visualizations, without implying proprietary integration.

## #13 — Golf Coaching Intelligence Engine (GCIE)
- Preserve existing FastAPI, database persistence and student/session OpenAI API workflow.
- PGA-guided diagnostic reasoning: observe ball flight, identify applicable law/principle, test the smallest practical safe setup/preference change, measure outcome, escalate only as needed.
- Provide a useful initial recommendation without requiring measured before/after data; refine as evidence arrives.
- Keep separate simulator/MCP pathway distinct from student/session API pathway. Multi-coach-ready architecture with coach-level permissions/provenance; automatically capture saved lessons and coaching cases for retrieval and future model training. No per-case approval gate; coach corrections update the record.

## #14 — Knowledge Acquisition Model (GCIE-KAM)
- Acquire, evaluate, version and incorporate permitted instructional references and saved coaching cases.
- Preserve source provenance, quality ratings, competing hypotheses, and evidence labels. Automatically capture session cases; coach corrections update or remove mistaken entries without an approval step.
- Distinguish AI-generated observations, coach corrections, and measured outcomes. Do not treat an external reference or an unmeasured lesson proposal as verified ground truth.

## #15 — Knowledge Model (GCIE-KM) & Retrieval
- Structured, retrievable representation of PGA framework, teaching preferences, TGM/TPI, P-position evidence, ball-flight laws, interventions, tests, and outcomes.
- RAG/semantic retrieval with citations and evidence strength; retrieve comparable session cases with their generated, corrected, and measured-outcome status, and show alternatives.
- Design schema and vector search for scalability, longitudinal analytics and eventual validated predictive ranking, not premature causal claims.

## #16 — PGA Teaching Framework, Preferences & Professional Values
- Highest-priority governing instructional authority: PGA PGM teaching philosophy, professional ethics and student-centered values.
- Keep six PGA laws, fourteen principles, and nine ball-flight patterns distinct; record teaching preferences separately from laws/principles.
- Preferences include grip, stance, alignment, posture, ball position, foot flare and student-specific accommodations.
- Always test the smallest safe, measurable preference adjustment first when appropriate; never force body positions beyond student capability.

## #17 — TGM, TPI, P1–P10 & Ball-Flight Integration
- Under the PGA framework, integrate TGM three essentials/imperatives, TPI body-swing screening, P1–P10 checkpoints, modern ball-flight relationships and Garmin R10 metrics.
- Screen lead-hip IR, trail-hip ER, thoracic rotation, lead-leg balance and ankle mobility where relevant.
- Keep interpretations testable and evidence-grounded. Include the coach's Adam Scott P5-to-P6 observation as a coach-authored hypothesis: hands AND club move nearly straight down rather than forward, with trail-arm external rotation associated with shallowing and face control; verify against actual frames before generalizing.

## #18 — Automatic Case Learning & Outcome Analytics
- Structured Coaching Case Record: presenting issue, ball flight, setup/preferences, observations, metrics, video/P checkpoints, TPI findings, hypotheses, intervention, before/after results, follow-up and evidence quality.
- Save each generated lesson automatically for retrieval and future training. Preserve whether a statement is AI-generated, coach-corrected, or supported by a measured outcome; coach feedback corrects or withdraws entries without per-case approval.
- Compare cases and track outcomes over time. Train GCIE’s model in batches after enough relevant examples accumulate; evaluate on held-out cases before using a new model version.

## #19 — Interactive 3D Ball-Flight Simulator & Teaching Recommendations
- Visually engaging 3D ball-flight comparison based on manually entered simulator metrics, with before/after toggle and clear simulated/not-measured labeling.
- Offer PGA-aligned explanation of how to produce a desired change, using the coaching reference-guide format; useful as a lesson-marketing demonstration.
- Do not imply exact flight prediction beyond the inputs/model's limits.

## #20 — Student Lesson Report & Video Evidence Workflow
- Integrate saved FO/DTL video, approved P1–P10 frames, overlays, Garmin R10 metrics, coach observations, diagnosis, smallest-change tests and before/after evidence.
- Report follows PGA hierarchy, with distinct six laws, fourteen principles, nine ball flights, preferences, TGM/TPI and biomechanics as relevant.
- Preserve existing print-pagination work: Visual Observation + Swing Problem together; five drills and three topic-matched video links; support persistent evidence and re-extraction.
- Save lesson notes and cases automatically. Record coach corrections as feedback; keep proposed outcomes distinct from measured results. No approval step is required for capture or reuse.

## #21 — One-Click P-Sheet Analyzer & X-Factor Approximation
- Analyze uploaded FO/DTL P-sheet images with automatic frame, body-landmark and club detection; do not require manual point marking.
- Flag visible candidate patterns with frame evidence, overlay, and confidence: sway/slide, casting or early release, steepening/shallowing, over-the-top delivery, early extension/loss of posture, setup geometry, and finish balance.
- Provide a low/medium/high qualitative estimate of relative thorax/shoulder-to-pelvis rotation near the top of the backswing when visible. Label it as a coarse, view-dependent approximation—not a measured 3D angle or a grade where high is automatically better.
- Prefer matching FO/DTL views of the same swing, automatically phase-align them where possible, and show the supporting frames and assumptions. If the views are unsynchronized or camera geometry is inadequate, report a single-view proxy or “insufficient evidence” instead of fabricating a combined 3D value.
- Include confidence and camera/2D limitations; allow the coach to accept or correct each finding. Apply the PGA framework before recommending instruction, and prioritize the smallest safe, testable change.

## #22 — STUMPY Swing Consistency & Pattern Analysis
- Use STUMPY’s matrix-profile methods to compare repeated swings and discover recurring movement subsequences (motifs) and unusual swings or swing phases (discords). Treat these as similarity and novelty measurements, not coaching grades.
- Compare like with like: same golfer, club, camera view, and comparable capture conditions. Use P1–P10 timestamps to phase-align each swing where available; use normalized 2D landmark trajectories and supported angle/path proxies, tempo, and phase durations as candidate time series.
- Report repeatability by swing phase and feature, identify the nearest matching swing segment, and flag a swing that differs from the golfer’s own set. Show the contributing swings/frames and capture-quality confidence so the coach can judge what changed.
- An outlier means “different from this set,” not “bad.” STUMPY must not label an unusual movement as a fault or infer its cause. The coach interprets it under the PGA teaching framework.
- Support within-session consistency and before/after lesson comparisons when there are enough comparable swings. Define minimum sample sizes and useful thresholds through validation; return “insufficient comparable swings” when the evidence is sparse or capture conditions do not match.
- Store structured analysis results, source swing/frame references, normalization and window parameters, STUMPY/library version, and confidence in the application database. Keep original video and image payloads in their media storage, linked by database references.
- Capture findings automatically with their evidence status. Preserve raw measurements separately from coach corrections so feedback can improve later analyses.
- Begin with exploratory CPU analysis on existing saved swing evidence. Do not require GPU, cross-student comparisons, or a new analytics service for the first increment.

## #23 — Student Session Comparison & Longitudinal Analysis
- Compare a student’s sessions to show what changed, what stayed consistent, which coaching change was tried, and whether the intended swing or ball-flight result followed.
- Bring together session goals, coach observations, setup preferences, P1–P10 checkpoints, biomechanics screenshots, linked swing video, Garmin R10 metrics, lesson notes and recorded outcomes.
- Link conclusions to the frames and measurements behind them. Call out missing or non-comparable evidence (such as a different club, camera view, or capture setup); do not present an unmeasured change as a successful result.
- Start with within-student comparisons. Automatically save comparison cases for GCIE retrieval and future model training, distinguishing generated analysis, coach corrections and measured outcomes.

## Execution rules
1. Status 'Planned — pipeline' means approved for future development, not completed.
2. Automatic capture and retrieval of saved coaching cases is authorized. Build model updates as versioned batches and evaluate them against held-out cases before using a new version.
3. Preserve earlier GCDevLog numbers; cross-reference #4–5 rather than overwriting.
4. Promote items through Planned → In Progress → Verification → Complete with implementation and validation evidence; capture coach corrections where provided, without requiring per-case sign-off for saved lessons or knowledge reuse.

### 2026-12-13 — GCIE-DIAG-03B-02A reconciliation
Critical. Fresh integration branch dev/gcie-diag-03b-integration from Render Dev feature/r2-media-storage at 692d4ac9062e835c0592a9f91ab3de8422b99f59. Ported four diagnostic-only files and minimal wiring in main, auth and base template. GCIE-DIAG-03 mobile intake and GCIE-DIAG-04 automated video analysis remain critical; full specifications and prior checkpoints retained in dev/gcie-diag-03b and default-branch log. Preview remains owner-only, default off, synthetic only. Regression, browser and authorization execution pending; no Render changes. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03B-02B test execution gate
Added branch-specific GitHub Actions workflow diagnostic-regression.yml (commit 49e2c9a6af66db36468e2ae1fba15cdb62f62bb6) to install dependencies, run diagnostic unit authorization tests and full pytest suite against temporary SQLite. Immediate push-run query returned no runs; execution and results unverified. Full HTTP authorization and browser acceptance remain outstanding. No deployment or production changes. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03B-02B-01 verified regression
Completed: GitHub Actions runs 49129614612 and 49129625320 both success. Latest job 151129422879 logs confirm 4 diagnostic route unit tests passed in 0.21s; full pytest 178 passed, 1 warning, 16 subtests passed in 11.01s. No failures to correct. Nonblocking Starlette/httpx and GitHub Actions Node deprecation warnings. Full HTTP middleware authorization and browser/device acceptance still outstanding; preview default off, synthetic only. Next 03B-02C predeployment HTTP authorization gate and Render Dev mobile acceptance. No deployment or production changes. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03B-02C HTTP acceptance gate
Added tests/test_diagnostic_http.py at eeb560c3c30d1c1d40866df84ca815589a5c47a6: real owner middleware with isolated in-memory sessions; missing, malformed, expired, wrong-owner and valid cookies; disabled flag; browser redirect; same-origin and cross-origin POST denial; no-store headers. Template rendering stubbed. CI push run not yet returned; do not deploy until results verified. Render and production unchanged; MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03B-02C-01
Verified CI run 49129805616: 186 passed, including eight new HTTP middleware tests, 16 subtests, one nonblocking pytest warning. Template rendering stubbed in HTTP tests. PR #42 merged into feature/r2-media-storage at a53a06d0278df58c8b370f2cb34416b03d8076dc. Render Dev only: merged GCIE_DIAGNOSTIC_PREVIEW=1 into existing environment; deploy dep-dcfbs5s0916s73aiflgg initiated, last observed build_in_progress. Live health, owner login, actual template and mobile acceptance pending. No production changes. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03B-02C-02/03 mobile acceptance COMPLETE
Render Dev deployment dep-dcfbs5s0916s73aiflgg independently confirmed live at commit a53a06d0278df58c8b370f2cb34416b03d8076dc. Coach reported 10/10 mobile acceptance checks passed: Google sign-in, sidebar, player intake, ball flight, launch calculations, P1–P10, TPI screen interface, action plan, navigation, touchscreen/layout. Prior CI 186 tests and 16 subtests passed. 03B synthetic preview accepted; actual database persistence, video analysis and official TPI scoring not implemented by this acceptance. Next critical dependency 03A persistent diagnostic schema and migration, then 03C autosave/recovery. Development only; production unchanged. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03F-01 enhanced TPI screening dashboard (Critical)
User supplied screenshot of TPI Pro Golf Fitness & Screening Suite and requested comparable information in Performance Diagnostic. Preserve accepted mobile preview; add responsive student summary (USGA Index, verified GFH only), aggregate pass/minor/major/untested counts, per-screen cards with anatomical category, purpose, protocol, verified pass criteria, green/yellow/red coach classifications, separate pain stop, bilateral measurements, units, breakout tests, notes, instructional animation, coach-reviewed exercise/drill recommendations and reassessment history. Distinguish local traffic-light classifications from official TPI scoring; no invented GFH formula, no automatic causal diagnosis or exercise prescription for pain. Store versioned protocols, observations, measurements, classifications, provenance and coach approvals under 03A schema; implement 03F-01 after dependencies, development only. No UI code or deployment in this checkpoint. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A initial implementation
Branch dev/gcie-diag-03a from current dev source. Added assessment, versioned protocol and revisioned evidence SQLAlchemy models; explicit additive schema installer, no startup wiring. Added file-backed SQLite persistence/idempotency/orphan rejection test with FK enforcement; enabled branch CI. Pending CI verification, service-layer student/session consistency, typed payload validation, approval immutability, live SQLite FK/backup migration gates, lesson association and autosave. No deployment or production changes. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-03 initial migration regression PASS
CI run 49130800614 job 151133170122 completed success: 187 passed, 16 subtests, one nonblocking warning; dedicated preview tests 4 passed. New file-backed SQLite test verifies additive installation twice, existing synthetic student preservation, assessment/evidence retrieval in new session, orphan rejection with FK enabled. Does not yet test engine restart or full existing database migration/backup; live FK enforcement and service-layer integrity remain pending. Next 03A-04 validation and integrity. No deployment or live database changes. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04 validation foundation
Added diagnostic_validation.py and 11 test cases for student/session consistency, draft-only edits, evidence origin/source, local screening classification, pain stop, degree units, finite numeric bounds, P1–P10 and rejection of unverified score/diagnosis fields. Bounds are provisional sanity checks, not official TPI or device limits. CI pending. Remaining: strict per-kind payload schemas, derived metric consistency, lesson links, idempotency/concurrency, approval transaction enforcement, nested claim validation and integration with persistence. No live changes. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04A partial integrity checkpoint
Prior validation CI run 49130981159 completed success. Added smash and face-to-path consistency checks (provisional rounding tolerances 0.02 and 0.1 degrees), nested prohibited score/claim key rejection, unavailable checkpoint handling, six additional tests. New CI pending. Strict schemas, lesson association, duplicate prevention and transactional approval remain open; no deployment. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04B transactional checkpoint
Verified prior CI 49131077988: 204 passed, 16 subtests, one warning. Added internal draft creation with stable ID, optimistic revision compare-and-update, append-only evidence and approval transition with nested transaction; added lifecycle test. New CI pending. Caller must authenticate coach and manage outer transaction; SQLite rollback/concurrency and simultaneous duplicate retry still require testing; strict schemas and lesson association pending. No live database or deployment changes. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04B regression verification
CI run 49131214705 completed success: 205 passed, 16 subtests, one warning, 11.81 seconds; separate preview run 4 passed. Sequential transaction lifecycle verified. Remaining 04C gates: concurrent retries, outer rollback, strict payload schemas, lesson association, authenticated service integration. No live changes. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04C rollback checkpoint
Added explicit SQLite outer BEGIN before savepoints to avoid legacy driver savepoint release committing independently; atomic SQLite insert-on-conflict for stable draft IDs. Added rollback/restart regression for evidence and approval. Reviewed existing SessionLesson model (session_id only); lesson linkage still requires schema/service integration and separate online lesson review. Concurrent multi-connection tests, strict payload schemas and CI verification remain open. No deployment. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04C-01
Verified CI 49131431800: 206 passed, 16 subtests, one warning; rollback and restart passed. Added independent SQLite connection simultaneous draft retry test and generated SessionLesson student/session association validator with three tests. New CI pending. Persistent lesson FK, online intake lesson mapping, strict schemas and concurrent evidence/approval tests remain open. No live changes. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04C-02
Verified CI 49150660993: 210 passed, 16 subtests, one warning; concurrent draft retry and three lesson validation tests passed. Added additive DiagnosticLessonLink table referencing generated session lessons, revision-protected draft link service, immutable association and retry test; updated isolated fixtures. New CI pending. Online intake lesson mapping, strict schemas, concurrent evidence/approval and live FK migration gates remain pending. No deployment. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04C-03
Verified prior job 151197148590 test output: 211 passed, 16 subtests, one warning; persistent generated lesson link test passed. Added optional diagnostic_online module referencing actual intake_lessons model, explicit installer requiring existing intake table, draft-only revision-protected linkage and wrong-session rejection; synthetic persistence test committed. New CI pending. No upload route, R2, live database or deployment changes. Need verify optional model registration/startup behavior, FK enforcement, strict schemas, concurrent evidence/approval and authenticated integration. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04C-04
Verified CI 49150971095: 212 passed, 16 subtests, one warning; online lesson persistence passed. Added provisional v1 typed allowlists for all eight evidence kinds, reject unknown/nested fields, invalid enums, nonfinite values, invalid frame indices, missing ball-flight and outcome pairs. Fifteen new tests committed; CI pending. Contract needs mobile/R10 mapping and source-specific validation; not official TPI scoring. Remaining FK enforcement, optional startup behavior, concurrent evidence/approval and authenticated integration. No deployment. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04C-05
Verified CI 49151115128: 227 passed, 16 subtests, one warning. Added opt-in SQLite FK connection listener and foreign_key_check preflight; not activated on existing app engine. Changed diagnostic outer transaction to BEGIN IMMEDIATE when no active driver transaction. Added orphan FK and competing evidence/evidence and evidence/approval tests. New CI pending. Existing database backup/audit, startup integration and already-active transaction behavior remain acceptance gates. No deployment. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04C-06
Verified CI 49151256359: 230 passed, 16 subtests, one warning; FK orphan and competing transaction tests passed. Added copy-only SQLite migration rehearsal using read-only source and exclusive destination, integrity/FK checks, additive schema and optional intake link, synthetic preservation test. New CI pending. Actual Render Dev database snapshot unavailable in current workflow; backup/rehearsal on actual copy and startup/active transaction acceptance remain pending. No deployment or live mutation. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-04C-07
Verified CI 49151494195: 231 passed, 16 subtests, one warning; synthetic copy-only migration rehearsal passed. Render connector lacks disk snapshot and shell access; actual backup remains blocked pending authorized Render dashboard shell. Do not expose database through HTTP or GitHub. Use SQLite online backup to private disk with restrictive permissions, integrity check and separate migration rehearsal; no production or live mutation. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-05-01
Added isolated DiagnosticService for owner-authorized create/read/save/approve, transaction-scoped commits, revision validation and recovery snapshots. Synthetic lifecycle test includes unauthorized operations, reconnect recovery, stale revision and approved immutability. CI pending. Principal must come from trusted existing middleware, never client input; no routes registered. Lesson link service methods, consistent read snapshots, HTTP authorization, source verification and actual Render backup/migration gate remain pending. MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03A-05-02
Verified CI 49151874382: 232 passed, 16 subtests, one warning. Reviewed existing auth middleware owner identity from validated session. Added diagnostic authorization adapter requiring trusted request.state.golf_owner matching configured owner and rejecting student state; six tests including spoofed header and missing config. New CI pending. No route registration, deployment or live migration. HTTP middleware integration, lesson services and actual backup remain pending. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-05-03
Verified CI 49152008767: 238 passed, 16 subtests, one warning; all six authorization tests passed. Added owner-authorized online lesson association and read methods, revision/id validation, transaction-scoped linking, consistent SQLite read transaction, minimal lesson id/submitted metadata only. Added lifecycle test covering unauthorized, wrong student/session, missing lesson, invalid/stale revision, retry, reconnect and approved immutability. New CI pending. No video URLs, guest tokens or R2 keys exposed; no routes registered. Actual backup/migration gate and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03A-05-04
Verified CI 49152131238 job 151201195346: 239 passed, 16 subtests, one warning. Added unregistered diagnostic API router factory with six endpoints, explicit feature gate, trusted coach identity, strict Pydantic bodies, no-store responses and generic conflict/not-found errors. Added isolated mocked HTTP boundary test. New CI pending. Real middleware CSRF/session integration, request size limits, validation error redaction, consistent recovery and actual backup/migration acceptance remain pending. No live activation. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-05-05
Verified CI 49152231434: 240 passed, 16 subtests, one warning. Added consistent SQLite read transactions, owner-only student-scoped draft listing (bounded), recovery with latest evidence per entry key and full evidence history, editable status, two unregistered GET endpoints. Added synthetic reconnect/history/stale-write/approval lifecycle test. New CI pending. History covers evidence revisions, not complete event audit; pagination, idempotent autosave retries, client integration and real HTTP security remain pending. Actual Render backup/migration and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03A-05-06
Verified CI 49152370758: 241 passed, 16 subtests, one warning. Added additive audit event table and transaction-scoped service events for create, evidence save, online lesson link and approval; owner-only audit read endpoint. Updated schema count tests and added atomic rollback/approval/history test. New CI pending. Audit is service-level, not tamper-proof or retroactive; direct primitives and future supersession require coverage. Approval currently checks nonempty draft, not clinical or coaching evidence completeness. Actual backup/migration, real HTTP security and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03A-05-07
CI 49152504080 failed: 241 passed, 1 failed, 16 subtests. Root cause missing approval audit event in service. Corrected atomic approval event write (d2987390). Added real GolfOwnerAuthMiddleware HTTP regression for invalid/expired/wrong-owner sessions, cross-origin mutation, disabled gate and authorized audit read. New consolidated CI pending; security acceptance not passed. Request size limits, validation error redaction and actual database migration remain pending. MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03A-05-07A
Verified CI 49152738319: 243 passed, 16 subtests, one warning; corrected atomic approval audit and real middleware security regression passed. Added route-scoped 64 KiB body limit (declared and streamed), generic validation errors and no-store headers; synthetic privacy regression committed. New CI pending. Limit selected provisionally for JSON evidence, not media uploads. Full security acceptance pending verification; actual Render backup/migration and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03A-05-07B
Verified CI 49152938684 on commit 77b2a23a2632282b306920e99f547dfb409b7830: 244 passed, 16 subtests, one warning, 14.30 seconds; separate preview suite 4 passed. Final current automated API privacy/security regression accepted, including declared and streamed body limits, validation redaction and no-store. 05-07 complete at automated development gate only. Next 05-08 development integration acceptance; actual private Render Dev backup and migration rehearsal remain mandatory before activation. No live routes, schema changes or deployment. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03A-05-08 integration checkpoint
Compared feature/r2-media-storage with dev/gcie-diag-03a: 72 ahead, 0 behind, 25 changed files, no deletions before this checkpoint. Verified Render Dev service srv-dc9433navr4c73c0gpog, persistent 1GB disk, autoDeploy off. Reviewed main.py startup Base.metadata.create_all; API imports must not occur before explicit migration gate. Added exclusive 0600 SQLite online backup helper with integrity check and overwrite rejection; rehearsal uses private copy. Added backup regression; CI pending. Actual disk backup and rehearsal blocked by lack of shell access; no merge, activation or deployment. MasterDevLog unresolved. Next verify backup regression and execute private backup/rehearsal via authorized Render shell.

### 2026-12-13 — GCIE-DIAG-03A-05-08C-01
Verified CI 49153224012 on 16cd5af5b3f3a6fd4a673aac796c6bc8760827be: 245 passed, 16 subtests, one warning, 17.16 seconds; separate preview suite 4 passed. Secure backup and synthetic copy rehearsal accepted. Rechecked Render connector capabilities: no shell/SSH or disk backup execution action. Actual private backup and migration rehearsal remain blocked pending authorized shell access; do not merge or activate diagnostic schema. No live database changes, deployment or added costs. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03C-01 isolated autosave architecture
Added transactional autosave service and unregistered owner-only endpoint. Replay exact canonical evidence at same base revision acknowledges original write without duplicate evidence/audit; differing stale edits conflict. Return acknowledged revision separately from latest assessment revision. Added synthetic reconnect/replay/conflict/approval tests; CI pending. Client architecture: serialized per-assessment queue, in-memory pending edits, explicit pending/saving/saved/offline/conflict states; no persistent browser storage of student data by default. Client implementation and durable offline recovery pending; unsent edits cannot survive browser closure yet. Actual Render backup/migration remains blocked; no activation or deployment. MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03C-02
Verified CI 49153528681: 246 passed, 16 subtests, one warning, 16.30 seconds. Implemented isolated ES module DiagnosticAutosave with 600ms provisional debounce, serialized queue, exact retry, revision acknowledgement, conflict/authorization/error stops and pending state notifications. Added four Node tests and CI execution. New CI pending. No template binding, persistent offline storage, conflict resolution UI or live API activation. Render backup/migration blocker and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03C-03
Verified CI 49153705881: 246 Python passed, 16 subtests, 4 Node passed, no failures. Added gated template autosave binding, accessible status, evidence mapping for intake, ball flight, manual impact (reported), P checkpoints, local screen classifications and plan. Context not supplied by preview route; no live writes. Mapping test committed; new CI pending. Date, follow-up, identity selection, hydration, per-camera editing, conflict UI, invalid field status and offline recovery still pending. Local screen classifications provisional, not official TPI. Render backup/migration and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03C-04
Verified CI 49153857733: 246 Python passed, 16 subtests, 5 Node passed, no failures. Added browser online/offline event recovery, manual retry, best-effort beforeunload warning and detachable event listeners; pending edits retained in memory, exact retry preserved. Added Node regression; new CI pending. Mobile OS termination/browser closure not protected; reconnect event not guaranteed, manual retry available. No durable offline storage or live activation. MasterDevLog and actual Render backup/migration unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03C-05
Verified CI 49153997410: 246 Python passed, 16 subtests, 6 Node passed, no failures. Added controller conflict review via authenticated recovery snapshot, explicit per-pending-edit keep_server/keep_local choices, pending edit change detection, revision rebase, approved record protection and reload-required state. Two Node tests committed; new CI pending. Choices apply to whole evidence entries, not field merges. Conflict review UI, form hydration and mobile acceptance remain pending; no silent overwrite. Render backup/migration and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03C-06
Verified successful CI 49154128923 for conflict controller. Added isolated diagnostic_recovery ES module: student-scoped draft listing, identity and editable draft checks, latest evidence hydration including zero values, camera-specific checkpoints and pain-stop. Added Node test; new CI pending. No live route activation or student selector/template binding yet; major screen classification not represented by existing preview options and requires UI expansion before full hydration acceptance. Dates, conflict review UI, offline durability, Render backup/migration and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03C-07
Verified CI 49154245309: 246 Python passed, 16 subtests, 9 Node passed, no failures. Added isolated opt-in encrypted offline envelope using Web Crypto AES-256-GCM, random salt/IV, PBKDF2 SHA-256 600000 iterations, minimum 16-character passphrase, owner/assessment authenticated context, 24-hour logical expiry and 256 KiB plaintext cap. Injected storage adapter contract; no real browser storage or controller binding yet. Test confidentiality, wrong scope/passphrase, tamper, expiry and deletion committed; CI pending. Provisional limits require mobile performance/security review. Expiry does not physically purge ciphertext; authenticated unlock, storage lifecycle, queue revision review, logout cleanup and real device tests remain required. No automatic replay or live activation. Render backup/migration and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03C-07A
Verified CI 49155827221: 246 Python passed, 16 subtests, 10 Node passed, no failures. Added isolated IndexedDB adapter for encrypted envelopes only, opaque random slots, transaction completion, reopen, expiry purge, delete and clear. Added pinned fake-indexeddb test dependency and reopen/cleanup regression; new CI pending. Adapter compatible with existing seal/read helpers; no autosave binding, authenticated slot discovery, logout hook or actual device testing yet. Expiry cleanup requires explicit invocation. No live storage activation or deployment. Render backup/migration and MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03C-07B
Verified CI 49155944428: 246 Python passed, 16 subtests, 11 Node passed, no failures. Added opt-in offline autosave binding with serialized encrypted checkpoints of active request, pending queue and revision; clears after acknowledged queue drain; reports storage errors separately. Recovery requests authenticated server snapshot, validates student/draft identity and stages explicit conflict review, no automatic replay. Added simulated restart test; new CI pending. Caller must supply authenticated owner and opaque slot; no UI, slot discovery, logout integration or actual device acceptance yet. Asynchronous encryption cannot guarantee capture before abrupt termination; no live activation. Render backup/migration and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03C-07C
Verified CI 49156643352: 246 Python passed, 16 subtests, 12 Node passed, no failures. Added isolated recovery lifecycle controller enable/unlock/discard/logout, injected authenticated context provider, student/assessment scope checks, explicit deletion confirmation, expiry purge and serialized operations. Added lifecycle regression; new CI pending. Host must implement real authenticated context provider, slot discovery, visible controls, logout hook and cross-tab coordination; cleanup is device-wide by explicit confirmation, not secure erasure. No live activation. Render backup/migration and MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03C-07D
Verified CI 49156777302: 246 Python passed, 16 subtests, 13 Node passed, zero failures. Added unregistered owner-authenticated recovery-context endpoint, gated Performance Diagnostic recovery panel and JS binding for enable/unlock/discard and explicit per-entry comparison using textContent. Manual opaque recovery code retained by coach; automatic discovery not implemented. Existing synthetic preview remains unchanged without context. New regression and actual DOM/browser acceptance pending; logout hook, cross-tab coordination, slot discovery, storage status accuracy and conflict refresh remain open. No live activation, deployment or database change. Render backup/migration and MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03C-07E
Prior interface CI run 49156971017 checked; added opaque slot discovery with expiry purge, authenticated discovery UI, explicit device-wide pre-sign-out cleanup control and checkpoint status messaging. Added discovery regression. No actual logout interception: base template has no logout control; normal sign-out remains separate. Cross-tab coordination, authenticated endpoint/DOM coverage, checkpoint status race and actual device acceptance remain open. No live activation or deployment. Render backup/migration and MasterDevLog unresolved.

### 2026-12-13 — GCIE-DIAG-03C-07F
Verified CI 49157078455: 246 Python passed, 16 subtests, 14 Node passed, zero failures. Extended actual middleware tests for recovery-context unauthorized/expired/wrong owner, disabled, spoofed header, no-store and approved draft rejection. Added gated clear-and-sign-out action using existing POST /logout, requiring confirmation and no pending writes. Added checkpoint generation guard to suppress stale completion status. New consolidated CI pending. Cross-tab exclusive ownership, global logout interception, DOM/browser tests and actual device acceptance remain open; this is not final security acceptance. Render backup/migration and MasterDevLog unresolved. No deployment or live database changes.

### 2026-12-13 — GCIE-DIAG-03C-07F-01
Verified CI 49158824660: 246 Python, 16 subtests, 14 Node passed, zero failures. Added origin-wide exclusive Web Locks guard for gated recovery panel, fail closed on unsupported browser, release on storage open failure and panel sign-out, pending edits guard on device-wide cleanup. Added mocked lock contention regression; new CI pending. Lock applies to cooperating recovery panels only; actual browser support, global logout paths, DOM tests and bfcache lifecycle still require verification. Final security acceptance not yet complete. Render backup/migration and MasterDevLog unresolved. No deployment or live database changes.

### 2026-12-13 — GCIE-DIAG-03C-07F-02
Checked exclusive lock regression run 49158956914. Added actual headless Chromium/WebKit browser acceptance test for two-tab lock contention, lock release on page close, encrypted IndexedDB reopen and cleanup. Added pinned Playwright 1.58.2 and browser installation to CI. New browser CI pending; does not establish actual iPad/Android compatibility, full DOM interface acceptance or application-wide logout protection. Final security acceptance remains open. Render backup/migration and MasterDevLog unresolved. No deployment or live database changes.

### 2026-12-13 — GCIE-DIAG-03C-07F-03
Verified CI 49159079352: 246 Python, 16 subtests, 15 Node passed; workflow failed at Playwright installation because Chromium unsupported on ubuntu26.04-x64. Browser tests did not execute. Pinned CI runner to ubuntu-24.04 for compatibility; rerun pending. No application code changes in this checkpoint. Full DOM acceptance, application-wide logout protection and physical-device acceptance remain open. Render backup/migration and MasterDevLog unresolved. No deployment or live database changes.

### 2026-12-13 — GCIE-DIAG-03C-07F-04
Checked corrected runner CI 49159234637: in_progress / null. Observed test output: No completed job logs yet. Browser acceptance requires successful execution, not merely installation. Full DOM acceptance, application-wide logout and physical-device acceptance remain open. Render backup/migration and MasterDevLog unresolved. No application changes or deployment.

### 2026-12-13 — GCIE-DIAG-03C-07F-04 continued
CI 49159234637 verified Ubuntu correction: 246 Python, 16 subtests, 15 Node passed; Chromium actual browser passed; WebKit failed on immediate lock acquisition after first tab close. Added bounded 5-second retry to browser test for asynchronous teardown, preserving fail-closed lock semantics. This changes test timing only, not runtime behavior; rerun required to establish eventual release. Full DOM, global logout, physical-device acceptance and Render backup/migration remain open. MasterDevLog unresolved. No deployment.

### 2026-12-13 — GCIE-DIAG-03C-07F-04 browser gate passed
Verified CI 49159457756 success: 246 Python, 16 subtests, 15 Node, 2 actual browser tests (Chromium and WebKit), zero failures. Bounded eventual lock release verified. User prioritizes final security acceptance and Render Dev database backup before mobile activation. Full interface/global logout security remains open. Render connector has no shell/SSH/backup action; actual backup and migration rehearsal blocked pending authorized shell access. MasterDevLog unresolved. No deployment or database changes.

### 2026-12-13 — GCIE-DIAG-04 Python video analysis specification (Critical)
Approved planning priority: high-FPS R2 video ingestion with PyAV/FFmpeg/OpenCV, preserve presentation timestamps and VFR; MediaPipe 33-landmark baseline; custom Ultralytics YOLO clubhead/grip/shaft/ball tracking with Supervision, benchmark MMPose/RTMPose for occlusion; NumPy vector math and SciPy Savitzky-Golay/Butterworth smoothing, derivatives and multi-signal P1–P10 phase detection; OpenCV overlays, Matplotlib synchronized kinematic plots, optional STUMPY multi-swing comparison. Validate camera geometry, confidence, timing and measured versus estimated values; no single-camera true 3D or physical-causation claims. Preserve PGA teaching hierarchy, D-Plane/R10, TPI screens, coach approval and evidence provenance. Requirements audit on both branches confirms numpy==2.3.5 and scipy==1.17.0; other listed libraries not declared. Separate worker recommended given 512 MB web service; benchmark memory, latency, accuracy, licensing and cost before adding dependencies or hosting. No new spending authorized. Prerequisites: finish 03C-07F full interface and application-wide logout security (Chromium/WebKit passed CI 49159457756); authorized Render Dev SQLite backup and integrity verification; rehearse additive migration on copy; gated API integration and regression; 03C-08 physical-device acceptance. Then implement 04A ingestion and 04B tracking, followed by 04C–04L in dependency order. 03D–03H diagnostic integration may proceed in coordinated stages after activation gates; not all are prerequisites to isolated video experiments. Development only; no production changes.
