# Windows preparation sign-in investigation

## What happened

Two Windows runs of `cloud-cleanup.ps1 -Prepare` stopped during sign-in
on December 13, 2026. Neither reached download confirmation. Preparation
cannot modify Photos.

The first run used provider 1.32.3. Its summary recorded
`authentication_attempted=true`, `authenticated=false`, `rate_limited=true`,
`retry_after_seconds=null` and `modification_requests=0`. The second run
reported the same pause condition during sign-in with no usable delay.
The PowerShell exit code of 1 came from the Python launcher.

Neither run recorded the HTTP status or the specific sign-in request.
The evidence cannot establish whether Apple limited requests, returned a
service error or supplied a retry hint. It also cannot establish whether
the credentials were accepted. There is no known retry interval.

## Reproduced script bug

A synthetic HTTP 200 response with `{"success":true,"retryAfter":null}` was
incorrectly classified as a pause. The guard now ignores null retry hints.
HTTP 429/503, recognized pause codes, `Retry-After` headers and non-null
retry hints still stop the run without retrying. The original responses
were not recorded, so this does not prove what caused the Windows failures.

## How to review

Start with [the simulated preparation test](../tools/cloud-probe/test_cloud_preparation.py)
and follow the response through [read_guard](../tools/cloud-probe/conflict.py),
[check_throttle](../tools/cloud-probe/changes.py) and
[account_session](../tools/cloud-cleanup/run.py). The guard checks responses
before the provider handles them. A first run can stop on a single response.

For a future separately approved preparation run, compare the console
message with these fields in the private session summary.

- `request_stage` identifies the request using a fixed label.
- `http_status` distinguishes 429 (rate limit) from 503 (service unavailable).
- `error_category` prefers a recognized Apple pause code. Otherwise it
  reports the HTTP category or `RETRY_HINT`. Even HTTP 200 can carry a
  pause code or retry hint.
- `retry_after_seconds` is null when the guard found no usable delay.

Keep account records local. Share only the diagnostic fields. Use synthetic
responses for development and leave automatic retries disabled. See the
[cleanup workflow](cloud-cleanup.md) for the limits of preparation.
