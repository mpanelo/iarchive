# iarchive walkthrough

Run from the checkout. Start with the demo, then use the commands below for an
existing archive.

## Windows demo

Allow scripts in this session, run setup, then start the guided demo:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\scripts\windows\setup.ps1
.\scripts\windows\demo.ps1
```

The policy lasts only for this PowerShell session. Repeat the policy command in
each new window or tab. If setup installs tools, open a fresh terminal before
starting the demo.
See [Windows setup](windows-testing.md) for installer details and automated tests.

## macOS demo

With Rust/Cargo and uv installed:

```sh
export CARGO_HOME="$PWD/.cargo-home"
export UV_CACHE_DIR="$PWD/.uv-cache"
uv sync --locked --project image-worker --group dev --python 3.12
uv run --locked --project image-worker python scripts/setup_metadata.py
cargo build --release --locked
sh scripts/demo.sh
```

## What the demo does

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
replicate --dry-run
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

## Archive an iCloud album on Windows

After [setup](windows-testing.md), connect two physical drives and start with
a small album:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\scripts\windows\archive.ps1
```

1. Choose the primary and secondary drive letters and enter the exact album name.
2. Answer `y` to download. Enter your Apple Account email and use the password
   dialog. Follow any verification-code prompts in Terminal.
3. Check the downloaded file count and bytes. Answer `y` to copy and deep-verify.

Run one archive at a time and keep other programs from writing to these cycle
folders. Later changes require fresh verification.

This copies the named album from your personal library (`PrimarySync`), not the
whole library. Use `-Library` to select another known library name. Requests start
at least one second apart; a server-requested pause stops the download.

Each run creates a new `iarchive-archives\archive-<id>` folder on both drives.
Finished media is in `media`; incomplete downloads stay outside it in `downloads`.
Earlier cycles are untouched. The downloader requests originals, available edited
and alternative images, original Live Photo motion and videos, without converting
or changing their metadata. Edited Live Photo motion and edit recipes are not
established by this workflow. The pilot stops at 100,000 downloaded files.

If copying or verification stops, use the **Resume** command printed in Terminal.
Keep the same checkout and run directory. Completed downloads resume locally
without signing in. An interrupted download needs a fresh cycle; keep its files
and start the script again. Keep the checkout's
`.smoke\archive-<id>` run private: it may contain account/session evidence,
especially after a crash. New downloads use isolated sign-in sessions.

Success verifies the downloaded bytes on both physical drives. It does not prove
complete cloud coverage, every possible variant or finished iPhone uploads.
Nothing is removed from iCloud or synced devices. This workflow still needs a
controlled Windows trial; begin with disposable media.

## Existing Windows archives

These examples use an existing source on D: and a replica on E:. Change the paths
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

For two physical Windows drives, require
`independent_physical_drives: VERIFIED BY OS TOPOLOGY`. Stop if that check fails.
Use the [two-drive tests](windows-two-drive-test.md) before trusting real archives.

On macOS, use the same command options with `./target/release/iarchive` and your
volume paths. Replication and deep verification need `--allow-unverified-devices`;
macOS currently cannot prove physical-drive independence.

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
Use the [two-drive checks](windows-two-drive-test.md) with synthetic files first.

List cycles with `iarchive cycles`. The gallery's cycle selector changes which
saved archive you review; it does not rescan its media.

## Review cloud archive evidence

Follow the [cloud review workflow](cloud-cleanup.md) to reconcile downloaded
resources, save your selection and rehearse one cleanup request offline.
Its separate Windows launcher supports controlled cleanup trials after physical
backup checks. The `iarchive` executable has no cloud removal command.

## Later downloads

Download into a separate folder and use a new cycle ID. Import and audit it with
the same app state to compare it with earlier archives. Earlier folders stay as
they are; similarity review can use their saved analysis while they are offline.

If a download stops, finish it with your downloader, pause the downloader, then
rerun `audit` for that cycle. Completed files reuse cached analysis. A `.partial`
file still present or a missing original keeps the inventory incomplete.

## Results and reruns

- A successful copy or deep check reports `complete: true` and
  `local_replica: LOCAL BYTES VERIFIED`.
- A preview reports `complete: false` because it has not copied anything.
- `status` shows saved state, not a fresh byte check.
- Inspect any error or incomplete result before continuing. See
  [exit codes](CLI.md#exit-codes) for details.
- After interruption, reconnect the drive and rerun the same copy command.
- A new index or audit invalidates saved verification and current review decisions.
- Use a new cycle for an intentionally changed snapshot and a fresh export filename.

[CLI options](CLI.md) · [Review controls](review.md) · [Recovery](replication.md#results-and-recovery) · [Safety](safety.md)
