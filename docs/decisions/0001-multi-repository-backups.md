# ADR 0001 — Incremental backups across independent repositories

**Proposed.** The [current workflow](../workflows.md) and
[replication safeguards](../replication.md) remain in force.
[ADR 0002](0002-storage-engine-selection.md) covers engine evaluation.

## Boundary

Provide the same backup and recovery operations on Windows, macOS and Linux.
Use portable resource IDs and relative paths. A backup written on one platform
must restore on another. Platform adapters report their own capabilities.
Missing filesystem or hardware evidence stays **NOT VERIFIED**.

Python obtains cloud observations and bytes. Rust owns planning, original
hashes, logical snapshots, replication policy and recovery. Platform launchers
handle interaction. Browsing belongs in a separate read-only client.

## Recovery contract

- Give each immutable logical snapshot a unique ID, UTC time, schema version,
  source scope and complete resource inventory. Record omissions, deletions
  and uncertain relationships explicitly. An unavailable required resource
  blocks completion. Source deletion never removes archived content.
- Preserve account, zone, asset, master, owner, version, variant, provenance,
  original name, capture time and offset, album membership and relationship
  evidence. Keep unknown fields distinct from negative observations.
- Identify content by SHA-256 and byte count. Identical bytes may share storage.
  Preserve every logical resource, including edits and motion companions.
- Each destination must resolve every content reference locally through a
  portable recovery map. Keep engine snapshot IDs separate from logical IDs.
  Discover the map without SQLite or a pointer to itself. Never require replay
  of prior logical manifests, another replica, the original computer or iCloud.
- Restore into fresh storage with documented independent tools and separately
  held keys. Reject links, reparse points, path escapes and collisions. Never
  overwrite files. Rehash originals and reconstruct the catalog from manifests.
- Encrypt content and private metadata before real use. Test offline key
  recovery. Exclude cloud credentials, sessions and signed URLs. Retain a
  separately protected inventory to detect deletion or rollback.

## Incremental operation

Reuse only when source identity, resource version evidence and verified bytes
agree. A filename, timestamp or asset tag alone is insufficient. Otherwise
download again or record a gap. Preserve previous versions.

Stage bounded batches outside media. Checkpoint only validated work. Keep
manifests and staging outside archive roots. For each destination, distinguish
stored content, published metadata, resolved references, verified bytes and
tested recovery. Track the time, coverage and method of each check.

Publish completion only after durable writes and independent verification
of the full dependency set. An interruption, lost acknowledgement or ambiguous
result leaves the operation unresolved. Recheck identity and reconcile existing
records before resuming. Never overwrite a conflict or count a partial.
Incremental checks cannot replace uncached deep verification.

Retain history and all referenced physical snapshots indefinitely. Disable
expiration and automatic pruning. Report capacity shortages. Record which
snapshots depend on damaged content. Import legacy cycles separately without
changing their files, bindings or historical evidence.

## Destinations and independence

Track each repository, replica, mount and observed failure domain separately.
Offline destinations remain pending. Report required and desired copy counts,
current verification, physical independence and cloud coverage independently.
One missing required copy blocks overall success.

Keep SQLite local. Serialize writers and maintenance per repository. After an
SMB reconnect, revalidate the endpoint, repository and ownership before use.
Stop publication if exclusive writing, safe paths, durable writes or
no-overwrite semantics cannot be established.

Count aliases once. Treat clones as unverified until independently enrolled.
Shares on one NAS share a failure domain by default. ZFS snapshots and scrubs
supplement application checks. Keep an offline or independently protected copy.

Neither NAS copies nor new engine receipts satisfy existing quarantine or
cloud removal gates. Preserve fresh raw-byte checks on both physical drives
and separate approval for any Photos change.
