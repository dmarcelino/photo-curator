"""The package stands on its own: the command line must not need the page."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MODULES = sorted(p.stem for p in (ROOT / 'curator').glob('*.py') if not p.stem.startswith('__'))


@pytest.mark.parametrize('module', ['', *MODULES])
def test_no_module_needs_flask_or_the_page(module):
    name = f'curator.{module}'.rstrip('.')
    code = (f'import sys, {name}\n'
            'print(sorted({"flask", "photo_curator", "web"} & set(sys.modules)))')
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, check=True,
                            capture_output=True, text=True)
    assert result.stdout.strip() == '[]'
