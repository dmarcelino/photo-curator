# Tasks

## 1. Included models

- [ ] 1.1 Add the files of YuNet and NanoDet and their licences to `curator/included/`, and `.gitattributes`. Verify with a test that size and SHA-256 of each file are the expected ones and that each has a licence, and that git stores them unchanged
- [ ] 1.2 Let `models.py` read included files, as in decision 2. Verify with tests for a missing and a damaged included file, for an entry with included and installed files, for damaged older copies in the data folder, and that installing and removing never change `curator/included/`
- [ ] 1.3 Include the files and licences in `packaging/build.py`, for the source package and all offline packages. Verify by building the source and Mac packages and comparing the checksums in them
- [ ] 1.4 Add the files to `CHECKSUMS.txt`, and describe them with their licences and sources in `README.md`. Verify that `shasum -c` passes and that the links work

## 2. Crops without people recognition

- [ ] 2.1 Add `faces.FINDER`, and let `CURRENT` use the same code. Verify with the real files on drawn faces that both return the same boxes and landmarks, and that the id, version and saved values of `CURRENT` are unchanged
- [ ] 2.2 Let `measure()` accept the saved values of a second step, and add the search for crops to `pipeline.py` as in decision 3. Verify with tests that a search after People looks for no faces, that a second search decodes nothing, that a stopped one continues, and that nothing with a description is saved
- [ ] 2.3 Use it in Finish, in God Mode and in `run`, without loading SFace. Verify with tests that all three give the same suggestions with and without people recognition, and that they name a damaged included file before anything is measured
- [ ] 2.4 Change the texts and checks of `doctor`, let `models remove crops` and `models remove people` delete what decision 3 says, and remove `models install crops`. Verify with tests for each command, also with files and data of the version before, and that accepted crops, marks and face data are kept where they should be
- [ ] 2.5 Update the sections on crop suggestions and on the command line in `README.md`, and Body data and Face data in `SECURITY.md`. Verify each command as written, and each statement about saved data against a test

## 3. Installing on the page

- [ ] 3.1 Download in parts, with progress and stopping, in `models.install()`. Verify with the test server for a complete, stopped, broken-off, too long and wrong download, and that the command and Ctrl-C work as before
- [ ] 3.2 Look for the certificates as in decision 6. Verify with tests that the second place is only used if Python's own don't exist, and that a server with an unknown certificate is refused
- [ ] 3.3 Add the routes of decision 4 and the details in `/api/people/problem`. Verify with tests that two requests start one download, that a request from another site or with `GET` is refused and downloads nothing, that a request can't choose the address, and that a step can run meanwhile
- [ ] 3.4 Show the box in People and in Rank, with progress, Stop, Try again and the way by hand. Verify in the browser with a local test server for each state, after loading the page again, after changing the step, with the keyboard and in a narrow window, and that Rank and God Mode can then be started with People Coverage
- [ ] 3.5 Describe the installation on the page and by hand in `README.md`, the exception to working offline in `SECURITY.md`, and correct the read-me files of the packages and `docs/index.html` where they say otherwise. Verify each statement in the running app

## 4. Packages

- [ ] 4.1 Let the smoke test look for crops in every package without a network, and add `--install-people`. Verify with the Mac package with and without the option
- [ ] 4.2 Use the option in the automatic build on all three systems. Verify that the workflow file is valid. The result on Windows and Linux is only known after a push

## 5. Everything together

- [ ] 5.1 Run all tests, the browser checks and the recorded results. Verify that the suggestions for the generated photos are the same as before this change
- [ ] 5.2 Install SFace once with the button from its real address, with an empty data folder of its own, and run People on generated photos. Verify that it works and that the only request goes to the host that the page names

## 6. Deleting face data on the page

Added after the review, because the packages can now have face data, and the command doesn't work there.

- [ ] 6.1 Add `POST /api/people/delete` as in decision 8, with the code of the command. Verify with tests what is deleted and kept, also in memory, that it is refused while a step runs and from another site, that a thumbnail that is being made doesn't come back, and that problems are named
- [ ] 6.2 Add the button and its confirmation to People. Verify in the browser: cancelling, deleting, the keyboard, a narrow window, and that People and Rank with People Coverage work again afterwards
- [ ] 6.3 Describe it in `README.md` and `SECURITY.md`, and say that the commands need the version from source. Verify that neither names something that a package can't do
- [ ] 6.4 Verify that no other computer can be needed or reached: run People and the search for crops with all network access blocked except to the computer itself
