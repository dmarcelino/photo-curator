# Design

## Context

See `proposal.md` for the motivation. What shapes the approach, as of commit `06d0feb`:

- `curator/measure.py` measures a photo per step and reuses saved values. The table `measurement` has the key (identity, step) and a version, and takes any JSON.
- `Analysis` in `curator/pipeline.py` runs the steps. The page starts them in threads and shows them through `/api/run`, `/api/progress` and `/api/stop`.
- `images.imread_bgr` returns upright pixels for JPEG and HEIC, and by default at half size.
- `packaging/smoke_test.py` expects every check of `doctor` to be `ok`.
- The Mac bundle runs on Python 3.9 with OpenCV 4.10.

Tried with OpenCV 4.10 on Python 3.9, on a Mac with Apple silicon and with generated 12-megapixel photos:

| What | Median |
|---|---|
| Decoding at full size | 15 ms |
| YuNet at 1024 / 2048 / 3200 px on the long edge | 12 / 31 / 63 ms |
| SFace, per face | 8 ms |

These photos contain no faces, so this says nothing about how well the models work.

## Goals / Non-Goals

**Goals:**

- Replacing the models means one new entry and, if needed, one small adapter.
- The user can judge the models on their own photos, and nobody else needs to see them.
- The next change can use the groups for selecting photos without changing this part.

**Non-Goals:**

- A plugin system, a setting for choosing a model, or several models at once.
- Core ML, the Neural Engine or a GPU. CPU time is a small part of a run.
- Installing from the page, or including the models in the bundles.
- Lasting identities for people. The numbers on the page can change with the slider.

## Decisions

### 1. Three modules, and only one knows the models

| Module | Content |
|---|---|
| `faces.py` | what a face is, the model entries, and the adapter for YuNet and SFace |
| `models.py` | installing, checking and removing model files |
| `people.py` | grouping. No file access, no OpenCV, no import of `faces.py` |

An entry has an id, a version, its files (name, address, SHA-256, size, licence), the limits that belong to it (how alike, smallest face), and a function that loads it. A loaded model does one thing: it takes the pixels of a photo and returns faces, each with a box, five landmarks, a confidence and a vector of length 1.

`people.py` gets vectors, the photo of each face, and a limit. It works with vectors of any length.

Detector and recogniser form one entry, because the recogniser depends on the detector's landmarks. An entry for another recogniser can reuse the YuNet part.

*Alternative:* separate interfaces for detecting, aligning and recognising, as in the fork plan. Rejected, because there is only one implementation of each, and wrong combinations would be possible.

### 2. Face data is a measurement, with the model in the name of the step

The step is called `faces:<model id>`, for example `faces:yunet-2026may+sface-2021dec`, and has the entry's version. So models never share data, going back to an earlier one needs no new measuring, and the format of the database stays the same.

`measure()` gets the function that measures as an argument for this step. Everything else, such as noticing changed files and trying unreadable ones again, stays as it is. A photo without faces is saved as an empty list.

Boxes and landmarks are fractions of the upright photo. Vectors are saved as 32-bit floats in base64, about 1 KB per face.

### 3. The YuNet file from May 2026

OpenCV's collection has two current versions. Both work with OpenCV 4.10 and take the same time. The newer one is the collection's default and is made for changing image sizes.

The files are downloaded from a fixed commit of `opencv/opencv_zoo`, so the address always gives the same file:

| File | Bytes | SHA-256 |
|---|---|---|
| `face_detection_yunet_2026may.onnx` | 229,738 | `ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0` |
| `face_recognition_sface_2021dec.onnx` | 38,696,353 | `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79` |

Commit: `eb9f4f2d4b79b58e5513b5d25d5f0243a8357bf4`. The collection keeps large files in Git LFS, so they come from `media.githubusercontent.com`, without a redirect.

### 4. Detecting at two sizes

YuNet finds faces of about 10 to 300 pixels, according to its documentation. One size can't cover both a group in the distance and a close-up. The photo is decoded at full size and searched at 2048 px and at 640 px on the long edge. Overlapping results are merged, and the more confident one stays.

The least confidence is 0.9 and the overlap 0.3, OpenCV's defaults for YuNet. A photo is never enlarged for the search.

SFace then gets the face from the full-size photo, because small faces need every pixel. Faces with a shorter side under 40 px in the full-size photo are saved, but not grouped.

SFace runs through `cv2.dnn`, with our own version of OpenCV's alignment. OpenCV 4.10's class for SFace needs a file path, and OpenCV can't open paths with accents on Windows. This way it only gets the content that was checked. A test compares the vectors with those of OpenCV's class.

*Alternative:* the half-size decoding of the other steps. Rejected, because it halves the detail of distant faces and saves little time.

### 5. Grouping by average similarity

Each face starts as its own group. The two most similar groups are merged until no pair is alike enough. The similarity of two groups is the average over all pairs of their faces, so a chain of similar faces can't join two people. Two groups that share a photo are never merged. Equal similarities are decided by the order of the photo names and faces.

The most similar partner of each group is remembered, so a merge doesn't search all pairs again. NumPy is enough.

*Alternative:* comparing each new face with the groups so far, like Dedup. Rejected, because the result would depend on the order.

### 6. Start stricter than OpenCV's limit

OpenCV gives 0.363 as the similarity from which two faces are the same person, measured on a public test set. The app starts at 0.40, and the slider goes from 0.30 to 0.60. Two merged people are worse than one person split in two, because later someone could be missing from an album without any sign of it.

The owner's test on 424 of their own photos (task 6.3) supports this. Going down from 0.40, nothing merged at 0.38. From 0.36 to 0.34, three pairs of rows merged that turned out to be different people, the first at 0.36. So 0.40 stays.

The owner considers YuNet and SFace good enough. Their weakness in this test was faces that are only partly visible, see decision 7.

40 px is still a starting value without evidence of its own: that folder had no smaller faces.

### 7. People is a fourth tab, not a step of God Mode

It reads all photos of the folder and doesn't depend on Cull or Dedup, so it can run at any time. It becomes part of the normal run when the selection uses it.

The worker keeps the faces in `state['people']`, so moving the slider only runs the grouping. `/api/people` takes the limit and returns the rows. `/api/people/problem` says whether the models are missing or damaged, so that opening the tab can explain it. Groups are numbered by number of photos, then by the first photo's name.

The view has four parts: people in several photos, people in one photo, faces that are only partly visible, and faces that are too small to compare.

The third part exists because of the first test on real photos. SFace often doesn't recognise a face that is cut off by the edge of the photo, and can find cut-off faces of different people alike. No limit solves that: before such a face joined the right person, different people were merged. A group with only cut-off faces is therefore not shown as another person. The grouping itself doesn't change, because most cut-off faces do end up with a completely visible one.

A face counts as cut off if the distance to the edge is at most 5% of its own width or height. The box of a cut-off face can end just before the edge, so 0% misses some. In that test, every value from 2% to 10% gave the same groups. It follows from the saved box, so no photo has to be measured again.

### 8. Face thumbnails

`/api/face` takes a photo's path and the number of a face, with the same path check as the other image routes. The first request for a photo cuts out all its faces, because decoding is the slow part. They are kept in a folder of their own in the temporary thumbnail folder, so that they can be deleted separately.

### 9. Installing

`models install people` downloads with Python's `urllib` to a temporary name in `models/` in the data folder, compares size and SHA-256, and then renames the file. `--from FOLDER` copies from a folder instead, for computers without a network connection or with a proxy that gets in the way.

The files are also checked each time a model is loaded, which takes a fraction of a second. OpenCV then never opens a file that isn't the expected one.

### 10. Removing

`models remove people` deletes the files, all measurements whose step starts with `faces:`, and the folder with face thumbnails. SQLite normally leaves deleted content in its file until the space is used again, so the deletion runs with `secure_delete`, writes the file anew with `VACUUM`, and then empties the write-ahead log. `secure_delete` alone isn't enough: in a trial, 15 of 8,739 pieces of vectors were still in the file, from rows that had been replaced earlier. With `VACUUM` there were none.

This command is needed because the documented way to delete saved data, deleting the data folder, would also delete the manual marks.

### 11. Tests without faces of real people

The repository allows no photos of people. Tests use a fake model that returns prepared faces and vectors, which also shows that a model can be replaced. A test with the real models runs only where they are installed. It checks that they load, accept unusual photo sizes, find a drawn face as a close-up and at a smaller size, and return vectors of the right length. Tests of the installation use a local server and small files.

No automatic test can say how well people are told apart. That is the owner's test.

## Measurements

On the same Mac as above, with Python 3.9.

Grouping 5,000 prepared faces (task 3.2) takes 0.2 to 0.4 seconds and about 110 MB, for 40 to 4,000 people and more or less similar faces.

People for the 250 generated 12-megapixel photos (task 6.2), with `tests/benchmark.py --models`:

| Run | Time | Photos decoded |
|---|---|---|
| First | 16.7 s | 250 |
| Second | under 0.1 s | 0 |

These photos have no faces, so the time for SFace, about 8 ms per face, comes on top. For comparison, the first run of Cull, Dedup and Rank together takes 20.6 s.

## Risks / Trade-offs

- **[SFace mixes up children or relatives]** → The People view shows this before anything depends on it. AuraFace is the next candidate. It has a 261 MB file, and has not been tried with OpenCV.
- **[Two real people in a mirror, a poster or a photo on the wall]** The same person can appear twice in one photo, and is then shown as two people. → Accepted.
- **[Sideways RAW photos]** A RAW preview without an orientation tag is read sideways, as in the other steps, and its faces may be missed. → Documented. The export already has the code to fix this later.
- **[Very large folders]** Grouping compares all faces with each other: 5,000 faces need about 100 MB, 10,000 about 400 MB. → Fine for albums. The task list measures 5,000 faces.
- **[Face data is sensitive]** → Private data folder, nothing in exports, a command that deletes it, and a clear description in `SECURITY.md`. A damaged database that was kept aside can still contain face data, and the description says so.
- **[OpenCV's collection moves or removes the files]** → `--from FOLDER`, and the checksums make any other source safe.
- **[Unclear training data of SFace]** → The app doesn't distribute the file. Including it in a bundle needs the owner's decision.

## Migration Plan

Nothing to convert. An earlier version of the app ignores the face data and the model files. Before going back for good, `models remove people` deletes both.
