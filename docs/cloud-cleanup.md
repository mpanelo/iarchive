# Windows cleanup trial

> [!WARNING]
> **Disposable items only.** The [last Windows trial](cloud-cleanup-trial.md#windows-removal-trial)
> stopped after Apple accepted removal. The revised post-check has only been
> tested with synthetic data. A concurrent edit can still be lost.

To keep a copy without removing anything, use [Archive an album](workflows.md#archive-an-icloud-album-on-windows).
This trial has its own gallery. Local archive flags never select items here.

## Prepare a review

Complete [Windows setup and two-drive tests](windows-testing.md). Use an album
with exactly five disposable items. Keep both drives connected. From the checkout,
replace `D:` and `E:` with your drive letters or omit both options for prompts.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\scripts\windows\cloud-cleanup.ps1 -Prepare -PrimaryDrive 'D:' -SecondaryDrive 'E:'
```

1. Enter the exact disposable album name. Answer `y` to sign in and capture fresh
   metadata.
2. Check the item/resource counts and bytes. Answer `y` to download. The limits
   are 21 resources, 32 MiB each and 64 MiB total.
3. Wait for two fresh copies, byte checks and physical drive checks. Open the
   printed link if the gallery does not open automatically.

Preparation leaves iCloud unchanged. Requests start at least one second apart.
Throttling or changed metadata stops the run. Keep the checkout's private
`.smoke` data and both `iarchive-sandbox\run-<id>` folders. Run one writer at a time.

## Choose and save

1. Everything starts **kept**. Open a thumbnail to see the full frame. Videos
   and Live Photos show stills. Expand the filename to check variants.
2. Check only items you intend to remove, including their variants. If you
   cannot recognize an item, keep it. Missing or unreadable JPEG previews
   block selection and preflight. You can still uncheck an item.
3. Click **Save draft**, even to keep everything. Keep the printed `draft.json`
   path. Press Enter in Terminal to close the gallery.

Saving rehashes both copies and writes the draft in three locations. It does
not approve removal or refresh cloud metadata and drive topology. Keep the
review link private. Editing immediately retires the previous draft. Save again
before closing.

## Reopen a saved draft

Use both original drives and the same checkout. No sign-in is needed.

```powershell
.\scripts\windows\cloud-cleanup.ps1 -Reopen
```

Choose a number or press Enter to cancel. Reopening checks all three draft
copies, the evidence and both media roots. Superseded, attempted or incomplete
drafts cannot be reused. Older drafts without reopen data need a new review.
For a specific file use `-Reopen -Draft`. **`-Draft` alone starts cleanup.**

## Run an approved cleanup

After separately approving the live trial, run:

```powershell
.\scripts\windows\cloud-cleanup.ps1
```

1. Paste the saved `draft.json` path. Both physical drives must be connected.
2. The helper freshly verifies both copies and OS drive topology before sign-in.
3. Enter the exact iCloud album name. Answer `y` to sign in.
4. After fresh cloud and backup checks, review the selected and kept counts.
   Only if every item is correct, answer `y` to move that selection to Recently Deleted.
   Enter cancels. Confirmation expires after two minutes.

The helper sends one bounded soft-delete request and checks the target records
and remaining album. Concurrent edits cannot be prevented. It preserves local
copies and never purges, retries or restores automatically. A stopped or unknown
result requires inspection. Attempted drafts cannot be reused. Keep Terminal
output, account sessions and all saved records private.

## Inspect saved cleanup and recovery records

Connect both original drives and use the same Windows account and elevation
as the cleanup attempt.

```powershell
.\scripts\windows\cloud-cleanup.ps1 -Inspect
```

Paste the **Cleanup records** directory from the original attempt. Omit
the trailing recovery folder and its ID. You can also supply the cleanup
directory with `-Run`.

Inspection is local and read-only. It checks three copies. A readable report
does not mean cleanup succeeded. Compare the original reply and outcome with
later observations. Missing or inconsistent outcomes remain unresolved.
Unverified recovery records are counted but omitted. **Never retry an attempted draft.**

## Read-only recovery

Reconnect both drives so all three record copies are readable, then run:

```powershell
.\scripts\windows\cloud-cleanup.ps1 -Recover
```

Paste the attempted cleanup directory printed by the earlier run. Answer `y`
to sign in for target lookups only. Recovery records fresh observations beside
all three copies and prints their path. It does not retry, restore, clear intent
or change the original outcomes. Matching plans, attempted intent and draft
markers are required in all three locations. Outcome journals may have different
tails after an interruption; recovery does not treat those tails as proof of success.

Check Recently Deleted and restore the test item manually when required.
**Never empty Recently Deleted for this trial.**

## Apple sign-in

Confirm sign-in and enter the same Apple Account email each time. Paste your
password into the Windows dialog and choose **OK**. If prompted, enter the
six-digit code in Terminal or select a phone by letter for SMS. Codes are
visible and may remain in scrollback. Never share credentials, logs or screenshots.

The launcher keeps the password in memory and saves a separate session for
each email under `.smoke/cleanup-sessions`. Keep this directory private.
Apple checks the session on later runs and may require sign-in sooner.
Reuse does not extend the seven days from successful sign-in. The next
confirmed sign-in removes expired entries. Older run folders are untouched.

## Troubleshooting

- **Sign-in failed** — Share only the [diagnostic fields](architecture.md#sign-in-diagnostics).
- **Access denied or incomplete search** — Use the account and elevation used
  for preparation. The list only shows accessible drafts. Check the folder
  owner under **Properties > Security > Advanced**. Do not reset permissions
  or repeat preparation to locate a draft.
- **Verification failed** — Exit 1 means a command error. Exit 2 means the
  result was incomplete. Check permissions and free space in the checkout and
  both artifact folders. Keep the original drives, letters and folders.
  Windows can renumber disks between [deep checks](replication.md).
- **Changed, missing, extra or unreadable files** — Stop. Preserve both
  copies and the private records. Never overwrite a copy or use an older
  manifest to bypass fresh verification.

See [post-check rules](architecture.md#removal-post-checks) and
[offline rehearsals](../tools/cloud-prototype/README.md#rehearse-a-saved-selection).
