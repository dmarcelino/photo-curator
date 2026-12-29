# Design

## Context

See `proposal.md` for the motivation. What shapes the approach, as of commit `25f4895`:

- The saved faces have their box and landmarks as fractions of the upright photo. So the app knows without opening a photo whether people are far away.
- Only faces are known, not bodies. A crop based on faces alone can cut off hands and feet, and people who look away.
- `measure()` in `curator/measure.py` takes a step with its own version and function, as for faces. The values are saved per content and reused.
- `curator/models.py` installs, checks and removes the files of an entry. Its texts only know people recognition.
- Tiers set by hand are rows in `mark` that belong to a photo in a folder. They follow a renamed photo and go when it is replaced.
- `export.convert()` makes a photo upright, converts it to sRGB and reduces it. For RAW files, `open_raw_for_export()` takes the embedded preview if it is large enough, and otherwise develops the file.
- The page builds the TOP N again whenever the weights, N or people change, without measuring anything.
- The saved data has format 2.

### What was tested before

A prototype of these rules ran on a folder of the owner with 424 photos. The owner judged the results.

| | |
|---|---|
| Photos with distant people, by the rule in decision 1 | 30 |
| Of these, with a suggestion in the shape of the photo | 18 |
| Without, because someone would be cut off | 11 |
| Without, because a body wasn't found | 1 |
| Different moments that the owner compared with the whole photo | 8 |
| The owner preferred the cautious crop (1.2 to 1.4 times) | 6 |
| The owner preferred a closer one (1.5 to 2 times) | 1 |
| Undecided | 1 |

Two of the eight photos were horizontal, and the owner wanted both of them vertical. In one of them, the prototype placed the person next to the main person right at the edge, which led to decision 5. So the vertical suggestions rest on few examples.

## Goals / Non-Goals

**Goals:**

- One function decides about suggestions, for the page and for `run`. It works on values only and opens no file.
- A wrong suggestion costs the user a look, and never a photo.
- An accepted crop shows the same part on the page and in the export.

**Non-Goals:**

- The best possible composition. The rules only avoid clear mistakes.
- Finding out whether the surroundings of distant people are intended. That is why the user decides.
- Bodies as a help for recognising people or for People Coverage.

## Decisions

### 1. Suggestions, and only for distant people

A photo is a candidate if its largest face is less than 8% of its height, and the main faces together span less than half of its width. Main faces are at least half as tall as the largest one. Faces under 40 pixels don't count, as in People.

The app only suggests. [Research at Google](https://arxiv.org/abs/2104.07608) trained a model to decide whether a photo needs another framing. It found 44% of those that did, with 30% false alarms. So this decision is much harder than finding a good crop.

*Alternative:* crop automatically and let the user undo it. Rejected for that reason. In an unattended run, nobody would notice a bad crop.

### 2. Bodies come from NanoDet

A new module, `curator/bodies.py`, finds people with NanoDet from OpenCV's collection, at the same fixed commit as YuNet and SFace: `object_detection_nanodet_2022nov.onnx`, 3,800,954 bytes, SHA-256 `4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186`, Apache 2.0. The pinned OpenCV 4.10 runs it. Of what it finds, only people are used, from a confidence of 0.35.

The measurement has the step `bodies:<model id>`, and the size of the upright photo and the boxes as fractions of it. It is made from the full-size photo, as in the prototype, and only for candidates. A lock lets one thread at a time use the network.

*Alternative:* YOLOX, also in the collection. It wasn't tested. It can replace NanoDet later, because the entry is as replaceable as the one for faces.

*Alternative:* estimate the body from the face. Rejected, because people sit, bend and stand behind others, and those without a visible face would be missed.

### 3. A pack of its own

`models install crops` and `models remove crops` handle an entry of its own. `models.py` gets the name and the install command from the entry, instead of the fixed texts about people recognition.

*Alternative:* add the file to the people pack. Rejected, because people recognition would then count as damaged for everyone who has it installed, until they install it again.

`models remove people` keeps the body data, and `models remove crops` deletes it. It says where people are in some photos, but it can't be used to recognise anyone.

### 4. How a crop is found

`curator/crops.py` gets the faces, the bodies and the size of the photo, and returns up to two crops. For each zoom, beginning with the closest, it tries positions on a fixed grid, drops those that break a rule, and takes the one closest to the wanted position. The first zoom with a valid position is the suggestion.

| | In the shape of the photo | Vertical |
|---|---|---|
| Zoom | 1.4, 1.35, 1.3, 1.25, 1.2 | 1.2, 1.1, 1.0 |
| Side to side | where the people are now, but between one and two thirds | see decision 5 |
| Height of the faces | where they are now, but between 25% and 42% from the top | the same |

- **Whole bodies:** the space beside each main person is at least 4% of the crop, 5% above and 3% below. If a body ends at an edge of the photo, the crop keeps that edge. A main face without a body means no suggestion.
- **Faces:** all faces of at least 40 pixels stay in, with 30% of their size around them.
- **Others:** a person who isn't a main person is either completely in the crop or completely out of it.
- **Direction:** if the main people clearly look to one side, there is more space on that side. The nose compared with the eyes shows it.
- **Size:** at least 2048 pixels on the longest side.

All these numbers are constants in one place. A zoom of 1.4 leaves half of the area. [GAIC](https://arxiv.org/abs/1909.08989), a known method for cropping, never goes below that either.

*Alternative:* a model that scores crops, such as GAIC. Rejected for now: there is no version for OpenCV, and the rules were good enough in the test.

*Alternative:* let a local language model choose. Rejected for now. In a test with similar photos, its choice often changed with the order of the photos, and it would need an exception from working offline.

### 5. People next to the main people

This only concerns the vertical suggestion, which leaves out most of the width.

Someone counts as next to a main person if they are at least 60% as tall, overlap at least half of that person's height, and the gap is at most half of that person's width. Their face doesn't have to be found. Only the main people have neighbours, not the neighbours themselves. Otherwise a crowd would become one group: in the prototype, that added up to six people.

The crop is centred on the main people and their neighbours together. If they don't fit with the space of decision 4, it is centred on the main people alone, and the neighbours are left out completely. If that is impossible too, there is no vertical suggestion.

### 6. Accepted crops are saved like marks

Format 3 adds the table `crop`, with one row per photo: a reference to `photo` that is deleted with it, and left, top, width and height as fractions of the upright photo. So a crop follows a renamed photo, goes when the photo is replaced, and doesn't apply to copies.

The box is saved, not which suggestion it was. New rules or another model never move a crop that the user has seen and accepted. If an accepted crop is not among the suggestions any more, it stays accepted and can be undone.

### 7. Where it runs

- **Page:** Rank gets the switch below People Coverage. With it, Rank looks for faces in all photos, as with People Coverage, and then for bodies in all candidates of the folder, not only in the TOP N. There are few candidates, and so the weights and N can still change the TOP N without measuring.
- **`run`:** `--suggest-crops` does the same. It checks both packs before it starts.
- Accepted crops are read whether or not the switch is on.

### 8. The page

- Cards in the TOP N have the label "Crop suggested" or "Cropped". A cropped photo has a cropped thumbnail.
- A line above the photos says how many suggestions there are, with a button "Review". It opens the first of them in the large view, where the arrows then go from one suggestion to the next.
- In the large view, the whole photo and its crops are next to each other, each with a button below it: "Keep whole photo", "Use this crop", "Use vertical crop". What applies now is marked, also in words. In a narrow window, they are below each other.
- "Original files" says that crops don't apply, if there are any in the TOP N.

`GET /api/crop` returns a small JPEG of a suggested or accepted crop, cached with the thumbnails. `POST /api/crop` gets the path and which suggestion to use, or none. The page can't send a box of its own, so the server only saves crops that follow the rules.

### 9. Exports

`export_photos()` gets `{path: box}`, read once at the start. `convert()` cuts out the box after making the photo upright and before reducing it.

A crop needs a larger source than a whole photo. For RAW files, the size that is asked for is therefore divided by the part that the crop keeps. A developed RAW file can show slightly more than the preview, on which the box was made. If their shapes differ by more than 1%, the preview is used, and the result has a note. So the user gets what the page showed, with fewer pixels.

Original files are copied as before. For each photo with an accepted crop, the result has the note that it wasn't applied.

### 10. What `run` reports

For each selected photo, the JSON document has `crop`: `accepted`, `suggested` or nothing. The counts and the message have the number of both. The saved run record has the same. Neither has boxes of people.

### 11. Tests without real people

As before: prepared faces and bodies, a fake detector and generated photos. The rules are tested with values only. One test compares the decoding of NanoDet's output with prepared numbers, so that no model file is needed.

### 12. Refined while implementing

- **Edges of the photo:** at an edge that the crop keeps, no extra space is needed. Someone within 1.5% of an edge counts as cut off by it, so that edge is kept.
- **One body for each main face:** if two main people are found as one body, there is no suggestion.
- **Others are strictly in or out:** the prototype accepted an overlap of 2% to 5%. So there can be fewer suggestions than in the prototype.
- **Vertical crops** have no additional space for the direction in which people look. They are centred, as decision 5 says.
- **Photos that OpenCV doesn't read upright** get no suggestion, because the faces and the box would be in another place than in the export. That concerns WebP files that have to be turned, photos that only say so in their XMP data, and RAW files with a preview that has to be turned but doesn't say so. The content decides, not the name of the file.
- **RAW files:** the 2048 pixels are counted in the image that was measured, which is usually the preview.
- **No longer suggested:** an accepted crop that isn't among the suggestions any more is shown next to them as "Your crop". After it was undone, it can't be chosen again.
- **Changed photos:** if a photo was changed after it was ranked, also during the export, the export has the whole photo, and the result says so.
- **The comparison** shows the whole photo and the crops as JPEGs of at most 1600 pixels, made with the same colour conversion as an export. The first try used the original for the whole photo. If a picture can't be loaded, the page tries again three times and then says so.
- **The large view** shows no scores next to a comparison if the window is less than 1300 pixels wide, so that the photos have more room.

### 13. Measured

`tests/benchmark.py` with the 250 generated photos of 12 megapixels, on the owner's Mac. Every photo got a prepared person who is far away, so bodies were looked for in all 250. In a real folder, that is a small part. The times are of one round.

| | First run | Second run |
|---|---|---|
| Rank with the search for faces, without bodies | 13.7 s | 0.1 s |
| Rank after that, with bodies in all 250 photos | 5.6 s, 250 photos decoded | 0.2 s, none decoded |
| Making the list for the page | 0.001 s | 0.001 s |

With the real model file, the boxes were right by eye for a sample picture of OpenCV with two players, 640×480, and the same after it was placed in a vertical photo.

## Risks / Trade-offs

- **[The surroundings were intended]** → The user sees both and decides. Nothing happens without that.
- **[The model misses someone, who is then cut off]** → Visible in the comparison. Documented as a limit.
- **[Someone holds or wears something that sticks out]** → The space around bodies helps a little. Also visible in the comparison.
- **[The rules come from one folder and one owner]** → They are cautious, and task 6.3 tries them on another folder.
- **[Vertical suggestions rest on two examples]** → The same task judges them separately. They can be switched off with one constant.
- **[Few suggestions in some folders]** → Intended. The page says how many there are, also if there are none.
- **[Rank takes longer the first time]** → Only with the switch. The search for faces is shared with People and People Coverage.
- **[An earlier version refuses the data after the upgrade]** → As with format 2. See the Migration Plan.

## Migration Plan

The upgrade to format 3 only adds an empty table. Tiers, ignored people, measurements and run records stay as they are.

An earlier version can't use the upgraded data. To go back, let it use another data folder with `PHOTOCURATOR_DATA`, or a complete copy of the data folder that was made before the upgrade.
