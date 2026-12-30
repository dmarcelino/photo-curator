"""Several photos at the same time, each in a worker thread."""

import os
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from itertools import islice


class Stopped(Exception):
    """The user asked to stop. Everything that was finished is kept."""


def photos_at_once():
    """How many photos are measured or exported at the same time. Half of the processor
    cores, so that the computer stays usable, and few enough for its memory."""
    return max(1, min(8, (os.cpu_count() or 1) // 2))


def for_each(names, work, use, watch, at_once):
    """Call `work(name)` for `at_once` photos at a time, each in a worker thread, and
    `use(name, its result)` in this thread and in the order of `names`, whichever is
    ready first. So `work` must not change anything that others use. Before each use(),
    `watch(done, total, name)` can raise Stopped.

    No worker is left when this ends, also if it is stopped or fails: photos in
    progress are finished, and the others that were taken on are dropped."""
    names, failed = list(names), threading.Event()

    def unless_failed(name):
        # The photos are started in their order, so use() never gets to one that is
        # skipped here: the result of the one that failed comes first.
        if failed.is_set():
            return None
        try:
            return work(name)
        except BaseException:
            failed.set()
            raise

    # A few more than there are workers, so that a slow photo keeps none waiting. Not
    # all, because Python only ends after everything that was handed to the workers.
    most = 2 * at_once if at_once > 1 else 1
    coming, taken_on = iter(names), deque()
    pool = ThreadPoolExecutor(at_once)
    try:
        for done, name in enumerate(names):
            watch(done, len(names), name)
            for other in islice(coming, most - len(taken_on)):
                taken_on.append(_start(pool, unless_failed, other))
            use(name, _result(taken_on.popleft()))
    finally:
        pool.shutdown(cancel_futures=True)


def _result(photo):
    # On Windows, Python can't react to Ctrl-C while it waits for another thread. So
    # wait a moment at a time, or a second Ctrl-C has no effect before the photo is done.
    while not photo.done():
        wait([photo], timeout=0.1)
    return photo.result()


def _start(pool, work, name):
    try:
        return pool.submit(work, name)
    except RuntimeError as error:
        # Only for_each() shuts down its pool, and not before this. So if no more is
        # accepted, Python itself is ending, because the app is being closed.
        if 'cannot schedule new futures' not in str(error):
            raise
        raise Stopped from None
