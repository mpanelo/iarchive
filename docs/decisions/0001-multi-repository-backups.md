# ADR 0001 — Incremental backups across independent repositories

**Proposed for review.** The [current workflow](../workflows.md) and
[replication safeguards](../replication.md) remain in force.

## Decision

Optimize iarchive for backup and recovery. Album folders duplicate shared
photos, and full copies per run duplicate unchanged files. Instead, store
immutable objects once per repository and describe each backup in a portable
snapshot. Browsing belongs in a separate read-only client.

## Repository and recovery

- Use one versioned format on local drives and mounted SMB shares. Record
  repository and replica IDs separately from mount paths and hardware evidence.
- Key objects by the full SHA-256 of the original bytes. Deduplicate exact
  files only. Keep distinct asset and resource records, including edits,
  motion companions, original names, album memberships and uncertain links.
- Give each immutable snapshot a unique ID and UTC time. Its complete manifest
  maps the declared source scope and resource versions to object hashes and
  sizes. Record omissions explicitly. Keep manifests and staging outside media.
- Every complete replica must restore a snapshot and rebuild the local SQLite
  catalog without another drive, the original computer or cloud access.
  Validate paths and hashes on restore. Never overwrite existing files.
- Retain history indefinitely. Source deletion never removes archived objects.
  No automatic garbage collection. Import existing cycles separately and leave
  them intact. Protect manifests as private data and keep credentials out.

## Incremental operation

Reuse a resource only when source identity, version evidence and verified
bytes support it. Otherwise download again or report a gap. Copy missing
objects to each destination, verify destination bytes independently and
stop on conflicts. Resume interrupted transfers from checked evidence.
Publish a completion marker last, after all referenced objects and the
manifest are durable. Partial work never counts as a completed snapshot.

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
