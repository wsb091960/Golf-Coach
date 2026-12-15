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

## #24 — GCIE-DIAG-03 — Mobile Golf Performance Diagnostic Intake
- Priority: HIGH / CRITICAL; foundational GCIE requirement. Approved 2026-12-13. Status: Planned — pipeline; development only, no production deployment.
- Integrate a smartphone/iPad touchscreen assessment into student and lesson records, with persistent database storage, draft recovery, access controls and private R2 video references.
- Cross-reference GCIE-DIAG-01 ball-flight intake and GCIE-DIAG-02 physical screening. Preserve PGA preferences, six rules and 14 principles as primary teaching hierarchy.
- 03A database schema/migration; 03B mobile interface; 03C draft saving/recovery; 03D Garmin R10 shot-level CSV and D-Plane metrics; 03E P1–P10 video checkpoints; 03F TPI screens, verified calculations and instructional animations; 03G coach-reviewed synthesis and two-track action plan; 03H longitudinal outcomes dashboard; 03I security, regression and smartphone/iPad acceptance.
- Four foundational screens: seated trunk rotation, pelvic rotation, lower quarter rotation, overhead deep squat. Additional worksheet screens: pelvic tilt, torso rotation, toe touch, 90/90 shoulder, single-leg balance, lat test, bridge with leg extension. Verify official scoring protocols before calculating scores; stop painful screens and avoid unsupported causal or medical diagnoses.
- Capture baseline and follow-up shot measurements, provenance, observed versus estimated values, screen results and breakouts, setup accommodations, exercises/drills, measurable targets and coach-approved interventions. Preserve raw evidence and existing data; evaluate comparable outcomes before GCIE learning claims.
- Prototype demonstrated in Chat; database integration and implementation not yet verified.

## #25 — GCIE-DIAG-04 — Automated Coach Assistant Video Analysis
- Priority: HIGH / CRITICAL. Approved 2026-12-13. Status: Planned — pipeline. Development only; no production deployment.
- Automatically queue private R2 lesson uploads for server-side analysis; support 10–15 approximately 30-second videos, capture-quality checks, retries, idempotency and student/lesson authorization.
- 04A upload processing; 04B body landmark and club tracking (OpenCV, MediaPipe, validated club detector); 04C P1–P10 identification; 04D biomechanical measurements; 04E validated TPI swing characteristic detection; 04F automatic overlays; 04G comparable multi-swing consistency (including STUMPY); 04H mobile diagnostic intake integration; 04I GCIE preliminary assessment; 04J coach review/correction; 04K persistent evidence/outcomes; 04L coach-reviewed held-out validation.
- Preserve PGA teaching hierarchy, GCIE-DIAG-01 ball-flight intake, DIAG-02 physical screening and DIAG-03 mobile diagnostic assessment. Distinguish observed, estimated and unavailable measurements; avoid inferring physical causes from video alone. Require coach approval before releasing instruction to students.
- Store source video/frame references, capture quality, algorithm versions, findings, recurrence counts, coach corrections, interventions and follow-up outcomes. Keep media private in R2. Benchmark server cost, latency and accuracy; no unvalidated confidence probabilities or automatic learning claims.
- Acceptance: synthetic upload-to-review workflow, authorization and retry tests, validated detection/overlay accuracy by camera view, smartphone/iPad review, and regression testing. Implementation not yet verified.

## Execution rules
1. Status 'Planned — pipeline' means approved for future development, not completed.
2. Automatic capture and retrieval of saved coaching cases is authorized. Build model updates as versioned batches and evaluate them against held-out cases before using a new version.
3. Preserve earlier GCDevLog numbers; cross-reference #4–5 rather than overwriting.
4. Promote items through Planned → In Progress → Verification → Complete with implementation and validation evidence; capture coach corrections where provided, without requiring per-case sign-off for saved lessons or knowledge reuse.

### 2026-12-13 · GC-CALENDAR-05A–D release candidate
Owner accepted Dev calendar. First screen goes to scheduling when connected. Settings contain Google controls. Production mapping uses read-only CRM registrations and online/video sessions. First CRM lesson retains the registration key. No intake migration or demo rows. Feature gated off by default. Tested synthetic backup and restore read, OAuth, scheduling and online instruction. Awaiting production OAuth configuration, verified production backup, preview approval and separate release approval. Do not merge until approved. See docs/calendar-release.md.

#### GC-CALENDAR-05D · Backup and baseline regression follow-up
Render production origin and online instruction flag confirmed. Private SQLite online backup at 2026-12-14 04:22:50 UTC, restore rehearsal in an isolated temporary directory, both integrity checks OK. Foreign key check found 10 pre-existing broken references across online submissions, invites and swing analyses. No record changes. Scheduler query on backup yielded two distinct entries. Review orphaned records separately before release. Google production callback https://www.busterball.com/auth/google/calendar/callback confirmed from live public origin. No merge, deploy or Google grant.
The portable simulator build was stale on main. Regenerated it from the existing D-Plane source and updated obsolete browser expectations for attack/plane-adjusted path and oblique shaft rotation. Added a zero-attack control check. Teaching model unchanged.

#### GC-CALENDAR-05E-03 · Final production preparation (2026-12-13 Pacific)
Owner confirmed custom-domain OAuth callback registration. Release PR #43 remains draft and unmerged; reviewed head 64000d22100586cf9d2ac9da08e3d9b2fe791f3a had successful Portable simulator offline checks, GCIE isolated tests and Online instruction pilot workflows. Production Calendar environment keys absent in Render audit; secret values not accessible via connector. Environment changes trigger deployment, so no production changes before approval. Prior backup rehearsal recorded 10 existing foreign-key violations; review and verify scheduling isolation before release, without deleting records. MasterDevLog location not verified. No new test execution or production deployment in this audit.

#### GC-CALENDAR-05E-04 · Database compatibility review
Source review confirms read-only lesson projection from students, CRM links, sessions and online submissions; appointment state uses separate .appointments.sqlite and OAuth vault .coach-calendar.enc. Existing synthetic projection/backup tests cover registration identity, first lesson association and restore. Production orphan rows not independently inspected; prior 10 foreign-key violations remain unresolved and strict backup script rejects such violations. Require private baseline comparison and verified backup before launch; no destructive cleanup. Production approval pending; no deployment or production changes. MasterDevLog still not located.


#### GC-CALENDAR-05E-05 · Continued production gate (2026-12-13 Pacific)
Conditional release remains BLOCKED. Production still runs main at 8bcba10 with the existing persistent /var/data disk and auto-deploy enabled. Current draft PR #43 is on release/gc-calendar-05 at eb752f30307970cc5569a70d4ef8d52161a96006. Its three current workflows had passed at audit time, but final rerun is requested and pending. Production direct environment-key inventory lacks GOOGLE_CALENDAR_CLIENT_ID, GOOGLE_CALENDAR_CLIENT_SECRET, GOOGLE_CALENDAR_ENABLED and GOOGLE_CALENDAR_PRODUCTION. Google Cloud Console could not be reached in the browser session; no client or secrets were configured. A prior private backup and isolated restore are documented (checksum fc4c0025387f31779a95b5c2c7a8705a7e35066c7fd8c493ed69880bde52b11f), but a fresh live SQLite backup, restore, integrity/FK query could not be run through the available Render connector. Ten pre-existing FK violations remain unverified for scheduling isolation. No merge, deploy, production config change, live OAuth authorization or scheduling test. Resume only with a fresh private production backup/restore, read-only integrity/FK and projection isolation proof, dedicated least-privilege production OAuth setup, owner authorization, scheduling lifecycle and full preservation/regression checks. No record cleanup or reassignment authorized.


#### GC-CALENDAR-05E-05 · Regression rerun result (2026-12-13 Pacific)
On release commit 4d65a838bc0099176bf864dd6fb8ab29d661fb1f, all three fresh GitHub Actions workflows completed successfully: Online instruction pilot run 49214719271, GCIE isolated tests run 49214719312, and Portable simulator offline checks run 49214719313. This validates the current candidate in CI only; production OAuth, live SQLite backup/restore and FK isolation, and live scheduling checks remain blocked as recorded above. No production change.

#### GC-CALENDAR-05E-05 · Production shell acceptance
Owner supplied shell screenshots: /var/data/golf_coach.db 39.38 MB; integrity OK; 10 foreign-key violations (online_submissions 6, online_student_invites 1, swing_analyses 3). Private backup /var/data/backups/pre-calendar-20261214-050136.db integrity OK, reference tuples match, SHA256 generated, BACKUP VERIFIED True. Read-only scheduling query returned 2 eligible rows, 2 unique keys, zero duplicates. Existing violations remain unresolved; no data repair or deployment performed. Conditional owner deployment approval received; credentials and final safety checks pending. MasterDevLog location outstanding.

#### GC-CALENDAR-05E-05 activation hotfix
Production merge e41a412 deployed live, but owner shell confirmed Calendar disabled because Render runtime service name is wsbco-golf-coach rather than Golf-Coach. All other displayed gates passed. Correct exact name and pin regression fixture to observed runtime value; retain all other security gates. Live acceptance pending; MasterDevLog not located.


### GC-SIM-BF-02 — Ball Flight Simulator enhancements (2026-12-14 Pacific)
Status: Planned; owner reports existing simulator is great. Preserve current functionality. Add signed adjustable angle of attack (AoA), allow negative ball start direction (left), zero (straight), positive (right), and add Driver, 6-Iron and Wedge selector (appears currently driver-only). Proposed adjustable presets and ranges: driver 100 mph / 10.5° static loft / +3° AoA; 6-iron 85 mph / 28° / -4°; pitching wedge 75 mph / 46° / -5°; AoA -10° to +10°, start direction -15° to +15°. Presets and ranges are proposed, not owner-approved limits. Recalculate trajectory, spin, carry, apex and dispersion using consistent impact geometry; distinguish static and dynamic loft, avoid double-counting start direction, normalize Garmin R10 sign conventions. Verify signed inputs, club-specific trajectories, existing controls and Chromebook/iPad/Android regression in Development before production. No implementation or deployment claimed.


### 2026-12-15 — GC-CF-PROXY-01 / GC-CF-PROXY-02 — Cloudflare infrastructure
Status: Planned; high priority. Prioritize GC-CF-PROXY-02 direct browser-to-private-R2 uploads for ten approximately 30-second videos per lesson, using short-lived presigned URLs, scoped object keys, authenticated student/lesson association, CORS, size/type limits, upload completion verification, retries and duplicate prevention. Measure Render bandwidth, memory, upload reliability and timeouts against baseline. GC-CF-PROXY-01A audit DNS/Render; 01B development proxy; 01C Full (strict) TLS, security/rate limits and cache rules; 01D regression; 01E separately approved production activation. Cache public static assets only; bypass authenticated pages, APIs, OAuth and private media. Preserve DNS/email records, QR registration, CRM, Calendar, authentication, R2 playback/download, GCIE and simulators. Test Chromebook/iPad/Android, multi-video uploads and rollback. Proxy alone does not accelerate Python/SQLite/GCIE. No implementation or DNS changes authorized by this log entry.


### 2026-12-15 — GC-PAYMENT-01 — PGA Coach Booking and Payment Integration
Status: Owner approved planning; high priority proposed. Use https://my.pga.com/coach/williamburton/schedule as external booking/payment destination. 01A add Book & Pay for a Lesson link; 01B verify existing PGA Coach lesson selection, pricing and Stripe checkout; 01C verify unified Coach’s Calendar compatibility and avoid duplicate bookings; 01D evaluate supported paid lesson/student/CRM association (manual reconciliation if no integration); 01E Chromebook/iPad/Android regression; 01F production acceptance and separately authorized deployment. Preserve free QR registration, R2 video uploads, authentication and existing records. No separate Stripe integration or payment-card storage. No implementation or deployment claimed.


### 2026-12-15 — GC-N8N-01 — Workflow Automation Integration
Status: Planned; development only. Evaluate n8n as a separate automation layer, not a replacement for FastAPI or coaching logic. GC-N8N-01 architecture, feasibility and cost; 02 isolated Render development hosting; 03 secure API/webhooks; 04 R2 video upload completion notifications and failure monitoring; 05 CRM and Calendar; 06 GCIE research ingestion and coach-approved evidence; 07 DevLog maintenance; 08 regression and separately authorized production acceptance. Keep videos private in R2; use metadata, least privilege, signed events, retries, idempotency and audit logs. Preserve QR registration, ten 30-second video uploads, authentication, existing records, PGA teaching hierarchy and external PGA Coach booking/payment. Onform and PGA integrations subject to supported interfaces. No new spending or deployment authorized.
