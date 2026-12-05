# External media storage for Golf Coach

R2 support is opt-in. This change prioritizes private OCR screenshot storage,
with video storage supported alongside it;
it does not create a Cloudflare account/bucket, activate billing, migrate live
files, or rewrite Git history. The default remains local until configured.

## Enable the storage account

1. The R2 subscription is active and the private Standard bucket
   `wsbco-golf-videos` exists. Keep public access and the public development URL
   disabled.
2. Use an R2 S3 token with **Object Read & Write**, scoped only to
   `wsbco-golf-videos`. Save its Access Key ID and Secret Access Key directly in
   Render; do not paste them into chat or source files.

The two projects share the account's free allowance; each bucket does not get a
separate 10 GB allowance. Check current [R2 pricing](https://developers.cloudflare.com/r2/pricing/).

## Configure Golf Coach on Render

Configure only the dedicated development service
[`golf-coach-pr31-r2-dev`](https://dashboard.render.com/web/srv-dc9433navr4c73c0gpog),
which follows PR #31's `feature/r2-media-storage` branch. It has auto-deploy
disabled. Do not configure the production `Golf-Coach` service as part of this
work. Add these settings without removing existing variables:

| Setting | Value |
|---|---|
| `R2_ACCOUNT_ID` | Cloudflare's 32-character account ID |
| `R2_BUCKET` | `wsbco-golf-videos` |
| `R2_ACCESS_KEY_ID` | Secret credential from R2 |
| `R2_SECRET_ACCESS_KEY` | Secret credential from R2 |
| `R2_PREFIX` | `golf-coach` (keep stable once media is saved) |
| `MEDIA_STORAGE_BACKEND` | `r2` in this development service after all credentials are set |

Production must retain `MEDIA_STORAGE_BACKEND=local`. Configure and test R2 with
synthetic data in the PR development service before enabling real student
uploads. A backend of `r2` with incomplete settings is an error; it will not
silently continue saving new uploads locally.

Private media stays behind the existing owner-authenticated app routes. The app
streams R2 content with byte-range support for seeking, retaining same-origin
canvas/OCR access without making the bucket public. **Render outbound bandwidth
still applies** to this proxy; R2's free egress does not waive Render's own
transfer charges. A future direct signed-delivery option can reduce that traffic
after its CORS and private-access behavior are tested. The current server-mediated
delivery path does not need bucket CORS. Direct multipart uploads use the exact
development origin `https://golf-coach-pr31-r2-dev.onrender.com`: allow `PUT`
only, `content-type` only, expose `ETag`, and use a 300-second preflight cache.
Do not add production origins. Never use `*` or enable public bucket access.

## 04C/04D development acceptance

The one-run diagnostic runner is `diagnostic.py`. It refuses to run unless
`RENDER_SERVICE_NAME=golf-coach-pr31-r2-dev`,
`RENDER_EXTERNAL_HOSTNAME=golf-coach-pr31-r2-dev.onrender.com`,
`R2_BUCKET=wsbco-golf-videos`, `MEDIA_STORAGE_BACKEND=r2`, and
`R2_DIAGNOSTIC_ENABLED=1` all match. It writes and verifies only a synthetic
multipart object under `diagnostics/golf-coach-pr31/`. Before and after the
attempt it lists and cleans pending uploads and objects under that reserved
diagnostic prefix only; it never removes any `golf-coach/` student media. Its
JSON result includes the failing stage and sanitized provider error code/HTTP
status, but never provider messages, credentials, or signed URLs. Test its
control flow with `python -m pytest -q
tests/test_media_storage.py tests/test_r2_multipart.py
tests/test_r2_multipart_routes.py tests/test_onform_r2_flow.py
tests/test_r2_diagnostic_runner.py` before any provider run.

For a supervised provider run, use the dedicated Free service only. Temporarily set the start command to
`python diagnostic.py && uvicorn app.main:app --host 0.0.0.0 --port $PORT`,
set `R2_DIAGNOSTIC_ENABLED=1`, and confirm the runner reports success. Restore
the normal start command and remove that flag immediately after the one run.
Do not configure the live service or trigger a production deployment. A failed
run must be inspected and corrected before a separately supervised run; never
automatically retry. The runner first confirms cleanup of any artifacts under
its isolated prefix before it starts a new multipart upload. Stop if that
prefix cannot be listed or cleaned.
This run does not verify browser CORS, anonymous access denial, video playback,
process restart, or restore after redeploy; perform those as separate acceptance
checks with non-student test data.

Development Google sign-in is gated to the exact Render service ID and hostname
by `app/services/golf_google_target.py`. Set `GOLF_GOOGLE_APP=golf_dev`,
`GOLF_PUBLIC_URL=https://golf-coach-pr31-r2-dev.onrender.com`, and the matching
service ID only on that Free service. The matching `golf_dev` Apps Script
configuration belongs in a separate private deployment with a separate script
property. Keep the existing live Apps Script deployment and production
credentials unchanged. Browser acceptance still needs a real owner-account
login plus wrong-account, cross-audience, replay, expiry and cross-site checks.

For direct multipart uploads, persist the R2 upload ID, generated object key,
declared size, video metadata and per-part client SHA-256 values in an
authorized upload-session database row. Issue 15-minute part URLs only after
checking that row's coaching-session scope. Upload parts at a fixed 16 MiB size
(except the final part); R2 requires equal non-final sizes and a 5 MiB minimum.
Resume by listing parts from R2 and reconciling their part numbers, ETags and
sizes with the database; do not trust a browser-only part list. On completion,
verify contiguous parts, total size, every saved per-part SHA-256 against the
completed object, and calculate the full object's SHA-256 before attaching the
video to its lesson. The bucket's existing lifecycle rule aborts abandoned
multipart uploads after 7 days. Completed objects are not expired by that rule.

Configure one lifecycle rule for **incomplete multipart uploads only**: abort
them after 7 days. Do not set object-expiration rules for completed media here;
completed originals follow the approved retention and deletion policy.

Do not change the bucket/prefix or discard the credentials after saving remote
media. Existing unmarked file references require the R2 backend for remote reads;
switching back to local is not a complete rollback after real remote uploads.
Restore originals or keep remote reads configured before changing write modes.

## Existing files: copy, verify, retain

Run migration where the **actual files exist**, not a clean Git checkout. Pause
writes and back up SQLite plus media before migration. The existing paths are
`app/media/session_videos` and `app/media/onform_screenshots`. The current code
uses those paths in the app tree; a Render disk mounted at `/var/data` does not
automatically make them persistent. Inventory before any redeploy that could
replace ephemeral local files.

```sh
python scripts/migrate_media_to_r2.py --manifest /var/data/media-inventory.json
python scripts/migrate_media_to_r2.py --apply --manifest /var/data/media-copy.json
```

The first command only inventories and needs no credentials. The second copies
each file to the matching category/name key, verifies downloaded SHA-256 bytes,
and retains all originals. It stops on conflicting objects and writes a private
manifest as progress is made. The script neither changes database references nor
deletes source files. Existing filename references stay valid with R2 enabled.
This command covers filesystem video/Onform images, not SQLite image blobs.

New session screenshots and P-sheets can also store compact R2 references in
their existing database columns; legacy raw-byte rows remain readable. Existing
database image blobs can be copied with the separate migration described below.
Whole-student/session object retention and orphan cleanup need
an explicit retention procedure; no bulk object deletion is added here.

### Existing images inside SQLite

Use `scripts/migrate_database_images_to_r2.py` on the database host. Run its
inventory mode first. Applying the migration requires a new SQLite backup file
and a private progress manifest; keep both outside Git. Each image is uploaded
and downloaded for checksum verification before its database bytes are replaced
with a compact reference. A conditional update leaves a concurrently changed
row alone. Existing references are skipped, and the backup retains the original
image bytes. The migration does not run `VACUUM` or remove the backup. Reclaiming
SQLite disk space is a separate operation after restore and playback checks.

```sh
python scripts/migrate_database_images_to_r2.py --database /var/data/golf_coach.db
python scripts/migrate_database_images_to_r2.py --database /var/data/golf_coach.db --apply --backup /var/data/backups/pre-r2.sqlite --manifest /var/data/backups/r2-images.jsonl
```

Use the actual configured database path. `--table session_screenshots` or
`--table session_p_sheets` can limit the migration; repeat `--table` to choose
both explicitly. Do not run it on an empty local checkout expecting it to find
the production database. Use a new backup and manifest path for each apply run.

## Primary coaching workflow: Onform screenshots and OCR

Screenshot imports are the most frequent workflow, by William's direction.
Preserve each original image with its session/swing association and keep raw
OCR text, reviewed metric values, P-position, and review state in the database.
New Onform source records also retain file size and SHA-256 for traceability.
The existing authenticated image URL remains usable for browser OCR after
storage moves to R2. Saving reviewed metrics must retain the same source image
metadata. Upload failure before a database save may clean up that new object;
an error preparing the response after a successful commit must never delete
the committed evidence.

Capture multiple screenshot sets under their distinct swings for the planned
baseline workflow. P1–P10 frames from one swing remain one swing sample.

Onform's published local-cache policy describes moving video off the device
while retaining cloud access; it does not establish a general 60-day video
deletion deadline. Keep Golf Coach's archive under its own retention policy
and preserve actual imported files independently of Onform sharing links.
See [Onform offline/cache documentation](https://support.onform.com/article/149-working-offline-with-onform).

## Acceptance before removing any original

- Upload one test screenshot and one video; confirm private viewing, pause,
  forward/backward seeking, downloads, and re-opening the session.
- Confirm screenshot OCR rereads and AI lesson/P-sheet analysis still resolve the
  original image bytes. Check that image references, metrics, and sessions persist.
- Confirm a logged-out browser cannot retrieve student media.
- Confirm a redeploy retains access and restore one migrated file from R2.
- Compare actual GitHub/Codespaces/Actions usage with its limit. Ignoring new
  media does not reclaim existing artifacts, LFS objects, or historical Git blobs.

No repository history rewrite, old artifact deletion, or original-media deletion
is included in this change. The checked-out Golf Coach source is small; the exact
reported account quota has not yet been identified.

## Podcast

The companion BusterBall_Podcast change uploads generated WAV files to its own
private R2 bucket and retains a small reference manifest in GitHub Actions.
Image/video uploads use the same uploader. It must be configured before merging
the workflow switch. Public RSS hosting needs a separately approved public
delivery bucket/domain and stable episode URLs; it is not enabled by this work.

References: [R2 setup](https://developers.cloudflare.com/r2/get-started/),
[R2 S3 credentials](https://developers.cloudflare.com/r2/api/tokens/),
[Python SDK](https://developers.cloudflare.com/r2/examples/aws/boto3/).
