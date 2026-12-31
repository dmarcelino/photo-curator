"""Tests about all steps of the page, and about defects that are known but not fixed yet."""

from contextlib import contextmanager

from page_helpers import start

# Every step that the page starts with /api/run/. A new step goes here, and then the tests of
# test_start_and_end.py cover it too.
STEPS = ('cull', 'dedup', 'rank', 'finish', 'people')


def prepare(client, step, folder):
    """Do what has to come before this step. Only Finish needs something: a ranking, and
    something to look for. For Finish and People, tests also need the fixture `model`."""
    if step == 'finish':
        start(client, 'rank', folder, suggest_brighter=True)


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
