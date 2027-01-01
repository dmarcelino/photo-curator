"""The rules that keep the code in order. They read the imports and calls in the source, so
they don't notice what is imported or called by a name made at run time. The checks of the page
look at what the app sends to the browser.

An import that makes a circle can keep the app from starting. Then conftest.py fails, and no
test runs. With `--noconftest`, the tests in this file still say which import is wrong."""

import ast
import importlib.util
import os
import re
import shutil
import subprocess
import tarfile
import zipfile
from html.parser import HTMLParser
from pathlib import Path

import pytest

import curator

ROOT = Path(__file__).resolve().parent.parent
CORE = {file.stem: file for file in (ROOT / 'curator').glob('*.py')}
WEB = {file.stem: file for file in (ROOT / 'web').glob('*.py')}

# The levels of `curator/`: a module imports only from lower ones. ARCHITECTURE.md has the same
# table, for people.
LEVELS = {
    '__main__': 8,
    'cli': 7,
    'pipeline': 6,
    'improvements': 5,
    'coverage': 4, 'faces': 4, 'measure': 4,
    'bodies': 3, 'decide': 3, 'dedup': 3, 'export': 3, 'store': 3,
    'brighter': 2, 'dates': 2, 'folders': 2, 'models': 2, 'ranking': 2,
    '__init__': 1, 'crops': 1, 'images': 1, 'paths': 1, 'people': 1, 'sharpness': 1,
    'workers': 1,
}

# What each module of `web/` may import from the others. ARCHITECTURE.md has the same table.
WEB_IMPORTS = {
    '__init__': (),
    'app': ('pictures', 'session', 'steps', 'system'),
    'pictures': (),
    'session': ('pictures',),
    'steps': ('pictures', 'session', 'system'),
    'system': (),
}
WITH_THE_ROUTES = 'app'                      # the only module that may know Flask

NETWORK = ('aiohttp', 'asyncio', 'ftplib', 'http', 'httpx', 'imaplib', 'poplib', 'requests',
           'smtplib', 'socket', 'socketserver', 'ssl', 'telnetlib', 'urllib.request', 'urllib3',
           'websocket', 'websockets', 'xmlrpc')

# The modules that decide from values, and what they can import: nothing in it reads a file.
DECIDING = ('brighter', 'coverage', 'crops', 'decide', 'people')
HARMLESS = ('collections', 'dataclasses', 'math', 'numpy', 'typing',
            *(f'curator.{module}' for module in DECIDING))
# Exceptions: these come from modules that can read, but only work on what they are given.
ALSO_HARMLESS = {
    # The file type and the RAW+JPG pairs follow from the names of the photos.
    'decide': ('pathlib.Path', 'curator.folders.collapse_raw_jpg_pairs',
               'curator.folders.filter_ftype', 'curator.images.is_raw'),
    # The correction of an accepted version changes the pixels of an open photo.
    'brighter': ('cv2', 'PIL.Image'),
}
# Names of functions that read or write files. Not `replace`, which dataclasses and texts have too.
# Accepted limit: another name for one isn't noticed, such as `f = cv2.imread; f(path)` or
# `from PIL.Image import open as get`.
OPENING = re.compile(r'open|open_\w+|\w*imread\w*|connect|read|read_\w+|load|loadtxt|genfromtxt'
                     r'|fromfile|memmap|stat|lstat|exists|is_?file|is_?dir|iterdir|r?glob|listdir'
                     r'|scandir|walk|samefile|urlopen'
                     r'|\w*imwrite\w*|write|write_\w+|writelines|save|savez|savez_compressed'
                     r'|savetxt|tofile|dump|mkdir|rmdir|touch|unlink|rename|symlink_to'
                     r'|hardlink_to|chmod')


def tree_of(file):
    return ast.parse(file.read_text(encoding='utf-8'), str(file))


def imports(file):
    """Everything that a file imports, also inside functions, with its full name: both
    `from .store import Photo` and `from curator.store import Photo` are `curator.store.Photo`.
    Also what it takes from that with a dot: `curator.store` after `import curator`."""
    tree, found, names = tree_of(file), set(), {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
                first = alias.name.split('.')[0]      # `import urllib.parse` gives the name urllib
                names[alias.asname or first] = alias.name if alias.asname else first
        elif isinstance(node, ast.ImportFrom):
            package = file.relative_to(ROOT).parts[:-1]
            of = [*package[:len(package) - node.level + 1]] if node.level else []
            of += [node.module] if node.module else []
            for alias in node.names:
                names[alias.asname or alias.name] = '.'.join([*of, alias.name])
                found.add(names[alias.asname or alias.name])
    return found | {f'{names[node.value.id]}.{node.attr}' for node in ast.walk(tree)
                    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id in names}


def is_part_of(name, modules):
    return any(name == module or name.startswith(f'{module}.') for module in modules)


def calls(tree):
    """The names of all that is called: `open` for open(…), `.open` for Image.open(…)."""
    called = [node.func for node in ast.walk(tree) if isinstance(node, ast.Call)]
    return {f.id if isinstance(f, ast.Name) else f'.{f.attr}' for f in called
            if isinstance(f, (ast.Name, ast.Attribute))}


def functions(module):
    return {node.name: node for node in tree_of(CORE[module]).body
            if isinstance(node, ast.FunctionDef)}


def opening(code, module):
    """The calls in `code` that open a file, by their names. A function of the same module can
    have such a name: what counts is what it calls itself."""
    return {name for name in calls(code) - set(functions(module))
            if OPENING.fullmatch(name.lstrip('.'))}


def with_what_it_calls(module, function):
    """{(module, name): code} of a function, and of all functions of `curator/` that it calls."""
    found, todo = {}, [(module, function)]
    while todo:
        module, function = todo.pop()
        code = functions(module).get(function)
        if code and (module, function) not in found:
            found[module, function] = code
            names = {name.lstrip('.') for name in calls(code)}
            todo += [(module, name) for name in names]
            taken = [name.split('.') for name in imports(CORE[module])]
            todo += [(name[1], name[2]) for name in taken if name[0] == 'curator'
                     and len(name) == 3 and name[1] in CORE and name[2] in names]
    return found


def listed(names):
    return ', '.join(sorted(names)) or 'nothing'


# --------------------------------------------------------------------------- #
#  The app
# --------------------------------------------------------------------------- #
def test_only_models_uses_the_network():
    packages = [file.parent for file in ROOT.glob('*/__init__.py')]
    files = [*ROOT.glob('*.py'), *(file for package in packages for file in package.rglob('*.py'))]
    expected = {ROOT / 'photo_curator.py', ROOT / 'web' / 'app.py',
                ROOT / 'curator' / 'models.py'}
    assert expected <= set(files), (
        f'Not found: {listed(str(file.relative_to(ROOT)) for file in expected - set(files))}. '
        'This test has to look at the page and at the one module that may use the network. If one '
        'has moved, correct its path in this test, and check that `files` has all of the app.')
    wrong = {file.relative_to(ROOT).as_posix(): listed(those) for file in files
             if file != CORE['models']
             and (those := {name for name in imports(file) if is_part_of(name, NETWORK)})}
    assert not wrong, (
        f'These files import something that uses the network: {wrong}. The app works offline: '
        'only curator/models.py may contact another computer, in install(), after the user asked '
        'for it. To take an address apart, urllib.parse is allowed.')


def test_the_guard_checks_every_request(app):
    for_all_routes = [f.__name__ for f in app.app.before_request_funcs.get(None, [])]
    assert '_guard_request' in for_all_routes, (
        '_guard_request() is not registered for the whole app, so other websites can use the '
        'server. It has to be decorated with @app.before_request, on the one Flask app that has '
        f'all routes. Registered now: {listed(for_all_routes)}.')


def page_functions():
    """(its name, its code) of each function of the page's Python, and of what is outside them."""
    packages = [file.parent for file in ROOT.glob('*/__init__.py') if file.parent.name != 'curator']
    files = [*ROOT.glob('*.py'), *(file for package in packages for file in package.rglob('*.py'))]
    return [(getattr(node, 'name', f'line {node.lineno}'), node)
            for file in files for node in tree_of(file).body]


# What may start a thread in the page's Python: the start of every step, and what runs next to any
# step. Accepted limit: another name for Thread, or a class made from it, isn't noticed.
STARTS_STEPS = 'start_step'
STARTS_THREADS = {STARTS_STEPS, 'api_dates', 'api_install_people', 'api_export'}


def test_only_one_function_starts_steps():
    starting = {name for name, code in page_functions()
                if {called.lstrip('.') for called in calls(code)}
                & {'Thread', 'Timer', 'ThreadPoolExecutor'}}
    wrong = starting - STARTS_THREADS
    assert not wrong, (
        f'{listed(wrong)} starts a thread. In the page, only {listed(STARTS_THREADS)} may do that. '
        f'A step is started by {STARTS_STEPS}(), for all steps in the same way: it refuses a second '
        'one, keeps a Stop that comes early, and the step ends in _ending(). Add the step to '
        'NEW_ENTRY in web/session.py and to _asked() in web/steps.py, and let the route call it. '
        'Only for something that runs next to any step, as an export does, add its function to '
        'STARTS_THREADS in tests/test_architecture.py.')
    assert starting == STARTS_THREADS, (
        f'{listed(STARTS_THREADS - starting)} no longer starts a thread. If it was renamed or '
        'removed, correct STARTS_THREADS in tests/test_architecture.py.')


# What may write these fields of a step, and what runs next to any step and has its own.
# start_step() also puts back what claim() returned, which this test can't see.
WRITES = {'running': {'claim', '_ending'}, 'cancel': {'claim', 'api_stop'}}
WRITES_ITS_OWN = {'api_dates', 'run_dates', 'api_install_people', 'run_install', 'api_export',
                  'run_export'}


def written(code):
    """The fields in `s['running'] = …`, `s.update(running=…)` and `s.update({'running': …})`."""
    for node in ast.walk(code):
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            yield getattr(node.slice, 'value', None)
        elif isinstance(node, ast.Call) and getattr(node.func, 'attr', None) == 'update':
            yield from (keyword.arg for keyword in node.keywords)
            yield from (getattr(key, 'value', None) for given in node.args
                        if isinstance(given, ast.Dict) for key in given.keys)


@pytest.mark.parametrize('field', WRITES)
def test_only_starting_and_ending_a_step_writes(field):
    writing = {name for name, code in page_functions() if field in written(code)} - WRITES_ITS_OWN
    assert writing == WRITES[field], (
        f'{listed(writing)} writes `{field}`. For a step, only {listed(WRITES[field])} may do that, '
        'so that all steps start and end in the same way. In the work of a step, raise Stopped or '
        'an error, or return: _ending() does the rest. Only for something that runs next to any '
        'step, as an export does, add its function to WRITES_ITS_OWN in tests/test_architecture.py. '
        'If a function was renamed, correct WRITES there.')


def defined_in(file):
    """The names that a module makes itself, outside its functions."""
    names = set()
    for node in tree_of(file).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            names |= {part.id for part in ast.walk(node)
                      if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)}
    return names


def taken_from_web(file):
    """(module, name) of all that a file takes from the modules of `web/`. The name is '' for a
    module as a whole."""
    parts = [name.split('.') for name in imports(file) if is_part_of(name, ['web'])]
    return {(part[1], part[2] if len(part) > 2 else '') if len(part) > 1 and part[1] in WEB
            else ('__init__', '') for part in parts}


def test_every_module_of_the_page_is_known():
    nested = {file.relative_to(ROOT).as_posix() for file in (ROOT / 'web').rglob('*.py')
              if file not in WEB.values()}
    assert not nested and set(WEB_IMPORTS) == set(WEB), (
        f'In a subfolder of web/: {listed(nested)}. Not in WEB_IMPORTS: '
        f'{listed(set(WEB) - set(WEB_IMPORTS))}. In it, but missing in web/: '
        f'{listed(set(WEB_IMPORTS) - set(WEB))}. Put a module directly in web/, and say in '
        'WEB_IMPORTS in tests/test_architecture.py what it may import from the others.')


@pytest.mark.parametrize('module', sorted(WEB))
def test_a_module_of_the_page_imports_only_what_it_may(module):
    allowed = WEB_IMPORTS.get(module, ())
    wrong = {other for other, _ in taken_from_web(WEB[module]) if other != '__init__'} - {*allowed}
    assert not wrong, (
        f'web/{module}.py imports {listed(wrong)}. Of the modules in web/, it may import '
        f'{listed(allowed)}. Pass the value as an argument, or move the code to a module that may '
        'import both.')


@pytest.mark.parametrize('module', sorted({*WEB} - {WITH_THE_ROUTES}))
def test_only_the_module_with_the_routes_knows_flask(module):
    wrong = {name for name in imports(WEB[module]) if is_part_of(name, ['flask', 'werkzeug'])}
    assert not wrong, (
        f'web/{module}.py imports {listed(wrong)}. Only web/{WITH_THE_ROUTES}.py may do that, so '
        'that everything else can be tested without a request. Return plain values, and let the '
        'route make an answer of them.')


def test_no_module_of_the_page_passes_a_name_on():
    """Or a test could replace a name in a module that doesn't use it, and would change nothing."""
    wrong = {f'{other}.{name} (in {file.relative_to(ROOT).as_posix()})'
             for file in [*ROOT.glob('*.py'), *WEB.values()]
             for other, name in taken_from_web(file) if name and name not in defined_in(WEB[other])}
    assert not wrong, (
        f'Taken from a module of web/ that only imports it: {listed(wrong)}. Import it from the '
        'module that defines it.')


def test_function_names_are_unique_in_the_page():
    """The rules about who starts threads and who writes `running` go by the names alone."""
    names = [name for name, code in page_functions() if isinstance(code, ast.FunctionDef)]
    twice = {name for name in names if names.count(name) > 1}
    assert not twice, (
        f'Two functions of the page have the same name: {listed(twice)}. Rename one of them.')


def test_nothing_imports_the_start_file():
    # Also a program in a text, which some tests start, and an import by a name in quotes. But not
    # a sentence such as "taken from" and then the file with its ending.
    in_text = re.compile(r'\b(?:(?:import|from) (?:[\w.]+, *)*|import_module\([\'"])'
                         r'photo_curator\b(?!\.py)')
    files = [*WEB.values(), *CORE.values(), *(ROOT / 'tests').glob('*.py'),
             *(ROOT / 'packaging').glob('*.py')]
    wrong = {file.relative_to(ROOT).as_posix() for file in files
             if any(is_part_of(name, ['photo_curator']) for name in imports(file))
             or in_text.search(file.read_text(encoding='utf-8'))}
    wrong -= {'tests/benchmark.py'}          # which also measures versions that had it all there
    assert not wrong, (
        f'{listed(wrong)} imports photo_curator.py, which only starts the app. Import the module '
        'that has what is needed.')


# --------------------------------------------------------------------------- #
#  The core
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize('module', sorted(CORE))
def test_the_core_imports_neither_flask_nor_the_page(module):
    """test_package.py looks at what is loaded. This also sees an import inside a function."""
    wrong = {name for name in imports(CORE[module]) if is_part_of(name, ('flask', 'photo_curator', 'web'))}
    assert not wrong, (
        f'curator/{module}.py imports {listed(wrong)}. The command line shares curator/, so it '
        'must work without Flask and the page. Pass what is needed as an argument, or move the '
        'code that needs a request to web/app.py, which may import curator.')


def test_every_module_has_a_level():
    nested = {file.relative_to(ROOT).as_posix() for file in (ROOT / 'curator').rglob('*.py')
              if file not in CORE.values()}
    assert not nested, (
        f'{listed(nested)} is in a subfolder. curator/ stays flat: these tests only know the '
        'levels of modules directly in it. Move the module to curator/ and give it a level.')
    assert set(LEVELS) == set(CORE), (
        f'Without a level: {listed(set(CORE) - set(LEVELS))}. With a level, but missing in '
        f'curator/: {listed(set(LEVELS) - set(CORE))}. Correct LEVELS in '
        'tests/test_architecture.py and the table in ARCHITECTURE.md. The level of a module is '
        'above those of all modules that it imports.')


@pytest.mark.parametrize('module', sorted(CORE))
def test_a_module_imports_only_from_lower_levels(module):
    level = LEVELS.get(module, 0)
    used = {name.split('.')[1] if name.split('.')[1] in CORE else '__init__'
            for name in imports(CORE[module]) if name.startswith('curator.')}
    wrong = {f'{other} (level {LEVELS.get(other)})' for other in used
             if LEVELS.get(other, level) >= level}
    allowed = {other for other in LEVELS if LEVELS[other] < level}
    assert not wrong, (
        f'curator/{module}.py is on level {level} and imports {listed(wrong)}. It may import only '
        f'from lower levels: {listed(allowed)}. Pass the value or the function as an argument, or '
        'move the code to a module that may import both. Only if the module really belongs '
        'higher, change its level here in LEVELS and in ARCHITECTURE.md.')


@pytest.mark.parametrize('module', DECIDING)
def test_a_deciding_module_imports_nothing_that_reads(module):
    allowed = HARMLESS + ALSO_HARMLESS.get(module, ())
    wrong = {name for name in imports(CORE[module]) if not is_part_of(name, allowed)}
    assert not wrong, (
        f'curator/{module}.py decides from values only, but imports {listed(wrong)}. Allowed are '
        f'{listed(allowed)}. Get the values as arguments, and read them in the module that calls '
        'this one. If the import can neither read a file nor a database, add it to HARMLESS in '
        'tests/test_architecture.py.')


@pytest.mark.parametrize('module', DECIDING)
def test_a_deciding_module_reads_nothing(module):
    wrong = opening(tree_of(CORE[module]), module)
    # Also not in the functions that it takes from modules that can read.
    for name in ALSO_HARMLESS.get(module, ()):
        if name.startswith('curator.'):
            _, other, function = name.split('.')
            assert other in CORE and function in functions(other), (
                f'ALSO_HARMLESS in tests/test_architecture.py allows {name} in '
                f'curator/{module}.py, but there is no such function. If it was moved or renamed, '
                'correct the name there. If it was removed, remove it there.')
            wrong |= {f'{call} (in {place}.{caller})'
                      for (place, caller), code in with_what_it_calls(other, function).items()
                      for call in opening(code, place)}
    assert not wrong, (
        f'curator/{module}.py decides from values only, so that a slider gives a new result at '
        f'once, but calls {listed(wrong)}. It may calculate with its arguments, and open no file '
        'and no database, neither to read nor to write. Measure in curator/measure.py, faces.py '
        'or bodies.py, and pass the values. This test goes by the name of what is called. If '
        'yours opens nothing, give it another name. A function of the module itself can have any '
        'name.')


# What says which settings are valid, and which results they make outdated. It is in a module that
# can read, because the limits of one belong to a model.
OF_THE_SETTINGS = ('defaults', 'limits_of', 'described', 'file_type', 'changed', 'outdated_by')


@pytest.mark.parametrize('function', OF_THE_SETTINGS)
def test_checking_settings_reads_nothing(function):
    those = with_what_it_calls('pipeline', function)
    assert those, (
        f'There is no {function}() in curator/pipeline.py. If it was renamed or removed, correct '
        'OF_THE_SETTINGS in tests/test_architecture.py.')
    wrong = {f'{call} (in {place}.{caller})' for (place, caller), code in those.items()
             for call in opening(code, place)}
    assert not wrong, (
        f'{function}() in curator/pipeline.py calls {listed(wrong)}. Whether a setting is valid, '
        'or makes a result outdated, follows from the values alone, so that a request can be '
        'checked at any time, also while a step runs. Open no file and no database in there.')


# --------------------------------------------------------------------------- #
#  The page
# --------------------------------------------------------------------------- #
def without_comments(script):
    """Texts in quotes come first, so that `'http://…'` stays. Not exact, as it knows neither
    regular expressions nor a template inside another one: a comment can be left."""
    text = r"""'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`"""
    return re.sub(rf'({text})|//[^\n]*|/\*.*?\*/', lambda m: m[1] or ' ', script, flags=re.S)


class Page(HTMLParser):
    """The page as the browser gets it: `ids` and `steps` of the markup, its `scripts` in their
    order, also those in files, and all of them as one `script` without comments."""

    def __init__(self, client):
        super().__init__()
        self.ids, self.steps, self.scripts = set(), set(), []
        self._client, self._in_script = client, False
        self.feed(client.get('/').get_data(as_text=True))
        self.script = without_comments('\n'.join(self.scripts))

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        self.ids.add(attributes.get('id'))
        self.steps.add(attributes.get('data-step'))
        self._in_script = tag == 'script'
        if self._in_script:
            self.scripts.append('')
        if self._in_script and 'src' in attributes:
            self.handle_data(self.text_of(attributes['src'], 'text/javascript'))
        if tag == 'link' and attributes.get('rel') == 'stylesheet':
            self.text_of(attributes['href'], 'text/css')

    def text_of(self, address, kind):
        response = self._client.get(address)
        assert response.status_code == 200, f'The page refers to {address}, which is missing.'
        assert response.content_type == f'{kind}; charset=utf-8', (
            f'The app serves {address} as {response.content_type}, not as {kind}, so the browser '
            'can refuse it. web/app.py sets the types with mimetypes.add_type().')
        # A checkout on Windows can have other line endings.
        return response.get_data(as_text=True).replace('\r\n', '\n')

    def handle_endtag(self, tag):
        self._in_script = False

    def handle_data(self, data):              # can get a script in several parts
        if self._in_script:
            self.scripts[-1] += data

    def values(self, variable):
        """What a variable can be in the script, where an id or an address is made with it."""
        script = self.script
        if variable in ('step', 'runningStep'):
            return self.steps - {None}
        if variable == 'kind':                    # of a suggestion
            return set(re.findall(r"\b(?:check|changed)\('(\w+)'", script))
        if variable == 'k':                       # of a weight
            lists = re.findall(r'\bconst CATS=\[(\[.*?\])\];', script)
        elif variable == 'id':
            lists = re.findall(r'\[((?:\[[^][]*\],?)+)\]\.forEach\(\(\[id\b', script)
        else:
            return set()
        found = {first for those in lists for first in re.findall(r"\['([\w-]+)'", those)}
        if variable == 'id':                      # also given to a function: `show=(id,text)=>`
            for function in re.findall(r'\b(\w+)=\(?id\b[^=]*=>', script):
                found |= self.given_to(function)
        return found

    def given_to(self, function):
        return set(re.findall(rf"\b{function}\('([\w-]+)'", self.script))

    def texts_after(self, before):
        """The texts in quotes after `before`, as templates: 'gallery', and w_${k} for both
        'w_'+k and `w_${k}`."""
        found = re.findall(before + r"""\s*(['"`])(.*?)\1(?:\s*\+\s*([\w.]+))?""", self.script)
        return {text + (f'${{{variable}}}' if variable else '') for _, text, variable in found}

    def each(self, template):
        """All that a template such as `w_${k}` can be. Nothing if its variable is unknown."""
        variable = re.search(r'\$\{(.*?)\}', template)
        if not variable:
            return {template}
        return {text for value in self.values(variable[1])
                for text in self.each(template.replace(variable[0], value))}


@pytest.fixture
def page(client):
    return Page(client)


def test_the_script_parses(page):
    node = shutil.which('node')
    if not node:
        if os.environ.get('CI'):                  # set by GitHub: nobody would notice a skip
            pytest.fail("Node is missing, which checks the syntax of the page's script. The "
                        'workflow has to install it, with actions/setup-node.')
        pytest.skip('Node is not installed, so the syntax of the script is not checked')
    assert page.scripts, (
        'The page has no script, so there is nothing to check. Page in tests/test_architecture.py '
        'finds what is in <script>, and the files that <script src="…"> names. If the page gets '
        'its script in another way, add that there.')
    # All together too: the browser refuses a script that declares a `const` of an earlier one.
    # Limit: they are checked as CommonJS, where `return` outside of a function is allowed. Not as
    # files, because Node's message would have their full path.
    for script in [*page.scripts, '\n'.join(page.scripts)]:
        result = subprocess.run([node, '--check', '--input-type=commonjs', '-'], input=script,
                                capture_output=True, text=True, encoding='utf-8')
        assert result.returncode == 0, (
            "The page's script has a syntax error, so nothing on the page would work. The number "
            f'after [stdin] is the line in the script, or in all of them one after another if each '
            f'is right on its own:\n{result.stderr}')


def test_every_address_in_the_script_is_a_route(app, page):
    # '/api/exif?path='+…, '/api/run/'+step, `/api/${kind}/problems`. The method isn't checked.
    literal = re.compile(r"""(['"`])(/api/(?:[\w/-]|\$\{[^{}`]+\})*)(\?[^'"`]*)?\1"""
                         r"""(?:\s*\+\s*([\w.]+\(?))?""")
    found = [m[2] + (f'${{{m[4]}}}' if m[4] and not m[3] else '')
             for m in literal.finditer(page.script)]
    # A call, such as encodeURIComponent(path), can give anything.
    templates = {re.sub(r'\$\{[^{}]*\([^{}]*\}', 'any-value', address) for address in found}
    assert len(found) == page.script.count('/api/') > 0, (
        'The script has an address that this test can\'t read. It can read a text in quotes, with '
        "a query or one variable at the end, such as '/api/run/'+step, and a template with "
        f'variables, such as `/api/${{kind}}/problems`. It read {listed(templates)}. Write the '
        'address in one of these ways. /api/ in a text or a comment can also be the cause: '
        'write it without the slashes.')

    unknown = {template for template in templates if not page.each(template)}
    assert not unknown, (
        f'What are the variables in {listed(unknown)}? Page.values() in '
        'tests/test_architecture.py has to say what they can be.')

    routes, wrong = app.app.url_map.bind('localhost'), set()
    for address in {address for template in templates for address in page.each(template)}:
        methods = routes.allowed_methods(address)
        # A route such as /api/progress/<step> takes any word, but the app knows only some.
        known = {*app.state, 'any-value'}
        if not methods or not set(routes.match(address, methods[0])[1].values()) <= known:
            wrong.add(address)
    allowed = {str(rule) for rule in app.app.url_map.iter_rules()}
    assert not wrong, (
        f"The page's script uses {listed(wrong)}, which the app doesn't have. Allowed are the "
        f'routes {listed(allowed)}, where <step> is one of {listed(app.state)}. Correct the '
        'address in the script, or add the route.')


def test_every_id_in_the_script_exists(page):
    script = page.script
    # getElementById('gallery'), getElementById('w_'+k), getElementById(id)
    part = r"(?:'[\w-]+'|\w+)"
    arguments = re.findall(rf'\bgetElementById\(({part}(?:\+{part})*)\)', script)
    assert len(arguments) == script.count('getElementById(') > 0, (
        "The script uses getElementById() in a way that this test can't read. It can read texts "
        "in single quotes and variables, joined by +, such as getElementById('w_'+k). Write it "
        'like that.')
    templates = {''.join(part.strip("'") if part.startswith("'") else f'${{{part}}}'
                         for part in argument.split('+')) for argument in arguments}
    # querySelector('#gallery .face'), closest(`#w_${k}`). Not the # in 'a[href="#top"]'.
    for selector in page.texts_after(r'\b(?:querySelector(?:All)?|closest|matches)\('):
        selector = re.sub(r'\[[^]]*\]?', '', selector)
        templates.update(re.findall(r'#((?:[\w-]|\$\{[^}]*\})+)', selector))

    unknown = {template for template in templates if not page.each(template)}
    assert not unknown, (
        f'What are the variables in the ids {listed(unknown)}? Page.values() in '
        'tests/test_architecture.py has to say what they can be.')

    # The script makes some elements itself: `<input id="topn">`, `<b id="wv_${k}">`.
    exist = page.ids | {name for template in re.findall(r'\bid="([^"]+)"', script)
                        if template != '${id}' for name in page.each(template)}
    # And with `.id='gallery'`, after createElement().
    exist |= {name for template in page.texts_after(r'\.id\s*=') for name in page.each(template)}
    # And with a function that gets the id: slider=(id,label)=>`<input id="${id}">`.
    for function in re.findall(r'\b(\w+)=\(?id\b[^=]*=>`[^`]*\bid="\$\{id\}"', script):
        exist |= page.given_to(function)
    missing = {name for template in templates for name in page.each(template)} - exist
    assert not missing, (
        f"The page's script looks for elements with the ids {listed(missing)}, which don't exist. "
        'Correct the id, or remove what uses it. This test looks at getElementById(), and at #… '
        'in querySelector(), closest() and matches(). It finds an id in the markup, in markup '
        'that the script makes, as id="…", and where the script sets it, as .id=\'…\'. If the '
        'script makes the element in another way, add that to `exist` in this test.')


# --------------------------------------------------------------------------- #
#  The bundles
# --------------------------------------------------------------------------- #
@pytest.fixture
def build():
    spec = importlib.util.spec_from_file_location('build', ROOT / 'packaging' / 'build.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def names_in(archive):
    if archive.suffix == '.zip':
        with zipfile.ZipFile(archive) as files:
            return set(files.namelist())
    with tarfile.open(archive) as files:
        return set(files.getnames())


def test_a_bundle_gets_every_file_of_the_app(build, tmp_path):
    if not (ROOT / '.git').exists() or not shutil.which('git'):
        pytest.skip('This is not a git checkout, or git is missing, so there is no list of the '
                    "app's files to compare with")
    # Also new files that are not added yet, but none that git ignores. The build itself refuses
    # both, see the next test.
    listing = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others',
                              '--exclude-standard'], cwd=ROOT, check=True, stdout=subprocess.PIPE)
    tracked = set(listing.stdout.decode('utf-8').split('\0')) - {''}
    # The app is every Python file in the root, and every folder there that is a package. So this
    # doesn't notice a new folder without an __init__.py, such as one with only data.
    packages = {name.split('/')[0] for name in tracked if re.fullmatch(r'[^/]+/__init__\.py', name)}
    of_the_app = {name for name in tracked
                  if (name.split('/')[0] in packages or re.fullmatch(r'[^/]+\.py', name))
                  and not set(name.split('/')) & set(build.NOT_COPIED)}
    assert {'photo_curator.py', 'curator/store.py', 'web/static/page.js'} <= of_the_app, (
        listed(of_the_app))

    build.copy_app(tmp_path)
    copied = {file.relative_to(tmp_path).as_posix() for file in tmp_path.rglob('*')
              if file.is_file()}
    assert copied == of_the_app, (
        f"Missing in the bundles: {listed(of_the_app - copied)}. In them, but not one of the app's "
        f'files: {listed(copied - of_the_app)}. copy_app() in packaging/build.py copies the '
        'packages in PACKAGES, without the names in NOT_COPIED. Add a new package to PACKAGES. If '
        'a file is not part of the app, move it out of the package.')

    def content(file):                       # a checkout on Windows can have other line endings
        data = file.read_bytes()
        return data.replace(b'\r\n', b'\n') if file.suffix in build.TEXT else data
    changed = {name for name in copied if content(tmp_path / name) != content(ROOT / name)}
    assert not changed, f'copy_app() in packaging/build.py changes {listed(changed)}.'


@pytest.mark.parametrize('extra, git, stops', [
    ('web/notes.txt', True, True),
    ('curator/.env.local', True, True),             # git ignores it
    ('web/static/.DS_Store', True, False),          # never copied
    ('web/notes.txt', False, False),                # a source archive: nothing to compare with
])
def test_a_build_stops_at_a_file_that_git_does_not_track(build, tmp_path, monkeypatch, extra, git,
                                                         stops):
    if not shutil.which('git'):
        pytest.skip('git is missing')
    root, built = tmp_path / 'app', tmp_path / 'built.zip'
    for name in ('photo_curator.py', 'curator/__init__.py', 'web/static/page.js'):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("__version__ = '1.0'\n")
    (root / '.gitignore').write_text('.env.local\n')
    if git:
        subprocess.run(['git', 'init', '--quiet'], cwd=root, check=True)
        subprocess.run(['git', 'add', '.'], cwd=root, check=True)
    (root / extra).write_text('private')
    monkeypatch.setattr(build, 'ROOT', root)
    monkeypatch.setattr(build, 'build_source', lambda *_: built.write_text('') or built)
    monkeypatch.setattr('sys.argv', ['build.py', 'source', '--out', str(tmp_path)])
    if stops:
        with pytest.raises(SystemExit, match=re.escape(extra)):
            build.main()
    else:
        build.main()
    assert built.exists() != stops


@pytest.mark.parametrize('target, start', [
    ('mac', 'Start Photo Curator.command'),
    ('windows', 'Start Photo Curator.bat'),
    ('linux', 'start-photo-curator.sh'),
])
def test_a_bundle_says_how_to_start_it(build, tmp_path, monkeypatch, target, start):
    monkeypatch.setattr(build, 'install_libs', lambda *_: None)          # both download
    monkeypatch.setattr(build, 'install_python', lambda *_: None)
    archive = build.build_bundle(target, '1.0', tmp_path, tmp_path)
    names, folder = names_in(archive), build.BUNDLES[target]['folder']
    assert {f'{folder}/{start}', f'{folder}/READ ME.txt'} <= names, listed(names)
    text = (tmp_path / folder / 'READ ME.txt').read_text(encoding='utf-8')
    assert 'PHOTO CURATOR v1.0 ' in text and start in text, text[:500]


def test_the_source_package_has_what_its_readme_needs(build, tmp_path):
    archive = build.build_source('1.0', tmp_path, tmp_path)
    names, folder = names_in(archive), tmp_path / 'photo-curator-1'
    (command,) = re.findall(r'^pip install .+$', (folder / 'README.md').read_text(encoding='utf-8'),
                            re.M)
    needed = {word for word in command.split() if word.endswith('.txt')} | {'photo_curator.py'}
    missing = {name for name in needed if f'{folder.name}/{name}' not in names}
    assert len(needed) == 3 and not missing, (
        f'README.md says to run `{command}`, but the source package lacks {listed(missing)}. '
        'build_source() in packaging/build.py has to copy each file that the command names.')
    # That is for a bundle: it starts with a launcher that this package doesn't have.
    assert not {name for name in names if name.endswith('READ ME.txt')}, listed(names)


# --------------------------------------------------------------------------- #
#  The tests and the documents
# --------------------------------------------------------------------------- #
def test_no_test_file_imports_another():
    tests = Path(__file__).parent
    names = {file.stem for file in tests.glob('test_*.py')}
    modules = [*names, *(f'tests.{name}' for name in names)]
    wrong = {file.name: listed(those) for file in tests.glob('*.py')
             if (those := {name for name in imports(file) if is_part_of(name, modules)})}
    assert not wrong, (
        f'These files import from a test file: {wrong}. Put what several tests need in a file '
        'that has no tests, such as helpers.py, page_helpers.py, step_helpers.py or '
        'fake_faces.py, or make it a fixture in conftest.py.')


def test_architecture_md_has_the_same_levels():
    text = (ROOT / 'ARCHITECTURE.md').read_text(encoding='utf-8')
    rows = re.findall(r'^\| (\d+) \| (.+) \|$', text, re.M)
    in_document = [(module, int(level)) for level, modules in rows
                   for module in re.findall(r'`(\w+)`', modules)]
    differences = set(in_document) ^ set(LEVELS.items())
    assert not differences and len(in_document) == len(LEVELS), (
        'The table "Levels of `curator/`" in ARCHITECTURE.md and LEVELS in '
        'tests/test_architecture.py have to name every module once, with the same level. '
        f'Different: {sorted(differences)}.')


def test_architecture_md_says_the_same_about_web():
    text = (ROOT / 'ARCHITECTURE.md').read_text(encoding='utf-8')
    rows = re.findall(r'^\| `web/(\w+)\.py` \| .+ \| (.+) \|$', text, re.M)
    in_document = {module: set(re.findall(r'`(\w+)`', others)) for module, others in rows}
    expected = {module: set(others) for module, others in WEB_IMPORTS.items()
                if module != '__init__'}
    assert in_document == expected and len(rows) == len(expected), (
        'The table in "The files of the page" in ARCHITECTURE.md and WEB_IMPORTS in '
        'tests/test_architecture.py have to name every module of web/ once, with the same imports. '
        f'The document has {in_document}.')


# Not in the repository: everyone makes their own.
NOT_TRACKED = {'.env.local', '.venv'}


def test_every_path_in_agents_md_exists():
    """A path has a slash, begins with a dot or ends like a file: not `state`, `run_…`, `PHOTOS`."""
    text = (ROOT / 'AGENTS.md').read_text(encoding='utf-8')
    commands = ' '.join(re.findall(r'^```\w*\n(.*?)^```', text, re.M | re.S))
    prose = re.sub(r'^```.*?^```', '', text, flags=re.M | re.S)
    file = r'[\w./-]+\.(?:md|py|toml|txt|yaml|yml)'
    named = {code for code in re.findall(r'`([^`\n]+)`', prose)
             if re.fullmatch(rf'{file}|[\w.-]+/[\w./-]*|\.[\w.-]+', code)}
    named |= {word for word in commands.split() if re.fullmatch(file, word)}
    expected = {'photo_curator.py', 'curator/', 'web/static/page.js', 'pipeline.py', '.env.local'}
    assert expected <= named, (
        f'This test no longer finds {listed(expected - named)} in AGENTS.md. If AGENTS.md is '
        'right not to name it any more, choose another path for `expected`: one of each kind. If '
        'it still has it, in `…` or in a command, correct how this test finds paths.')
    missing = {path for path in named - NOT_TRACKED
               if not (ROOT / path).exists() and not (ROOT / 'curator' / path).exists()}
    assert not missing, (
        f'AGENTS.md names {listed(missing)}, which does not exist. Name a path from the root of '
        'the repository, or a module of curator/ by its file name. If everyone makes it '
        'themselves, add it to NOT_TRACKED in tests/test_architecture.py.')


def test_the_linter_has_one_version():
    places = ('.github/workflows/test.yml', 'AGENTS.md')
    versions = {place: re.findall(r'\bruff==([\w.]+)', (ROOT / place).read_text(encoding='utf-8'))
                for place in places}
    assert all(versions.values()) and len(set(sum(versions.values(), []))) == 1, (
        f'{places[0]} and {places[1]} have to name the same version of the linter, as '
        f'ruff==<version>. They name: {versions}.')


# Where a file says which version this is. tests/test_cli.py checks the title of the page. Not here:
# what an earlier version brought, such as "What's new in v7.0", and what the build fills in.
VERSION_PLACES = {
    'README.md': r'^\*\*v([\w.-]+)\*\* ·',
    'docs/index.html': r'^ *Photo Curator <span [^>]*>v([\w.-]+)</span>',
    'packaging/mac/READ ME.txt': r'\APHOTO CURATOR v([\w.-]+) ',
    'web/templates/page.html': r'<div class="brand">[^<]*<small>v([\w.-]+)</small>',
}


@pytest.mark.parametrize('place', VERSION_PLACES)
def test_every_place_names_the_same_version(place):
    text = (ROOT / place).read_text(encoding='utf-8')
    found = re.findall(VERSION_PLACES[place], text, re.M)
    assert found, (
        f'This test no longer finds the version in {place}. If the file still says it, correct the '
        'pattern in VERSION_PLACES in tests/test_architecture.py. If not, remove its line there.')
    assert set(found) == {curator.__version__}, (
        f'{place} says v{", v".join(found)}, but curator/__init__.py says v{curator.__version__}. '
        f'Write v{curator.__version__} in {place}, or correct __version__ if that is wrong.')


ARCHIVE = re.compile(r'\.(?:zip|7z|rar|tar(?:\.\w+)?|tgz|tbz2?|txz|gz|bz2|xz|zst|whl|dmg|iso)$', re.I)
LARGE = 1_000_000                                 # bytes
# Larger files that belong in the repository, and why.
LARGE_FILES = {
    'curator/included/object_detection_nanodet_2022nov.onnx': 'the model that finds bodies',
    'tests/data/panasonic-lx7.rw2': 'the RAW photo that the tests and the smoke test read',
    'docs/assets/cull.gif': 'shows Cull on the website',
    'docs/assets/dedup.gif': 'shows Dedup on the website',
    'docs/assets/rank.gif': 'shows Rank on the website',
}


def test_git_tracks_no_archive_and_no_other_large_file():
    """Whatever was committed once stays in the history, and everyone who clones downloads it."""
    if not (ROOT / '.git').exists() or not shutil.which('git'):
        pytest.skip('This is not a git checkout, or git is missing, so there is no list of the '
                    'files in the repository')
    listing = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, check=True,
                             stdout=subprocess.PIPE)
    tracked = set(listing.stdout.decode('utf-8').split('\0')) - {''}
    archives = {name for name in tracked if ARCHIVE.search(name)}
    assert not archives, (
        f'Git tracks the archives {listed(archives)}. Take them out with `git rm --cached`, before '
        'they are pushed. A bundle is attached to a release, and packaging/build.py makes it.')

    sizes = {name: (ROOT / name).lstat().st_size for name in tracked
             if os.path.lexists(ROOT / name)}              # not if it was just deleted
    large = {name for name, size in sizes.items() if size > LARGE}
    new = {f'{name} ({sizes[name]:,} bytes)' for name in large - set(LARGE_FILES)}
    assert not new, (
        f'Git tracks files of more than {LARGE:,} bytes: {listed(new)}. Make them smaller, or take '
        'them out with `git rm --cached`, before they are pushed. If one has to be in the '
        'repository, add it to LARGE_FILES in tests/test_architecture.py, with the reason.')
    unneeded = {name for name in LARGE_FILES
                if name not in tracked or (name in sizes and sizes[name] <= LARGE)}
    assert not unneeded, (
        f'{listed(unneeded)} is no longer tracked or no longer large. Remove it from LARGE_FILES '
        'in tests/test_architecture.py.')
