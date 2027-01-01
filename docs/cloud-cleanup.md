# Cloud cleanup review

Review and rehearsal commands leave iCloud unchanged. The separate Windows
launcher can move a confirmed selection to Recently Deleted after fresh backup
checks. Live cleanup is under evaluation; use only a separately approved
disposable selection. The [Windows trial](cloud-gallery-handoff.md#windows-removal-trial)
ended with an unresolved automated post-check.

## Review matched archive items

Run [fresh reconciliation](../tools/cloud-prototype/README.md#verify-current-copies)
and save its JSON output as `reconciliation-private.json`. Use the same resource
report and download manifest:

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/prepare_review.py --reconciliation reconciliation-private.json --resource-report resource-report-private.json --download-manifest download-manifest-private.json
```

Use the locked cloud-probe environment for JPEG support. The Windows launcher
sets this up automatically.

1. Keep Terminal open and open its printed review link.
2. Check items to include in a draft. Everything starts kept; variants stay together.
3. Click **Save draft**. You can also save a draft that keeps everything.
4. Adjust the selection and save again, or press Enter in Terminal to close.

Open a thumbnail to see the full frame. Press Escape or **Close** to return.
Videos and Live Photos show a still. Expand the filename for variant details.
Only previously downloaded JPEG previews are displayed. If none can be shown,
the server refuses new selection, saving that choice or starting preflight.
A previously selected item can still be unchecked.
Saved HTML contains no photos. Keep the temporary review link private.

Saving rehashes both copies and writes identical drafts
under `reviews` in all three verification bundles, outside media. Each save has
a SHA-256 digest; it is not a removal confirmation or an approval signature.
Edits retire the previous draft. Changed evidence, missing or damaged files,
or an incomplete save stop the review and require fresh preparation.

The recorded OS drive check is shown separately. This helper does not refresh
physical-drive topology or cloud metadata. Complete resource relationships,
cloud coverage and removal approval remain unverified. Files may change after
a check. Keep reports and drafts private, and run one writer at a time.

### Reopen a saved draft

On Windows, connect both original drives and run this from the same checkout.

```powershell
.\scripts\windows\cloud-cleanup.ps1 -Reopen
```

Choose a review by number, newest first. Press Enter without a number to
cancel. The gallery opens after local checks, without Apple sign-in or media
downloads. If the browser stays closed, open the link printed in Terminal.
**Save before closing if you change a checkbox.** The first edit retires the
previous draft immediately. Press Enter in Terminal to finish.

To choose a specific file, use `-Reopen -Draft` together. `-Draft` alone
starts the separate cleanup workflow.

If you see **Review search incomplete**, the list includes only accessible
reviews. **Access denied** identifies a path Windows would not let the
launcher check. The draft may still exist. Use the account that ran
preparation. If you originally used **Run as administrator**, use that
same account and elevation to reopen. If you are unsure, check the folder's
**Properties > Security > Advanced** for its owner or ask your administrator
to inspect it. Keep access restricted. Do not reset permissions or repeat
preparation just to locate a draft.

After closing a review started with Python, Terminal prints a **Reopen with** command. Run it
to restore your choices. Any of the three published `draft.json` copies can be
used with `--resume`:

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/prepare_review.py --resume /path/to/draft.json
```

Reopening checks all three copies, the original evidence and both media roots.
Edits create a new draft; existing drafts are never overwritten. Superseded,
damaged or incomplete drafts are refused. Older drafts without reopen metadata
need a new review. Reopening never approves cloud removal.

### Rehearse read-only checks

For a saved draft containing selected items:

```sh
python3 tools/cloud-cleanup/preflight.py --simulate --draft /path/to/draft.json
```

Answer `y` to **Run read-only check? [y/N]**. Blank input or No cancels.
The helper then rehashes both copies and checks an in-memory metadata model
twice automatically. Success prints **Check passed**.

The model starts from the draft's recorded metadata. It does not read iCloud or
prove cloud coverage, drive independence or protection against later edits.

Plans, check records and receipts are saved under `preflight` beside all three
draft copies. The full plan digest stays in these files. A valid receipt requires
matching `receipt.json` and `complete.json` in every location. Changed evidence,
expired checks, partial saves or failed reads stop the check. Start a new check
after a failure. These receipts never authorize removal.

### Check current iCloud metadata

This optional read-only check requires separate account-access approval. From
the checkout, use the pinned cloud environment and your exact album name:

```sh
uv run --locked --project tools/cloud-probe --python 3.12 python tools/cloud-cleanup/preflight.py --read-only-cloud --draft /path/to/draft.json --album 'Your album name'
```

Answer `y` to **Run read-only check? [y/N]**, then enter any credentials in
Terminal. This is the only confirmation. The helper checks the draft's account,
private zone and album identity, rehashes both local copies and checks current
metadata automatically. Each metadata snapshot uses two matching album passes,
including kept items. Success prints **Check passed** and saves read-only receipts.

The album is limited to 1,000 items. Each of the two metadata snapshots permits
at most 50 queries. Requests start at least one second apart. Throttling,
incomplete results or changed identities, tags or resources stop the run without
retrying. To reuse a previously authenticated session, add
`--reuse-session cloud-probe-RUN_NAME`.

Private metadata and session files stay under `.smoke`; receipts stay beside
the drafts. No media is downloaded or removed. Matching metadata does not prove
complete cloud coverage, independent drives or protection against later edits.
The archive CLI still cannot authenticate or remove cloud items.

## Rehearse a saved selection

After saving your review draft, rehearse its exact selection offline:

```sh
python3 tools/cloud-cleanup/supervised.py --simulate --draft /path/to/draft.json
```

The helper rehashes both copies and runs the existing preflight against an
in-memory cloud model. Check the selected and kept counts, then answer `y` to
**Simulate this selection? [y/N]**. Enter cancels. Confirmation expires after two
minutes. Changes to the selection, evidence or copies stop the rehearsal.

It sends one mock soft-delete request for at most 100 selected items. Each item
gets an accepted, rejected or unknown outcome. Lost replies, unexpected records
and failed post-checks stay unknown; the helper never retries. Asset tags cannot
prevent a concurrent iCloud edit. Local copies are preserved, and no cloud
authentication or requests occur.

Drive independence is modeled and labeled **SIMULATED; NOT VERIFIED**. To require
the real deep verifier and fresh OS topology, add `--iarchive` with your executable:

```powershell
python tools/cloud-cleanup/supervised.py --simulate --draft 'D:\iarchive-artifacts\draft.json' --iarchive '.\target\release\iarchive.exe'
```

Use the saved draft path printed by your review. This check requires two distinct
physical drives; unknown topology stops it. macOS cannot currently prove it.
Cloud operations still use the offline model.

Plans, journals and outcomes are saved under `cleanup` beside all three draft
copies. Intent must reach every journal before the mock request. The helper
prints the retained directory. Inspect it without resuming:

```sh
python3 tools/cloud-cleanup/supervised.py --inspect /path/to/cleanup/run
```

Starting the request marks every draft copy so rerunning the same draft is
refused, including after a restart. Incomplete records remain unresolved.
Inspection never retries, restores or
approves a live operation. A read-only preflight receipt cannot authorize removal.

## Windows cleanup trial

### Apple sign-in

Confirm sign-in in the terminal and enter the same Apple Account email
each time. When Windows opens the password dialog, copy the password from
Bitwarden and use **Ctrl+V** or right-click **Paste** in the field. Use
**Show password** only in private. Choose **OK**. If prompted, enter the
six-digit code in the terminal or select a phone by letter to receive a
text message. Your selection and code are visible as you type and can
remain in terminal scrollback. Omit them when sharing screenshots or logs.

The launcher keeps the password in memory and saves a separate session for
each email under `.smoke/cleanup-sessions`. Keep this directory private.
Apple checks the session on later runs and may require sign-in sooner.
Reuse does not extend the seven days from successful sign-in. The next
confirmed sign-in removes expired entries. Older run folders are untouched.

Preparation, cleanup and recovery share this behavior. Every operation
still requires confirmation. If sign-in fails, share only the
[diagnostic fields](cloud-signin-handoff.md#how-to-review).

### Prepare a review

Run [Windows setup](windows-testing.md) and the [two-drive checks](windows-two-drive-test.md)
first. Use an album containing exactly five disposable items. Keep both
drives connected. Run from the checkout:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\scripts\windows\cloud-cleanup.ps1 -Prepare -PrimaryDrive 'D:' -SecondaryDrive 'E:'
```

Replace the drive letters with yours, or omit them to be prompted.

1. Enter the exact disposable album name. Answer `y` to sign in and capture fresh
   metadata.
2. Check the item/resource counts and bytes. Answer `y` to download. The limits
   are 21 resources, 32 MiB each and 64 MiB total.
3. The helper makes fresh copies on both drives, verifies their bytes and OS
   topology, then opens the review. All items start kept. Choose items and save
   the draft; press Enter in Terminal to close the page.

Preparation stops there. It makes no Photos changes. Requests start one second
apart; throttling or changed metadata stops the run without retry. Downloads and
private evidence stay in the checkout's `.smoke` directory; drive copies use new
`iarchive-sandbox\run-<id>` folders. Keep all these folders for the trial.
Copies on the checkout alone do not prove independent backups.
Use [Reopen a saved draft](#reopen-a-saved-draft) to return to the gallery.

### Run an approved cleanup

After separately approving the live trial, run:

```powershell
.\scripts\windows\cloud-cleanup.ps1
```

1. Paste the saved `draft.json` path. Both physical drives must be connected.
2. The helper freshly verifies both copies and OS drive topology before sign-in.
3. Enter the exact iCloud album name. Answer `y` to sign in.
4. After fresh cloud and backup checks, review the selected and kept counts.
   Answer `y` to move that selection to Recently Deleted. Enter cancels.

The helper sends one bounded soft-delete request and checks the target records
and remaining album. Concurrent edits cannot be prevented. It preserves local
copies and never purges, retries or restores automatically. A stopped or unknown
result requires inspection; rerunning the same draft is refused. Keep Terminal
output, account sessions and all saved records private.

### If deep verification fails

The first local check runs before sign-in. A failed check stops cleanup.
The launcher reports the verifier exit code and recognized findings, keeping
raw errors and private filenames out of the message. Exit 1 indicates a
command error. Exit 2 means the verifier returned an incomplete result.

- For access or storage errors, check permissions and free space for the
  checkout and both drive artifact folders.
- For identity or independence errors, check that the original two physical
  drives are connected at their original locations. Primary and secondary
  refer to the roles chosen during preparation.
  - A changed volume or folder identifier means the recorded drive volume
    or media directory no longer matches. Check for reassigned drive letters
    or a recreated directory.
  - A path mismatch means the verifier found a different location than
    expected. Keep the original folders and records in place.
  - Windows may renumber disks after reconnection. [Deep verification](replication.md)
    accepts renumbering between independent snapshots. If a disk warning
    persists, stop and check that both drives stayed connected and Windows
    could identify their separate physical disks throughout verification.
- For changed, missing, extra or unreadable files, preserve both copies and
  investigate the differences before proceeding. Do not overwrite either copy.
- For an unclassified failure, keep the records and report the exit code.

An older manifest cannot substitute for fresh verification. To view the
gallery without starting cleanup, [reopen the draft](#reopen-a-saved-draft).

### Inspect saved cleanup and recovery records

Connect both original drives and use the same Windows account and elevation
as the cleanup attempt.

```powershell
.\scripts\windows\cloud-cleanup.ps1 -Inspect
```

Paste the **Cleanup records** directory from the original attempt. Omit
the trailing recovery folder and its ID. You can also supply the cleanup
directory with `-Run`.

Inspection checks all three record copies locally. It does not sign in,
download media, retry removal or change records. A successful inspection
only means the report could be read. Incomplete or inconsistent outcome copies
remain unresolved. Complete recovery observations can still be shown; unverified
recovery records are counted and omitted. Compare the recorded reply and original
outcome with any later recovery observations. New runs distinguish failed
target lookups, changed resources, missing deletion confirmation, rejected
target changes, album read or comparison failures and record publication
failures. Older runs may only identify the stage. Recovery does not check
album membership or reconstruct a missing post-check. Never retry the draft.

Failed post-checks retain available validated target and album observations.
They are marked incomplete and do not establish successful cleanup. If saving
fails, partial copies remain unverified. Keep these private records for diagnosis.

Before removal, both asset and master change tags must match the review.
After an accepted reply, both tags may change if the lookup confirms deletion,
the same asset and master, and unchanged recorded resources. The remaining
album must still match the expected items and metadata. Rejected items must
remain undeleted with unchanged tags. An unknown reply stays unresolved
even if a later lookup shows deletion.

### Read-only recovery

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
Inspect Recently Deleted manually and restore
the disposable test item there when required. Never empty Recently Deleted for
this trial.

Tools and temporary files stay in the checkout. The launcher restores its
process environment when it exits; see the [technical boundary](architecture.md#separate-cloud-cleanup-transport).

## Synthetic demo

This is an **offline demo**, not a cloud deletion command. It creates synthetic
files and two local copies in a fresh temporary directory. It never signs in,
reads your archives or changes iCloud. The archive CLI still has no cloud deletion.

From the checkout, with Python 3.12 or newer:

```sh
python3 tools/cloud-cleanup/cleanup.py --simulate
```

On Windows, use `python` instead of `python3`.

1. Keep Terminal open and open its printed review link.
2. Uncheck items you want to keep in iCloud. Each checkbox includes all variants.
3. Click **Save selection** after making changes, or **Continue to confirmation**.
4. Click **Copy confirmation**, then paste into Terminal. A blank answer cancels.

The page shows the selected and kept counts. **Keep all** clears the selection;
cancel in Terminal to finish without simulating removal. Local copies are always
kept. Previews are synthetic illustrations.

Changing the selection invalidates its previous confirmation immediately when
the helper receives the edit. Saving freshly checks the backups and creates a
new immutable plan. Confirmations from earlier plans are refused; the review
stays open so you can copy the current one.

The helper freshly hashes both copies, rechecks the mock album, and changes only
mock memory. It saves the sealed plan, journal and successful result in
`state`, `replica-a/cleanup` and `replica-b/cleanup`, outside the media folders.
The printed directory is retained for inspection. Saved selections are stored
under `revisions` in those folders. Earlier plans remain for reference.
Omit `--simulate` for a styled, read-only saved preview.

The editor runs only on this computer, uses no external services, and stops when
the Terminal command finishes. It cannot start execution from the page.

Changed or incomplete evidence blocks execution. Lost replies, unexpected
results and failures stop later targets. Started plans cannot be rerun; inspect
the journal instead. Journal files are numbered, identical events at all three
locations. An interrupted write can leave incomplete copies; that is a failure,
not permission to continue.

### Demo limits

The two folders are on one filesystem. This demo does not prove independent
drives, real cloud-to-file relationships, full cloud coverage or recovery.
Its resource identities and media bytes are invented test evidence.

A preflight check cannot prevent an edit between the check and removal. The
mock deliberately accepts that race; a failed post-check stops subsequent
targets but cannot undo an accepted request.

Live archive cleanup still needs a separately approved connected trial, the
final two-drive check, and explicit acceptance of this race. The
[one-photo trial](cloud-cleanup-trial.md#recorded-result) records the bounded
soft-delete/recovery evidence and remaining gaps. It does not enable archive
cleanup. No automatic emptying of Recently Deleted is planned.

[Research findings](../tools/cloud-probe/README.md#concurrency-decision)
