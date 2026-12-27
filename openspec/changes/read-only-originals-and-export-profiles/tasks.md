# Tasks

## 1. Read-only photo folder

- [x] 1.1 Make the `snapshot` test helper also record modification times, permissions and hidden files, without an exception for the signature cache. Add `tests/test_originals.py` with the "Full pipeline" scenario, and verify that it fails on today's signature cache
- [x] 1.2 Move the Dedup signature cache to the app's cache folder, one file per photo folder, and verify that 1.1 passes and the signature tests in `tests/test_dedup.py` pass with the new location
- [x] 1.3 Make tier changes label-only by removing `_relocate_for_status`, and verify with tests that paths never change, and that counts and later Dedup and Rank runs follow the label
- [x] 1.4 Remove `/api/move-blurry`, `/api/set-auto`, `state['auto']`, the "Move blurry" button, the auto-move setting and `photo_file_organizer.py`. Replace the move tests in `tests/test_file_moves.py`, and verify that the removed routes return 404
- [x] 1.5 Refuse a photo folder that contains the app's settings or cache, and verify with a test that no run starts and the page shows the reason
- [x] 1.6 Add tests for a folder without write permission, a stopped run, an unreadable photo and folders left by earlier versions, and verify that the photo folder is unchanged in each
- [x] 1.7 Delete the unused `photo_ranking_engine.py`, and verify that nothing imports it and the full test suite passes
- [x] 1.8 Update `README.md`, `SECURITY.md` and the bundled read-me files for labels instead of moves, including how to move photos back, and verify that a search for `Blurred/` and `Duplicates/` finds only that explanation
- [x] 1.9 Remember tiers set by hand in the app's cache folder and apply them in later Cull runs. Verify with tests for a second Cull, a restart, a replaced photo and a damaged file, and that the photo folder is unchanged

## 2. Offline page

- [x] 2.1 Remove the map, its script, the `/vendor` route, `vendor/` and the Google Maps link, and show coordinates as text. Verify with a test that a photo with GPS data still reports its coordinates
- [x] 2.2 Remove the Ko-fi badge and limit the security policy to the local app. Verify with tests that the policy names no external host and the page contains no external URL
- [x] 2.3 Remove `vendor/` from `packaging/build.py` and from the checks in `packaging/smoke_test.py`, remove the entries of deleted files from `CHECKSUMS.txt`, and verify that the source bundle builds
- [x] 2.4 Remove the map from `README.md`, `SECURITY.md` and the bundled read-me files, and verify that a search for MapLibre and OpenFreeMap outside `docs/` finds nothing

## 3. Converting a photo

- [x] 3.1 Create `photo_export.py` with the two profiles and the conversion to an upright, resized JPEG. Verify size, quality, 4:4:4 and all eight orientations with tests
- [x] 3.2 Convert to sRGB from embedded profiles. Verify with tests for Display P3 colours, a missing and a damaged profile, CMYK, transparency and 16-bit greyscale
- [x] 3.3 Write only the sRGB profile as metadata. Verify with a test that marker texts in EXIF, GPS, XMP, IPTC and the comment are absent from the exported bytes
- [x] 3.4 Add full-size RAW decoding to `raw_loader.py` for export. Verify with tests for a large preview, a small preview, no preview and a preview without an orientation tag, and that analysis still uses the fast path

## 4. Exporting a selection

- [x] 4.1 Add the output folder check. Verify with tests for a missing folder, the photo folder, a subfolder, symbolic links, different letter case and the parent folder
- [x] 4.2 Export a list into a new numbered folder through temporary files with a check of each result. Verify with tests for names, order, exporting twice, exact copies, an unreadable photo and a full disk
- [x] 4.3 Make `/api/export` start a background export with progress, stop and results. Verify with tests for an unknown profile, a second export at the same time, stopping, and changes to weights or folder during a run
- [x] 4.4 Remove the Phone BG selection, its routes, controls and tests, and verify that its routes return 404 and the page no longer mentions it

## 5. Export controls

- [x] 5.1 Add the profile list, the output folder with a Browse button, and the metadata warning for Original files to the Rank step. Verify in the browser that the warning appears and that both choices are remembered after a reload
- [x] 5.2 Show progress, a Stop button and the result with failed photos. Verify in the browser with a folder that contains an unreadable photo
- [x] 5.3 Describe the export profiles and their known limits in `README.md`, and verify that the described steps match the page

## 6. Integration checks

- [x] 6.1 Extend `packaging/smoke_test.py` with a WhatsApp HD export of the JPEG, HEIC and RAW samples and an unchanged photo folder, including hidden files. Verify that it passes for the Mac bundle on Python 3.9
- [x] 6.2 Verify that the full test suite passes on macOS, Windows and Linux in GitHub Actions. **Windows and Linux passed there. macOS passed locally on Python 3.9, because no GitHub runner was available**
- [x] 6.3 **Skipped, not verified: no iPhone available.** On a copy of real iPhone photos, compare exports with the originals side by side, send a few through WhatsApp in HD, and record in `design.md` the received size and whether 4096 px and quality 88 should stay
