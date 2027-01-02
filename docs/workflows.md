# iarchive workflows

- [Archive an iCloud album on Windows](#archive-an-icloud-album-on-windows)
- [Use existing files on Windows or macOS](#use-existing-files)
- [Try the demo with generated photos](#try-the-demo)

## Archive an iCloud album on Windows

**Experimental. Use a small disposable album for the first Windows trial.**
This downloads one album and leaves iCloud unchanged. Run [Windows setup](windows-testing.md)
first. We recommend the [two-drive tests](windows-testing.md#two-drive-tests)
before using real photos. Connect both physical drives and run from the checkout.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\scripts\windows\archive.ps1
```

1. Choose the primary and secondary drive letters and enter the exact album name.
2. Check the album and both destinations. Answer `y` once to sign in, download,
   copy and deep-verify. Enter your [Apple Account email](#apple-sign-in).
3. The script displays the file count and bytes, then copies and verifies
   automatically. Leave both drives connected until it finishes.

Keep other programs from writing to the archive. Wait for confirmation that
both copies passed fresh verification on separate physical drives. This covers
downloaded bytes only. It cannot prove every variant was available, all iPhone
uploads finished or the whole library was backed up.

### If the run stops

- **During download** — Keep the unfinished files and start the script again
  for a fresh cycle. An incomplete download cannot resume.
- **After download** — Use the printed **Resume** command from the same checkout
  and confirm once to copy or reverify without signing in again.

Each run creates `iarchive-archives\archive-<id>` on each drive. Look in `media`
for finished files. Partial downloads stay in `downloads`. Keep both drive folders
and the private `.smoke\archive-<id>` folder.

<details>
<summary>Download scope and limits</summary>

The default library is `PrimarySync`. Use `-Library` for another known library.
Requests start at least one second apart and stop on a server pause.
The pilot allows up to 100,000 downloaded files.

The helper requests originals, available edited and alternative images,
original Live Photo motion and videos without conversion or metadata edits.
Edited motion and edit recipes remain unverified.

</details>

## Apple sign-in

Enter your Apple Account email. If prompted, check that the password field
has focus before pasting, then choose **OK**. Follow the device or SMS prompt.
Your email and verification codes remain visible in Terminal. Keep them private.

Archive and cleanup share a session for up to seven days from sign-in.
Reuse does not extend it. Apple may ask you to sign in sooner. Use the same
Windows account and elevation for both launchers. Keep `.smoke/cleanup-sessions`
private. Passwords stay in memory.

## Use existing files

After [Windows setup](windows-testing.md), run from the checkout. On macOS,
follow the [build steps](#macos) through `cargo build`, then use
`./target/release/iarchive` and your volume paths. macOS requires
`--allow-unverified-devices` for replication and deep verification because
it cannot prove physical-drive independence.

The examples use a source on D: and a replica on E:. Change the paths
and cycle ID to match your archive. Keep state and artifacts outside media. Pause
any downloaders or other programs writing to these folders.

Create the replica and artifact folders if needed:

```powershell
New-Item -ItemType Directory -Force 'E:\iCloud Photos Backup', 'D:\iarchive-artifacts', 'E:\iarchive-artifacts'
```

Run each command separately and stop if it fails. These commands use the default
app state directory. Add `--state-dir PATH` to every command to choose another.

```powershell
.\target\release\iarchive.exe doctor --primary 'D:\iCloud Photos' --secondary 'E:\iCloud Photos Backup'
.\target\release\iarchive.exe init --primary 'D:\iCloud Photos' --secondary 'E:\iCloud Photos Backup'
.\target\release\iarchive.exe import --source 'D:\iCloud Photos' --cycle archive-2026-10-13
.\target\release\iarchive.exe index --cycle archive-2026-10-13
.\target\release\iarchive.exe audit --cycle archive-2026-10-13
.\target\release\iarchive.exe report --cycle archive-2026-10-13
.\target\release\iarchive.exe export-manifest --cycle archive-2026-10-13 --output 'D:\iarchive-artifacts\inventory-2026-10-13.jsonl'
.\target\release\iarchive.exe --dry-run replicate --cycle archive-2026-10-13 --primary-artifacts 'D:\iarchive-artifacts' --secondary-artifacts 'E:\iarchive-artifacts'
```

Check the preview before copying:

```powershell
.\target\release\iarchive.exe replicate --cycle archive-2026-10-13 --primary-artifacts 'D:\iarchive-artifacts' --secondary-artifacts 'E:\iarchive-artifacts'
.\target\release\iarchive.exe relationships --cycle archive-2026-10-13
.\target\release\iarchive.exe review --cycle archive-2026-10-13
```

Open the printed URL and save your notes. Press **Ctrl+C** to stop the gallery,
then run:

```powershell
.\target\release\iarchive.exe verify --deep --cycle archive-2026-10-13 --primary-artifacts 'D:\iarchive-artifacts' --secondary-artifacts 'E:\iarchive-artifacts'
.\target\release\iarchive.exe status --cycle archive-2026-10-13
```

On Windows, require
`independent_physical_drives: VERIFIED BY OS TOPOLOGY`. Stop if that check fails.

## Optional quarantine and restore

After saving flags and stopping review, preview the entire related group:

```powershell
.\target\release\iarchive.exe --dry-run quarantine --cycle archive-2026-10-13
```

If blocked, stop and read the findings. Otherwise check every listed file, then
replace `DIGEST` with the preview's confirmation. Replace `ID` with the resulting
quarantine ID when restoring:

```powershell
.\target\release\iarchive.exe quarantine --cycle archive-2026-10-13 --confirm DIGEST
.\target\release\iarchive.exe --dry-run restore --quarantine-id ID
.\target\release\iarchive.exe restore --quarantine-id ID
```

Quarantine keeps the files on the primary drive, beside the media tree, and
retains an immutable `plan.json`. The secondary originals stay untouched. Unknown
metadata or unassigned variants block moves; similar names never prove a group.
Use the [two-drive checks](windows-testing.md#two-drive-tests) with synthetic files first.

List cycles with `iarchive cycles`. The gallery's cycle selector changes which
saved archive you review; it does not rescan its media.

## Later downloads

For `archive.ps1`, follow [If the run stops](#if-the-run-stops).

With an external downloader, use a separate folder and a new cycle ID.
Import and audit it with the same app state to compare it with earlier archives. Earlier folders stay as
they are; similarity review can use their saved analysis while they are offline.

If that download stops, finish it with your downloader, pause the downloader, then
rerun `audit` for that cycle. Completed files reuse cached analysis. A `.partial`
file still present or a missing original keeps the inventory incomplete.

## Local CLI results and reruns

- A successful copy or deep check reports `complete: true` and
  `local_replica: LOCAL BYTES VERIFIED`.
- A preview reports `complete: false` because it has not copied anything.
- `status` shows saved state, not a fresh byte check.
- Inspect any error or incomplete result before continuing. See
  [exit codes](CLI.md#exit-codes) for details.
- If `replicate` stops, reconnect the drive and rerun the same copy command.
- A new index or audit invalidates saved verification and current review decisions.
- Use a new cycle for an intentionally changed snapshot and a fresh export filename.

[CLI options](CLI.md) · [Review controls](review.md) · [Recovery](replication.md#results-and-recovery) · [Safety](safety.md)

## Try the demo

### Windows

Complete [Windows setup](windows-testing.md#2-set-up), then run from the checkout.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\scripts\windows\demo.ps1
```

### macOS

With Rust/Cargo and [uv](https://docs.astral.sh/uv/) installed, clone outside
your archive. If you already have a checkout, open it and skip the first two commands.

```sh
git clone https://github.com/mpanelo/iarchive.git
cd iarchive
export CARGO_HOME="$PWD/.cargo-home"
export UV_CACHE_DIR="$PWD/.uv-cache"
uv sync --locked --project image-worker --group dev --python 3.12
uv run --locked --project image-worker python scripts/setup_metadata.py
cargo build --release --locked
sh scripts/demo.sh
```

### What the demo does

The script creates fresh synthetic images and separate media, state and report
folders under `.smoke/workflow-<id>`. It prints that path and retains all results.
It stops on a failed command.

```text
doctor
init
import
index
audit
report
export-manifest
--dry-run replicate
Confirm the copy
replicate
review
Ctrl+C to finish review
verify --deep
status
```

Check the replication preview and answer `y` to copy. Open the gallery's printed
URL, save your notes, then press **Ctrl+C** in the terminal. The script waits for
the gallery to stop before verifying. Ctrl+C elsewhere cancels the demo.

Both copies are on one volume. This demo verifies local bytes; physical backup
independence and cloud coverage remain **NOT VERIFIED**.

## Separate cleanup research

The [Windows cleanup trial](cloud-cleanup.md) uses its own disposable album,
copies and selection. Neither the archive helper nor local review authorizes removal.
