# ADR 0002 — Storage engine selection

**Proposed for evaluation. No production format selected.**

[ADR 0001](0001-multi-repository-backups.md) requires independent recovery
without a full staging mirror. Prefer an established engine for chunking,
packing, compression, encryption, indexes and physical snapshots.

## Candidates

| Candidate | What to prove | Tradeoff |
| --- | --- | --- |
| [Restic CLI](https://restic.readthedocs.io/en/stable/075_scripting.html), format v2 | A complete manifest can locate immutable batches using stock tools alone. | Stable process boundary, potentially many batches per restore. |
| [Rustic Core](https://github.com/rustic-rs/rustic_core) | Merge stored trees without staging historical media. Restore with Restic. | Native Rust APIs, higher compiler minimum and library coupling. |
| Whole-file baseline | Measure exact deduplication and direct recovery costs. | No encryption or production durability. Comparison only. |

Start with Restic. Favor Rustic if merged trees materially simplify recovery
and pass identical preservation checks. A merged content tree may contain
historical resources. Only the logical inventory determines snapshot membership.
Keep Kopia in reserve. Avoid maintaining a custom production storage format.

Use one writer implementation per repository. Pin versions and test both
directions of cross-engine reading. Never mix repair, pruning or upgrades.
A successful engine exit or a readable index alone cannot establish recovery.

## Selection gates

Use [the synthetic evaluation](../../tools/storage-evaluation/README.md).
Record pass, fail or untested separately for each platform and version.

1. Restore every original and selective variants from each historical snapshot
   after catalog and primary loss. Compare independent SHA-256 values and
   relationships. Repeat without iarchive and across operating systems.
2. Reject missing or corrupted content, incomplete snapshots, unsafe paths,
   competing writers, exhausted space and ambiguous outcomes. Test interruption
   during download, copy and publication. Preserve earlier snapshots.
3. Verify independent keys, offline recovery instructions and protected
   history. Demonstrate recovery after a tool upgrade.
4. Qualify NTFS, exFAT, physical reconnects and SMB separately. Test share
   aliases, remaps, lost acknowledgements and NAS restart durability.
5. Compare 1% changes, duplicates, metadata-only updates and large inventories.
   Measure staging, I/O, repository growth, memory, time and recovery steps.
   Prioritize restoration correctness over speed.

Only select a format after reviewing the evidence and unresolved risks.
Production integration, migration and changes to safety gates require separate
decisions.
