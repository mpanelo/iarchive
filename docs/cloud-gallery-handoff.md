# Gallery review handoff

The operator reported that the five-item preparation captured 21 resources
(21,952,452 bytes) and ended without removal. Generated filenames made the
old review hard to use. All five cards listed JPEG previews. Synthetic gallery
checks covered enlargement and saved selections. Use [local reopen](cloud-cleanup.md#reopen-a-saved-draft)
only for eligible drafts. The attempted draft below is retired from use.

## Windows removal trial

The operator reported that fresh local checks passed on two OS-verified
physical drives after both Windows disk numbers changed. One of five items
was selected. Inspection showed one removal request and an accepted reply.
The automated run stopped during the post-check. No verified original
post-check was saved. The operator saw four items in the album and the
selected item in Recently Deleted.

Later read-only recovery found the deletion flag set, matching recorded
resources and different asset and master tags. Recovery did not check album
membership. The previous verifier required the master tag to stay unchanged.
That could explain the stop, but the original failed condition is unknown.
The four remaining items' metadata and manual restoration were not confirmed.
Preserve the stopped outcome and never repeat the request.

The revised [post-check rules](cloud-cleanup.md#inspect-saved-cleanup-and-recovery-records)
have synthetic coverage in `tools/cloud-probe/test_cloud_workflow.py`.
They have not been validated by another live removal. Review the accepted
reply with both tags changed alongside the changed-resource, missing-flag,
rejected-target and changed-album cases. Use synthetic fixtures only.

## Review boundaries

- Start with the Windows launcher and `tools/cloud-cleanup/prepare_review.py`.
  Reopen uses the local editor, retains the draft schema and checks all three
  published copies and both media roots. Only the operator should use real
  records. Use temporary synthetic fixtures for development.
- Inspect `review.py` and `review.js` for bearer authorization, numeric item
  indexing, no-store responses, lazy loading and selection behavior. The
  server checks preview bytes against the recorded hash and returns a resized
  JPEG without source metadata. Saved HTML stays media-free.
- Check that a cropped tile opens to the full frame, that a missing preview
  cannot be newly selected in the gallery and that prior choices survive
  reopening. Editing retires a saved draft immediately. No cleanup action
  is available in the editor.
- Video and Live Photo cards display stills. Badges reflect recorded resource
  types. They do not establish complete relationships or cloud coverage.
  Full-library scale and physical drive independence remain unverified here.

## Synthetic review check

From a configured checkout, run the focused tests.

```powershell
uv run --locked --project image-worker python -m unittest discover -s tools/cloud-cleanup -p test_prepare_review.py
```

Use the operator's feedback on recognition, selection clarity and reopening
to identify follow-up work. Keep private media, draft paths and review URLs
out of reports. No live sign-in or cleanup is needed for code review.
