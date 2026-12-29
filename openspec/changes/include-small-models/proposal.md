# Proposal

## Why

Suggestions for crops don't work until the user installs three model files with two commands, and the offline packages can't install them at all. When the owner tried the step Finish, the missing model was the first thing that went wrong. Two of the three files are small, and only the third, which tells people apart, has to stay out.

## What Changes

- **YuNet**, which finds faces (0.2 MB, MIT), **and NanoDet**, which finds bodies (3.8 MB, Apache 2.0), are part of Photo Curator: in the repository, in the source package and in all offline packages, with their licences.
- Suggestions for crops work right away, without a command, a button or a network connection. They are still off by default.
- Suggestions for crops no longer need the file that tells people apart. They save where faces are, and no longer the numbers that describe a face.
- **SFace**, which tells people apart (38.7 MB, Apache 2.0), stays a separate installation, because it isn't documented what it was trained with. People and People Coverage need it.
- Where SFace is missing, People and Rank show a button **Install** with what is downloaded, from where, how large it is and under which licence. The page shows the progress, and the user can stop it. **Nothing is downloaded before the user presses it.** This also works in the offline packages.
- `models install people` downloads only SFace.
- **BREAKING**: `models install crops` no longer exists, because there is nothing to install. It was never on the main branch or in a release. `models remove crops` stays, and deletes what was measured for crops.

Not in this change: including SFace, other models, choosing between models, updating models without a new version of the app, and installing Python libraries such as rawpy from the page. The plan `brighten-dark-faces` says that it needs people recognition. With this change, the included YuNet is enough, so that plan has to be updated before it starts.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `offline-operation`: The app includes the models for finding faces and bodies. Besides the command, the button Install can download a model.
- `crop-suggestions`: Suggestions need no installation and no people recognition, and save less about faces.
- `finish-step`: God Mode no longer has to check for a model that isn't installed, only for a damaged one.
- `people-recognition`: The page can install what People needs.
- `people-coverage`: The page offers the installation instead of naming a command.
- `command-line`: What `models` and `doctor` do, and what `run` needs for suggestions.

## Impact

- **Code**: `models.py` (included files, progress, stopping), `faces.py` (finding faces apart from comparing them), `measure.py` and `pipeline.py` (positions of faces as a measurement of their own), `cli.py`, and the page and local API in `photo_curator.py`.
- **Repository and downloads**: 4 MB larger. The source package grows from 0.1 to about 4 MB, and an offline package by about 4 MB. A model file that is replaced later stays in the history of the repository.
- **Saved data**: no new format. Face data and ignored people are kept and still used. Model files that an earlier version installed are no longer needed, except SFace.
- **Local API**: the installation can be started, watched and stopped.
- **Security**: a page in the browser can now start a download. The address and the checksum are fixed in the app, and requests from other sites are refused as before.
- **Packaging**: the build includes the files and their licences. The tests of the packages check crop suggestions, and in the automatic build also the installation of SFace.
- **Docs**: `README.md`, `SECURITY.md`, the read-me files of the packages, `docs/index.html` and `CHECKSUMS.txt`.
