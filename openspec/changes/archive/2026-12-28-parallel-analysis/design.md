# Design

## Context

See `proposal.md` for the reasons. Every step calls `measure()` for one photo after another: read the file and compute its identity, look up a saved measurement, otherwise decode and measure, and save. What follows depends on the order of the photos: grouping in Dedup, the lists of scores, and the problems that are listed.

The database connection belongs to the thread that opened it. The SQLite version used here is built so that threads must not use one connection at the same moment (`THREADSAFE=2`).

### Measurements

A prototype replaced the loops from outside, without changes to the app. 36 generated photos of 40 megapixels (15 MB on average), 54 faces, on a Mac with 18 cores and 64 GB. The times are from one of two runs, whose totals differed by at most 3%, and the memory is the higher of both. Scoring photos that are left out wasn't part of it:

| Photos at a time | All steps | Cull | Dedup | Rank | Finding faces | Sharpness of faces | Peak memory |
|---|---|---|---|---|---|---|---|
| 1 (today) | 31.3 s | 5.4 | 9.2 | 4.8 | 8.3 | 3.5 | 0.8 GB |
| 4, one model | 10.5 s | 1.6 | 2.6 | 1.4 | 3.9 | 1.0 | 1.8 GB |
| 4, a model for each thread | 10.2 s | 1.6 | 2.6 | 1.4 | 3.6 | 1.0 | 2.4 GB |
| 8, one model | 7.7 s | 0.9 | 1.5 | 0.8 | 3.9 | 0.6 | 2.9 GB |
| 8, a model for each thread | 6.3 s | 0.9 | 1.5 | 0.8 | 2.4 | 0.6 | 4.0 GB |

- All saved values and the groups were identical in every run.
- An earlier, single round had slower outliers (46 s for one photo at a time), so small differences mean nothing.
- 16 HEIC photos of 12 megapixels, each read three times: 6.2 s one at a time and 1.3 s with eight in Cull, with identical values, also in Dedup and Rank.
- RAW: 24 copies of the small sample file in the tests gave identical images. That says little about the speed with real RAW files.
- Not measured: Windows, Linux, computers with few cores or little memory, and hard disks.

### After the change

Measured with the finished code on the same Mac, in turns with the version before, two rounds. The totals of the rounds differed by at most 0.1 s, and the memory is the higher of both.

The 36 photos of 40 megapixels again, with half of them left out, so that scoring those is part of it too:

| Version | All steps | Cull | Dedup | Rank | Left out | Finding faces | Sharpness of faces | Peak memory |
|---|---|---|---|---|---|---|---|---|
| Before | 31.3 s | 5.4 | 4.2 | 2.2 | 7.5 | 8.3 | 3.5 | 0.9 GB |
| After, 4 at a time | 10.6 s | 1.6 | 1.2 | 0.7 | 2.2 | 3.9 | 1.0 | 1.9 GB |
| After, 8 at a time (the default on this Mac) | 8.0 s | 0.9 | 0.7 | 0.4 | 1.4 | 3.9 | 0.6 | 2.8 GB |

All saved values, groups, scores and problems were identical in all six runs.

`tests/benchmark.py`, 250 photos of 12 megapixels, eight at a time:

| Version | Cull | Dedup | Rank | All three | People | Rank with People Coverage | Second run of all three |
|---|---|---|---|---|---|---|---|
| Before | 5.6 s | 6.6 s | 8.3 s | 20.5 s | 17.0 s | 20.4 s | 0.1 s |
| After | 1.5 s | 1.0 s | 1.6 s | 4.1 s | 14.0 s | 14.5 s | 0.1 s |

- The second run decoded nothing, with either version.
- Finding faces gains much less with these smaller photos: most of the time is spent in the one model (decision 6), and less on decoding.
- The benchmark gave its prepared faces to the photos in the order in which they were looked at, so the number of people covered changed. It now depends on the photo, and both versions cover the same number.

### The owner's test

The owner ran Cull, Dedup, Rank and People on a folder of their own and accepted the result. There are no times from that test: in the last run all measurements were reused, and it wasn't compared with the version before. So the times above are from generated photos only.

## Goals / Non-Goals

**Goals:**
- One place that processes several photos at a time, used by every step on the page and in `run`.
- The order in which results are used doesn't depend on which photo is ready first.

**Non-Goals:**
- The shortest possible time. Extracting the additional features that Dedup needs for unclear cases stays one at a time, because grouping decides which ones it needs.

## Decisions

### 1. Threads, not processes

Decoding and OpenCV let other threads work meanwhile, as the measurements show. Threads share the model and the database connection, and work the same in the Mac app and on Windows.

*Alternative:* processes. Each would load its own libraries and model, and starting them in a bundled app needs special care.

### 2. Workers measure, the step's own thread decides

`Analysis` gets one method that replaces the loops in `_measured()`, `rank_others()` and `face_sharpness()`. It hands photos to the workers, waits for the results **in the order of the photos**, and passes each to a function of the step. Only `measure()` runs in a worker. `watch`, grouping, lists and `problems` stay in the thread of the step, so they need no locks and their order stays the same. A worker returns a problem instead of recording it.

In `rank_others()`, a worker makes both measurements of a photo. Whether a photo needs the one for Dedup is known before it starts, because only the photo's own turn changes that.

The method takes a function instead of being a generator. So all workers have ended when it returns, also after Stop or an error, and before the database is closed.

### 3. Only a few photos ahead

At most twice as many photos as there are workers are taken on. A slow photo then doesn't leave the other workers idle, and there are never many results in memory.

This limit also matters when the app is closed: Python waits for everything that was handed to the workers. In a test with 80 waiting tasks of half a second on eight workers, the program took 5 seconds to end, and 1 second with 16.

If the app is closed during a step, Python accepts no more photos. That counts as Stop, not as an error. It is recognised by the message of the error, because the Python versions differ in whether the main thread still counts as running at that moment.

After Stop, waiting photos are dropped and those in progress are finished and saved. `Stopped at 100/250` still counts the photos whose results were used. A few more can already be saved.

### 4. Half of the cores, at most eight photos

`max(1, min(8, cores // 2))`. The computer stays usable, and computers with fewer cores, which often also have less memory, need less of it: four photos at a time with eight cores, two with four. Twelve at a time were faster still in the prototype (4.9 s, one run), but needed 5.6 GB with a model for each thread.

*Alternatives:* a setting, which few people could choose well, and measuring free memory, which needs another dependency or code for each system. Both can be added if someone reports a problem. `Analysis` takes the number as an argument, for the tests.

### 5. A lock around the database

The connection may be used by several threads, and a lock in `Store` lets only one of them in at a time, for each query and each complete transaction. Decoding and computing the identity stay outside the lock.

If another program keeps the data locked, SQLite waits 10 seconds before it gives up. The workers that waited behind that one fail together with it, and photos that weren't started yet are skipped. Otherwise each would wait 10 seconds in turn: in a test with a limit of 1 second and eight at a time, the error came after 12 seconds, and now after 1.

*Alternative:* a connection for each worker. They would wait for each other when saving, and the checks when opening would have to be repeated or skipped.

### 6. One model with a lock

`_YuNetSFace` keeps the size of the photo and the current face between calls, so two threads must not use it at the same time. A lock inside it is enough: decoding, the slower part for large photos, still runs in parallel. A model for each thread saves about 1.4 of 7.7 seconds with eight photos at a time, and nothing measurable with four, but takes 1 GB more.

### 7. OpenCV's own threads stay as they are

On macOS, OpenCV ignores a limit of one thread (it still reported 18). Its own threads made no difference to the values. On Windows and Linux the tests check the values.

### 8. No new versions of the measurements

The values are the same, so saved ones stay valid.

## Risks / Trade-offs

- [Computers with little memory and very large photos, for example 200 megapixels] → Fewer photos at a time with fewer cores. Not tested on such a computer. The README names the higher need.
- [A library that isn't safe with several threads could crash the whole app] → Reading JPEG, HEIC and RAW in parallel was tested on macOS, and a test with all three runs on every system in CI. Pillow loads its less common formats, such as TIFF and WebP, when it first needs them, and not safely for several threads, so the app loads them all when it starts. *Writing* large HEIC files crashed in my tests, also one at a time, but the app never does that.
- [Hard disks and network drives can be slower when several files are read at once] → Not measured. The computing usually takes longer than the reading.
- [Two copies of the same photo can be measured at the same moment, instead of the second reusing the first] → Costs a little time. Both save the same values.
- [Starting two steps at once, for example in two browser tabs, doubles the memory] → Possible today too. The page itself runs one step at a time.
- [Other programs feel slower during a run] → Half of the cores stay free of workers, although OpenCV's own threads can use them for moments.
