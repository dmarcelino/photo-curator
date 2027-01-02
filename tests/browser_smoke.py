"""The page in a real browser: scenarios in Chromium, which run the page's script.

Not part of the normal tests. pytest only collects files named test_… by itself, so this one has
to be named. Once, to install the browser:

    uv run --no-project --with-requirements requirements-browser.txt \\
        python -m playwright install --only-shell chromium

And to run it (without uv, see requirements-browser.txt):

    uv run --no-project --python .venv/bin/python --with pytest==9.2.0 \\
        --with-requirements requirements-browser.txt python -m pytest -q tests/browser_smoke.py

Each scenario starts the app of the demo in a process of its own, with an empty data folder, and
opens new windows, so nothing is left of the scenario before. All use the same generated photos,
which the app never changes. A scenario also fails if the script has an error that nobody caught,
if the console shows an error, if a request fails that `expected` doesn't name, or if one goes to
another computer, which is refused. It then keeps a picture of each window, what happened in it
and the log of the app, and says where."""

import json
import multiprocessing
import os
import re
import shutil
import sys
import threading
import time
from contextlib import contextmanager
from functools import partial
from urllib.parse import urlsplit

import demo
import pytest
from PIL import Image
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import TimeoutError as TookTooLong
from playwright.sync_api import expect, sync_playwright

SECONDS = 30                                 # for each thing to happen. Nothing takes that long
ANSWER_LIMIT = 10                            # seconds, as in the page's script
FAILURE = 'This failure was made by the test'
NO_ANSWER = 'net::ERR_FAILED'                # what the browser says after route.abort()
CUT_OFF = 'net::ERR_ABORTED'                 # and if the page or a reload ends a request
SMALL_PICTURE = re.compile(r'/api/thumb\?')
ELSEWHERE = re.compile(r'\w+://(?!127\.0\.0\.1[:/])')      # an address on another computer

# A message disappears after some seconds. This remembers all of them.
REMEMBER_MESSAGES = """
window.allMessages = [];
new MutationObserver(changes => changes.forEach(change => change.addedNodes.forEach(node => {
  if (node.classList && node.classList.contains('toast')) allMessages.push(node.textContent);
}))).observe(document, {childList: true, subtree: true});
"""


# --------------------------------------------------------------------------- #
#  The app, in a process of its own
# --------------------------------------------------------------------------- #
def end_with_the_test():
    """Without this, the app would go on if the process of the test is killed."""
    multiprocessing.parent_process().join()
    os._exit(1)


def serve(folder, address, go_on, dedup_fails, slow, stalls):
    """What the process does. It sends its address once it accepts requests. The events are the
    switches of the test. Two work where a step says what it is doing, which it does before each
    photo: every step waits there until `go_on` is set, and Dedup fails there while `dedup_fails`
    is set. The other two are about the answers to the progress of a step, which then come in
    four parts: while `slow` is set, with a wait between them that is shorter than the page's
    limit, but together longer. And while `stalls` is set, nothing comes after the first part."""
    threading.Thread(target=end_with_the_test, daemon=True).start()
    sys.stdout = sys.stderr = open(folder / 'app.log', 'w', buffering=1, encoding='utf-8')
    # NumPy's threads wait for each other when it is loaded. On a busy computer, that can take a
    # minute.
    os.environ['OPENBLAS_NUM_THREADS'] = '1'
    private = folder / 'app'
    private.mkdir()
    app = demo.prepare(private)
    from werkzeug.serving import make_server

    from web import steps
    say = steps._say

    def say_and_obey(s, text):
        say(s, text)
        if dedup_fails.is_set() and s is app.state['dedup']:
            raise RuntimeError(FAILURE)
        go_on.wait()
    steps._say = say_and_obey
    answer = app.app.wsgi_app

    def in_parts(environ, start_response):
        whole = answer(environ, start_response)
        if '/api/progress/' not in environ['PATH_INFO'] or not (slow.is_set() or stalls.is_set()):
            return whole

        def parts():
            content = b''.join(whole)
            whole.close()
            size = -(-len(content) // 4)
            for begin in range(0, len(content), size):
                if begin:
                    time.sleep(ANSWER_LIMIT * 0.4)
                    while stalls.is_set():
                        time.sleep(0.1)
                yield content[begin:begin + size]
        return parts()
    app.app.wsgi_app = in_parts

    server = make_server('127.0.0.1', app.PORT, app.app, threaded=True)
    address.send(f'http://127.0.0.1:{app.PORT}')
    server.serve_forever()


class App:
    """The running app, with its switches, and the windows that show its page. `problems` is what
    should not have happened in any of them."""

    def __init__(self, browser, photos, folder):
        self.photos, self.folder, self.windows, self.problems = photos, folder, [], []
        self.downloads = folder / 'app' / 'Downloads'
        self._context = browser.new_context()
        self._context.set_default_timeout(SECONDS * 1000)
        self._context.add_init_script(REMEMBER_MESSAGES)
        # Of the context, so that a window that the page itself opens counts too. A redirect by
        # the app isn't refused, only noticed.
        self._context.on('request', self._on_request)
        self._context.route(ELSEWHERE, lambda route: route.abort())
        (folder / 'app.log').touch()
        new = multiprocessing.get_context('spawn')           # nothing of this process gets in
        self._go_on, self.dedup_fails = new.Event(), new.Event()
        self.slow, self.stalls = new.Event(), new.Event()
        self._go_on.set()
        self._address, its_end = new.Pipe(duplex=False)
        self._process = new.Process(target=serve, daemon=True, args=(
            folder, its_end, self._go_on, self.dedup_fails, self.slow, self.stalls))
        self._process.start()
        its_end.close()                      # so that recv() notices if the process ends

    def wait_until_it_runs(self):
        try:
            assert self._address.poll(SECONDS * 2), 'The app did not start in time.'
            self.url = self._address.recv()
        except EOFError:
            pytest.fail(f"The app did not start:\n{(self.folder / 'app.log').read_text('utf-8')}")

    def _on_request(self, request):
        if ELSEWHERE.match(request.url):
            self.problems.append(f'The page asked another computer: {request.url}')

    def check(self):
        for window in self.windows:
            window.page.evaluate('0')        # what happened before has been reported by then
        assert not self.problems, '\n'.join(self.problems)

    def hold(self):
        """From now on, a step waits before its next photo."""
        self._go_on.clear()

    def release(self):
        self._go_on.set()

    def open_window(self):
        window = Window(self._context.new_page(), self.problems)
        self.windows.append(window)
        window.page.goto(self.url)
        self.check()                         # else a broken script only shows as a long wait
        window.choose(self.photos)
        return window

    def post(self, route, **body):
        """Ask the app for something, as another window does."""
        response = self._context.request.post(f'{self.url}{route}', data=body)
        assert response.ok, response.text()

    def set(self, **options):
        self.post('/api/weights', **options)

    def options(self):
        return self._context.request.get(f'{self.url}/api/state').json()['options']

    def keep_evidence(self):
        evidence = self.folder / 'failure'
        evidence.mkdir()
        shutil.copy(self.folder / 'app.log', evidence)
        for i, window in enumerate(self.windows, 1):
            try:
                window.page.screenshot(path=evidence / f'window-{i}.png', timeout=5000)
            except BrowserError as error:
                window.log.append(f'No picture: {error}')
            (evidence / f'window-{i}.txt').write_text('\n'.join(window.log), encoding='utf-8')
        return evidence

    def end(self):
        self._context.close()
        self._process.terminate()
        self._process.join(SECONDS)
        assert self._process.exitcode is not None, 'The process of the app did not end.'


class Window:
    """A window with the page. `log` is what happened in it, `sent` has (the path, the content) of
    each POST request, and what should not have happened is added to `problems`."""

    def __init__(self, page, problems):
        self.page, self.log, self.problems, self.sent = page, [], problems, []
        self.expected = set()                # {(path of a request, its status or its error)}
        page.on('pageerror', lambda error: self._problem(f'Error in the script: {error}'))
        page.on('console', self._on_console)
        page.on('request', self._on_request)
        page.on('response', lambda r: r.status >= 400 and self._on_failure(r.request, r.status))
        page.on('requestfailed', lambda r: self._on_failure(r, r.failure))

    def _problem(self, text):
        self.log.append(f'PROBLEM  {text}')
        self.problems.append(text)

    def _on_console(self, message):
        self.log.append(f'console  {message.type}: {message.text}')
        # A request that failed is in the console too, but _on_failure() knows if it was expected.
        if message.type == 'error' and not message.text.startswith('Failed to load resource'):
            self._problem(f'Error in the console: {message.text}')

    def _on_request(self, request):
        path = urlsplit(request.url).path
        self.log.append(f"request  {request.method} {path} {request.post_data or ''}")
        if request.method == 'POST':
            self.sent.append((path, request.post_data_json))

    def _on_failure(self, request, why):
        path = urlsplit(request.url).path
        self.log.append(f'failed   {request.method} {path}: {why}')
        # The page itself stops loading a picture that nobody will see.
        stopped = request.resource_type == 'image' and why == CUT_OFF
        if not stopped and (path, why) not in self.expected:
            self._problem(f'{request.method} {path} failed: {why}')

    def failures(self, path):
        return len([line for line in self.log if line.startswith('failed ') and path in line])

    # What a user does and sees.

    def reload(self, *asked):
        """A reload can cut a request off. The page asks for the shortcuts again and again, and
        for the dates of the photos soon after it got its folder, also by the reload before this
        one. `asked` names what else it can be asking for: the progress of a step that runs, and
        the dates that a step uses, if it was just opened."""
        before = self.expected
        self.expected = before | {(path, CUT_OFF) for path in (
            '/api/shortcuts', '/api/dates', '/api/progress/dates', *asked)}
        self.page.reload()
        self.page.evaluate('0')              # what the reload cut off has been reported by then
        self.expected = before

    def choose(self, folder):
        self.page.fill('#folderInput', str(folder))
        self.knows_the_dates()

    def knows_the_dates(self):
        """The page has asked the app about the folder, and got an answer."""
        expect(self.page.locator('#dateCount')).to_contain_text('photos are in the range')

    def open_step(self, step):
        self.page.click(f'.step[data-step={step}]')
        self.shows_step(step)

    def shows_step(self, step):
        expect(self.page.locator('.step.active')).to_have_attribute('data-step', step)

    def choose_type(self, name):
        with self.page.expect_response('**/api/weights'):
            self.page.click(f'.chip[data-t={name}]')
        expect(self.page.locator('.chip[data-t].active')).to_have_attribute('data-t', name)

    def set_top(self, n):
        with self.page.expect_response('**/api/weights'):
            self.page.fill('#topn', str(n))

    def start(self):
        self.page.click('#startBtn')

    def shows_stop(self):
        expect(self.page.locator('#startBtn')).to_have_text('■ Stop')

    def is_ready(self):
        """Nothing runs, and both buttons can start something."""
        for button, text in ('#startBtn', '🚀 Start'), ('#godBtn', '⚡ God Mode · Run All'):
            expect(self.page.locator(button)).to_have_text(text)
            expect(self.page.locator(button)).to_be_enabled()

    def shows_progress(self, text):
        expect(self.page.locator('#progressText')).to_contain_text(text)

    def shows_photos(self):
        expect(self.page.locator('#gallery .photo-card').first).to_be_visible()

    def names(self):
        return self.page.locator('#gallery .photo-name').all_inner_texts()

    def remove(self, name):
        card = self.page.locator('.photo-card', has=self.page.get_by_text(name, exact=True))
        card.locator('.remove-btn').click()
        expect(card).to_have_count(0)

    def says(self, text):
        """In a message, now or earlier since the page was loaded."""
        try:
            self.page.wait_for_function('text => allMessages.some(m => m.includes(text))', arg=text)
        except TookTooLong:
            pytest.fail(f'The page never said "{text}", only '
                        f"{self.page.evaluate('allMessages')}.")

    def run_god_mode(self):
        self.page.click('#godBtn')
        self.says('God mode complete')
        self.shows_step('finish')
        self.shows_photos()


def with_other_settings(route):
    """Answer with the page of the app, but with other defaults and limits in it."""
    def changed(match):
        settings = json.loads(match[1])
        settings['strictness'] = {'default': 1.2, 'min': 0.7, 'max': 1.5}
        settings['rescue']['default'] = False
        settings['topn'] = {'default': 7, 'min': 3, 'max': 9}
        return f'const SETTINGS={json.dumps(settings)};'
    answer = route.fetch()
    body, count = re.subn(r'const SETTINGS=(.*);', changed, answer.text())
    assert count == 1
    route.fulfill(response=answer, body=body)


# --------------------------------------------------------------------------- #
#  What each scenario gets
# --------------------------------------------------------------------------- #
@pytest.fixture(scope='module')
def browser():
    expect.set_options(timeout=SECONDS * 1000)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture(scope='module')
def photos(tmp_path_factory):
    folder = tmp_path_factory.mktemp('generated') / 'photos'
    demo.make_photos(folder)
    return folder


@contextmanager
def _started(browser, photos, folder):
    app = App(browser, photos, folder)
    try:
        app.wait_until_it_runs()
        yield app
        app.check()
    except (Exception, pytest.fail.Exception) as error:
        print('Kept in', app.keep_evidence())
        if app.problems:
            raise AssertionError('\n'.join([*app.problems, f'Then: {error}'])) from error
        raise
    finally:
        app.end()


@pytest.fixture
def started(browser, photos, tmp_path):
    """`with started() as app:` runs the app during a scenario, and checks its windows at the
    end."""
    return partial(_started, browser, photos, tmp_path)


# --------------------------------------------------------------------------- #
#  The scenarios
# --------------------------------------------------------------------------- #
def test_from_the_settings_to_the_export(started):
    with started() as app:
        window = app.open_window()
        page = window.page

        page.fill('#opt', '1.3')
        page.uncheck('#cRescue')
        window.choose_type('raw')
        window.open_step('dedup')
        page.fill('#opt', '0.9')
        with page.expect_response('**/api/weights'):
            page.select_option('#pairMode', 'raw')
        window.open_step('rank')
        window.set_top(12)
        for reloaded in False, True:         # no step was started
            if reloaded:
                window.reload('/api/ranges')
            window.open_step('cull')
            expect(page.locator('#opt')).to_have_value('1.3')
            expect(page.locator('#optVal')).to_have_text('1.30')
            expect(page.locator('#cRescue')).not_to_be_checked()
            expect(page.locator('#cAdaptive')).to_be_checked()
            expect(page.locator('.chip[data-t].active')).to_have_text('RAW only')
            window.open_step('dedup')
            expect(page.locator('#opt')).to_have_value('0.9')
            expect(page.locator('#pairMode')).to_have_value('raw')
            window.open_step('rank')
            expect(page.locator('#topn')).to_have_value('12')

        window.open_step('cull')
        window.choose(app.photos)
        window.choose_type('jpg')            # none of the photos is a RAW file
        window.open_step('finish')
        page.check('#suggestCrops')
        window.run_god_mode()
        steps = [(path, sent) for path, sent in window.sent if path.startswith('/api/run/')]
        assert [path for path, _ in steps] == [
            f'/api/run/{step}' for step in ('cull', 'dedup', 'rank', 'finish')]
        for _, sent in steps:                # whatever the step uses of it
            assert (sent['strictness'], sent['adaptive'], sent['rescue'], sent['similarity'],
                    sent['type'], sent['pairs']) == (1.3, True, False, 0.9, 'jpg', 'raw')

        # The answer to a change in Cull has the ranking, which isn't shown there.
        window.open_step('cull')
        culled = window.names()
        with page.expect_response('**/api/weights'):
            page.fill('#opt', '1.25')
        page.evaluate('selecting')           # until the page has used the answer
        window.shows_step('cull')
        expect(page.locator('#gallery .photo-name')).to_have_text(culled)
        window.open_step('finish')
        window.shows_photos()

        page.click('#cropReview')
        page.wait_for_function(              # the pictures move the buttons when they arrive
            "() => [...document.querySelectorAll('#lbCompare img')].every(i => i.naturalWidth)")
        page.locator('#lbCompare button', has_text='Use this crop').first.click()
        expect(page.locator('#lbCompare .used button')).to_have_text('Use this crop')
        page.click('#lbClose')
        expect(page.locator('#cropText')).to_contain_text('1 photo cropped.')
        cropped = page.locator('.photo-card', has=page.locator('.badge.crop', has_text='Cropped'))
        name = cropped.locator('.photo-name').inner_text()

        count = page.locator('#gallery .photo-card').count()
        expect(page.locator('#exportBtn')).to_have_text(f'⬇ Export {count} photos')
        page.click('#exportBtn')
        expect(page.locator('#exportResult')).to_contain_text('Saved in')
        exported = [file for file in app.downloads.rglob('*') if file.is_file()]
        assert len(exported) == count
        sources, smaller = {photo.stem: photo for photo in app.photos.iterdir()}, []
        for file in exported:                # each is called <its rank>_<the name of its photo>
            source = sources[file.stem.split('_', 1)[1]]
            with Image.open(source) as whole, Image.open(file) as made:
                if made.size != whole.size:  # this export only reduces far larger photos
                    assert made.width * made.height < whole.width * whole.height
                    smaller.append(source.name)
        assert smaller == [name]             # so no crop that was only suggested

        window.remove(next(shown for shown in window.names() if shown != name))
        expect(page.locator('#removedN')).to_have_text('1')
        left = window.names()
        assert name in left and len(left) == count - 1

        # The page sends nothing before it has the options of the app, and asks again after a failure.
        # What is changed meanwhile comes on top of them.
        window.expected = {('/api/state', NO_ANSWER)}
        waiting, already_sent = [], len(window.sent)
        page.route('**/api/state', lambda route: route.continue_() if waiting
                   else waiting.append(route))
        # Until then it shows the defaults of the app, here with other numbers than the real ones.
        page.route(f'{app.url}/', with_other_settings)
        with page.expect_request('**/api/state'):
            window.reload()
        page.unroute(f'{app.url}/')
        expect(page.locator('#opt')).to_have_attribute('min', '0.7')
        expect(page.locator('#opt')).to_have_attribute('max', '1.5')
        expect(page.locator('#opt')).to_have_value('1.2')
        expect(page.locator('#optVal')).to_have_text('1.20')
        expect(page.locator('#cRescue')).not_to_be_checked()
        window.open_step('rank')
        for beyond in '12', '2':             # allowed by the app, but not by the page's definition
            page.fill('#topn', beyond)
            page.locator('#topn').blur()
            expect(page.locator('#topn')).to_have_value('7')
        window.open_step('finish')
        page.check('#suggestBrighter')
        with page.expect_response('**/api/weights'):
            waiting[0].abort()
        # And only that is sent, so the other number for TOP N never gets to the app.
        sent = [options for path, options in window.sent[already_sent:] if path == '/api/weights']
        assert {'suggest_brighter': True} in sent
        assert all(options in ({}, {'suggest_brighter': True}) for options in sent)
        # The page stays in the step that the user opened meanwhile, and shows the ranking there.
        window.shows_step('finish')
        expect(page.locator('#folderInput')).to_have_value(str(app.photos))
        expect(page.locator('#gallery .photo-name')).to_have_text(left)
        expect(page.locator('#removedN')).to_have_text('1')
        window.open_step('rank')
        expect(page.locator('#gallery .photo-name')).to_have_text(left)
        expect(page.locator('#topn')).to_have_value('12')
        window.open_step('finish')
        expect(page.locator('#suggestCrops')).to_be_checked()
        expect(page.locator('#suggestBrighter')).to_be_checked()
        expect(cropped.locator('.photo-name')).to_have_text(name)
        window.open_step('cull')
        window.knows_the_dates()
        window.is_ready()


def test_an_included_photo_and_original_names(started):
    with started() as app:
        window = app.open_window()
        page = window.page
        window.run_god_mode()
        window.open_step('rank')
        window.shows_photos()
        last = window.names()[-1]
        card = page.locator('.photo-card', has=page.get_by_text(last, exact=True))

        # Included in the large view, with the key.
        card.locator('.photo-img').click()
        expect(page.locator('#lbInclude')).to_have_text('☆ Include')
        expect(page.locator('#lbInclude')).to_have_attribute('aria-pressed', 'false')
        with page.expect_response('**/api/decision'):
            page.keyboard.press('i')
        expect(page.locator('#lbInclude')).to_have_text('★ Included')
        expect(page.locator('#lbInclude')).to_have_attribute('aria-pressed', 'true')
        page.click('#lbClose')
        expect(card.locator('.mine')).to_have_text('★ Included')
        expect(page.locator('#gallery .mine')).to_have_count(1)
        assert (window.sent[-1][0], window.sent[-1][1]['choice']) == ('/api/decision', 'included')

        # It keeps its place in a smaller TOP N, and Cull and Finish mark it too.
        window.set_top(3)
        expect(page.locator('#gallery .photo-card')).to_have_count(3)
        expect(card.locator('.mine')).to_be_visible()
        expect(page.locator('#cullChanged')).to_be_hidden()
        window.open_step('cull')
        expect(card.locator('.mine')).to_be_visible()
        expect(page.locator('#gallery .mine')).to_have_count(1)
        window.open_step('finish')
        expect(card.locator('.mine')).to_be_visible()

        # After a reload, the first answer says which photos are included.
        window.reload('/api/ranges')
        window.shows_step('rank')
        expect(card.locator('.mine')).to_have_text('★ Included')
        card.locator('.photo-img').click()
        expect(page.locator('#lbInclude')).to_have_text('★ Included')
        page.click('#lbClose')

        # Removing and restoring go the same way, and leave it included.
        window.remove(next(name for name in window.names() if name != last))
        expect(page.locator('#removedN')).to_have_text('1')
        expect(page.locator('#gallery .photo-card')).to_have_count(3)
        with page.expect_response('**/api/decision'):
            page.click('#restoreAll')
        expect(page.locator('#removedBox')).to_be_hidden()
        assert window.sent[-1] == ('/api/decision', {'restore': True})
        expect(card.locator('.mine')).to_be_visible()

        # An export with the names of the photos. The browser remembers the choice.
        window.open_step('finish')
        window.shows_photos()
        shown = window.names()
        expect(page.locator('#exportNamesHelp')).to_contain_text('rank in front')
        page.check('#exportOriginalNames')
        expect(page.locator('#exportNamesHelp')).to_contain_text('names of the photos')
        page.click('#exportBtn')
        expect(page.locator('#exportResult')).to_contain_text('Saved in')
        exported = sorted(file.name for file in app.downloads.rglob('*') if file.is_file())
        assert exported == sorted(f"{name.rsplit('.', 1)[0]}.jpg" for name in shown)
        window.reload('/api/ranges')
        window.open_step('finish')
        expect(page.locator('#exportOriginalNames')).to_be_checked()

        # And no longer included, with the button.
        card.locator('.photo-img').click()
        with page.expect_response('**/api/decision'):
            page.click('#lbInclude')
        expect(page.locator('#lbInclude')).to_have_text('☆ Include')
        page.keyboard.press('Escape')
        expect(page.locator('#lightbox')).not_to_have_class(re.compile('open'))
        expect(page.locator('#gallery .mine')).to_have_count(0)
        assert window.sent[-1][1]['choice'] is None


def test_the_order_by_date_and_the_large_view(started):
    with started() as app:
        window = app.open_window()
        page = window.page
        window.run_god_mode()
        order = page.locator('#filterBar .chip[data-order]')
        chosen = page.locator('#filterBar .chip[data-order].active')
        taken = dict(page.evaluate('ranked.map(p => [p.name, p.taken])'))
        ranks = dict(page.evaluate('ranked.map(p => [p.name, String(p.rank)])'))

        # Finish: by rank first, then by date. Each photo keeps its rank.
        by_rank = window.names()
        expect(order).to_have_text(['By rank', 'By date'])
        expect(chosen).to_have_text(['By rank'])
        order.nth(1).click()
        expect(chosen).to_have_text(['By date'])
        expect(order.nth(0)).to_have_attribute('aria-pressed', 'false')
        by_date = sorted(by_rank, key=lambda name: (taken[name], int(ranks[name])))
        assert all(taken.values()) and by_date != by_rank
        expect(page.locator('#gallery .photo-name')).to_have_text(by_date)
        expect(page.locator('#gallery .rank-num')).to_have_text([ranks[name] for name in by_date])

        # The large view goes on in the same order, also after a decision in it.
        page.locator('#gallery .photo-img').first.click()
        expect(page.locator('#lbName')).to_have_text(f'#{ranks[by_date[0]]}  {by_date[0]}')
        page.keyboard.press('ArrowRight')
        expect(page.locator('#lbName')).to_have_text(f'#{ranks[by_date[1]]}  {by_date[1]}')
        for pressed in 'true', 'false':      # included, and no longer
            with page.expect_response('**/api/decision'):
                page.keyboard.press('i')
            expect(page.locator('#lbInclude')).to_have_attribute('aria-pressed', pressed)
            expect(page.locator('#lbCount')).to_have_text(f'2 / {len(by_date)}')
        page.keyboard.press('ArrowRight')
        expect(page.locator('#lbName')).to_have_text(f'#{ranks[by_date[2]]}  {by_date[2]}')
        page.click('#lbClose')

        # It only has buttons for its photo, also when photos are removed.
        window.remove(by_date[-1])
        expect(page.locator('#removedN')).to_have_text('1')
        page.locator('#gallery .photo-img').first.click()
        buttons = page.locator('.lb-actions button:visible')
        expect(page.locator('#lbInclude')).to_be_visible()
        expect(page.locator('#lbRemove')).to_be_visible()
        assert 'Restore' not in ' '.join(buttons.all_inner_texts())
        page.click('#lbClose')

        # Rank stays in the order of the ranks, without the choice, and Finish keeps it.
        window.open_step('rank')
        window.shows_photos()
        expect(page.locator('#filterBar')).to_be_hidden()
        expect(page.locator('#gallery .photo-name')).to_have_text(
            [name for name in by_rank if name != by_date[-1]])
        page.locator('#gallery .photo-img').first.click()
        expect(page.locator('#lbRemove')).to_be_visible()
        assert 'Restore' not in ' '.join(buttons.all_inner_texts())
        page.click('#lbClose')
        with page.expect_response('**/api/decision'):
            page.click('#restoreAll')                    # the one next to the number stays
        expect(page.locator('#removedBox')).to_be_hidden()
        window.open_step('finish')
        expect(chosen).to_have_text(['By date'])
        expect(page.locator('#gallery .photo-name')).to_have_text(by_date)

        # An export is the same with either order: the files have their ranks in front.
        page.click('#exportBtn')
        expect(page.locator('#exportResult')).to_contain_text('Saved in')
        exported = sorted(file.name for file in app.downloads.rglob('*') if file.is_file())
        assert len(exported) == len(by_rank)
        for place, (file, name) in enumerate(zip(exported, by_rank), 1):
            assert int(file.split('_')[0]) == place and name.rsplit('.', 1)[0] in file, exported

        # People: the faces of each row in the order that is chosen, and the rows stay.
        def rows():
            return page.evaluate("""[...document.querySelectorAll('.person')].map(row =>
                [...row.querySelectorAll('.face')].map(face => face.title))""")
        def answer(order):                   # what the app says for an order, row by row
            return page.evaluate("""order => fetch(`/api/people?alike=${alike}&order=${order}`)
                .then(r => r.json())
                .then(d => d.people.filter(p => p.length > 1).map(p => p.map(f => f.name)))""", order)
        # With these weights, the sharpest photo of a person is not their oldest one.
        window.open_step('rank')
        with page.expect_response('**/api/weights'):
            page.evaluate("""() => ['aesthetic', 'composition', 'technical', 'color'].forEach(name => {
                const slider = document.getElementById('w_' + name);
                slider.value = 0; slider.dispatchEvent(new Event('input', {bubbles: true})); })""")
        window.open_step('people')
        window.start()
        expect(page.locator('.people')).to_be_visible()
        window.is_ready()
        expect(order).to_have_text(['By rank', 'By date'])
        expect(chosen).to_have_text(['By rank'])
        expect(order.nth(0)).to_be_enabled()
        best_first = rows()
        assert best_first == answer('rank') and all(len(row) > 1 for row in best_first)
        with page.expect_response('**/api/people?*order=date'):
            order.nth(1).click()
        expect(chosen).to_have_text(['By date'])
        expect(order.nth(0)).to_have_attribute('aria-pressed', 'false')
        oldest_first = rows()
        assert oldest_first == answer('date') != best_first
        assert [sorted(row) for row in oldest_first] == [sorted(row) for row in best_first]

        # The browser remembers both orders. After a reload, the page shows the people of a new
        # Start.
        def people_again(order):
            window.reload('/api/ranges')
            window.open_step('people')
            with page.expect_response(f'**/api/people?*order={order}'):
                window.start()
            expect(page.locator('.people')).to_be_visible()
            window.is_ready()
        window.reload('/api/ranges')
        window.open_step('finish')
        window.shows_photos()
        expect(chosen).to_have_text(['By date'])
        expect(page.locator('#gallery .photo-name')).to_have_text(by_date)
        people_again('date')
        expect(chosen).to_have_text(['By date'])
        assert rows() == oldest_first
        with page.expect_response('**/api/people?*order=rank'):
            order.nth(0).click()
        people_again('rank')
        expect(chosen).to_have_text(['By rank'])
        assert rows() == best_first


def test_a_second_start_leads_to_the_step_that_runs(started):
    with started() as app:
        first, second = app.open_window(), app.open_window()
        app.hold()
        first.start()
        first.shows_progress('Culling')
        first.reload('/api/progress/cull')   # and it goes on following the Cull
        first.shows_step('cull')
        first.shows_progress('Culling')
        first.shows_stop()

        second.expected = {('/api/run/dedup', 409)}
        second.open_step('dedup')
        second.start()
        second.says('Cull is still running')
        second.shows_step('cull')
        second.shows_stop()

        with second.page.expect_response('**/api/stop/cull'):
            second.page.click('#startBtn')
        app.release()
        for window in first, second:
            window.shows_progress('Stopped')
            window.is_ready()

        # Now the windows have other options. The second one follows with those of the app, and its
        # Stop was for its own start, which is refused.
        for window in first, second:
            window.open_step('rank')
        first.set_top(6)
        expect(second.page.locator('#topn')).to_have_value('50')
        app.hold()
        first.start()
        reading = 'Reading when the photos were taken'       # the first thing that Rank does
        first.shows_progress(reading)
        second.expected = {('/api/run/rank', 409)}
        held, already_sent = [], len(second.sent)
        second.page.route('**/api/run/rank', held.append)
        with second.page.expect_request('**/api/run/rank'):
            second.start()
        second.shows_stop()
        second.page.click('#startBtn')
        expect(second.page.locator('#startBtn')).to_have_text('Stopping…')
        held[0].continue_()
        second.says('Rank is still running')
        second.shows_progress(reading)
        second.shows_stop()
        expect(second.page.locator('#topn')).to_have_value('6')

        first.set_top(4)                     # which the second one learns when the step ends
        app.release()
        for window in first, second:
            window.shows_progress('Done')
            window.is_ready()
            expect(window.page.locator('#topn')).to_have_value('4')
            expect(window.page.locator('#gallery .photo-card')).to_have_count(4)
        assert '/api/stop/rank' not in [path for path, _ in second.sent[already_sent:]]

        # A window that only asks for the ranking keeps what the other one changed, and shows it.
        first.set_top(6)
        second.open_step('finish')
        second.open_step('rank')
        expect(second.page.locator('#topn')).to_have_value('6')
        expect(second.page.locator('#gallery .photo-card')).to_have_count(6)
        assert second.page.request.get(f'{app.url}/api/state').json()['options']['topn'] == 6


def with_one_raw_photo(route):
    """Answer with the progress of a Cull that has only shown one photo so far, a CR2 file."""
    answer = route.fetch()
    photo = {'name': 'first.cr2', 'path': '/first.cr2', 'thumb': 'data:,', 'score': '1',
             'badge': 'Sharp', 'badgeType': 'good', 'tier': 'sharp', 'raw': True, 'fmt': 'CR2',
             'heic': False, 'kept': True, 'rejected': False}
    progress = answer.json()
    progress.update(photos=[photo], stats={**progress['stats'], 'images': 1})
    route.fulfill(response=answer, json=progress)


def test_a_file_type_that_the_photos_do_not_have(started):
    """They are JPG and PNG files."""
    with started() as app:
        window = app.open_window()
        page, chosen = window.page, window.page.locator('.chip[data-t].active')
        everything = len(list(app.photos.iterdir()))
        for held, name in ('heic', 'HEIC only'), ('ext:nef', 'NEF only'):
            app.set(type=held)
            window.reload()
            window.choose(app.photos)
            expect(chosen).to_have_text(name)
            if held == 'heic':               # NEF comes below
                window.start()
                window.shows_progress('Done in')
                window.is_ready()
                expect(chosen).to_have_text('All types')
                expect(page.locator('#gallery .photo-card')).to_have_count(everything)

        # While Cull runs, a NEF file can still come.
        app.hold()
        page.route('**/api/progress/cull', with_one_raw_photo)
        window.start()
        expect(page.locator('#sImages')).not_to_have_text('0')
        expect(page.locator('#gallery')).to_contain_text('No results')
        expect(chosen).to_have_text('NEF only')
        page.unroute('**/api/progress/cull')
        app.release()
        window.shows_progress('Done in')
        window.is_ready()
        expect(chosen).to_have_text('All types')
        expect(page.locator('#gallery .photo-card')).to_have_count(everything)

        # The app gets that with the next request, here the start of Dedup.
        window.open_step('dedup')
        window.start()
        window.shows_progress('unique of')
        window.is_ready()
        assert app.options()['type'] == 'all'

        # The same if another window then chooses one.
        window.open_step('cull')
        for strictness, held in ('1.15', 'all'), ('1.2', 'heic'), ('1.25', 'all'):
            if held == 'heic':
                app.set(type='heic')
            with page.expect_response('**/api/weights'):
                page.fill('#opt', strictness)
            page.evaluate('selecting')
            expect(chosen).to_have_text('All types')
            window.shows_photos()
            assert app.options()['type'] == held

        # Another window runs Cull again. The photos that this one has say nothing about the new ones.
        app.hold()
        app.post('/api/run/cull', folder=str(app.photos), type='ext:nef')
        window.expected = {('/api/run/cull', 409)}
        window.start()
        window.says('Cull is still running')
        window.shows_stop()
        expect(chosen).to_have_text('NEF only')
        app.release()
        window.shows_progress('Done in')
        window.is_ready()
        expect(chosen).to_have_text('All types')
        window.shows_photos()


def test_photos_of_each_person(started):
    with started() as app:
        window, other = app.open_window(), app.open_window()
        page, slider, number = window.page, '#peopleCoverage', '#coverageVal'

        def choose(n):
            with page.expect_response('**/api/weights'):
                page.fill(slider, str(n))
            page.evaluate('selecting')       # until the page has used the answer
            expect(page.locator(number)).to_have_text(str(n) if n else 'off')

        window.open_step('rank')
        window.set_top(6)
        expect(page.locator(slider)).to_have_value('0')
        expect(page.locator(number)).to_have_text('off')
        choose(1)
        window.open_step('cull')             # so that Finish has nothing to look for
        window.run_god_mode()
        window.open_step('rank')
        window.shows_photos()
        once = window.names()
        # One person is blurred in their only photo.
        expect(page.locator('#appear p').first).to_have_text('👥 6 of 7 people appear. Not covered:')

        choose(2)
        twice = window.names()
        assert set(twice) != set(once) and len(twice) == len(once) == 6
        expect(page.locator('#appear')).to_contain_text(
            '6 of 7 people appear, 3 of them at least twice.')
        choose(3)
        expect(page.locator('#appear')).to_contain_text(
            '6 of 7 people appear, none of them at least 3 times.')
        assert app.options()['people_coverage'] == 3
        choose(0)
        standard = window.names()
        assert set(standard) != set(once)
        expect(page.locator('#appear')).to_be_hidden()
        assert app.options()['people_coverage'] == 0

        # Another window shows the number once it gets an answer, and so does a reload.
        choose(2)
        assert window.names() == twice
        other.open_step('rank')
        other.set_top(6)
        expect(other.page.locator(slider)).to_have_value('2')
        expect(other.page.locator(number)).to_have_text('2')
        window.reload('/api/ranges')
        window.open_step('rank')
        expect(page.locator(slider)).to_have_value('2')
        expect(page.locator(number)).to_have_text('2')
        expect(page.locator('#gallery .photo-name')).to_have_text(twice)


def test_people_follow_what_another_window_changed(started):
    with started() as app:
        window = app.open_window()
        page, held = window.page, []
        window.open_step('people')
        window.start()
        expect(page.locator('.people')).to_be_visible()
        window.is_ready()
        # Nothing is ranked yet, so the faces are in the order of the dates.
        expect(page.locator('#filterBar .chip[data-order].active')).to_have_text('By date')
        expect(page.locator('#filterBar .chip[data-order="rank"]')).to_be_disabled()

        # An answer that comes while People is shown, here to a change in Rank.
        window.open_step('rank')
        page.route('**/api/weights', held.append)
        with page.expect_request('**/api/weights'):
            page.fill('#topn', '12')
        with page.expect_response('**/api/people?*'):
            window.open_step('people')
        highest = page.locator('#alike').get_attribute('max')
        app.set(alike=float(highest))
        with page.expect_response(f'**/api/people?alike={highest}&order=*'):
            held[0].continue_()
        expect(page.locator('#alike')).to_have_value(highest)


def test_changes_that_wait_or_fail(started):
    with started() as app:
        window = app.open_window()
        page, held, changes = window.page, [], []
        page.on('request', lambda r: '/api/weights' in r.url and changes.append(r.post_data_json))

        # The answer to a later change comes first, and doesn't have the earlier one yet.
        window.open_step('rank')
        page.route('**/api/weights', lambda route: route.continue_() if held
                   else held.append(route))
        with page.expect_request('**/api/weights'):
            page.fill('#topn', '12')
        with page.expect_response('**/api/weights') as later:
            page.fill('#w_color', '40')
        assert later.value.json()['options']['topn'] == 50
        page.evaluate('selecting')           # until the page has used that answer
        expect(page.locator('#topn')).to_have_value('12')
        with page.expect_response('**/api/weights'):
            held[0].continue_()
        assert app.options()['topn'] == 12
        page.unroute('**/api/weights')

        # A change that didn't get there is sent again with the next one.
        window.expected = {('/api/weights', NO_ANSWER)}
        page.route('**/api/weights', lambda route: route.abort(), times=1)
        page.fill('#topn', '8')
        window.says("The selection couldn't be updated")
        with page.expect_response('**/api/weights'):
            page.fill('#w_color', '35')
        assert changes[-1] == {'topn': 8, 'weights': {'color': 35}}
        assert (app.options()['topn'], app.options()['weights']['color']) == (8, 35)

        # Without the settings of the app, the page sends nothing, but keeps what was changed.
        window.expected = {('/api/state', NO_ANSWER)}
        page.route('**/api/state', lambda route: route.abort())
        window.reload()
        window.open_step('rank')
        changes.clear()
        page.fill('#topn', '9')
        window.says("The selection couldn't be updated")
        assert changes == [] and app.options()['topn'] == 8
        page.unroute('**/api/state')
        with page.expect_response('**/api/weights'):
            page.fill('#w_color', '30')
        assert changes == [{'topn': 9, 'weights': {'color': 30}}]


def test_a_small_picture_that_was_cut_off(started):
    """The first download of every small picture fails. The page asks again, and shows them."""
    with started() as app:
        window, cut = app.open_window(), set()
        page = window.page
        window.expected.add(('/api/thumb', NO_ANSWER))

        def once(route):
            if 'again=' in route.request.url or route.request.url in cut:
                return route.continue_()
            cut.add(route.request.url)
            route.abort()
        page.route(SMALL_PICTURE, once)
        window.start()
        window.shows_progress('Done in')
        window.shows_photos()
        page.wait_for_function("""cut => {
            const all = [...document.querySelectorAll('#gallery img.photo-img')];
            const again = all.filter(im => im.src.includes('again=') && im.naturalWidth);
            return cut && again.length === cut && all.every(im => !im.complete || im.naturalWidth);
        }""", arg=len(cut))
        assert cut
        page.unroute(SMALL_PICTURE)

        # The ranking keeps a picture that it got in this way, and doesn't ask for it once more.
        window.open_step('rank')
        window.start()
        window.shows_progress('ranked')
        window.shows_photos()
        before = window.failures('/api/thumb')
        page.fill('#topn', '5')
        expect(page.locator('#gallery .photo-card')).to_have_count(5)
        assert window.failures('/api/thumb') == before


def test_a_tier_that_is_saved_after_another_step_was_opened(started):
    """The answer comes when the page shows the ranking. That stays, and Cull has the tier."""
    with started() as app:
        window = app.open_window()
        page, badge = window.page, window.page.locator('#gallery .badge-tier').first
        window.start()
        window.shows_progress('Done in')
        window.open_step('rank')
        window.start()
        window.shows_progress('ranked')
        window.shows_photos()
        ranked = window.names()
        window.open_step('cull')
        window.shows_photos()
        tier, held = badge.get_attribute('data-tier'), []
        page.route('**/api/toggle-status', held.append)
        with page.expect_request('**/api/toggle-status'):
            badge.click()
        window.open_step('rank')
        expect(page.locator('#gallery .photo-name')).to_have_text(ranked)
        with page.expect_event('requestfinished', lambda r: '/toggle-status' in r.url):
            held[0].continue_()
        page.wait_for_timeout(500)           # the page has used the answer by then
        expect(badge).to_have_count(0)
        expect(page.locator('#gallery .rank-num')).to_have_count(len(ranked))
        assert window.names() == ranked
        page.unroute('**/api/toggle-status')
        window.open_step('cull')
        expect(badge).to_have_attribute(
            'data-tier', {'sharp': 'soft', 'soft': 'blurry', 'blurry': 'sharp'}[tier])


def test_god_mode_stops_after_a_failure(started):
    with started() as app:
        window = app.open_window()
        app.dedup_fails.set()
        window.page.click('#godBtn')
        window.says(f'God Mode stopped, because Dedup failed. Error: {FAILURE}')
        window.shows_step('dedup')
        window.shows_progress(f'Error: {FAILURE}')
        window.is_ready()

        app.dedup_fails.clear()
        window.start()
        window.shows_progress('Done in')
        window.shows_photos()
        window.is_ready()
        window.run_god_mode()


def test_a_setting_that_changes_while_god_mode_runs(started):
    """Rank then has another one than Dedup had, and doesn't build on it. Finish says so too."""
    with started() as app:
        window = app.open_window()
        page, note = window.page, window.page.locator('#cullChanged')

        def hold_dedup(route):               # Cull has ended by then
            app.hold()
            route.continue_()
        page.route('**/api/run/dedup', hold_dedup)
        page.click('#godBtn')
        window.shows_step('dedup')
        window.shows_progress('Deduping')
        with page.expect_response('**/api/weights'):
            page.select_option('#pairMode', 'raw')
        page.unroute('**/api/run/dedup')
        app.release()
        window.says('God mode complete')
        window.shows_step('finish')
        window.shows_photos()
        said = 'RAW+JPG pairs changed since Dedup, so this TOP N can have duplicates.'
        expect(note).to_contain_text(said)
        window.reload()
        window.shows_step('rank')
        for step in 'finish', 'rank':
            window.open_step(step)
            window.shows_photos()
            expect(note).to_contain_text(said)

        for step, done in ('dedup', 'unique of'), ('rank', 'dedup survivors'):
            window.open_step(step)
            window.start()
            window.shows_progress(done)
            window.is_ready()
        window.shows_photos()
        expect(note).to_be_empty()


def test_a_start_that_gets_no_answer(started):
    with started() as app:
        window = app.open_window()
        window.expected = {('/api/run/cull', NO_ANSWER)}
        window.page.route('**/api/run/cull', lambda route: route.abort())
        window.start()
        window.says("Cull couldn't be started. Is Photo Curator still running?")
        window.is_ready()

        window.page.unroute('**/api/run/cull')
        window.start()
        window.shows_progress('Done in')
        window.shows_photos()
        window.is_ready()

        # Stop before the answer: it is sent once the app has accepted the start.
        app.hold()
        held = []
        window.page.route('**/api/run/cull', held.append)
        with window.page.expect_request('**/api/run/cull'):
            window.start()
        window.shows_stop()
        window.page.click('#startBtn')
        expect(window.page.locator('#startBtn')).to_have_text('Stopping…')
        assert '/api/stop/cull' not in [path for path, _ in window.sent]
        with window.page.expect_response('**/api/stop/cull'):
            held[0].continue_()
        app.release()
        window.shows_progress('Stopped')
        window.is_ready()
        assert [path for path, _ in window.sent].count('/api/stop/cull') == 1

        # The same, but the answer is lost, although the app has accepted the start.
        app.hold()
        with window.page.expect_request('**/api/run/cull'):
            window.start()
        window.shows_stop()
        window.page.click('#startBtn')
        expect(window.page.locator('#startBtn')).to_have_text('Stopping…')
        assert held[1].fetch().status == 200
        with window.page.expect_response('**/api/stop/cull'):
            held[1].abort()
        app.release()
        window.shows_progress('Stopped')
        window.is_ready()

        # The answer is lost without a Stop: the page sees that the step runs, and follows it.
        app.hold()
        with window.page.expect_request('**/api/run/cull'):
            window.start()
        assert held[2].fetch().status == 200
        with window.page.expect_request('**/api/progress/cull'):
            held[2].abort()
        window.shows_stop()
        app.release()
        window.shows_progress('Done in')
        window.shows_photos()
        window.is_ready()
        assert window.page.evaluate('allMessages').count(
            "Cull couldn't be started. Is Photo Curator still running?") == 1      # the first start


def test_a_stop_that_does_not_reach_the_app(started):
    """The step goes on, so the page says so and the button can stop it again."""
    with started() as app:
        window = app.open_window()
        page = window.page
        app.hold()
        window.start()
        window.shows_progress('Culling')
        window.expected = {('/api/stop/cull', NO_ANSWER)}
        page.route('**/api/stop/cull', lambda route: route.abort(), times=1)
        page.click('#startBtn')
        window.says("Cull couldn't be stopped. Is Photo Curator still running?")
        window.shows_stop()
        expect(page.locator('#startBtn')).to_be_enabled()
        window.shows_progress('Culling')

        with page.expect_response('**/api/stop/cull'):
            page.click('#startBtn')
        app.release()
        window.shows_progress('Stopped')
        window.is_ready()
        assert [path for path, _ in window.sent].count('/api/stop/cull') == 2

        # The same for an export. The page follows it for as long as it has no answer about it.
        window.run_god_mode()
        button, held, released = page.locator('#exportBtn'), [], []
        window.expected = {('/api/stop/export', NO_ANSWER), ('/api/progress/export', CUT_OFF)}
        page.route('**/api/progress/export',
                   lambda route: route.continue_() if released else held.append(route))
        button.click()
        expect(button).to_have_text('■ Stop export')
        page.route('**/api/stop/export', lambda route: route.abort(), times=1)
        button.click()
        window.says("The export couldn't be stopped. Is Photo Curator still running?")
        expect(button).to_have_text('■ Stop export')
        expect(button).to_be_enabled()
        released.append(True)
        held.pop().continue_()
        window.says('exported')
        expect(button).to_contain_text('⬇ Export')
        expect(button).to_be_enabled()


def test_a_lost_connection_while_a_step_runs(started):
    with started() as app:
        window = app.open_window()
        app.hold()
        window.start()
        window.shows_progress('Culling')

        window.expected = {('/api/progress/cull', NO_ANSWER), ('/api/run/cull', 409)}
        with window.page.expect_event('requestfailed', lambda r: '/progress/cull' in r.url):
            window.page.route('**/api/progress/cull', lambda route: route.abort(), times=1)
        for _ in range(2):                   # so the page has used the first of these answers
            with window.page.expect_response('**/api/progress/cull'):
                pass
        window.shows_progress('Culling')
        window.shows_stop()
        assert window.page.evaluate('allMessages') == []

        window.page.route('**/api/progress/cull', lambda route: route.abort())
        window.says('The connection to Photo Curator was lost. Is it still running?')
        window.is_ready()
        assert window.failures('/api/progress/cull') == 1 + 3
        window.shows_progress('The connection was lost.')

        window.page.unroute('**/api/progress/cull')
        window.start()                       # Cull still runs, so this leads back to it
        window.says('Cull is still running')
        window.shows_progress('Culling')
        window.shows_stop()
        app.release()
        window.shows_progress('Done in')
        window.shows_photos()
        window.is_ready()


def test_an_answer_that_arrives_slowly(started):
    """A long answer over a slow connection takes longer than the limit, which is for each part of
    it. So that is no lost connection. An answer that stops in the middle is a request that
    failed."""
    with started() as app:
        window = app.open_window()
        page = window.page
        app.hold()
        window.start()
        window.shows_progress('Culling')

        def next_answer():
            """How many seconds the next answer about the progress took that arrived completely."""
            with page.expect_event('requestfinished', lambda r: '/progress/cull' in r.url) as asked:
                pass
            return asked.value.timing['responseEnd'] / 1000

        app.slow.set()
        took = next_answer()
        if took < ANSWER_LIMIT:              # that one was on its way already
            took = next_answer()
        assert took > ANSWER_LIMIT
        app.slow.clear()
        for _ in range(2):                   # so the page has used the slow answer
            next_answer()
        window.shows_progress('Culling')
        window.shows_stop()

        window.expected = {('/api/progress/cull', CUT_OFF)}
        with page.expect_event('requestfailed', lambda r: '/progress/cull' in r.url):
            app.stalls.set()
        app.stalls.clear()
        for _ in range(2):
            next_answer()
        window.shows_progress('Culling')
        window.shows_stop()
        assert page.evaluate('allMessages') == []
        app.release()
        window.shows_progress('Done in')
        window.shows_photos()
        window.is_ready()

