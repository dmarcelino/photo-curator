# Security Policy & Threat Model

Photo Curator is a **100% local** desktop tool. It runs a small Flask server bound
to `127.0.0.1` and opens a browser tab against it. No data leaves your machine:
no uploads, no telemetry, no external APIs. The page makes no outbound request,
and its security policy blocks them.

There is one exception to working offline, and it only happens when you ask for
it: the optional people recognition needs one more file. If you press **Install**
in People or in Rank, or run `python3 -m curator models install people`, the app
downloads it from OpenCV's collection on GitHub (`media.githubusercontent.com`).
The request contains the address of the file and the version of Python, and nothing
about you, your photos or your folders. As with any download, GitHub sees your IP
address. If you put the file into the data folder yourself, or use the command with
`--from FOLDER`, the app makes no request. Everything else works offline, also the
suggestions for crops and brighter faces: the models that find faces and bodies are
part of the app.

This document describes the threat model and the mitigations in place.

## Threat model

The app reads and serves image files from a folder you select, and writes exports
to another folder you select.
The realistic threats for a localhost tool are therefore:

1. **A malicious web page reaching the local server.** Any site you visit, and
   any page that another program serves on your computer, can
   make your browser send requests to `http://127.0.0.1:5014`. Via a
   DNS-rebinding attack a remote site can even make those requests appear
   same-origin. If the server served arbitrary files, such a page could read
   your photos — or any file — off disk.
2. **Path traversal / arbitrary file read.** A crafted `?path=` parameter
   (`../../etc/passwd`, an absolute path, or a symlink) could escape the
   selected folder.
3. **Network exposure.** If the server bound to `0.0.0.0` it would be reachable
   by other devices on your LAN.
4. **Supply-chain / dependency vulnerabilities.** A compromised or outdated
   third-party package.
5. **Accidental data loss.** A bug or mistaken click destroying originals.

Out of scope: an attacker who already has local code-execution or filesystem
access on your machine (they don't need this app), and multi-user/hostile-LAN
server hardening (the app is single-user and loopback-only).

## Mitigations

| Threat | Mitigation |
|--------|------------|
| Malicious page / DNS rebinding (1) | Every request is rejected (HTTP 403) unless its `Host` header is the app's own address: `127.0.0.1` or `localhost`, with the app's port or without a port. If it has an `Origin` header, that has to be `http://` and one of the same addresses, so requests from other websites and from a page on another port of your computer are rejected too. There is [one exception](#a-page-on-port-80-of-your-computer): port 80. A rebound attacker domain fails the `Host` check. |
| Path traversal / arbitrary read (2) | The page can only ask for crops and brighter versions of photos in the ranked folder, and only for those that the app suggested or you accepted. The image, thumbnail, and EXIF endpoints resolve the requested path with `os.path.realpath()` (collapsing `..` and following symlinks) and serve it only if it is a real image file **inside** the currently selected or a recently used folder. Everything else returns 404. |
| Network exposure (3) | The server binds explicitly to `127.0.0.1`, never `0.0.0.0`. It is unreachable from the network. |
| Dependency vulnerabilities (4) | `requirements.txt` has exact versions, except for `rawpy` and `pillow-heif`, which have a range there. `packaging/constraints.txt` has the exact versions of those two and of libraries that only some systems need. The install command in the README uses both files. Scan them with `pip-audit -r requirements.txt -r packaging/constraints.txt`. |
| Another site starts a download (1) | The page can only ask the local app to start, watch and stop the one download. The address and the checksum are fixed in the app, and nothing in a request can change them. Requests from other sites are rejected as above. |
| Changed or damaged model files (4) | The address points to one fixed version, the server's certificate is always checked, and the app knows the size and the SHA-256 checksum of each file. A file that differs is not installed. All model files, also those that are part of the app, are checked again each time they are loaded, and OpenCV only gets the content that was checked. |
| Accidental data loss (5) | The photo folder is only ever read: the app has no operation that creates, changes, moves or deletes anything in it. "Blurry" and "duplicate" are labels. The app's data, cache and settings live elsewhere, and a photo folder that contains them is refused. Exports go to a **new** folder in an output folder that must lie outside the photo folder (symbolic links and other spellings of the path are resolved first), so nothing that already exists is overwritten or removed. |
| Private details in shared photos | The WhatsApp HD profile writes pixels and an sRGB profile only: no GPS location, EXIF, XMP, IPTC, comments or thumbnails. The Original files profile keeps all of it, and the page warns about that. |
| Response hardening | Security headers on every response: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and a Content-Security-Policy that allows the local app only. |

### A page on port 80 of your computer

A browser leaves out the port in `Origin` if it is 80, and the app accepts an `Origin`
without a port. So if another program on your computer serves a page at `http://localhost`
or `http://127.0.0.1`, that page can send the app requests that need no JSON content. With
them, it can stop a step or an export, open the dialog for choosing a folder, start the
download for People, or delete the face data. It can't start a step or an export, mark,
include or remove photos or change settings: those requests need JSON content, and the browser only sends that
to another address if the app allows it, which it doesn't. For the same reason, the page's
script can't read the app's answers.

## What the app stores

| What | Where | Content |
|---|---|---|
| Data | The app's data folder: `~/Library/Application Support/Photo Curator` (macOS), `%LOCALAPPDATA%\Photo Curator` (Windows), `~/.local/share/photo-curator` (Linux), or the folder in `PHOTOCURATOR_DATA` | Names of photo folders and photos, their sizes, dates and checksums, the capture time from the EXIF data, scores and similarity data, the tiers you set by hand, which photos you included or removed, and the settings and result of each command line run. If you use People or People Coverage: the installed model file and [face data](#face-data). If you use crop suggestions: [where faces and bodies are](#body-data) and the crops you accepted. If you use suggestions for brighter faces: where faces are, [how light they are](#how-light-faces-are) and the brighter versions you accepted. No copies of photos, and no GPS locations. |
| Thumbnails and previews | `photocurator_thumbs` in the system's temporary folder | Small and larger JPEGs of photos you looked at, also of suggested and accepted crops and brighter versions, and in the subfolder `faces` thumbnails of faces, if you use People or People Coverage |
| Recent folders | `.photo_curator_recents.json` in your home folder | Paths of the last eight photo folders |

Which photos you included or removed is saved for the photo folder in which you did
it, until you take it back: press **★ Included** in the large view of a photo again, or
**restore all** in Rank or Finish for the removed photos. Nothing of it is written
to the photo folder or into an exported photo.

On macOS and Linux, the data folder is created so that only your user account
can open it. On Windows, it is in your user profile, which other users can't
open. The data is not encrypted.

The folder for thumbnails and previews is private in the same way: on macOS and
Linux, the page lets only your user account open it, each time it starts, also if
the folder exists already. If the system removes the folder while the page runs,
the page creates it again in the same way. If it can't make the folder private
when it starts, for example because another user of the computer has made a folder
with that name, it leaves that one alone and says so in its log. It then uses a new private folder until it ends, `photocurator_thumbs_`
with random characters after it, and deletes that one when you quit. If it is
killed or crashes, the folder stays until you or the system delete it. On Windows,
the app doesn't change who can open the folder. There, the temporary folder is
normally in your user profile, and the permissions that the app could set have
little effect.

To delete any of it, quit the app and delete the folder or file. Nothing of it
is needed to open your photos or exports.

### Face data

If you use the optional People view or People Coverage, the app saves for each
face where it is in the photo and a list of 128 numbers that describes it, to
compare it with other faces. Such a description can be used to recognise a
person, so treat the data folder as sensitive. With People Coverage, the app
also saves a number for how sharp each face is. If you ignore people, it saves
which faces you ignored, for the photo folder in which you did it. That says who
doesn't matter to you, so it is treated like the other face data. The app has no
names for the faces, compares only faces of the same photo folder, and never
writes face data into exports or results.

With People Coverage, the result of a command line run and its saved record have
the numbers of people who were found, covered and ignored, and say which photos
were chosen so that everyone appears. They don't say which photos show the same
person, or someone you ignore.

To delete all of it, select **Delete face data…** in People, and confirm. This
works in every package. It deletes the face data of all photo folders, also where
faces were found for suggestions and how light they are, which faces you ignored and
the face thumbnails, clears them from the memory of the running app, and rewrites the saved
data so that nothing of the faces is left in the file. The tiers you set by hand,
the photos you included or removed and all other measurements are kept.

If you run the app from source, this command does the same and also deletes the
installed model file. Quit the app first, and run it in the app's folder:

```bash
python3 -m curator models remove people
```

Neither can reach these copies:

- Damaged data that the app kept aside: files in the data folder whose names start
  with `photo-curator-damaged`. The page and the command list them. Delete them
  yourself if you don't need them.
- Backups of your computer, such as Time Machine.

If the page couldn't use the usual folder for thumbnails, it has a
[folder of its own](#what-the-app-stores) while it runs. **Delete face data…** deletes the
thumbnails of faces in it, but the command doesn't know it. If that folder was left
after a crash, neither can reach it: delete it yourself.

Both delete nothing in a `photocurator_thumbs` that is a link or, on macOS and Linux,
belongs to another user. The same goes for the folder `faces` in it. They say so, and
delete the rest of the face data.

### Body data

If you use crop suggestions, the app looks for faces in the photos of the TOP N, and
saves for each one where it is: a rectangle, the positions of the eyes, the nose and the
corners of the mouth, its size and how certain the app is. It doesn't save the 128
numbers that describe a face. If People or People Coverage has found the faces in a
photo already, the app uses their [face data](#face-data) and saves nothing more about
faces. For photos with distant people, it also saves where people are in the photo, as
rectangles. For each crop you accepted, it saves which part of the photo it is.

The result of a command line run and its saved record say which of the selected
photos have a suggestion or an accepted crop, but not where in the photo.
Exported photos have no such data.

**Delete face data…** in People also deletes where faces were found for suggestions, but
not where bodies are. To delete both, quit the app and run this in the app's folder.
It needs the version from source. It also deletes how light faces are, as measured for
suggestions. What you accepted and the face data of People are kept.

```bash
python3 -m curator models remove crops
```

`models remove people` keeps the rectangles around bodies. As above, the command can't reach
damaged data that was kept aside, or backups.

### How light faces are

If you use suggestions for brighter faces, the app looks for faces in the photos of the
TOP N and saves where they are, in the same way as for crops. For photos with faces that
are large enough to compare, it also saves how light each face is, and how light the
rest of the photo is, as numbers from 0 to 100. How light a face is depends on the light
in the photo, but also on the skin, so it is treated like the other face data: **Delete
face data…** and both commands above delete it, and nothing of it is left in the file.

For each brighter version you accepted, the app saves three numbers: how much brighter
it is, and what counts as dark and as light in this photo. What counts as dark follows
from how light the main faces are, so it says about how light they were. The
correction needs it, so it is kept when you delete the face data, and the photo is
still exported brighter. To delete it too, choose **Keep as it is** for the photo in
Finish before you delete the face data. For photos that you keep as they are, the app
only saves that you do.

The result of a command line run and its saved record say which of the selected photos
have a suggestion or an accepted brighter version, but not how light a face is. They
don't mention photos that you keep as they are.
Exported photos have no such data.

## Verifying your download

Each release has a `CHECKSUMS-bundles.txt` with the SHA-256 checksum of every
download. Save it next to your download and verify before running:

```bash
# macOS
shasum -a 256 --ignore-missing -c CHECKSUMS-bundles.txt
# Linux
sha256sum --ignore-missing -c CHECKSUMS-bundles.txt
```

On Windows, run `Get-FileHash <file>` in PowerShell and compare the result.

If the checksum does not match, do not run the file — re-download from the
official source.

## Reporting a vulnerability

This is an MIT-licensed hobby project. Please open an issue (or, for anything
sensitive, contact the maintainer privately) describing the problem and how to
reproduce it. Since the app is local-only and stores no credentials, the
blast radius of most issues is limited to the machine running it.
