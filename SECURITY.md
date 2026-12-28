# Security Policy & Threat Model

Photo Curator is a **100% local** desktop tool. It runs a small Flask server bound
to `127.0.0.1` and opens a browser tab against it. No data leaves your machine:
no uploads, no telemetry, no external APIs. Neither the app nor its page makes
any outbound request, and the page's security policy blocks them.

This document describes the threat model and the mitigations in place.

## Threat model

The app reads and serves image files from a folder you select, and writes exports
to another folder you select.
The realistic threats for a localhost tool are therefore:

1. **A malicious web page reaching the local server.** Any site you visit can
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
| Malicious page / DNS rebinding (1) | Every request is rejected unless its `Host` header is a loopback address (`127.0.0.1`/`localhost`), and any cross-site `Origin` is rejected (HTTP 403). A rebound attacker domain fails the `Host` check. |
| Path traversal / arbitrary read (2) | The image, thumbnail, and EXIF endpoints resolve the requested path with `os.path.realpath()` (collapsing `..` and following symlinks) and serve it only if it is a real image file **inside** the currently selected or a recently used folder. Everything else returns 404. |
| Network exposure (3) | The server binds explicitly to `127.0.0.1`, never `0.0.0.0`. It is unreachable from the network. |
| Dependency vulnerabilities (4) | Dependencies are pinned to exact versions in `requirements.txt`. Scan them with `pip-audit -r requirements.txt`. |
| Accidental data loss (5) | The photo folder is only ever read: the app has no operation that creates, changes, moves or deletes anything in it. "Blurry" and "duplicate" are labels. The app's data, cache and settings live elsewhere, and a photo folder that contains them is refused. Exports go to a **new** folder in an output folder that must lie outside the photo folder (symbolic links and other spellings of the path are resolved first), so nothing that already exists is overwritten or removed. |
| Private details in shared photos | The WhatsApp HD profile writes pixels and an sRGB profile only: no GPS location, EXIF, XMP, IPTC, comments or thumbnails. The Original files profile keeps all of it, and the page warns about that. |
| Response hardening | Security headers on every response: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and a Content-Security-Policy that allows the local app only. |

## What the app stores

| What | Where | Content |
|---|---|---|
| Data | The app's data folder: `~/Library/Application Support/Photo Curator` (macOS), `%LOCALAPPDATA%\Photo Curator` (Windows), `~/.local/share/photo-curator` (Linux), or the folder in `PHOTOCURATOR_DATA` | Names of photo folders and photos, their sizes, dates and checksums, the capture time from the EXIF data, scores and similarity data, the tiers you set by hand, and the settings and result of each command line run. No copies of photos, and no GPS locations. |
| Thumbnails and previews | `photocurator_thumbs` in the system's temporary folder | Small and full-size JPEGs of photos you looked at |
| Recent folders | `.photo_curator_recents.json` in your home folder | Paths of the last eight photo folders |

On macOS and Linux, the data folder is created so that only your user account
can open it. On Windows, it is in your user profile, which other users can't
open. The data is not encrypted.

To delete any of it, quit the app and delete the folder or file. Nothing of it
is needed to open your photos or exports.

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

`CHECKSUMS.txt` is for the files in this repository, not for release downloads.

If the checksum does not match, do not run the file — re-download from the
official source.

## Reporting a vulnerability

This is an MIT-licensed hobby project. Please open an issue (or, for anything
sensitive, contact the maintainer privately) describing the problem and how to
reproduce it. Since the app is local-only and stores no credentials, the
blast radius of most issues is limited to the machine running it.
