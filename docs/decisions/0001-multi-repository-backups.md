# ADR 0001 — Incremental backups across independent repositories

**Proposed for review.** The [current workflow](../workflows.md) and
[replication safeguards](../replication.md) remain in force.

## Proposed boundary

Optimize iarchive for backup and recovery. Album folders duplicate shared
photos, and full copies per run duplicate unchanged files. iarchive owns
photo identities, portable logical snapshots, whole-file verification,
replication policy and recovery requirements. Browsing belongs in a separate
read-only client.

**The physical repository format and engine remain open.** A storage engine
may choose its own chunking, packing, compression, encryption and snapshot
layout. Record the choice in a separate decision after a synthetic evaluation.

## Repository and recovery

- Use a versioned logical manifest on local drives and NAS storage. Record
  repository and replica IDs separately from mount paths and hardware evidence.
- Record the SHA-256 and size of every original resource. Reuse complete
  files only for exact byte matches. Keep distinct asset and resource records,
  including edits, motion companions, names, album memberships and uncertain links.
- Give each immutable snapshot a unique ID and UTC time. Its complete manifest
  maps the declared source scope and resource versions to recoverable content.
  Record omissions explicitly. Keep manifests and staging outside media.
- Every complete replica must restore a snapshot and rebuild the local SQLite
  catalog without another drive, the original computer or cloud access.
  Validate paths and hashes on restore. Never overwrite existing files.
- Retain history indefinitely. Source deletion never removes archived objects.
  No automatic garbage collection. Import existing cycles separately and leave
  them intact. Protect manifests as private data and keep credentials out.

## Incremental operation

Reuse a resource only when source identity, version evidence and verified
bytes support it. Otherwise download again or report a gap. Copy missing
content to each destination, verify destination bytes independently and
stop on conflicts. Resume interrupted transfers from checked evidence.
Publish completion only after the manifest, recovery mappings and all
referenced content are durable on that destination. Retain every physical
snapshot needed for recovery. Partial work never counts as complete.

Track completion per snapshot and destination. An offline destination stays
pending while others can finish. Report required and desired copy counts,
current verification, failure-domain independence and cloud coverage
separately. Incremental checks cannot replace an uncached deep verification.
Sharing objects saves space but makes corruption affect multiple snapshots.

## NAS and independence

Treat an SMB share on a ZFS NAS as another repository. Keep SQLite local,
batch remote operations and verify repository identity after reconnection.
Stop publication if exclusive writing, safe paths, durable writes or
no-overwrite semantics cannot be established. ZFS snapshots and scrubs
can supplement application checks.

Count aliases of one share once. Treat shares on one NAS as one failure
domain by default. Configured labels and distinct paths cannot prove
hardware independence. Report unknown topology as **NOT VERIFIED**.
NAS copies do not qualify for the existing two-physical-drive cleanup gate.

## Storage evaluation

Compare the [Restic CLI](https://github.com/restic/restic) and a Rust
integration using [rustic_core](https://github.com/rustic-rs/rustic_core).
Evaluate the cost of subprocess and version management against library
coupling and API stability. Test repository interoperability in both
directions with pinned versions. Compare both with a simple whole-file
store as a design baseline. No engine or custom format is approved.

Use the same synthetic library and record pass, fail or untested for each case.

1. Back up a baseline, then change 1% of resources. Include duplicate assets,
   edits, motion companions and album-only changes. Restore both complete
   logical snapshots. Measure staging space, bytes read and transferred,
   storage growth, time and peak memory. Identify any full-mirror requirement.
2. Replicate to a second repository and an SMB test share. Interrupt transfers,
   reconnect and check that each replica can resolve its own references even
   when engine snapshot IDs differ. Test missing and corrupt shared content.
3. On a clean machine with one replica, documented tools and recovery keys,
   recover the manifest and media without iarchive, the original catalog or cloud access.
   Compare full and selective restores with independently recorded SHA-256
   values. Rebuild the catalog and check all logical relationships.

Reject designs that lose history, depend on another replica for recovery
or cannot prove restored bytes. Prefer an existing engine if it meets these
requirements with less long-term maintenance. Document any remaining gaps.

## Independent review

Before implementation, document blockers and the evidence needed to resolve them.

1. Can a clean machine restore a chosen snapshot from one replica after
   catalog loss, including duplicate assets and all recorded variants?
2. Can a disconnect, competing writer, share remap or lost acknowledgement
   publish false success, overwrite data or count one copy twice?
3. Which source changes require fresh downloads, and how will verification
   expose corruption of an object shared by several snapshots?
4. Which format, privacy and migration decisions must be settled before
   storing real media, including encryption and recovery of keys?
