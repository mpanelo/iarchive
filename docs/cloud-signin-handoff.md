# Windows preparation sign-in investigation

## Findings

Windows preparation initially stopped before sign-in completed. The first
two runs recorded a pause without a status or retry interval. A synthetic
HTTP 200 response with a null retry hint reproduced a false pause. The
guard now ignores null hints and still stops on HTTP 429 or 503.

A later run returned HTTP 503 during sign-in initiation. The pinned
[icloudpd 1.36.2 release](https://github.com/icloud-photos-downloader/icloud_photos_downloader/releases/tag/v1.36.2)
adds the missing `X-Apple-Frame-Id` header. A subsequent run reached
sign-in completion and returned HTTP 401 with Apple code -20101.

Browser sign-in succeeded. A local password comparison failed after
terminal paste. After switching to a native Windows dialog, the user
confirmed both a match and successful sign-in. The exact cause of the
earlier mismatch remains unknown. See [Windows sign-in](cloud-cleanup.md#apple-sign-in)
for the current session policy.

## How to review

Start with [the simulated preparation test](../tools/cloud-probe/test_cloud_preparation.py)
and follow the response through [read_guard](../tools/cloud-probe/conflict.py),
[check_throttle](../tools/cloud-probe/changes.py) and
[account_session](../tools/cloud-cleanup/run.py). The guard checks responses
before the provider handles them. A first run can stop on a single response.

Check these fields in the private session summary.

- `session_reused` and `session_expires_at` report reuse and the fixed
  UTC deadline after successful authentication.
- `authentication_stage` identifies the sign-in step that stopped.
- `two_factor_requested` records whether the provider required verification.
  A null value means the check did not complete. It cannot establish
  whether a notification reached a device.
- `request_stage` identifies the last request using a fixed label.
  A successful HTTP status can precede a later local failure.
- `request_blocked` flags a local scope, TLS or redirect refusal.
- `apple_error_code` reports a negative numeric service code when the
  failed sign-in response contains a recognized field. It can be null
  or absent. Raw messages and verification codes are excluded.
- `http_status` distinguishes 429 (rate limit) from 503 (service unavailable).
- `error_category` identifies the failure using a fixed label. For pauses
  it prefers a recognized Apple pause code. Otherwise it
  reports the HTTP category or `RETRY_HINT`. Even HTTP 200 can carry a
  pause code or retry hint.
- `retry_after_seconds` is null when the guard found no usable delay.

Keep account records local. Share only the diagnostic fields. Use
synthetic responses for development and leave automatic retries disabled.
