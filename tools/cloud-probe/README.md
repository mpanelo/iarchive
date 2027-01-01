# Cloud research tools

For ordinary archiving use the [Windows album helper](../../docs/workflows.md#archive-an-icloud-album-on-windows).
These experiments require separate approval for each account, scope and action.

`probe.py` reads Photos using the locked icloudpd 1.36.2 provider. The separate
[Favorite experiment](#favorite-conflict-experiment) and
[removal trials](../../docs/cloud-cleanup-trial.md) can **change iCloud**.
See [Windows sign-in findings](../../docs/cloud-cleanup-trial.md#windows-sign-in).

| Scope | Access |
| --- | --- |
| `auth` | Sign-in, verification and session trust. |
| `libraries` | Authentication plus private/shared library zones. |
| `album` | One approved album's metadata. |
| `originals` | Exactly two approved originals from a completed baseline. |
| `variants` | Four originals, one motion companion and one full-image rendition from a four-asset baseline. |
| `changes` | Identity/version changes across one separately approved private zone. |

Unexpected endpoints, queries, redirects and resource selections are blocked.
This is a bounded experiment, not a complete cloud inventory.

## Prepare on macOS

From the checkout:

```sh
export UV_CACHE_DIR="$PWD/.uv-cache"
export UV_PYTHON_INSTALL_DIR="$PWD/.smoke/cloud-tools/python"
uv sync --locked --project tools/cloud-probe --python 3.12
```

The provider needs Python below 3.14. Managed Python stays in the checkout; the
venv is `tools/cloud-probe/.venv`. The lock uses the official pure-Python provider
wheel so the helper can guard its transport.

## Authenticate and discover libraries

After approval, run in your own interactive Terminal:

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-probe/probe.py libraries
```

Or double-click `run-macos.command`, which defaults to `libraries` and sets the
local environment. From a shell it forwards supplied arguments.

Type `READ ONLY LIBRARIES`. Enter account credentials locally; inputs are hidden.
Upstream requests a push code. If it does not arrive, choose a displayed masked
phone number for SMS. Never send passwords or codes in chat.

The helper uses upstream login, not its own protocol or a keyring provider. Some
account configurations remain unsupported. It does not change security settings.
See [upstream authentication](https://icloud-photos-downloader.github.io/icloud_photos_downloader/authentication.html).

## Read one test album

After agreeing on the album and metadata-only scope:

```sh
tools/cloud-probe/run-macos.command album --album 'Synthetic test album' --expected-assets 4
```

Type `READ ONLY ALBUM`. Approved fixture counts are 2, 4 or 5.
Unexpected counts stop the run before asset enumeration.

New captures bind the authenticated account ID privately in `album-private.json`
and `resource-report-private.json`; it is never printed in the summary. Zone IDs
retain their full returned structure. Missing owner identity stays unknown.

The probe rejects missing, duplicate or incomplete album matches. It makes two
metadata passes, bounded to 1,000 assets, comparing membership, full identities,
change tags and resource metadata. Membership, asset and master records stay
separate. Captions/locations are not requested; signed URLs and wrapping keys are
removed from output. Provider checksums remain opaque.
Capture and added dates (`assetDate` and `addedDate`) stay private as raw Unix
milliseconds. Missing dates remain unknown; dates never establish asset identity.

For session reuse, add `--reuse-session cloud-probe-<run-name>`. Only a successful
matching run beneath this checkout's `.smoke` is accepted. Upstream revalidates
it and may ask for credentials. Reuse updates that run's sensitive cookie cache;
new outputs get their own directory. Run one probe at a time.

## Resource report

`resource-report-private.json` keeps each resource's full owner identity/tag,
field, size, type, opaque checksum and URL availability. Assets reference masters
through returned `masterRef`; equal names/checksums do not merge resources.

| Provider field | Label |
| --- | --- |
| `resOriginalRes` | Original |
| `resOriginalAltRes` | Alternate original |
| `resOriginalVidComplRes` | Original video companion |
| `resJPEGFullRes`, `resVidFullRes` | Full image/video |
| `resSidecarRes` | Sidecar |
| Other requested JPEG/video sizes | Preview |
| Unexpected fields | Unknown |

Labels follow the [pinned provider source](https://github.com/icloud-photos-downloader/icloud_photos_downloader/blob/879c561240d993d748ddb4546f935090502b16d3/src/pyicloud_ipd/services/photos.py).
The report uses raw requested fields because the provider's version lookup omits
some. It makes no extra queries.

Missing originals, types or URLs, empty resources, ambiguous owners, shared or
unreferenced masters and unknown fields remain findings. Ambiguous resources
stay separate. Pair confidence remains `unknown`; record links do not prove
media content relationships.

Live runs use `expectation_status: NOT PROVIDED`. Offline comparisons can check
explicit expected fields; even `MATCHED OBSERVED FIELDS` proves metadata agreement
only. Unrequested or unknown variants may remain undiscovered.

## Check current iCloud metadata

This optional read-only check requires separate account-access approval. From
the checkout, use the pinned cloud environment and your exact album name:

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/preflight.py --read-only-cloud --draft /path/to/draft.json --album 'Your album name'
```

Answer `y` to **Run read-only check? [y/N]**, then enter any credentials in
Terminal. This is the only confirmation. The helper checks the draft's account,
private zone and album identity, rehashes both local copies and checks current
metadata automatically. Each metadata snapshot uses two matching album passes,
including kept items. Success prints **Check passed** and saves read-only receipts.

The album is limited to 1,000 items. Each of the two metadata snapshots permits
at most 50 queries. Requests start at least one second apart. Throttling,
incomplete results or changed identities, tags or resources stop the run without
retrying. To reuse a previously authenticated session, add
`--reuse-session cloud-probe-RUN_NAME`.

Private metadata and session files stay under `.smoke`; receipts stay beside
the drafts. No media is downloaded or removed. Matching metadata does not prove
complete cloud coverage, independent drives or protection against later edits.
The archive CLI still cannot authenticate or remove cloud items.

## Download a captured test set

This separate helper uses a completed [read-only metadata capture](#check-current-icloud-metadata).
Prepare without account access:

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-probe/download_observed.py --baseline .smoke/cloud-probe-example/metadata-1-private.json --album 'Synthetic test album'
```

After separate approval for the exact account, album and downloads, add `--live`
and answer `y` to **Download these resources? [y/N]**. The album, resource
count, total bytes and destination appear before the question. Blank input or
No cancels before account access. The capture digest stays in the saved
provenance. Credentials stay in Terminal. Add
`--reuse-session cloud-probe-RUN_NAME` to reuse a previously authenticated
private session.

Limits: five items, 21 resources, 32 MiB each and 64 MiB total. Every captured
resource is included, including separately owned previews. Changed metadata,
missing resources, redirects, throttling or uncertain replies stop the run.
Requests start at least one second apart; there are no automatic retries.

The fresh `.smoke` run keeps `copy-a`, `copy-b`, resource reports and download
provenance. Completion requires matching metadata passes before and after,
independent SHA-256 reads of both copies, a completed download manifest and
`complete.json`. Interrupted runs remain incomplete; do not resume them.
These local copies do not prove separate physical drives or complete cloud
coverage. This helper never modifies Photos or approves removal.

## Investigate a change feed

**This reads an entire private zone across all record types.** Album approval
does not cover it. Prefer a disposable account. After separate approval,
use the exact zone and owner from library discovery.

```sh
tools/cloud-probe/run-macos.command changes --zone-name 'approved-zone' --zone-owner 'returned-owner'
```

Type `READ ONLY CHANGES`. Authentication and private/shared zone discovery happen
first; record requests are restricted to the selected private zone's full identity.
Missing owners, deleted zones, ambiguous matches and the default zone are refused.
There is no album filter. Keep zone identities and outputs private.

The probe requests only record IDs, types and version tags, across all record
types. It drains an initial feed and one follow-up delta. Changes and tombstones
remain separate observations; unknown types are preserved. Other returned record
fields, including captions, locations, URLs and keys, are discarded.

| Limit | Budget |
| --- | --- |
| Initial feed and delta combined | 100 pages, 10,000 records, 8 MiB, 120 seconds checked between reads |
| Page | 100 records, 2 MiB |
| Connection / read | 10 / 30 seconds |
| Linked history | 20 runs including this one, 64 MiB of input reports |

Redirects, transport retries, expired or stalled tokens and incomplete responses
stop the run. No automatic restart, polling or chaining.

With separate approval, continue a batch stopped by its page, record or time
budget. Keep every linked run.

```sh
tools/cloud-probe/run-macos.command changes --continue-from cloud-probe-example
```

For one new delta after a **completed** capture, use this instead.

```sh
tools/cloud-probe/run-macos.command changes --since-run cloud-probe-completed
```

Both commands validate linked reports, tokens, account and full zone. They
use fresh output and the same limits. Missing, edited, unsafe or inconsistent
history blocks continuation, as do throttled or failed runs. Hashes detect
changes but cannot authenticate reports. A continuation completes the initial
feed before the delta. A new delta never repeats the initial traversal.

A controlled edit test uses fresh metadata for the disposable test album. After
the baseline is confirmed, toggle Favorite on one item and run one approved delta.
Compare exact asset IDs and version tags with a fresh album capture. An observed
tag change demonstrates visibility only; it does not prove Favorite semantics,
complete coverage or an atomic guard against later changes.

For a separately approved upload test, create one unique synthetic JPEG dated
January 2, 2001. The output's parent directory must already exist:

```sh
uv run --locked --project image-worker python fixtures/dated_upload.py --output .smoke/dated-upload
```

Capture the four-item album and a completed fresh delta **before uploading**.
Then upload the generated JPEG directly into the test album at
[iCloud Photos](https://www.icloud.com/photos). After it shows five items, capture
one new delta and the five-item album. Compare the new full asset ID, capture and
added dates with the baseline; keep the earlier selection unchanged. No media
downloads are needed. This tests observed new-upload detection, not complete
coverage or protection against later changes.

Change-feed request starts are at least one second apart. Slow responses count
toward that interval. HTTP 429/503, CloudKit throttling errors or a server retry
delay stop the run without another request. The summary reports
`retry_after_seconds` when supplied; wait at least that long before any separately
approved retry. Missing or invalid delays stay unknown. When both the HTTP header
and JSON body supply delays, the longer delay applies. See Apple's
[throttling guidance](https://developer.apple.com/documentation/technotes/tn3162-understanding-cloudkit-throttles).

Tokens and sanitized pages stay in private files. Each page is saved before the
next request. Only `summary.json` with `change_feed_completed: true` establishes
that both phases finished across the validated chain. Partial pages never
establish completion. Per-run counts and cumulative observation counts are
separate; neither is a count of unique photos.

The request shape follows Apple's [CloudKit change-feed documentation](https://developer.apple.com/library/archive/documentation/DataManagement/Conceptual/CloudKitWebServicesReference/FetchingRecordZoneChanges%28changeszone%29.html).
Completion does not prove full coverage, an atomic snapshot, completed iPhone
uploads or protection against changes after the final read. See
[recorded observations](#recorded-observations) for the live results.

## Download two originals

Requires separate download approval and a completed two-asset/two-master baseline.
Older baselines without an account binding need a fresh metadata capture.
An account mismatch stops the run before library or album queries.

Replace `cloud-probe-example` with that run's basename:

```sh
tools/cloud-probe/run-macos.command originals --album 'Synthetic test album' --baseline cloud-probe-example
```

Type `DOWNLOAD TWO ORIGINALS`. Full identities, tags and metadata must still match.
Only `resOriginalRes` is fetched. Limits: 256 MiB and 180 seconds per original,
plus a 30-second provider request timeout. Ambiguity, unsafe URLs or drift block
it. There is no automatic retry or partial-byte resume.

## Download six resources

Requires separate approval and a four-asset/four-master metadata baseline:

```sh
tools/cloud-probe/run-macos.command variants --album 'Synthetic test album' --baseline cloud-probe-example
```

Type `DOWNLOAD SIX RESOURCES`. Selection is exactly four `resOriginalRes`, one
`resOriginalVidComplRes` and one `resJPEGFullRes`. Limits: 32 MiB per resource,
64 MiB total and 180 seconds per resource, plus the provider timeout.

Owner IDs/tags, fields, types, sizes and checksums are bound separately. Missing
or ambiguous selected owners, drift, unexpected counts or normalized URL
collisions block the run. Unselected preview/sidecar/alternate metadata remains
in the report; it is not permission to download those resources.

## Download checks

Both download scopes use single-use approved URLs held only in memory. They
stream through the pinned provider, check declared byte counts and full ranges,
and reject error-document content types. Fresh files use exclusive creation,
generated names and link/reparse checks. Bytes are never converted.

Each file is copied into a second directory and both copies are independently
SHA-256 hashed. Partial files and progress are retained after failure. A final
metadata pass checks drift. Success requires `resource_download_completed` in
`summary.json`; the older originals scope also records `original_download_completed`.

Equal local hashes do not prove a remote SHA-256 match or the provider checksum
algorithm. Both copies are on one filesystem. Playback, decoding, Live Photo
pairing and edit matching need separate content checks. None of this proves
complete archival coverage or independent backups.

## Favorite conflict experiment

`conflict.py` is a separate research helper. **Prepare and review it offline
first; live use requires separate approval.** It can attempt one Favorite update
on the synthetic JPEG identified by saved upload evidence. It never removes
media. The ordinary `probe.py` and `run-macos.command` retain their existing scope.

After approval, replace the evidence path, five-item baseline run and album name:

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-probe/conflict.py --evidence .smoke/dated-upload/evidence-private.json --baseline cloud-probe-example --album 'Synthetic test album'
```

For a separately approved **read-only diagnostic**, add `--metadata-only` and
type `READ ONLY FAVORITE`. It captures the five-item baseline and one targeted
lookup, then stops without a toggle or update. Diagnostics contain only field
presence, value types and the master-reference match. `metadata_diagnostics_completed`
means diagnostics were collected; missing values remain unknown.

For the separately approved write trial:

1. Type `FAVORITE CONFLICT TEST` and authenticate locally.
2. Start with the synthetic photo favorited. After the helper captures it, turn
   Favorite off and back on for that photo only. Leave its heart on and type
   `CYCLED`.
3. The helper checks five-item membership, relationships, resource metadata and
   the changed asset tag. Type `TRY ONE STALE FAVORITE` to attempt one update with
   the old tag, attempting to clear Favorite. Both captured Favorite values must
   explicitly be `1`, and the version tags must differ.
4. Leave Photos alone while it checks the result. Restore Favorite manually
   afterward if desired; there is no automatic restoration.

The protection test requires an exact per-record `CONFLICT` plus unchanged
Favorite, version tag and other captured metadata afterward. Acceptance,
unrelated errors, lost replies or failed post-checks are inconclusive. If accepted,
Favorite may turn off on this one photo. A missing post-check field remains
unknown. A timeout never causes a write retry.

The helper binds account, full private zone, album, asset and master IDs to the
saved evidence and baseline hashes. These detect changed inputs, not forged
reports or remote byte identity. Fresh metadata must agree before the trial.
Missing Favorite values remain unknown. Unexpected schema or scope stops it.

Request starts are at least one second apart. Targeted exchanges allow three
lookups and one update, with a 256 KiB response cap, 45-second stream budget and
10/30-second connection/read timeouts. Album metadata uses the existing bounded
two-pass reader with an additional 256 KiB response cap. Server-requested pauses
stop further requests, including the post-check. No redirects or write retries.

Private outputs use fresh `.smoke/cloud-probe-*` directories: the bound evidence,
three album/lookup observations, exclusive file-flushed write intent, a sanitized
outcome and `summary.json`. Interrupted attempts are not resumable. Never reuse
their intent to send again. A new trial requires a fresh capture and confirmation.
Only `stale_update_rejected: true` records the observed conflict result; it does
not prove deletion behavior, master/resource protection or whole-library safety.

## Recorded observations

Controlled album edits used disposable media; change-feed reads covered the
approved private zone. These observations leave complete coverage and safe
automated removal unproved.

- **Initial feed:** Two linked batches completed 113 initial pages with 10,912
  metadata records and one empty delta page. An earlier run stopped at its
  10-page cap.
- **Favorite delta:** One changed asset ID/tag matched the fresh four-item album
  capture. One delta page also returned three unrelated metadata records.
  Membership, masters and other requested fields stayed unchanged; Favorite
  itself was not requested.
- **Old-dated upload:** A new fifth member, captured January 2, 2001 and added
  between checkpoints, matched the seven-record delta by full ID/tag. Its ID was
  absent from earlier history. The original four assets, masters, membership and
  saved baseline stayed unchanged. No media was downloaded.
- **Favorite diagnostics:** The first preflight stopped before any toggle/update
  on unknown Favorite/master metadata. One lookup found a matching master but
  absent `isFavorite`; a second diagnostic after manual favoriting returned an
  explicit integer and new tag. Other captured metadata/membership stayed
  unchanged. Both diagnostics sent zero updates.
- **Stale Favorite updates:** Two trials each used three lookups and one update.
  Favorite was explicitly `1` around an off/on cycle with differing tags; an
  update carrying the older tag and `isFavorite: 0` was accepted. Post-checks
  confirmed Favorite `0`, a new target tag and unchanged other album/resource
  metadata. The first trial omitted wrapper flags; the October 17, 2026 repeat
  set both `remapEnums` and `getCurrentSyncToken` to `True`. Neither trial
  downloaded or removed media.

Offline integration compares the conflict helper's common query/body with the
pinned provider request. Flags are recorded as `photo_query_flags`. These findings
do not establish deletion behavior or general concurrency guarantees.

The separate [one-photo trial](../../docs/cloud-cleanup-trial.md#recorded-result)
records the soft-delete and manual-restoration result, including remaining gaps.

### Stale-tag soft-delete check

For the separately approved deletion-race check, add `--stale-tag-delete --live`
to the [JPEG trial command](../../docs/cloud-cleanup-trial.md#prepare-offline). Start with Favorite on. After the helper
captures the asset tag, turn Favorite off and back on for that photo only, then
answer `y` after it syncs. Each confirmation uses `[y/N]`; Enter cancels.
The helper verifies the new tag and asks before sending at most
one soft-delete request with the earlier tag. It never purges or retries.

A `CONFLICT` counts only when a fresh lookup and album capture confirm the item
stayed active. If the update is accepted, the item moves to Recently Deleted;
restore it manually and let the helper recheck its metadata and preserved local bytes.
Unknown results require manual inspection. This single-item experiment does not
prove general deletion safety.

This mode allows at most five paired asset/master lookups and one original GET.

## Concurrency decision

The bounded offline review on October 17, 2026 found no additional enforceable
version condition in the pinned provider. Automated archive cleanup remains
unavailable; these findings do not authorize deletion.

Source inspection of icloudpd 1.32.3 found that `PhotoAsset.id` identifies a master,
while removal targets a separate asset record. The removal helper does not inspect
per-record replies; HTTP success alone is insufficient. Rank-based enumeration
can miss concurrent changes, and the provider's version map omits some resources.

| Mechanism | Finding |
| --- | --- |
| `update` with `recordChangeTag` | Both Favorite trials and one soft-delete accepted an older tag. See the [stale-tag result](../../docs/cloud-cleanup-trial.md#stale-tag-jpeg). This tag cannot serve as our deletion concurrency guard. |
| `atomic: true` | Groups submitted operations; it does not condition a write on omitted master/resource records or the whole inventory. |
| Change-feed `syncToken` | A read checkpoint. The documented modification request has no whole-zone token condition. `getCurrentSyncToken: true` did not prevent the observed stale Favorite update. |
| `replace` or `delete` | Different mutations, not extra guards for the Photos `isDeleted` update. Replacing can clear omitted fields; deleting a CloudKit record does not establish Photos removal or recovery behavior. |

Sources: Apple's [modification contract](https://developer.apple.com/library/archive/documentation/DataManagement/Conceptual/CloudKitWebServicesReference/ModifyRecords.html),
[record tags](https://developer.apple.com/library/archive/documentation/DataManagement/Conceptual/CloudKitWebServicesReference/Types.html#//apple_ref/doc/uid/TP40015240-CH3-SW1)
and [change checkpoints](https://developer.apple.com/library/archive/documentation/DataManagement/Conceptual/CloudKitWebServicesReference/FetchingRecordZoneChanges%28changeszone%29.html),
plus the pinned [removal helper](https://github.com/icloud-photos-downloader/icloud_photos_downloader/blob/879c561240d993d748ddb4546f935090502b16d3/src/icloudpd/base.py#L808)
and [Photos wrapper](https://github.com/icloud-photos-downloader/icloud_photos_downloader/blob/879c561240d993d748ddb4546f935090502b16d3/src/pyicloud_ipd/services/photos.py).
Apple documents conflict rejection for tagged updates in general CloudKit, not
the private Photos endpoint. Whether resource/master changes invalidate the asset
tag remains unverified, as do provider checksum meaning, full coverage and account
compatibility.

An extra preflight read or an upstream allowlist can narrow selection but cannot
close the interval between the final read and the write. Reopening automation
research requires a concrete server-enforced condition and separately approved
evidence for Photos behavior, resource changes and recovery. Manual selection in
Photos remains a user action; local reports cannot certify it as safe removal.

## Keep outputs private

Every run creates `.smoke/cloud-probe-<id>`:

| Output | Contents |
| --- | --- |
| `summary.json` | Status, counts and findings; the only printed output. |
| `cookies/` | Sensitive upstream sessions. Never commit or share. |
| `zones-private.json` | Returned zone identities from discovery. |
| `album-private.json`, `resource-report-private.json`, `album-pass-*-page-*.json` | Identities, resource findings and partial metadata passes. |
| `copy-a/`, `copy-b/` | Private downloaded test media, for download scopes only. |
| `download-*-private.json`, progress files, `post-download-private.json` | Approved bindings, download/copy checks and final metadata. |
| `changes-*-private.json`, `changes-private.json` | Account/zone binding, sanitized events, tokens and phase counts. |

Do not upload or commit private reports, media or cookies. macOS run directories
use mode `0700` and a restrictive umask. Raw responses, signed URLs, wrapping
keys, exceptions and debug logs are suppressed. Failures retain explicit findings
and exit nonzero.

macOS results do not establish Windows behavior. Private archives are never
development fixtures. Offline integration invokes the real pinned removal helper
with synthetic records and proves every ordinary probe scope blocks it before
transport. See [concurrency limits](#concurrency-decision) before interpreting results.

## Offline checks

These fake-response tests forbid sockets and need no account:

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python -m unittest discover -s tools/cloud-probe -v
```

CI and Windows tests run this separately from image-worker tests. Missing provider
dependencies fail instead of skipping integration coverage.
