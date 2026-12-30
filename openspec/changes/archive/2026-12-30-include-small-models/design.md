# Design

## Context

See `proposal.md` for the motivation. What shapes the approach, as of commit `3d2b4de`:

- `faces.CURRENT` is one entry for YuNet and SFace together. It is loaded as a whole, and one measurement holds the box, the landmarks and the description of each face.
- `crops.py` uses the box, the landmarks and the size of a face, and never the description. So suggestions need SFace only because of the way it is loaded.
- `models.py` reads files from `models/` in the data folder, checks size and SHA-256 each time, and gives OpenCV the checked content. `install()` downloads a file in one piece, without progress.
- The page only knows a command. The offline packages have no convenient way to run it.
- `packaging/build.py` copies only `*.py` files of the app, as text.
- `photo-curator-7.zip` in the repository is an older source package, from before the package `curator`. The automatic build makes the current ones.

### Licences and training data

Checked on 2026-12-29 at the commit of OpenCV's collection that the app already uses:

| | Licence of the file | What is known about its training |
|---|---|---|
| YuNet | MIT, needs its copyright notice | Its training code uses the dataset WIDER FACE. The dataset's page on Hugging Face gives CC BY-NC-ND 4.0, which excludes commercial use |
| NanoDet | Apache 2.0, needs the licence text. There is no NOTICE file | OpenCV's page only says that it was evaluated with COCO |
| SFace | Apache 2.0 | Not documented on OpenCV's page |

The licence of a dataset is not the licence of a model that was trained with it, and whether one affects the other is not settled. This plan follows the licences that the publishers gave the files.

## Goals / Non-Goals

**Goals:**

- One way to load a model, whether it is included or installed.
- Face data, ignored people and accepted crops of earlier versions stay valid.
- The same suggestions as before, for every photo.

**Non-Goals:**

- A general way to manage models on the page. There is one button for one thing.
- Making the installation of SFace possible without the user's decision.
- Smaller or converted versions of the files. The checksums of the publisher stay valid.

## Decisions

### 1. The files are in `curator/included/`

They are next to the code that uses them, so the source, the command line and all packages find them in the same way: relative to `models.py`. The licences are beside them, as `LICENSE-YuNet.txt` and `LICENSE-NanoDet.txt`. `.gitattributes` marks `*.onnx` as binary.

The folder is not called `models`, because `curator/models.py` exists.

*Alternatives:* downloading them in the build would keep the repository smaller, but whoever runs the app from source would still miss them, which is how the owner found the problem. Git LFS needs another program, and GitHub's source archives don't contain the files by default.

### 2. `ModelFile` says whether it is included

`_read()` takes an included file from `curator/included/` and any other from the data folder. Both are checked in the same way.

- Whether an entry is installed depends only on its files that aren't included.
- An included file that is missing or damaged raises an error of its own: "… is part of Photo Curator, but is missing or damaged. Download Photo Curator again." Installing can't repair it, so nothing offers that.
- `missing()` and `install()` skip included files.
- `remove()` never touches `curator/included/`. It also deletes copies of YuNet and NanoDet that an earlier version put into the data folder.

### 3. Finding faces is an entry of its own

`faces.FINDER` has only YuNet, and returns faces without a description. `faces.CURRENT` keeps its id, version and files, and uses the same code to find faces. So the saved face data and the ignored people stay valid.

What `FINDER` found is saved as the step `faces:found:<id>`. Its name begins like all face data, so `models remove people` deletes it too. `models remove crops` deletes this step and the bodies.

Looking for crops takes for each photo, in this order:

1. what `CURRENT` saved, if People or People Coverage did that
2. what `FINDER` saved
3. a new search with `FINDER`

For this, `measure()` can be given a second step whose saved values are as good. SFace is not loaded for crops, even if it is installed. A test makes sure that both entries return the same boxes and landmarks for the same photo.

The advantage is less data: whoever only wants crops has no descriptions of faces on the computer. The price is that People, if it is used after looking for crops, opens the photos again.

*Alternative:* using `CURRENT` for crops if it is installed would save that second search, but then what is saved about faces would depend on something the user can't see.

### 4. The page installs SFace through the local app

| Route | What it does |
|---|---|
| `POST /api/install/people` | Starts the installation, or joins the one that is running |
| `GET /api/progress/install` | Running, percent, text, and why it failed |
| `POST /api/stop/install` | Stops it |

- The request names no address and no file. Both are fixed in the code, so a request can't make the app download anything else. `POST` and the checks of `Host` and `Origin` protect it like every other route that changes something.
- One lock allows one installation at a time. It is independent of the steps, so Cull or Rank can run meanwhile.
- `install()` gets a function for the progress. It downloads in parts of 256 KB, calls the function after each and while it waits for the server, and the function raises `Stopped` to end it. The command shows the same progress, and Ctrl-C works as before.
- `/api/people/problem` also says whether the installation can help, and what it downloads: name, size, licence and host. The page has no copy of these.

The page has one function that draws this box, for People and for People Coverage in Rank. It has the text, the button **Install** (or **Install again**), the progress with **Stop**, and after an error the reason, **Try again** and the way by hand. After the installation, the box says that it is done and Start works. Nothing starts by itself.

*Alternative:* letting the browser download the file would need an exception in the security policy of the page, and the user would have to move the file.

### 5. By hand, without a network

`_read()` already accepts a correct file in `models/` in the data folder, however it got there. So the page names the address of the file and this folder, as text to copy. The app creates the folder when it shows this. This is the only way for a package without a terminal, and `--from FOLDER` stays for the command line.

### 6. Certificates in the packages

The download needs the certificates of the system. The Mac package uses Apple's Python, which has them. The Python in the Linux package may look for them in a place that some distributions don't have, such as those based on Red Hat. If Python's own places have no certificates that OpenSSL can find, the app tries `/etc/pki/tls/certs/ca-bundle.crt`. It isn't enough that they exist: Rocky 8 can have the folder without the file names that OpenSSL looks for. **It never downloads without checking the certificate**, and the checksum is checked in any case.

The smoke test gets the option `--install-people`, which installs SFace in the package and runs People. The automatic build uses it on Windows, on a Mac and on Rocky Linux 8. Without the option, the test needs no network and checks that suggestions for crops work.

### 7. `models install crops` goes

It was never on the main branch or in a release, so nobody depends on it. A command that only says "nothing to install" would have to be documented and tested for nobody.

### 8. Face data can be deleted on the page

Since People can be installed in every package, face data can arise in every package. The command `models remove people` needs the libraries, which only the launcher of a package finds, so it isn't a way out there. People gets the button **Delete face data**, with `POST /api/people/delete`.

- It deletes what the command deletes, with the same code, except the model file: that isn't personal, and People can be used again at once.
- It is for all photo folders, and the page says so before the user confirms. The confirmation is part of the page, with **Cancel** focused.
- It also clears what the app has in memory, so nobody has to quit the app. The lock of the steps, of ignoring and of the thumbnails are held meanwhile, so that no request that has already begun brings something back.
- It is refused while a step or an export runs.

*Alternative:* describing a command for each package would need a terminal, and a different command for each system.

## Risks / Trade-offs

- **[YuNet was trained with a dataset for non-commercial use]** → The owner knows this and decided on 2026-12-29 to include it, under the MIT licence of its author. The app names the licence and source of each file, and each file can be left out again: without YuNet, it goes back to the installation, as SFace.
- **[A replaced model file stays in the history of the repository]** → 4 MB each time. The files change rarely, and a new version of a model also means new measurements.
- **[A damaged download of the app]** → The checksum is checked at every use, and the message says what to do.
- **[The two entries find different faces after a later change]** → One implementation, and a test that compares them.
- **[The host of SFace changes or removes the file]** → The page and the command say that the download failed. A file from elsewhere is accepted if it is the same.
- **[A company network blocks the download]** → The way by hand, from decision 5.
- **[Some people take "100% offline" to mean that the app never uses the internet]** → The page says what it downloads before it does, and `README.md` and `SECURITY.md` name this one exception.

## Migration Plan

No new format of the saved data. After an update, SFace that was installed before is used, and the older copies of YuNet and NanoDet in the data folder are ignored. An earlier version of the app still works with the data folder, and still needs its own files there.
