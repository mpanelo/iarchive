# Architecture

## Component boundaries

Rust owns SQLite archive state, file hashing, drive identity, replication,
deep verification and local recovery. Python integrates the pinned cloud
provider, applies per-workflow transport restrictions and coordinates Rust
commands. Its download receipts cannot replace fresh native verification.
PowerShell handles Windows setup, drive selection and process launch. Keep
account credentials inside the Python process that uses them.

The Windows archive and cleanup launchers use [shared helpers](../tools/cloud-common/README.md)
to validate [per-account sessions](workflows.md#apple-sign-in). Each workflow
enforces its own permissions. Research probes keep separate session paths.

## Archive-only launcher

`scripts/windows/archive.ps1` runs `tools/cloud-archive` separately from the Rust
CLI and cleanup transport. It uses the locked icloudpd provider for one named
album. Fixed arguments request originals, available adjusted/alternative images,
original Live Photo motion and videos. There is no whole-library mode yet.

The wrapper rejects Photos modification endpoints, redirects and throttling,
spaces request starts by one second, and isolates sign-in in the download
worker. It binds destination paths to full observed IDs to detect filename
collisions. Warnings, failed assets, partial streams and extra staging files
prevent a download receipt. No source metadata editing or local pruning is enabled.

Only a completed, hashed download can publish into a fresh cycle's `media`
directory. Failed downloads remain outside media and require a new cycle.
Completed downloads can resume local publication/copying without authentication.
Native replication and a new deep verification remain authoritative for local
bytes and OS topology. Plans, download evidence and native recovery bundles are
retained outside media on both drives. Cloud/resource completeness and completed
phone uploads remain unverified; these records never authorize cleanup.

## Components

| Component | Responsibility |
| --- | --- |
| `iarchive` | CLI, configuration, orchestration and embedded gallery. |
| `iarchive-core` | Domain types, path rules and analysis interfaces. |
| `iarchive-store` | SQLite state, migrations, candidates and review notes. |
| `iarchive-fs` | Inventory, hashes, copying and drive checks. |
| `image-worker` | Local image decoding and measurements, managed by uv. |

Rust uses edition 2024 with a declared minimum of 1.89. That minimum is not yet
independently tested. Dependencies include bundled rusqlite, clap, serde/TOML,
SHA-256, walkdir and fs2. Cloud operations are unavailable in the archive CLI; its inventory
provider returns an error and exposes no deletion method.

## State

SQLite uses WAL, foreign keys and one writer. A state-directory lock serializes
CLI operations. Newer database schemas are rejected.

JSONL remains version 1. Files use a cycle ID and normalized relative path;
absolute roots are mount hints, not permanent identities.

Import records `IMPORTED`, not completed cloud download. Scans commit per-file
progress, invalidate prior completion and mark missing files only after complete
traversal. Changed hashes invalidate analysis and related candidates.

## Paths and hashes

Links/reparse points, traversal and unsafe output paths are refused. Non-Unicode
or non-normalized names stop traversal. Reserved/long Windows names are warnings;
case/NFC collisions block completion. NFC plus Unicode lowercase is an
approximation of filesystem name equivalence.

Hashing streams bytes with a 1 MiB reader and 64 KiB blocks, checking size/mtime
before and after. Scan caches use path, size and mtime; `index --deep` bypasses
that cache. Replica checks always independently hash both roots.

Exact duplicates mean equal bytes, not equal cloud assets. Inventory classification
uses extensions. Metadata-proven local relationships are recorded separately;
filenames never prove variant links or cloud identity. Cross-cycle facts are
saved observations.

## Copying and bundles

Preflight freezes the full raw inventory, binds root/volume identities, checks
capacity and hashes existing targets. Conflicts, extras, partials, collisions and
traversal errors block it. Visual candidates never filter the raw archive.

New copies use retained `.partial` files outside media, sync bytes/mtime and
publish through `tempfile::persist_noclobber`. Final inventories rehash both roots.
Resume restarts unfinished files from zero; it never trusts old partial bytes.

Success publishes matching manifest/database/summary bundles in app state and
both artifact directories. [SQLite backup](https://docs.rs/rusqlite/0.41.1/rusqlite/backup/index.html)
includes WAL contents. Publication is not a cross-volume transaction; failed runs
invalidate completion and retain historical artifacts. See [recovery](replication.md#results-and-recovery).

Windows combines volume GUIDs, root identities,
[disk extents](https://learn.microsoft.com/windows/win32/api/winioctl/ni-winioctl-ioctl_volume_get_volume_disk_extents)
and [storage queries](https://learn.microsoft.com/windows/win32/api/winioctl/ni-winioctl-ioctl_storage_query_property).
Unix binds device/inode identities but does not resolve physical disks.

## Image worker

Python 3.12–3.14 uses Pillow, pillow-heif, ImageHash and NumPy from uv.lock.
Rust launches the venv's Python directly so timeouts stop the actual decoder.
Each invocation handles one file; JSONL supports batches up to 64. Per-file
startup isolates crashes but costs throughput.

Protocol 1 carries request/file IDs, input, authorized roots and requested
algorithms. The worker limits decoding to 64 million pixels. Rust validates
versions, IDs, metrics and thumbnail containment. A failed file produces a
finding while other files continue.

EXIF orientation and color conversion affect previews only. Features include
64-bit pHash, brightness percentiles, near-black share, edge energy and sharpness.
Dark score ≥0.65 proposes review. Similarity uses distance ≤6, a 10% aspect-ratio
limit, at most 64 neighbors and one pair per image. Dark/uniform images are
excluded. These heuristics are not exhaustive; crops can be missed.

Audit hashes images before and after analysis. Cache keys include source hash
and algorithm version. Missing previews trigger analysis; a full cache reports
an error. Default capacity is 1 GiB, with a 1 MiB reserve per new preview.
Videos, RAW, unknown files and decode failures prevent a complete visual audit;
multi-frame images are rejected.

## Gallery

Axum 0.8 and a Tokio current-thread runtime serve embedded HTML/CSS/JavaScript
on IPv4 loopback. A random 256-bit token in the URL fragment authorizes API and
thumbnail requests. Host/Origin checks, no CORS, no-store responses, CSP and a
16 KiB body limit protect the interface. See Axum's
[serve API](https://docs.rs/axum/0.8.9/axum/fn.serve.html) and
[body limit](https://docs.rs/axum/0.8.9/axum/extract/struct.DefaultBodyLimit.html).

Review holds the state lock. It loads saved groups/findings and shows 12 groups
per page. Allowlisted thumbnail IDs can include explicit cross-cycle members.
Preview reads check containment and links, use no-follow leaf opens, cap bytes
at 8 MiB and check JPEG markers. Originals are never served.

Keep, flag, defer and reset append notes. Fingerprints bind the cycle, scans,
group ID/type/version/explanation and recorded member metadata/features.
Regenerated groups cannot inherit old notes through reused IDs. Reset clears
the current note while retaining history. Notes do not change replica completion;
future whole-database backups include them.

## Separate cloud cleanup transport

`tools/cloud-cleanup/cloud_removal.py` binds one soft-delete request to the exact
asset IDs, tags, account and private zone of a saved review. It does not itself
authenticate or approve removal. The separate guided launcher supplies those
steps. Development uses
mocked HTTP; the command-line rehearsal still uses its in-memory provider.

The caller must supply fresh backup/preflight checks, confirmation and durable
intent before a write. The adapter permits at most 100 selected assets and one
write attempt. Shared pacing starts requests at least one second apart. Reads
and writes use verified TLS, no redirects or automatic retries, 10/30-second
connection/read timeouts, and 256 KiB/45-second response limits. Throttling stops
later requests; an expired session requires separate recovery authentication.

Per-record replies distinguish accepted, rejected and unknown. Acceptance alone
does not establish observed deletion or safe recovery. A recovery-only instance
cannot write; it allows two lookups of the same target/master IDs. Returned
metadata excludes signed URLs, wrapping keys and captions. Missing records or
ambiguous flags stay unresolved. Target lookups do not prove album membership,
complete resource coverage or protection against concurrent edits. See the
[recorded stale-tag result](cloud-cleanup-trial.md#stale-tag-jpeg).

`cloud_workflow.py` connects that transport to `supervised.Cleanup`. The connected
path requires the same saved draft, fresh OS-verified physical backups, matching
album metadata, and a final default-No confirmation. Simulated topology is
refused before cloud reads. Exclusive draft markers and mirrored intent precede
the single write attempt; confirmation is checked again after intent publication.
Replies and post-checks are retained separately from final per-item outcomes.
Selected resources and the remaining album must match; unknown replies are never
promoted to success by a later observation.

Recovery uses a recovery-only transport and the frozen draft embedded in the
attempted plan. It publishes fresh target facts in three immutable recovery
bundles. It does not rewrite the original outcomes, clear start markers, restore,
or retry. `scripts/windows/cloud-cleanup.ps1` launches `tools/cloud-cleanup/run.py`
in the pinned cloud environment, with process-only settings. Local evidence and
strict drive proof precede authentication. Cleanup and recovery have separate
sign-in prompts; only cleanup offers a final removal confirmation. The launcher
records safe session summaries and never calls system prerequisite installers.
Connected development checks use synthetic files, modeled OS topology and mocked
HTTP. Actual cloud access requires separate approval; the read-only preflight
authentication context is not used for writes.

### Removal post-checks

Before removal, both asset and master change tags must match the review.
After an accepted reply, both tags may change if the lookup confirms deletion,
the same asset and master, and unchanged recorded resources. The remaining
album must still match the expected items and metadata. Rejected items must
remain undeleted with unchanged tags. An unknown reply stays unresolved
even if a later lookup shows deletion.

Failed checks retain validated target and album observations as incomplete.
Reports distinguish lookup failures, changed resources, missing deletion flags,
rejected target changes, album read or comparison failures and publication
failures. Older reports may only identify the stage. Recovery checks targets
only and cannot reconstruct the original album check.

### Sign-in diagnostics

Share only these fields from the private session summary. Keep the file local.

| Fields | Meaning |
| --- | --- |
| `session_reused`, `session_expires_at` | Reuse and fixed UTC expiry. |
| `authentication_stage`, `request_stage` | Sign-in step and last request. |
| `two_factor_requested` | Null means unknown. A request does not prove code delivery. |
| `request_blocked` | Local scope, TLS or redirect refusal. |
| `apple_error_code` | Recognized negative service code, if present. |
| `http_status`, `error_category` | 429 means rate limited, 503 unavailable. HTTP 200 can still carry a pause code or retry hint. |
| `retry_after_seconds` | Null means no usable delay. |

## Limits

- Doctor checks availability and tool readiness, not physical independence or
  cloud completeness. uvx-only icloudpd installations remain unverified.
- File-size memory is bounded; lists still grow with file count. Large-library
  throughput and gallery performance need benchmarks.
- Directories are not OS snapshots. Pause other writers. Path checks do not
  isolate the app from hostile local processes racing directory changes.
- Real USB disconnect/reconnect and minimum-compiler compatibility remain untested.

See [safety](safety.md) and [recorded checks](development.md#recorded-manual-checks).
