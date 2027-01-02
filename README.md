# 📸 Photo Curator

<img width="1503" height="744" alt="Photo-Curator-header" src="https://github.com/user-attachments/assets/7c3a22ff-b035-4feb-8d13-07f26dbf1879" />
<img width="2752" height="1536" alt="Automated_Photo_Culling_Workflow" src="https://github.com/user-attachments/assets/d6092dc5-b13e-469f-bdcb-9f03c7c7d223" />

**v8.0** · A local, browser-based tool for culling and ranking large photo libraries. Point it at a folder of **JPEG, PNG, HEIC or RAW** files (Canon CR2/CR3, Nikon NEF, Sony ARW, DNG and more) — and it walks you through four steps — **drop the blurry ones, collapse burst duplicates, surface your best shots, and finish and export them** — all running entirely on your own machine. Nothing is ever uploaded anywhere.

Built for photographers who come home from a trip with a few thousand frames and want the keepers fast.

<p align="center">
  <img src="https://img.shields.io/badge/pipeline-Cull%20→%20Dedup%20→%20Rank%20→%20Finish-blue" alt="pipeline: Cull → Dedup → Rank → Finish">
  <img src="https://img.shields.io/badge/RAW-CR2%20·%20CR3%20·%20NEF%20·%20ARW%20·%20DNG%20%2B%20more-8a2be2" alt="RAW support">
  <img src="https://img.shields.io/badge/HEIC-iPhone%20·%20HEIF%20·%20HIF-0d9488" alt="HEIC support">
  <img src="https://img.shields.io/badge/needs-Python%203.14-blue" alt="Needs Python 3.14">
  <img src="https://img.shields.io/badge/runs-100%25%20local-16a34a" alt="100% local">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License">
</p>

> **Photo Curator is free and open source.**

---

## Contents

- [Why Photo Curator](#why-photo-curator)
- [What's new in v7.0 — HEIC / iPhone photos](#-whats-new-in-v70--heic--iphone-photos)
- [RAW support (since v6.0)](#raw-support-since-v60)
- [Features](#photo-curator-features)
- [Install](#install)
- [Run](#run)
- [Workflow](#workflow)
- [People](#people)
- [People Coverage](#people-coverage)
- [Crop suggestions](#crop-suggestions)
- [Brighter faces](#brighter-faces)
- [Command line](#command-line)
- [How it works](#how-it-works)
- [Platform notes](#platform-notes)
- [License](#license)

## Why Photo Curator

A long shoot leaves you with thousands of near-identical frames, blurred misfires, and a handful of genuine keepers buried in the middle. Going through them by hand is slow and easy to get wrong. Photo Curator does the first ruthless pass for you — in seconds per hundred photos — and **leaves every decision reversible**. Your photo folder is only ever read: nothing in it is moved, changed or deleted, and your files never leave your computer.

## 🆕 What's new in v7.0 — HEIC / iPhone photos

Photo Curator now reads **HEIC/HEIF** straight from an iPhone import — no conversion step, no detour through Photos:

- **Formats** — `.heic`, `.heif` and `.hif` (iPhone and Android stills, plus Canon/Sony HEIF), decoded by [`pillow-heif`](https://pypi.org/project/pillow-heif/) (libheif). EXIF — date, lens, GPS, orientation — comes through exactly as it does for JPEG, so burst timing works unchanged.
- **A HEIC filter chip** in Cull sits next to *All types · RAW only · JPG only*, and every HEIC card carries a teal **HEIC** tag.
- **Browser-safe display** — only Safari renders HEIC natively, so the large view is a JPEG copy, as for all other formats (at most 2560 pixels on the longest side, cached). Your `.heic` files are never modified.
- **Mixed folders just work** — a card or folder holding JPEG + HEIC + RAW is culled, deduped and ranked in one pass, and every card is tagged with its real format (HEIC, CR2, PNG, TIFF…).

**Full format list:** JPEG · PNG · HEIC / HEIF / HIF · TIFF · BMP · WebP · every RAW format LibRaw reads. PNG, TIFF and BMP carry no EXIF, so those frames get no capture time or location — dedup falls back to hash-only clustering for them, everything else works the same.
- `pillow-heif` is in `requirements.txt`; without it the app keeps working and says so in the sidebar.

## RAW support (since v6.0)

Photo Curator also curates your **RAW files** alongside JPEGs:

- **Formats** — Canon **CR2/CR3**, Nikon NEF, Sony ARW, Adobe DNG, Fuji RAF, Olympus ORF, Panasonic RW2, Pentax PEF and more (anything LibRaw reads).
- **Fast by design** — instead of demosaicing every file, the full-size JPEG preview your camera embeds in each RAW is used for thumbnails, analysis and on-screen display. EXIF (date, lens, GPS, orientation) comes along with it. Files without a usable preview fall back to a half-size RAW develop.
- **Shoot RAW+JPG?** Two tools keep pairs under control:
  - **Cull filter chips** — view **All types · RAW only · JPG only**; every card carries a **RAW** (purple) or **JPG** (gray) tag. The filter carries into Dedup and Rank, and the app tells you when only one format continues.
  - **RAW+JPG pair setting** (Dedup panel) — collapse same-frame pairs (`IMG_0001.CR2` + `IMG_0001.JPG`) to one file before deduping: keep both, keep RAW, or keep JPG. Applies in Rank too, so no more duplicate keepers. If you change this setting or the file type after Dedup, Rank uses what Cull kept instead, or all photos if you skipped Cull, and Rank and Finish ask you to run Dedup again.
- **Originals stay originals** — the *Original files* export copies the untouched RAW file, never a converted preview.
- Powered by [`rawpy`](https://pypi.org/project/rawpy/) (LibRaw). It's in `requirements.txt`; without it the app keeps working JPEG-only and says so in the sidebar.

## Photo Curator Features

## 1. Cull
- **1 · Cull** — flags out-of-focus shots using a *contrast-normalized* sharpness measure, so genuinely soft frames are caught while low-contrast-but-sharp shots (haze, night, big skies) are kept. Sorts into **Sharp / Soft (recoverable) / Blurry**, with a one-click tier toggle on the badge of every photo. Filter by **RAW / JPG** when you shoot both. **Blurry is only a label**: Dedup and Rank leave those photos out, and the files stay where they are. Tiers you set by hand are remembered, also after a restart or when you rename the photo.

<div align="center"><img width="800" height="450" alt="PhotoCuratorv3 4-ezgif com-video-to-gif-converter" src="https://github.com/user-attachments/assets/aa7b4452-f6ba-497c-8ed6-b31748a7e068" /></div>

### Choosing dates

A memory card often has photos of several occasions. After you choose a folder, Cull reads when its photos were taken, and shows a slider with two handles for the start and the end. **Photos outside these dates are skipped completely**: they are not measured, compared, scored, searched for people or selected, as if they were not in the folder. What is saved about them is kept.

- **Sessions:** the slider has one stop for each session. A new session starts after more than two hours without a photo. So you can select only the lunch or only the dinner of the same day, and a party past midnight stays in one piece. A bar shows how many photos each session has. If there is only one session, there is no slider.
- **Exact times:** the two fields below show the start and the end, and you can type others, for example if two sessions are less than two hours apart. Both minutes belong to the range.
- **Photos without a date** belong to the full range only. As soon as you leave out other photos, they are left out too. Cull says how many photos are in the range, and how many have no date.
- **Start** applies the dates. Until then, the photos on the page stay as they are. You don't have to wait for the slider: while the dates are still being read, a step works on all photos.
- **The other steps** use the dates of the last complete Cull of this folder, and show them. If you change the dates afterwards, they say so and name the step to run again. If you never ran Cull, Dedup and People use the dates that are selected, and Rank uses those of Dedup, or the selected ones if you never ran Dedup either.

Good to know:

- The time is the one that the camera recorded. If its clock was wrong, or if two cameras differ, the sessions are wrong too: check the times, and type others if needed. The date of the file never counts, because copying can change it.
- The slider is about the folder you chose, without its subfolders. If a card has your photos in several folders, such as `100CANON` and `101CANON`, choose the dates in each of them.
- Another folder, or a restart, begins with the full range again.

## 2. Dedup
- **2 · Dedup** — global perceptual-hash clustering collapses burst sequences to a single frame. EXIF capture-time tightens burst detection, ORB feature-matching prevents distinct scenes from being wrongly merged, and the **sharpest** frame of each group goes on to Rank, labelled **"Best of N"** (so you can see how many near-duplicates it stood in for). Frames with no near-duplicate are labelled **"Original"**. The **RAW+JPG pairs** setting collapses same-frame format pairs before clustering. Matching is vectorized and every photo is measured only once, so big cards stay fast.

<img width="2157" height="963" alt="Dedup-Japan" src="https://github.com/user-attachments/assets/a7a7eb2d-f68e-4ec0-9b0b-efc50769c0b2" />

## 3. Rank and find TOP Photos
- **3 · Rank** — scores each photo on composition, lighting, focus, color, and contrast, then shows your **TOP N** with a per-photo hexagonal radar chart and a TOP-N average "metric profile". Ranking shows live per-photo progress with **percentage, elapsed time, and ETA**. Rank doesn't look for similar photos itself: if you skip Dedup, several photos of one burst can be in the TOP N.
<div align="center">
<img width="800" height="450" alt="PhotoCuratorv3 4-ezgif com-video-to-gif-converter (2)" src="https://github.com/user-attachments/assets/1a5a205a-9358-4422-9da4-c1d1e64e3416" />
</div>

<img width="2855" height="1866" alt="Rank view" src="https://github.com/user-attachments/assets/bc403303-2edf-4a48-9f25-27502627416f" />

<img width="3550" height="1497" alt="SCR-20260531-sxoh" src="https://github.com/user-attachments/assets/f63464b1-02d2-4bb6-8db1-72b4c861f5b5" />


<img width="2139" height="954" alt="Rank radar" src="https://github.com/user-attachments/assets/2499032b-35da-4823-8d01-0efee29c7b58" />

## 4. Finish and export
- **4 · Finish** — shows the same **TOP N** as Rank, and has everything that happens to these photos: [suggestions for closer crops](#crop-suggestions) and for [brighter faces](#brighter-faces), if you switch them on, and the export. You can go back to Rank at any time, for example to change a weight: no photo is scored again, and Finish shows the new TOP N. If you use suggestions, press **Start** again for the photos that are new in it. **✕ Remove** takes a photo out of the selection: in Rank, the next photo takes its place, and in Finish, nothing does, so you have one photo less. A removed photo [stays removed](#including-and-removing-photos), also when you press **Start** in Rank again: then the next photo takes its place in Finish too. **restore all** in the sidebar brings all removed photos back.

Finish needs a ranked folder. If you run Cull or Dedup again, or choose another folder, run Rank again first. If you only change in Cull whether a photo is kept, both steps still show the TOP N, with a note that it can be out of date. They also say so if you stopped Rank before all photos were scored.

To see only the photos with suggestions, use the filters above the photos: **Crop suggested** and **Dark faces**. Each one shows the photos with the label of the same name. With both on, you see the photos that have at least one of the two. A photo leaves the filtered gallery when it loses that label, for example because you accepted its crop. **The filters only change what you see:** the ranks stay the same, and the export always has the whole TOP N. While a filter is on, **Showing** in the sidebar says how many photos you see, such as 12 of 50. The filters stay on when you go to another step and come back, and are off after you start Cull, Dedup or Rank.

Next to the filters, **By rank** and **By date** set the order of the photos in Finish. By rank, the best photo comes first. By date, the oldest one does, and photos without a date come last. One of the two is always on. Like the filters, the order only changes what you see: each photo keeps its rank, Rank stays in the order of the ranks, and the export is the same. Your browser remembers the order, also after a restart of Photo Curator.

To export:

1. Choose a **Profile**.
2. Leave **Output folder** empty to export to your Downloads folder. Or choose another one with **Browse…**, or paste a path. It must exist and lie outside your photo folder.
3. Press **Export**. The button says how many photos that are. You can go on working while it runs, also in the other steps, or press **Stop export**.

| Profile | What you get |
|---------|--------------|
| **WhatsApp HD** (default) | The [crops](#crop-suggestions) and [brighter versions](#brighter-faces) you accepted apply. JPEGs of at most 4096 pixels on the longest side, at quality 88 with full colour detail (4:4:4), converted to sRGB. Location, camera details, comments and all other metadata are removed. Smaller photos are not enlarged. |
| **Original files** | Exact copies in their original format, RAW and HEIC included. They are never cropped or brightened, and the result says so for each photo for which you accepted that. ⚠️ They keep the GPS location and all other metadata. |

Every export goes to a new folder. In Downloads, it has the date: `2026-12-29_Photo_Curator_Photos`. In a folder that you chose, it is named after your photo folder and the profile, such as `Christmas - WhatsApp HD`. The next one gets a number, such as `Christmas - WhatsApp HD 2`, so earlier exports are never touched. File names start with the rank: `001_IMG_1234.jpg`. With **Keep original file names**, they are the names of your photos instead, such as `IMG_1234.jpg`, and so no longer sort from the best photo to the worst. If two photos would get the same name, for example `IMG_1234.CR2` and `IMG_1234.JPG` in WhatsApp HD, the better ranked one keeps it, the other one gets a number, such as `IMG_1234 2.jpg`, and the result says so. When it is done, the panel shows where the photos are and names any that failed, with the reason. The browser remembers your profile, your output folder and whether you keep the original file names. To use Downloads again, empty the field. If the remembered folder is gone, Photo Curator says so and empties it for you. If your browser saves its downloads somewhere else, Photo Curator doesn't know that, and uses the Downloads folder of your system.

**Known limits of WhatsApp HD**

- WhatsApp compresses photos again when it sends them, so choose **HD** there too.
- Photos that mark Adobe RGB only in their EXIF, without an embedded colour profile, are treated as sRGB and can look dull. Some cameras do this. The same goes for HEIC files that describe their colours without a profile.
- HDR photos are exported as their standard version, without the HDR layer.
- A RAW file whose embedded preview is too small is developed from the sensor data. It can look different from the camera's own JPEG, and the result says so. A crop needs this more often, because it only uses a part of the preview. If the preview has another shape than the sensor data, a crop is always taken from the preview, so that you get the part you saw, and the result says that it has fewer pixels.

## 📍 Photo EXIF & Location Data - (new since v3.7)

(new since v3.7) — full photo context in one glance. The lightbox Details panel shows EXIF info (camera, lens, aperture, shutter, ISO), date & time, and the exact GPS coordinates as plain text — for RAW files too, read from the camera's embedded preview. There is no map, because a map service would learn where your photos were taken.

## ⚡️God Mode

- **⚡ God Mode** — one button runs the whole pipeline automatically: **Cull → Dedup → Rank**, advancing through each stage and landing in **Finish** with your ranked TOP N. If you switched [crop suggestions](#crop-suggestions) or [brighter faces](#brighter-faces) on, it looks for them too. It accepts none of them and exports nothing: review the result, and then [export](#4-finish-and-export) it. If a step fails, it stops there and says which step it was and why.

- **Built for big libraries** — live preview (newest first) with pagination for huge sets, per-stage progress with elapsed time and **ETA**, EXIF-orientation-correct thumbnails, light/dark theme, and a lightbox with arrow-key review.

<img width="2151" height="953" alt="Library view" src="https://github.com/user-attachments/assets/d42867cb-1b99-4966-8e5e-1693e97a1c25" />

## Install

Packages of this version are not published yet, so Photo Curator runs from source: get it from this repository with **Code → Download ZIP** or `git clone`, and run the commands below in its folder.

### 🛠️ Run from source

Needs **Python 3.14**, the version that it is tested with. On a Mac, it also needs **macOS 15** or newer. With an Intel processor, `rawpy` has no ready-made package, so the command below may fail or take long.

```bash
pip install -r requirements.txt -c packaging/constraints.txt
```

> RAW support comes from `rawpy` and HEIC support from `pillow-heif` (both in `requirements.txt`). If your setup is older and has no RAW or HEIC support, run the command above again. Without either one Photo Curator keeps working on the remaining formats and shows a notice in the sidebar.

## Run

```bash
python photo_curator.py
```

Then open <http://127.0.0.1:5018> (note 50 mm, F1.8 in the port) in your browser. Pick a folder (or paste a path), choose a step, and press **Start**.

If you reload the page or open it in a second window, it shows the folder you chose with **Browse** or started a step for, the settings of all steps, and the last TOP N of that folder, without the photos you removed. If you started Cull or Dedup again since, run Rank again first. It also follows a step that is running; if that was part of God Mode, the next steps don't start. Only the [selected dates](#choosing-dates) start anew. Once you close Photo Curator, it forgets all of this.

## Workflow

A typical pass on a full card is **Cull → Dedup → Rank → Finish** in order — each step feeds its survivors to the next, so your TOP N has no blurry photos and only the best one of similar photos. Rank scores those first. Once your TOP N is final, it also scores the photos that were left out, so that they are known if you change your mind; you can stop it then without losing the ranking.

If the folder has photos of several occasions, [choose the dates](#choosing-dates) in Cull first. All steps then only work on those photos.

### Including and removing photos

Sometimes you know better: a photo is blurry but the only one of a moment, or it is sharp and you don't want it.

- **☆ Include** in the large view of a photo, or the key **I**, selects the photo whatever Photo Curator thinks of it. You can do this in every step and in People. Its card then says **★ Included**. Press it again, and Photo Curator decides again.
- **✕ Remove** in Rank and Finish takes a photo out of the selection.

An included photo is always handed on and selected:

- Cull hands it on if it is blurry, also if you marked it blurry by hand. Its tier stays what it is.
- Dedup keeps it in place of the best photo of its group. If you include two photos of one group, it keeps both.
- Rank selects it if its score is low, and [People Coverage](#people-coverage) never exchanges it for another photo.

Included photos are part of the TOP N, at their place by score: with TOP 10 and three included photos, seven others are selected. If you include more photos than TOP N, all of them are selected and no others, and Rank says so.

**The filters you set yourself still count:** the file type, the RAW+JPG setting and the [dates](#choosing-dates). Rank says which included photos they leave out, and why: the first three by name, and how many more there are.

- A photo that Rank didn't take last time, for example a blurry one, joins when you press **Start** in Rank again. Until then, Rank and Finish say that the TOP N can be out of date. If Cull hands on another photo because of it, Rank then builds on Cull and asks you to run Dedup again, as after a tier that you set by hand.
- Including and removing exclude each other: what you did last counts.
- Photo Curator remembers both for this photo folder, also after a restart and when you rename a photo, and [`run`](#command-line) follows them. If you edit a photo, nothing is decided about it any more.
- To undo: press **★ Included** again, or **restore all** in the sidebar of Rank and Finish for the removed photos.

In a hurry? Press **⚡ God Mode** to run them automatically and jump straight to your ranked TOP N in Finish. Either way, **your photo folder is never changed** — every decision is a label that you can undo.

To be faster, Photo Curator measures several photos at the same time: half as many as your computer has processor cores, and at most eight. That needs more memory while it works: with photos of 40 megapixels, about 2 GB with four at a time and 3 GB with eight, on the Mac where it was measured. The **WhatsApp HD** export works the same way, and needs up to about 5 GB with eight such photos at a time. Copies of **Original files** are made one by one, because that is faster.

When the ranking looks right, go on to **Finish**, choose an export profile, and press **Export**. See [Finish and export](#4-finish-and-export).

### Your photo folder is read-only

Photo Curator never creates, changes, moves or deletes anything in the folder you pick. Its [data](#where-your-data-is), thumbnails and settings live elsewhere, so it refuses a folder that contains them, such as your whole home folder. Pick a more specific one.

**Coming from an earlier version?** Earlier versions moved photos into `Blurred/` and `Duplicates/` inside your photo folder, and wrote exports to `TOP_N/` and `PhoneBG/` there. Those folders stay as they are, and Photo Curator doesn't look inside them. To include the moved photos again, drag them back into the photo folder with Finder or Explorer. If a photo with the same name is already there, keep both: they may be different photos.

## People

The **People** tab shows who is in which photos of a folder. It is separate from the four steps: it can run before or after any of them, but not while Cull, Dedup, Rank or Finish runs, and none of them starts while People runs. It looks at every readable photo in the [dates](#choosing-dates) of Cull, also blurry ones and duplicates, and changes nothing in Cull, Dedup, Rank, Finish or God Mode. Only if you switch [People Coverage](#people-coverage) on does the selection take people into account.

- **In several photos** — one row per person, with those in the most photos first. Select a face to open its photo, or **Show all** if a row is too long for the window. Above the people, **By rank** and **By date** set the order of the faces in each row. The rows themselves stay as they are. By rank, the face from the photo with the best score comes first, and photos without a score come last. The weights of Rank count for that. By date, the face from the oldest photo comes first, and photos without a date come last. If you ranked this folder, the order is by rank until you change it. If you didn't, it is by date, and **By rank** can't be chosen. Your browser remembers this order too, apart from the one of Finish.
- **In one photo** — people who were not recognised in another photo.
- **Ignored** — people you chose to [ignore](#ignoring-people), if there are any.
- **Only partly visible** — faces at the edge of a photo that are not alike enough to one that is completely visible. A cut-off face is often not recognised, so it can be of a person above.
- **Too small to compare** — faces under 40 pixels, often in the background.

**How alike faces must be** changes the groups at once, without looking at the photos again. When in doubt, Photo Curator shows one person as two instead of merging two people. If one person has several rows, move the slider to the left; if a row has different people, move it to the right.

People have no names. Photo Curator doesn't guess names, ages or relationships, and doesn't connect people from different folders. The numbers, such as *Person 3*, can change when you move the slider, ignore someone or add photos.

### Ignoring people

Other guests in a restaurant and passers-by are recognised too. Select **Ignore** next to a person, or below a face in *In one photo*, and [People Coverage](#people-coverage) selects no photos for them and doesn't list them as missing. Their photos are not excluded: they can still be selected for their score or for someone else. Nothing else changes, and **Undo** takes it back.

An ignored person stays in their place, dimmed, until the view is loaded again, for example when you move the slider or change tabs. Then they are in the section **Ignored**, still with **Undo**.

- **When someone counts again:** a person is ignored only while you ignored every face in their row. If another face joins it, because you moved the slider or added photos, they count again, and the row says, for example, *4 of 5 faces ignored*. Select **Ignore** again if that is right.
- **One person with two rows** has to be ignored in both. Or move the slider to the left first, until they have one row.
- Photo Curator remembers whom you ignore in this photo folder, also after a restart or when you rename a photo. If you edit a photo, the faces in it are no longer ignored. In other folders, nobody is ignored because of it.

### People Coverage

The TOP N has the photos with the best scores, so someone who was there can be missing from it. With People Coverage, Photo Curator selects photos so that everyone it recognises appears. Move the slider **Photos of each person** in the Rank step to choose in how many photos, from 1 to 10. It works for any gathering, and also in God Mode. At 0 it is off, which is the default. It needs [people recognition](#installing-it).

The number is what Photo Curator aims for, not a limit: someone in many good photos can appear more often, and someone with fewer suitable photos, or if there are not enough places, less often. With 1, it only tries not to leave anyone out, and more places are left for the best scores. The higher the number, the fewer those are.

1. **Everyone once.** Photos that show the most people who are still missing come first. If there are not enough places, people in several photos come before people in only one.
2. **Similar photos** count once. Another photo of a group can represent it if it shows more people, and a second one is only added for someone who would be missing otherwise.
3. **Everyone once more**, if you chose 2 or a higher number: a second photo of everyone, then a third one, and so on up to your number, as far as there are suitable photos and places.
4. **Tidying up.** Photos that nobody needs any more are dropped, and others are replaced by better ones that show the same people.
5. **The other places** go to the best scores. Photos of people who appear less often than average are slightly preferred, by at most 5 of 100 points.

Photos that were chosen this way have the label **For coverage**. Above the photos, Rank and Finish say how many people appear, and from 2 on also how many of them appear at least that often. They show a face of everyone who doesn't appear at all, with the reason: no place left, their only face is blurred, you left out their photos, you removed them in Finish, or a photo couldn't be read. Select the face to open the photo. **Keep TOP N**, the weights, **Photos of each person** and **✕ Remove** in Rank change the selection at once, and so do **How alike faces must be** and **Ignore** in People. If you ignore people, they also say how many, and show a face of each.

- **Run Dedup before Rank**, as God Mode does. Without it, each photo of a burst counts as another appearance.
- **"At least 3 times"** can be fewer people than you would count yourself, because similar photos count once, and photos in which someone's face isn't sharp enough don't count for them.
- A photo counts for someone only if their face is sharp enough, whatever the rest of the photo is like. So a photo that Cull calls blurry can be chosen if a face in it is sharp. For someone in several photos without a sharp face, the least blurred one is used and labelled **Blurred face**.
- Photos that you marked blurry by hand, removed or left out with the file type or the RAW+JPG setting are never chosen.
- The first time, Rank takes longer, because it looks for faces in all photos. Until that is done, the page shows the photos with the best scores.

On the command line, give the number after `--people-coverage`. Without one, it means 2. `--alike` is the slider of the People view:

```bash
python3 -m curator run ~/Pictures/Christmas --people-coverage 3
python3 -m curator run ~/Pictures/Christmas --people-coverage
python3 -m curator run ~/Pictures/Christmas --top 30 --people-coverage 1 --alike 0.45
```

Put the photo folder first, as here. Directly after `--people-coverage`, it would be read as the number, and the command stops with a message.

`run` also ignores the people you [ignored](#ignoring-people) on the page for this folder. To change whom, use the page. The result says how many people were found, covered, not covered and ignored, and how many appear at least as often as you chose. It also says which photos were chosen so that everyone appears, but not who is in them or which photos show someone you ignore.

**Known limits**

- It can only cover people it recognises. Someone whose face is never found, is too small or is only partly visible can still be missing.
- Strangers count too, until you [ignore them](#ignoring-people). One person who was recognised as two needs places for both, and more of them with a higher number, unless you move the slider in People.
- Closed eyes and unfortunate expressions are not noticed.
- A photo can be chosen for someone in the background although people in front are out of focus. The app can't tell whether that was intended.
- Photos are chosen step by step. In rare cases, other photos could have shown more people, or someone more often. With a higher number, it can even happen that someone is in one photo fewer than with a lower one.
- Beards, glasses and make-up make a face look sharper to the app, and smooth skin less sharp. In very dark photos, noise can still make a blurred face look sharp.

### Installing it

People and People Coverage are optional. They need one file that is not part of Photo Curator, because it isn't documented what it was trained with: SFace, which tells people apart. Photo Curator never downloads it by itself.

Open **People**, or move **Photos of each person** in Rank to 1 or more. The page says what is missing, how large it is, where it comes from and under which licence. Press **Install**, and when it is done, press **Start**. You can stop the download, and use the other steps meanwhile. If you [run from source](#%EF%B8%8F-run-from-source), this command does the same:

```bash
python3 -m curator models install people
```

| File | What it does | Licence | Source |
|---|---|---|---|
| `face_recognition_sface_2021dec.onnx` (38.7 MB) | SFace tells people apart | Apache 2.0 | [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/eb9f4f2d4b79b58e5513b5d25d5f0243a8357bf4/models/face_recognition_sface) |

This is the only time that Photo Curator uses the internet. It sends nothing about you, your photos or your folders, and installs the file only if it is exactly the expected one.

**By hand:** if the download fails, for example because a company network blocks it, the page shows the address of the file and a folder. Download the file, also on another computer, put it into that folder without changing its name, and press **Start**. On the command line, you can name the folder that has the file instead:

```bash
python3 -m curator models install people --from ~/Downloads
```

### Deleting face data

Select **Delete face data…** in People, and confirm. This deletes the face data of all photo folders, whom you ignore and the face thumbnails. Your photos, the tiers you set by hand, the photos you included or removed and the crops and brighter versions you accepted stay, and People can be used again.

If you [run from source](#%EF%B8%8F-run-from-source), a command does the same and also deletes the installed file. Quit Photo Curator first:

```bash
python3 -m curator models remove people
```

### Known limits

- How well it works depends on your photos. Children, relatives who look alike, faces from the side, sunglasses and bad light are the hardest.
- Someone who is in a photo twice, for example in a mirror or on a poster, is shown as two people.
- Some RAW files don't say which way up their preview is. Those photos are read sideways, and faces in them can be missed.

## Crop suggestions

In some photos the people are far away, and there is a lot of ceiling, floor or street around them. Switch **Suggest crops** on in [Finish](#4-finish-and-export) and press **Start**, and Photo Curator suggests a closer crop for such photos. It is off by default, works in God Mode too, and never changes which photos are selected.

Photo Curator only looks in the photos of the TOP N. If other photos come into the TOP N later, for example because you change a weight, the page says that it hasn't looked in all of them yet. Press **Start** again: only the new ones take time, because the results are saved. You can stop the search and export at any time: what it has found is shown, and the next search continues with the other photos.

**Nothing is cropped until you accept it, and your originals never change.** Photo Curator can't tell whether you wanted the surroundings in the photo, so you decide:

1. Photos in the TOP N with a suggestion have the label **Crop suggested**. The line above the photos says how many there are.
2. Press **Review** to go through them. The arrows then go from one of these photos to the next. You can also open a single photo. While a [filter](#4-finish-and-export) is on, **Review** and the arrows only go through the photos that you see.
3. The whole photo is next to its suggestions. Choose **Use this crop**, **Use vertical crop** or **Keep whole photo**. What applies now says **In use**.

A photo with an accepted crop has the label **Cropped** and a cropped thumbnail in Finish. Rank always shows the whole photo, because its scores are for that. **Keep whole photo** undoes it. If a crop can't be saved, the page says why, and the photo stays as it was.

Photo Curator remembers accepted crops for this photo folder, also after a restart, when you rename a photo, or if you switch suggestions off. If you edit or replace a photo, its crop no longer applies. Copies of a photo are not cropped.

Crops apply when you export with **WhatsApp HD**. **Original files** are always exact copies. See [Finish and export](#4-finish-and-export).

### When there is a suggestion

Only if all of this is true:

- The people are far away: the largest face is less than 8% of the height of the photo, and the main people take up less than half of its width. The main people are those whose faces are at least half as tall as the largest one.
- The whole visible body of each main person was found, and fits in the crop with some space around it. If someone is already cut off at an edge of the photo, the crop keeps that edge.
- Every face of at least 40 pixels stays in the photo, and the edges cut through nobody else who was found.
- At least 2048 pixels of the original are left on the longest side.

The crop has the shape of the photo and is between 1.2 and 1.4 times closer. A horizontal photo can also get a vertical suggestion, which is at most 1.2 times closer. It includes the people right next to the main people if they fit.

So expect few suggestions, and none in some folders. The first search takes the longest, because it looks for faces in all photos of the TOP N. If People or Rank with People Coverage did that already, it isn't done again.

### What it needs

Nothing to install, and no network connection. The two model files are part of Photo Curator, in the folder `curator/included`, together with their licences:

| File | What it does | Licence | Source |
|---|---|---|---|
| `face_detection_yunet_2026may.onnx` (0.2 MB) | YuNet finds faces | [MIT](curator/included/LICENSE-YuNet.txt) | [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/eb9f4f2d4b79b58e5513b5d25d5f0243a8357bf4/models/face_detection_yunet) |
| `object_detection_nanodet_2022nov.onnx` (3.8 MB) | NanoDet finds whole bodies | [Apache 2.0](curator/included/LICENSE-NanoDet.txt) | [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/eb9f4f2d4b79b58e5513b5d25d5f0243a8357bf4/models/object_detection_nanodet) |

Photo Curator checks them each time it uses them. If one is missing or damaged, it says so: then download Photo Curator again. [People](#people) uses YuNet too.

Looking for crops saves where faces and bodies are, but no description of a face that could be used to recognise someone. [Delete face data](#deleting-face-data) also deletes where faces are. If you [run from source](#%EF%B8%8F-run-from-source), quit Photo Curator and run the command below to delete both, but not the face data of People. It also deletes what was measured for [brighter faces](#brighter-faces). What you accepted is kept, and still applies.

```bash
python3 -m curator models remove crops
```

### On the command line

```bash
python3 -m curator run ~/Pictures/Christmas --suggest-crops
```

This says which of the selected photos have a suggestion. To see and accept them, use the page. Crops you accepted there apply to every export with `run`, also without this option.

### Known limits of suggestions

- They only avoid clear mistakes. Whether a crop is better is up to you.
- Bodies are not always found completely. Then a crop can cut off a leg or an arm. Someone whose face and body were both missed can be cut off too. Look at the edges before you accept.
- What people hold or wear, such as a balloon or a long dress, isn't looked for.
- If two of the main people stand so close that they are found as one body, there is no suggestion.
- Photos without a face of at least 40 pixels get no suggestion.
- Nor do photos that have to be turned but only say so in their XMP data, and RAW files whose preview has to be turned but doesn't say so.
- For RAW files, the 2048 pixels are counted in the embedded preview, not in the sensor data.

## Brighter faces

If people stand in front of a window or a bright sky, their faces are often too dark to see well. Switch **Suggest brighter faces** on in [Finish](#4-finish-and-export) and press **Start**, and Photo Curator suggests brighter versions of such photos. Like [crop suggestions](#crop-suggestions), it is off by default, works in God Mode too, looks only in the photos of the TOP N, and never changes which photos are selected. You can use both at the same time.

**Nothing gets brighter until you accept it, and your originals never change:**

1. Photos in the TOP N with a suggestion have the label **Dark faces**. The line above the photos says how many there are.
2. Press **Review** to go through all photos with a suggestion. If a photo also has one for a crop, that comes first. If only the filter **Dark faces** is on, you go through only the photos with this label, and the brightness comes first. To go back and forth between the two, use **Crop** and **Brightness** above the pictures.
3. Select **As it is**, **A little brighter** or **Brighter** below the picture to see that version. This doesn't change anything yet. To compare, hold the picture with the mouse or a finger, or hold the space bar: until you let go, you see the photo as it is, in the same place.
4. Press **Use “Brighter”** or **Use “A little brighter”** to accept the version that you see, or **Keep as it is**. What applies now says **In use**.

Which version looks better is a matter of taste. Photo Curator only finds photos in which it could be worth a look.

A photo with an accepted brighter version has the label **Brightened** and a brighter thumbnail in Finish. You can change to the other version at any time, and **Keep as it is** undoes it. If your choice can't be saved, the page says why, and the photo stays as it was. A crop and a brighter version of the same photo are independent: you can accept or undo either one, and a crop doesn't change how bright the photo is.

If you keep a photo as it is, the label goes away, and **Review** doesn't ask about its brightness again. To change your mind, open the photo in Finish while **Suggest brighter faces** is on, and choose another version.

Photo Curator remembers these choices in the same way as accepted crops: also after a restart, when you rename a photo, or if you switch suggestions off, but not for a photo that you edit or replace, or for a copy. Accepted versions apply when you export with **WhatsApp HD**. **Original files** are always exact copies.

### When there is a brighter version

Lightness goes from 0 for black to 100 for white. There is a suggestion only if both are true:

- The faces of the main people have a lightness under 30. The main people are those whose faces are at least half as tall as the largest one.
- Their faces are at least 20 darker than the rest of the photo.

If there are several main people, their median counts, so one dark face among five light ones is not enough. A photo that is dark everywhere gets no suggestion, and neither do faces in snow that are only darker than the snow.

A brighter version changes all dark parts of the photo, and not only the faces. With **Brighter**, they get at most one stop brighter, which is twice as much light, and less if the difference is smaller. **A little brighter** has half as many stops. No part gets darker, and very light parts stay almost as they are.

### What it needs and saves

Nothing to install, and no network connection: only the model that finds faces, which is [part of Photo Curator](#what-it-needs). Photo Curator saves where faces are and how light they are, and [Delete face data](#deleting-face-data) deletes both. Your choices are kept, and the brighter versions you accepted still apply. See [SECURITY.md](SECURITY.md#how-light-faces-are).

### Suggestions with `run`

```bash
python3 -m curator run ~/Pictures/Christmas --suggest-brighter
```

This says which of the selected photos have a suggestion, without those that you keep as they are. To see and accept them, use the page. Brighter versions you accepted there apply to every export with `run`, also without this option.

### Known limits of brighter faces

- **Photo Curator doesn't know why a face is dark.** It only compares the face with the rest of the photo. So someone with dark skin in front of something light can get a suggestion, although nothing is wrong with the photo. That is one of the reasons why nothing happens until you accept it. It doesn't try to make all faces equally light.
- It also doesn't know whether you wanted a silhouette.
- Noise in dark parts can become easier to see. **A little brighter** brightens it less, too.
- Photos without a face of at least 40 pixels get no suggestion, and neither do the photos that have to be turned for which there are [no crops](#known-limits-of-suggestions) either.
- If a RAW file is developed for an export, because its preview is too small, the result can look different from what you accepted.

## Command line

If you [run from source](#%EF%B8%8F-run-from-source), you can also do all of this without the browser, for example from a script. `run` does the same as God Mode, with the same defaults, and uses the tiers that you set by hand on the page, and the photos that you [included or removed](#including-and-removing-photos) there. With [People Coverage](#people-coverage), it also uses whom you ignored there. [Crops](#crop-suggestions) and [brighter versions](#brighter-faces) you accepted apply too. Without `--output` it only lists the best photos:

```bash
python3 -m curator run ~/Pictures/Christmas
python3 -m curator run ~/Pictures/Christmas --output ~/Desktop
python3 -m curator run ~/Pictures/Christmas --top 20 --type jpg --weight sharpness=30 --weight color=5
python3 -m curator run ~/Pictures/Christmas --from 2026-12-24 --to 2026-12-26
python3 -m curator run ~/Pictures/Christmas --from "2026-12-24 18:30"
python3 -m curator run ~/Pictures/Christmas --output ~/Desktop --profile originals --json > result.json
python3 -m curator run ~/Pictures/Christmas --output ~/Desktop --original-names
python3 -m curator run --help
```

`--from` and `--to` are the [dates](#choosing-dates) of Cull: `run` then skips all photos that were taken at another time, and those without a date. Give a day, or a day with a time in quotes. You can use one without the other. Both ends belong to the range: `--to 2026-12-26` includes that whole day, and `--to "2026-12-26 18:30"` that whole minute. The result says how many photos were outside the dates, and with `--json`, their reason is `other date`. A photo that can't be opened counts as one that could not be read, because its date isn't known.

With `--original-names`, the exported files have the names of your photos, as with **Keep original file names** on the page. The result says how many photos you included and removed, and lists the included ones that a filter left out. With `--json`, each photo has what you decided about it.

Press Ctrl-C to stop. The same command then continues where it stopped. With `--json`, the standard output is one JSON document with the settings, the decision for every photo and the export; progress and messages go to the standard error output.

`models install people` installs what [People](#people) and [People Coverage](#people-coverage) need, and `models remove people` deletes it and the face data. `models remove crops` deletes what was measured for [crop suggestions](#crop-suggestions) and [brighter faces](#brighter-faces). With `--people-coverage`, `run` selects photos so that everyone appears, in as many photos as the number after it says. With `--suggest-crops`, it says which photos could get a closer crop, and with `--suggest-brighter`, which ones could get a brighter version.

To check whether RAW and HEIC photos can be read, the [data folder](#where-your-data-is) can be used, suggestions for crops and brighter faces work, and people recognition is installed:

```bash
python3 -m curator doctor
```

| Exit code | Meaning |
|---|---|
| 0 | Everything succeeded |
| 1 | Failed, there was nothing to select, for example because no photo was taken in the dates, or a model file is needed and missing or damaged |
| 2 | Wrong option, date, photo folder or output folder; nothing was done |
| 3 | Finished, but some photos could not be read or exported |
| 130 | Stopped with Ctrl-C |

## How it works

<img width="2752" height="1536" alt="Pipeline diagram" src="https://github.com/user-attachments/assets/4dba8472-c45a-42d6-aa04-070f9843c639" />

| Step | Metric | Notes |
|------|--------|-------|
| RAW decode | Embedded JPEG preview via `rawpy`/LibRaw (fallback: half-size demosaic) | ~50× faster than developing the sensor data; EXIF/GPS/orientation preserved. Exports develop the RAW at full size when the preview is too small. |
| HEIC decode | `pillow-heif`/libheif, registered as a Pillow plugin | EXIF/GPS/orientation preserved. OpenCV can't read HEIF, so analysis routes through Pillow; the browser gets a cached JPEG transcode. |
| Cull | `var(Laplacian) / var(image)` for each of about 8×8 tiles of a 1024px copy, and of these values the 90th percentile | Resolution-independent; normalizes out contrast so haze ≠ blur. The sharpest parts count, so a soft background doesn't make a photo blurry. Threshold is adjustable. With **Quality rescue**, a photo a little below the limit for Blurry is still Soft if it is among the best 30% of the folder in detail, contrast and colour. |
| Dedup | 192-bit perceptual hash (avg + dual difference hash) + ORB confirm | Global clustering; EXIF-timed bursts get a relaxed bar; keeps the sharpest frame. RAW+JPG pairs can pre-collapse to one. |
| Rank | Weighted focus / lighting / contrast / color / composition | Per-photo radar + TOP-N average profile. |
| People Coverage | `var(Laplacian) / var(image)` of each face, reduced to 40 px on its shorter side, without the outermost pixels | Optional. Tells whether a face is sharp enough to count, apart from the rest of the photo. |
| People | YuNet at 2048 and 640 px, then SFace on the full-size photo, with OpenCV | Optional, and SFace has to be [installed](#installing-it). Groups are merged by the average similarity of their faces; two faces in one photo are never the same person. |
| Crop suggestions | YuNet as for People, then NanoDet at 416 px, with OpenCV, then fixed rules | Optional. Only looks for bodies in photos with distant people. |
| Brighter faces | CIELAB lightness of the faces and of the rest, on a 1600px copy; then a guided filter on a 1024px copy | Optional. Only measures photos with faces of at least 40 px. The same factor for red, green and blue. |
| Export | Pillow, with LittleCMS for colours | Upright, cropped and brighter if you accepted that, converted to sRGB, resized with Lanczos, 4:4:4. Each file is read back before it gets its final name. |

Every photo is measured once. Another run, also with other settings or after a restart, reuses the results, and so does a run that was stopped halfway. Only new and edited photos are measured again.

### Where your data is

Photo Curator keeps what it measured, the tiers you set by hand, the photos you included or removed and a record of every [command line](#command-line) run in one private folder on your computer:

| System | Folder |
|---|---|
| macOS | `~/Library/Application Support/Photo Curator` |
| Windows | `%LOCALAPPDATA%\Photo Curator` |
| Linux | `$XDG_DATA_HOME/photo-curator`, usually `~/.local/share/photo-curator` |

- It has the names of your photos and folders, and numbers about each photo, but no copies of photos. Expect about 2 KB per photo, and about 10 KB more for photos that are hard to tell apart.
- If you use [People](#people) or [People Coverage](#people-coverage), it also has the installed model file and, for every face, its position, its sharpness and a numeric description, about 1 KB per face, and which faces you ignore. This is sensitive: see [SECURITY.md](SECURITY.md#face-data). [Delete face data](#deleting-face-data) in People deletes it and keeps the rest.
- If you use [crop suggestions](#crop-suggestions), it also has where the faces are, where the bodies are in photos with distant people, and the crops you accepted. `models remove crops` deletes all of that except the crops, and keeps the face data of People.
- If you use [brighter faces](#brighter-faces), it also has where the faces are, how light they and the rest of the photo are, which brighter versions you accepted, and which of these photos you keep as they are. Both ways to delete the data above delete all of that except your choices.
- Measurements belong to a photo's content, so they survive renaming a photo and moving a folder. Tiers you set by hand, the photos you included or removed, whom you ignore, and crops and brighter versions you accepted survive renaming a photo within its folder, but **not moving the folder**.
- To start afresh, quit Photo Curator and delete the folder. Your photos and exports are not affected, but the tiers you set by hand, the photos you included or removed, whom you ignore, and the crops and brighter versions you accepted are gone, and every photo is measured again.
- If the data gets damaged, Photo Curator keeps the damaged file next to the new one and tells you its name.
- To use another folder, set the environment variable `PHOTOCURATOR_DATA` before you start Photo Curator. It must be on a local disk, not on a network drive, and outside your photo folder.

Thumbnails, also of faces, and previews are in your system's temporary folder, because they are quick to make again. On macOS and Linux, only your user account can open their folder. The list of recent folders is in `.photo_curator_recents.json` in your home folder.

## Platform notes

Tested on **macOS** (Apple Silicon), **Windows 10/11 x64** and **Linux x86_64**. On macOS the native folder picker uses `osascript` and SD-card detection scans `/Volumes`; on Windows it uses the standard folder dialog and scans drive letters for `DCIM`. On Linux SD-card detection scans the folders in `/media`, `/mnt`, `/media/$USER` and `/run/media/$USER`. There is no folder dialog, but you can paste a folder path into the field and everything else works the same.

## License

[MIT](LICENSE)
