# Windows setup and tests

Use Windows 11 x64, including Home, with PowerShell 5.1 or 7. Run from a regular
terminal. You need Git and internet access for initial setup.

[Set up](#2-set-up) to run [iarchive](workflows.md). To test, choose
[local checks](#3-test-locally) or [two-drive tests](#two-drive-tests).
Tests use generated files and leave your photo archive untouched.

## 1. Clone

Open PowerShell in the folder where you want the checkout:

```powershell
git clone https://github.com/mpanelo/iarchive.git
cd iarchive
```

Already cloned? Open that checkout instead. To update before testing, run
`git pull --ff-only`. Keep the checkout outside archives and synced folders.

## 2. Set up

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\scripts\windows\setup.ps1
```

Run the policy command once in each new PowerShell window or tab. It lasts only
for that session and needs no administrator terminal.

Setup detects Rustup/Cargo, uv, MSVC C++ tools and a Windows SDK. Compatible tools
are reused; missing tools are installed through WinGet. It then installs locked
project dependencies and builds `target\release\iarchive.exe`.
**Prerequisite installers can change Windows outside the checkout** and may ask
for administrator access. Project tools stay in `.windows-sandbox`; this is a
storage folder, not OS isolation. Profiles and saved execution policies are not
changed.

Wait for `Setup complete`. If tools were installed, open a fresh terminal in the
checkout before testing and repeat the policy command. Complete any requested
restart and rerun setup.

## 3. Test locally

```powershell
.\scripts\windows\test.ps1
```

This runs Rust/Python checks, builds the release executable, then tests the CLI
with synthetic PNG, JPEG and HEIC files. It checks hashing, cached scans,
non-overwriting replication, recovery bundles and expected failures.

Stop and read the error if a command fails. Missing optional ffprobe or icloudpd
is fine; the image worker is required.

## Two-drive tests

After setup, keep both physical drives connected. Replace `D:` and `E:` with
your letters. Run each command separately and stop on failure. The first
command includes the local checks. Wait for `PASS` and confirm
`automated_checks: PASSED` in its summary.

### 1. Test each drive

```powershell
.\scripts\windows\test.ps1 -ExternalDrives 'D:', 'E:'
```

This writes fresh test files under `iarchive-sandbox\run-<id>` on each selected
drive. Existing archives are untouched. An existing sandbox without the ownership
marker is refused. Files are retained after the test.

This checks each volume separately. Continue below to test copying between drives.

### 2. Copy and recover

```powershell
.\scripts\windows\test-two-drives.ps1 -PrimaryDrive 'D:' -SecondaryDrive 'E:'
```

This checks copying, reruns, hashes, both backup recoveries, corruption, missing
files and an unavailable folder. It requires Windows to report distinct physical
disks. On exFAT, a restored folder may get a new identity; the script checks the
old cycle's refusal, then verifies the unchanged files in a fresh state directory.
The summary's `final_state` points to the state used for final verification.

Wait for `PASS`.

### 3. Interrupt and resume

```powershell
.\scripts\windows\test-two-drive-interruption.ps1 -PrimaryDrive 'D:' -SecondaryDrive 'E:'
```

This stops its own copy process while a generated 512 MiB file is incomplete,
then resumes and verifies the copy. The old partial must stay unchanged outside
media. It does not test unplugging a drive.

If no incomplete partial is caught, repeat this step with a larger file:

```powershell
.\scripts\windows\test-two-drive-interruption.ps1 -PrimaryDrive 'D:' -SecondaryDrive 'E:' -InterruptionMiB 1024
```

Sizes from 64–2048 MiB are supported. Retries use fresh folders; keep the results
of other passing steps. A completed copy does not prove interruption or resume.

### 4. Review, quarantine and restore

```powershell
.\scripts\windows\test-review-two-drives.ps1 -PrimaryDrive 'D:' -SecondaryDrive 'E:'
```

This uses five generated files. It proves their metadata groups, flags two images,
quarantines four associated files, verifies both copies, then restores the
original paths, hashes and timestamps. The secondary media must stay unchanged.
It also resumes a simulated download in a second cycle, checks cache reuse and
cross-cycle matches, and copies it without changing the earlier archive.
Wait for `PASS` and `download_recovery: PASSED` in the summary.

### 5. Keep the results

Keep all printed summaries, their `reports` folders and both drive-run folders.
Check every summary for `passed: true`. The interruption summary must also
show `interruption.status: PASSED`. Leave the test folders in place.

## Results and storage

If full checks already passed for this code, use the existing build for smoke
checks only:

```powershell
.\scripts\windows\test.ps1 -SmokeOnly -ExternalDrives 'D:', 'E:'
```

The summary then marks automated checks as skipped. Rerun full checks after code
changes.

A successful `test.ps1` run prints `PASS` and its `summary.json` path. Require
`passed: true` and `automated_checks: PASSED` for a full run.

```text
.windows-sandbox/     project tools, caches and temporary files
image-worker/.venv/   image worker
target/               compiled binaries
.smoke/windows-<id>/  state, previews, reports and snapshots
```

Drive runs also retain generated media, bundles and partials under the marked
sandbox. Tests deliberately corrupt their own fixtures, so do not reuse them as
a clean archive. Nothing is cleaned up automatically.

If no report was created, use the console error. Passing tests do not prove that
your real archive or iCloud library is fully backed up.

A Windows archive trial verified seven files (14,267,473 bytes) on two
OS-reported physical drives. This covered the downloaded files only.

## Troubleshooting

### Scripts are disabled

Repeat the session-only policy command from [Set up](#2-set-up), then rerun the
script. Organization policies may still restrict scripts.

### Setup passed, but Cargo is missing

Open a fresh terminal in the checkout, repeat the session policy command and
retry. An old terminal may have the PATH from before installation. For custom
Rust installations, make sure the Cargo launcher directory is on PATH.

### A prerequisite cannot be installed

Fix the reported installer error, open a fresh terminal, and rerun setup.
Installed compatible tools will be reused. WinGet comes from
[App Installer](https://learn.microsoft.com/en-us/windows/package-manager/winget/).

<details>
<summary>Manual WinGet commands</summary>

Run only what you need.

```powershell
winget install --exact --id Microsoft.VisualStudio.2022.BuildTools --source winget --override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended --norestart"
winget install --exact --id Rustlang.Rustup --source winget
winget install --exact --id astral-sh.uv --source winget
```

If C++ tools are installed but the SDK is missing:

```powershell
winget install --exact --id Microsoft.WindowsSDK.10.0.22621 --source winget --custom /norestart
```

For uv older than 0.12.3:

```powershell
winget upgrade --exact --id astral-sh.uv --source winget
```

These installers can change Windows outside the checkout.
[Rust prerequisites](https://rust-lang.github.io/rustup/installation/windows-msvc.html) · [uv installation](https://docs.astral.sh/uv/getting-started/installation/)

</details>

Continue with the [full workflow](workflows.md) to use the CLI yourself.
