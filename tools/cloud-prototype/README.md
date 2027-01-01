# Offline cloud safety prototype

Tests selection and recovery rules against an in-memory cloud model. There is no
network, account login or real cloud operation. The demo creates synthetic files
in a fresh temporary directory and retains them for inspection.

## Run

Python 3.12 or newer; no extra Python packages. Tests also use the built archive CLI:

```sh
cargo build --locked -p iarchive
uv run --locked --project image-worker python -m unittest discover -s tools/cloud-prototype -v
uv run --locked --project image-worker python tools/cloud-prototype/demo.py
```

The default demo creates a sealed plan. Add `--simulate` to exercise the mock
operation. Type its printed phrase with the exact count and full plan digest.
Only mock memory changes; fixture bytes remain unchanged. Refused confirmation
or blocked operations exit nonzero.

## What is tested

- Full account, zone, asset, master, owner, resource and version bindings.
- Separate original, edited, sidecar, motion, RAW/JPEG and alternate variants,
  including duplicate filenames.
- Independent SHA-256 reads of both replicas during planning and execution/resume.
- Refusal of unknown relationships, missing resources, unreadable files,
  incomplete inventories and unmapped extras, including outside a selected subset.
- Immutable target/resource plans, digests and exact confirmation. A seal detects
  edits; it is not a digital signature.
- Complete inventory preflight and an atomic generation/resource check in the mock.
  Concurrent changes and newly uploaded old photos stop execution.
- Durable intent before each mock request. Partial failures stop later targets.
  Lost replies remain uncertain until exact active/Recently Deleted inventories
  reconcile them; uncertain requests are never blindly retried.
- Retention in mock Recently Deleted. There is no expunge operation.

Tests forbid sockets and cover path, credential, scope, interruption and response
failures. Simulated Windows attributes do not prove native junction behavior.

## Outputs

```text
<fresh temporary directory>/
  state/plan.json
  state/audit.jsonl       # after a simulation attempt
  replica-a/media/       # synthetic bytes
  replica-a/review/      # plan, audit and limits
  replica-b/media/
  replica-b/review/
```

Both review bundles contain matching plans/audits outside media.

## Reconcile saved reports

Compare a sanitized resource report, completed download provenance and an
iarchive **replica** JSONL manifest. An inventory export is insufficient.

```sh
python3 tools/cloud-prototype/reconcile.py --resource-report resource-report-private.json --download-manifest download-manifest-private.json --replica-manifest manifest.jsonl
```

This reads only the three reports and prints private JSON to stdout. It never
opens media, authenticates, makes requests or creates a cloud operation plan.
Inputs are limited to 16 MiB each and 20,000 records. Keep output private: it
contains full identities and relative paths.

Paths bind through download provenance. Defaults strip `copy-a/` and `copy-b/`
before comparison with archive-relative paths. Use `--primary-prefix` and
`--secondary-prefix` for a different recorded layout. Names, dates and equal
hashes never supply missing identities or path mappings.

The report checks account/library scope, asset/master/owner tags, every observed
resource, recorded sizes and response/copy/replica SHA-256 values. Unknown or
missing variants, ambiguous owners or paths, and unmapped files remain findings.
Opaque provider checksums are compared as metadata only.

New probe captures record the account binding privately. Older reports produce
`observation_account_unbound` and need a fresh capture. Zone IDs are compared as
complete objects, including returned owner fields. Missing owner identity produces
`observation_zone_owner_unbound`; no owner is inferred from the account.

Exit 0 means recorded observations match, 2 means findings, and 1 means invalid
input. Even a match leaves fresh local checks, physical independence, cloud
coverage, content relationships and removal approval unverified. Input digests
identify the compared bytes; they do not authenticate the reports.

### Verify current copies

Use matching evidence, the existing cycle's state directory and its artifact
directories. For example, on Windows:

```sh
python tools/cloud-prototype/reconcile.py --resource-report resource-report-private.json --download-manifest download-manifest-private.json --replica-manifest manifest.jsonl --verify-local --iarchive ./target/release/iarchive.exe --state-dir ./state --primary-artifacts D:/PhotoArchive/artifacts --secondary-artifacts E:/PhotoArchive/artifacts
```

On macOS, use `python3` and the executable without `.exe`. Supply your actual
state and artifact paths. For a same-disk test, add `--allow-unverified-devices`;
this acknowledges byte-only verification and never proves separate drives.

This runs `iarchive verify --deep`, updates local state and publishes new bundles
outside media on both drives. It never copies, repairs or removes media. Only
the new manifest is reconciled; failed checks never reuse an old success.
Changed inputs or drive identities stop the check. Run one writer at a time.

`fresh_local_bytes` verifies matched resources at that check.
`physical_drive_independence` requires fresh OS topology, available on Windows.
Cloud evidence remains recorded only; coverage and removal approval stay
unverified. Files can change after verification. Exit 1 also covers failed or
interrupted local verification. Keep the JSON output private.

## Review matched archive items

These separate research commands use the locked probe environment for JPEG
support. For the guided trial use the [Windows launcher](../../docs/cloud-cleanup.md).
Save [fresh reconciliation](#verify-current-copies) output as
`reconciliation-private.json` and reuse the same report and manifest.

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/prepare_review.py --reconciliation reconciliation-private.json --resource-report resource-report-private.json --download-manifest download-manifest-private.json
```

Follow [Choose and save](../../docs/cloud-cleanup.md#choose-and-save).
The server verifies preview hashes and serves resized JPEGs without source
metadata. Saved HTML contains no photos. Drafts under `reviews` in all three
bundles have SHA-256 digests, not signatures. Reopen any valid copy with the
printed command.

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/prepare_review.py --resume /path/to/draft.json
```

### Rehearse read-only checks

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/preflight.py --simulate --draft /path/to/draft.json
```

Answer `y` to rehash both copies and check the draft's in-memory model twice.
Enter cancels. This cannot prove cloud coverage or drive independence.

Plans, check records and receipts are saved under `preflight` beside all three
draft copies. The full plan digest stays in these files. A valid receipt requires
matching `receipt.json` and `complete.json` in every location. Changed evidence,
expired checks, partial saves or failed reads stop the check. Start a new check
after a failure. These receipts never authorize removal.

A separate [live metadata check](../cloud-probe/README.md#check-current-icloud-metadata)
requires explicit account approval.

## Rehearse a saved selection

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/supervised.py --simulate --draft /path/to/draft.json
```

Check the counts and answer `y` within two minutes. Enter cancels. Preflight
rehashes both copies. Changed evidence or selection blocks the attempt.
One mock request covers up to 100 selected items. This is a simulation limit.
Lost replies, unexpected records and failed post-checks stay unknown.

Drive independence defaults to **SIMULATED; NOT VERIFIED**. To require fresh
Windows topology and deep verification, add `--iarchive` with your executable.
The provider stays offline.

```powershell
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/supervised.py --simulate --draft 'D:\iarchive-artifacts\draft.json' --iarchive '.\target\release\iarchive.exe'
```

Intent must reach all three journals under `cleanup` before the request.
Inspect the printed directory without resuming.

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/supervised.py --inspect /path/to/cleanup/run
```

Starting the request marks every draft copy so rerunning the same draft is
refused, including after a restart. Incomplete records remain unresolved.
Inspection never retries, restores or approves a live operation.

## Synthetic gallery demo

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/cleanup.py --simulate
```

This older offline demo creates synthetic media on one filesystem. Open the
printed link, uncheck items to keep and choose **Save selection** or
**Continue to confirmation**. Use **Copy confirmation** and paste into Terminal.
Blank input cancels. Omit `--simulate` for a saved read-only preview.

Edits invalidate confirmation immediately. Saving rehashes the copies and
retains immutable revisions. Inspect the plan and numbered journal in `state`,
`replica-a/cleanup` and `replica-b/cleanup`. Partial journals and started plans
cannot be rerun. Unlike the atomic prototype, this demo models an accepted
race. A failed post-check stops later targets but cannot undo the request.

## What remains unproved

**Passing this mock does not establish safe iCloud removal.** Its inventories,
stable generations, authoritative relationships and atomic conditional operation
have not been established for the live provider. Synthetic checksums must never
be substituted for opaque provider checksums.

The mock race test changes an asset, master, resource or inventory generation
after preflight. It also inserts a newly uploaded old-dated asset. Rejection
retains all media, stops later targets and records an uncertain attempt. This
tests the mock's intended guarantees, not Photos server behavior.

See the probe's [recorded observations](../cloud-probe/README.md#recorded-observations)
and [concurrency decision](../cloud-probe/README.md#concurrency-decision) for live
findings, upstream request behavior and sources. The mock's atomic checks are
stronger than anything established for Photos. No automated removal is enabled.

The prototype uses trusted temporary directories. Path checks are not OS isolation
against hostile concurrent replacements. Production durability, device identity,
approval integrity and audit design need further work. Run one writer per state.
