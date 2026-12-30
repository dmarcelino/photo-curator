# Tasks

Checks in the browser use generated photos and the fake models of the tests, and never a folder with real photos.

## 1. Filters in the gallery

- [x] 1.1 Decide in one place whether a photo has an open suggestion for a crop or for its brightness, and use it for the labels and the numbers. Give the gallery of Rank and Finish its own list of shown photos (decision 2). Verify in the browser that nothing changes yet: labels, numbers, opening a photo, accepting, undoing, removing and restoring in Finish, and the same without improvements in Rank
- [x] 1.2 Add the two pills to the filter bar in Finish, with `aria-pressed`. Verify in the browser with photos that have only a crop, only dark faces, both and none: each pill alone, both, and none, the order and ranks, the keyboard, both themes, a narrow window, and no pills without a ranking or in another step
- [x] 1.3 Show "12 of 50" in the sidebar while a filter is on, and the message if no photo is left. Verify in the browser after accepting the last suggestion, with the improvement switched off, before a search, and after removing all photos. Verify that the numbers of suggestions and the export button stay those of the whole TOP N, and that an export has all of its photos
- [x] 1.4 Keep the filters between the steps and during a search, and switch them off when Cull, Dedup or Rank starts. Verify in the browser by going to Rank and back, with another weight and N, with a search that runs while a filter is on, with another folder, and with God Mode
- [x] 1.5 Describe the filters in the section "Finish and export" of `README.md`, also that the export has the whole TOP N. Verify each statement against the running page

## 2. Large view and review

- [x] 2.1 Let the large view and **Review** go only through the shown photos, and keep a photo that was just decided until the view is closed. Verify in the browser with each filter: the arrows, accepting and undoing, removing and restoring, removing the last photo, and that closing the view shows the right gallery
- [x] 2.2 Open photos with the improvement of the filter if only one is on (decision 4). Verify in the browser for a photo with both kinds: from the gallery and in a review, forwards and backwards, with each filter, both and none, and that the review still asks about both kinds
- [x] 2.3 Update the steps for reviewing in the sections "Crop suggestions" and "Brighter faces" of `README.md`. Verify each statement against the running page

## 3. Integration checks

- [x] 3.1 Update `CHECKSUMS.txt`. Verify that `shasum -a 256 -c CHECKSUMS.txt` and the full test suite pass, and that the browser console has no errors in any step
