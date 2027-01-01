"""Tests about all steps of the page, and about defects that are known but not fixed yet."""

from contextlib import contextmanager

from page_helpers import start

import photo_curator

STEPS = photo_curator.STEPS                  # so that the tests cover a new step too


def prepare(client, step, folder):
    """Do what has to come before this step. Only Finish needs something: a ranking, and
    something to look for. For Finish and People, tests also need the fixture `model`."""
    if step == 'finish':
        start(client, 'rank', folder, suggest_brighter=True)


def run_here(step, folder, *how, selected=None, **options):
    """Run a step in the thread of the test, as start_step() does in one of its own. `how` and
    `options` are what its function gets after the folder: first its Settings, in which empty()
    puts the dates, and then the loaded models, if it needs any. run_finish() gets no folder, but
    the ranking and the names, and then its Settings."""
    at, how = 2 if step == 'finish' else 0, list(how)
    photo_curator.claim(step, folder)
    how[at] = photo_curator.empty(step, folder, how[at], selected)
    if step != 'finish':
        how.insert(0, str(folder))
    getattr(photo_curator, f'run_{step}')(*how, **options)


def session(app):
    """All that the app remembers, to compare it with later: the state, whose dictionaries,
    lists and sets are copied, and the recent folders."""
    def copy(value):
        if isinstance(value, dict):
            return {key: copy(v) for key, v in value.items()}
        if isinstance(value, (list, tuple)):
            return type(value)(map(copy, value)) if type(value) in (list, tuple) else value
        return set(value) if isinstance(value, set) else value
    return copy(app.state), app.load_recents()


class KnownDefect(AssertionError):
    """The app doesn't do yet what contract() asks for."""


@contextmanager
def contract():
    """For the asserts that fail because of a known defect. With `raises=KnownDefect`, the
    marker xfail only expects those to fail. Anything else, such as a mistake in what the test
    prepares, still fails the test. Once the defect is fixed, the marker has to go."""
    try:
        yield
    except AssertionError as error:
        raise KnownDefect(str(error)) from error
