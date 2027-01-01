#!/usr/bin/env python3
"""
Photo Curator — full pipeline (Cull · Dedup · Rank · Finish)
=============================================================================
The page, for the four steps:

  1 · CULL   contrast-normalized sharpness (haze/night/low-contrast shots are
             kept; only true blur is flagged). Per-photo Sharp/Blurry override.
  2 · DEDUP  global perceptual-hash clustering (FastBatchDeduplicator) — burst
             sequences collapse to their sharpest frame.
  3 · RANK   the advanced engine (curator.ranking) with LIVE weight sliders,
             per-photo radar + sub-score breakdown, and non-destructive
             Remove/Restore from both the grid and the lightbox.
  4 · FINISH the same TOP N, for improving and exporting it. It can suggest
             closer crops, and brighter versions of photos with dark faces.
             Both only apply to exports, and only after the user accepted them.

PEOPLE is separate from these steps: it shows who is in which photos of the
folder, and needs a model file that is downloaded if the user asks for it. With
People Coverage, which is off by default, Rank also looks for people and selects
photos so that everyone appears.

Steps feed each other: Rank uses Dedup survivors if present, else Cull
survivors, else the whole folder. "Blurry" and "duplicate" are only labels: the
photo folder is never written to.

This file only starts the app. Its routes are in web/app.py, the page's markup is in
web/templates/page.html, and its styles and its script are in web/static/.

Uses cv2, numpy, Pillow and Flask, and for RAW and HEIC photos rawpy and pillow-heif.
Offline, except for that download. Port 5014.
"""

from curator import paths
from web.app import PORT, app

if __name__ == '__main__':
    paths.prepare_cache_folder()
    # Bind to loopback only — never reachable from the local network.
    app.run(host='127.0.0.1', port=PORT, debug=False, threaded=True)
