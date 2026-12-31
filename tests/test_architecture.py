"""The rules that keep the code in order. They read the imports and calls in the source, so
they don't notice what is imported or called by a name made at run time. The checks of the page
look at what the app sends to the browser.

An import that makes a circle can keep the app from starting. Then conftest.py fails, and no
test runs. With `--noconftest`, the tests in this file still say which import is wrong."""

import ast
import os
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CORE = {file.stem: file for file in (ROOT / 'curator').glob('*.py')}

# The levels of `curator/`: a module imports only from lower ones. ARCHITECTURE.md has the same
# table, for people.
LEVELS = {
    '__main__': 7,
    'cli': 6,
    'pipeline': 5,
    'coverage': 4, 'faces': 4, 'measure': 4,
    'bodies': 3, 'decide': 3, 'dedup': 3, 'export': 3, 'store': 3,
    'brighter': 2, 'dates': 2, 'folders': 2, 'models': 2, 'ranking': 2,
    '__init__': 1, 'crops': 1, 'images': 1, 'paths': 1, 'people': 1, 'sharpness': 1,
    'workers': 1,
}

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
READING = re.compile(r'open\w*|\w*imread\w*|connect|read|read_\w+|load|loadtxt|genfromtxt|fromfile'
                     r'|memmap|stat|lstat|exists|is_file|is_dir|iterdir|r?glob|listdir|scandir'
                     r'|walk|samefile|urlopen')


def tree_of(file):
    return ast.parse(file.read_text(encoding='utf-8'), str(file))


def imports(file):
    """Everything that a file imports, also inside functions, with its full name: both
    `from .store import Photo` and `from curator.store import Photo` are `curator.store.Photo`."""
    found = set()
    for node in ast.walk(tree_of(file)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            package = file.relative_to(ROOT).parts[:-1]
            of = [*package[:len(package) - node.level + 1]] if node.level else []
            of += [node.module] if node.module else []
            found.update('.'.join([*of, alias.name]) for alias in node.names)
    return found


def is_part_of(name, modules):
    return any(name == module or name.startswith(f'{module}.') for module in modules)


def calls(tree):
    """The names of all functions and methods that are called."""
    functions = [node.func for node in ast.walk(tree) if isinstance(node, ast.Call)]
    return {f.id if isinstance(f, ast.Name) else f.attr for f in functions
            if isinstance(f, (ast.Name, ast.Attribute))}


def listed(names):
    return ', '.join(sorted(names)) or 'nothing'


# --------------------------------------------------------------------------- #
#  The app
# --------------------------------------------------------------------------- #
def test_only_models_uses_the_network():
    packages = [file.parent for file in ROOT.glob('*/__init__.py')]
    files = [*ROOT.glob('*.py'), *(file for package in packages for file in package.rglob('*.py'))]
    assert {ROOT / 'photo_curator.py', CORE['models']} <= set(files)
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


# --------------------------------------------------------------------------- #
#  The core
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize('module', sorted(CORE))
def test_the_core_imports_neither_flask_nor_the_page(module):
    """test_package.py looks at what is loaded. This also sees an import inside a function."""
    wrong = {name for name in imports(CORE[module]) if is_part_of(name, ('flask', 'photo_curator'))}
    assert not wrong, (
        f'curator/{module}.py imports {listed(wrong)}. The command line shares curator/, so it '
        'must work without Flask and the page. Pass what is needed as an argument, or move the '
        'code that needs a request to photo_curator.py, which may import curator.')


def test_every_module_has_a_level():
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
    def reading(tree):
        return {name for name in calls(tree) if READING.fullmatch(name)}
    wrong = reading(tree_of(CORE[module]))
    # Also not in the functions that it takes from modules that can read.
    for name in ALSO_HARMLESS.get(module, ()):
        if name.startswith('curator.'):
            _, other, function = name.split('.')
            (code,) = [node for node in tree_of(CORE[other]).body
                       if isinstance(node, ast.FunctionDef) and node.name == function]
            wrong |= {f'{call} (in {other}.{function})' for call in reading(code)}
    assert not wrong, (
        f'curator/{module}.py decides from values only, so that a slider gives a new result at '
        f'once, but calls {listed(wrong)}. It may calculate with its arguments, and open no file '
        'and no database. Measure in curator/measure.py, faces.py or bodies.py, and pass the '
        'values.')


# --------------------------------------------------------------------------- #
#  The page
# --------------------------------------------------------------------------- #
class Page(HTMLParser):
    """The page as the browser gets it: `ids` and `steps` of the markup, and its `scripts`."""

    def __init__(self, client):
        super().__init__()
        self.ids, self.steps, self.scripts = set(), set(), []
        self._client, self._in_script = client, False
        self.feed(client.get('/').get_data(as_text=True))
        self.script = '\n'.join(self.scripts)

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        self.ids.add(attributes.get('id'))
        self.steps.add(attributes.get('data-step'))
        self._in_script = tag == 'script'
        if self._in_script:
            self.scripts.append('')
        if self._in_script and 'src' in attributes:
            response = self._client.get(attributes['src'])
            assert response.status_code == 200, f"The page's script {attributes['src']} is missing."
            self.handle_data(response.get_data(as_text=True))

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

    def each(self, template):
        """All that a template such as `w_${k}` can be. Nothing if its variable is unknown."""
        variable = re.search(r'\$\{(\w+)\}', template)
        if not variable:
            return {template}
        return {text for value in self.values(variable[1])
                for text in self.each(template.replace(variable[0], value))}


@pytest.fixture
def page(client):
    return Page(client)


def test_the_script_parses(page, tmp_path):
    node = shutil.which('node')
    if not node:
        if os.environ.get('CI'):                  # set by GitHub: nobody would notice a skip
            pytest.fail("Node is missing, which checks the syntax of the page's script. The "
                        'workflow has to install it, with actions/setup-node.')
        pytest.skip('Node is not installed, so the syntax of the script is not checked')
    assert page.scripts
    for script in page.scripts:
        file = tmp_path / 'page.cjs'              # .js could also be read as a module
        file.write_text(script, encoding='utf-8')
        result = subprocess.run([node, '--check', str(file)], capture_output=True, text=True,
                                encoding='utf-8')
        assert result.returncode == 0, (
            "The page's script has a syntax error, so nothing on the page would work. The number "
            f'after page.cjs is the line in the script:\n{result.stderr}')


def test_every_address_in_the_script_is_a_route(app, page):
    # '/api/exif?path='+…, '/api/run/'+step, `/api/${kind}/problems`
    literal = re.compile(r"""(['"`])(/\w(?:[\w/-]|\$\{\w+\})*)(\?[^'"`]*)?\1(?:\s*\+\s*(\w+))?""")
    found = [(m[2], m[4] if m[4] and not m[3] else None) for m in literal.finditer(page.script)]
    templates = {path + (f'${{{variable}}}' if variable else '') for path, variable in found}
    count = sum(path.startswith('/api/') for path, _ in found)
    assert count == page.script.count('/api/') > 0, (
        'The script has an address that this test can\'t read. It can read a text in quotes, with '
        "a query or one variable at the end, such as '/api/run/'+step, and a template with "
        f'variables, such as `/api/${{kind}}/problems`. It read {listed(templates)}.')

    unknown = {template for template in templates if not page.each(template)}
    assert not unknown, (
        f'What are the variables in {listed(unknown)}? Page.values() in '
        'tests/test_architecture.py has to say what they can be.')

    routes, wrong = app.app.url_map.bind('localhost'), set()
    for address in {address for template in templates for address in page.each(template)}:
        methods = routes.allowed_methods(address)
        # A route such as /api/progress/<step> takes any word, but the app knows only some.
        if not methods or not set(routes.match(address, methods[0])[1].values()) <= set(app.state):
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
        "in single quotes and variables, joined by +, such as getElementById('w_'+k).")
    templates = {''.join(part.strip("'") if part.startswith("'") else f'${{{part}}}'
                         for part in argument.split('+')) for argument in arguments}
    selectors = re.findall(r"""\b(?:querySelector(?:All)?|closest|matches)\((['"`])(.*?)\1""",
                           script)
    templates.update(name for _, selector in selectors
                     for name in re.findall(r'#([\w-]+)', selector))
    templates.update(re.findall(r"\.id===?'([\w-]+)'", script))       # event.target.id

    unknown = {template for template in templates if not page.each(template)}
    assert not unknown, (
        f'What are the variables in the ids {listed(unknown)}? Page.values() in '
        'tests/test_architecture.py has to say what they can be.')

    # The script makes some elements itself: `<input id="topn">`, `<b id="wv_${k}">`.
    exist = page.ids | {name for template in re.findall(r'\bid="([^"]+)"', script)
                        if template != '${id}' for name in page.each(template)}
    # And with a function that gets the id: slider=(id,label)=>`<input id="${id}">`.
    for function in re.findall(r'\b(\w+)=\(?id\b[^=]*=>`[^`]*\bid="\$\{id\}"', script):
        exist |= page.given_to(function)
    missing = {name for template in templates for name in page.each(template)} - exist
    assert not missing, (
        f"The page's script looks for elements with the ids {listed(missing)}, which don't exist. "
        'An id has to be in the markup, or in markup that the script makes, as id="…". Correct '
        'the id, or remove what uses it.')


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


# Not in the repository: everyone makes their own.
NOT_TRACKED = {'.env.local', '.venv'}


def test_every_path_in_agents_md_exists():
    """A path has a slash, begins with a dot or ends like a file: not `HTML`, `run_…`, `PHOTOS`."""
    text = (ROOT / 'AGENTS.md').read_text(encoding='utf-8')
    commands = ' '.join(re.findall(r'^```\w*\n(.*?)^```', text, re.M | re.S))
    prose = re.sub(r'^```.*?^```', '', text, flags=re.M | re.S)
    file = r'[\w./-]+\.(?:md|py|toml|txt|yaml|yml)'
    named = {code for code in re.findall(r'`([^`\n]+)`', prose)
             if re.fullmatch(rf'{file}|[\w.-]+/[\w./-]*|\.[\w.-]+', code)}
    named |= {word for word in commands.split() if re.fullmatch(file, word)}
    assert {'photo_curator.py', 'curator/', 'pipeline.py', '.env.local'} <= named
    missing = {path for path in named - NOT_TRACKED
               if not (ROOT / path).exists() and not (ROOT / 'curator' / path).exists()}
    assert not missing, (
        f'AGENTS.md names {listed(missing)}, which does not exist. Name a path from the root of '
        'the repository, or a module of curator/ by its file name. If everyone makes it '
        'themselves, add it to NOT_TRACKED in tests/test_architecture.py.')
