# Proposal

## Why

In Finish, only some photos of the TOP N have a suggestion, and they are spread over the whole gallery. **Review** goes through all of them one by one, but there is no way to see them side by side, or to look at only one kind.

## What Changes

- Two filter pills at the top of Finish, above the photos: **Crop suggested** and **Dark faces**. They have the names of the labels on the photos.
- Each pill is switched on and off on its own. With one on, Finish shows only the photos with that label. With both on, it shows the photos with at least one of the two. With none on, it shows the whole TOP N, as now.
- A photo leaves the filtered gallery when its label goes away, for example because the user accepted the crop. While the large view is open, the photo stays there.
- The large view and **Review** go only through the photos that are shown. If only one pill is on, each photo opens with that improvement.
- While a pill is on, the sidebar says how many photos are shown, for example "12 of 50".
- **The filters only change what is shown.** The TOP N, the ranks, the numbers of suggestions above the photos and the export stay the same: the export always has the whole TOP N.

Not in this change: filters for "Cropped", "Brightened" or "For coverage", filters in Rank, exporting only the photos that are shown, and numbers on the pills.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `finish-step`: Finish gets filters for photos with suggestions. The two requirements that say that Rank and Finish show the same photos get an exception for them.

## Impact

- **Code**: only the page in `photo_curator.py`. The answers of the app already say which photos have a suggestion.
- **Local API, saved data, `run`, dependencies**: no change.
- **Docs**: `README.md`, and `CHECKSUMS.txt` because `photo_curator.py` changes.
