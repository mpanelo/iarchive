# Gallery review handoff

The operator reported that the five-item preparation captured 21 resources
(21,952,452 bytes) and ended without removal. Generated filenames made the
old review hard to use. All five cards listed JPEG previews. The new gallery
has been exercised with synthetic media only. The operator will assess the
private album separately using [local reopen](cloud-cleanup.md#reopen-a-saved-draft).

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
