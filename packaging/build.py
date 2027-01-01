#!/usr/bin/env python3
"""Build a Photo Curator release artifact.

    python packaging/build.py {mac,windows,linux,source} [--version 7.0] [--out dist]

The version defaults to __version__ in curator/__init__.py; an explicit --version
(e.g. a release tag) must agree with it. Needs Python 3.11+ with pip, and
internet access. Any target builds on any OS, but only the matching OS can run
the result: see smoke_test.py.
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / 'packaging'

# What the app consists of, next to the Python files in the root.
PACKAGES = ('curator', 'web')
NOT_COPIED = ('__pycache__', '.DS_Store', 'Thumbs.db')
TEXT = ('.py', '.txt', '.html', '.css', '.js')             # get the same line endings everywhere

# Self-contained CPython for the Windows and Linux bundles. To update, change
# all of these together; the digests are listed on the GitHub release page.
PYTHON_RELEASE = '20261215'
PYTHON_VERSION = '3.11.18'
PYTHON_URL = ('https://github.com/astral-sh/python-build-standalone/releases/download/'
              '{release}/cpython-{version}+{release}-{triple}-install_only_stripped.tar.gz')

BUNDLES = {
    # No Python inside: the launcher uses Apple's /usr/bin/python3, which is 3.9.
    'mac': {
        'folder': 'PhotoCurator',
        'archive': 'PhotoCurator-Mac-AppleSilicon-Offline-v{version}.zip',
        'launcher': 'Start Photo Curator.command',
        'readme': PACKAGING / 'mac' / 'READ ME.txt',
        'python': '3.9',
        'platforms': ['macosx_11_0_arm64'],
    },
    'windows': {
        'folder': 'PhotoCurator-Win',
        'archive': 'PhotoCurator-Windows-x64-Offline-v{version}.zip',
        'launcher': 'Start Photo Curator.bat',
        'readme': PACKAGING / 'windows' / 'READ ME.txt',
        'python': '3.11',
        'platforms': ['win_amd64'],
        'runtime': ('x86_64-pc-windows-msvc',
                    '6d08094757f2f7a0dc7bd6f64bdbd4cab2210c4ba203344cd496b1d506c0379e'),
    },
    # The platform list is what holds the documented glibc 2.28 minimum.
    'linux': {
        'folder': 'PhotoCurator-Linux',
        'archive': 'PhotoCurator-Linux-x64-Offline-v{version}.tar.gz',
        'launcher': 'start-photo-curator.sh',
        'readme': PACKAGING / 'linux' / 'READ ME.txt',
        'python': '3.11',
        'platforms': ['manylinux_2_28_x86_64', 'manylinux_2_27_x86_64',
                      'manylinux_2_17_x86_64', 'manylinux2014_x86_64'],
        'runtime': ('x86_64-unknown-linux-gnu',
                    '5f30d27b1b62ad31d6a229d8da25a8d331fecde5ee64f8aef0ed53be0dadd0a3'),
    },
}


def resolve_version(requested):
    source = (ROOT / 'curator' / '__init__.py').read_text(encoding='utf-8')
    match = re.search(r"^__version__ = '(\d+(?:\.\d+)*)'$", source, re.M)
    if not match:
        sys.exit('No __version__ found in curator/__init__.py')
    app = match.group(1)
    if not requested:
        return app
    version = requested.removeprefix('v')
    if not re.fullmatch(r'\d+(\.\d+)*(-[A-Za-z0-9.]+)?', version):
        sys.exit(f'Not a version: {requested!r} (expected something like v7.0 or v7.1-rc1)')
    if version.split('-')[0] != app:
        sys.exit(f'Version {requested} does not match curator/__init__.py, which says v{app}')
    return version


def write_text(source, dest, version=None, newline='\n'):
    """Copy a text file with fixed line endings, whatever git checked out."""
    text = source.read_text(encoding='utf-8')
    if version:
        text = text.replace('@VERSION@', version)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open('w', encoding='utf-8', newline=newline) as out:
        out.write(text)


def write_readme(source, dest, version, newline='\n'):
    """READ ME.txt names the version in its first line; keep that line true."""
    write_text(source, dest, version, newline)
    title, rest = dest.read_text(encoding='utf-8').split('\n', 1)
    title = re.sub(r'\bv\d+(\.\d+)*(?![\w.-])', f'v{version}', title, count=1)
    with dest.open('w', encoding='utf-8', newline=newline) as out:
        out.write(f'{title}\n{rest}')


def app_files():
    """The start file, and the packages with everything in them."""
    sources = list(ROOT.glob('*.py'))
    for package in PACKAGES:
        for folder, folders, names in os.walk(ROOT / package):
            folders[:] = [name for name in folders if name not in NOT_COPIED]
            sources += [Path(folder, name) for name in names if name not in NOT_COPIED]
    return sorted(sources)


def check_app_files():
    """Stop if a file would be published that git doesn't track, such as notes or a file with
    settings. A source archive has no list to compare with."""
    if not (ROOT / '.git').exists():
        return
    listing = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, check=True,
                             stdout=subprocess.PIPE)
    tracked = set(listing.stdout.decode('utf-8').split('\0'))
    extra = [name for name in (file.relative_to(ROOT).as_posix() for file in app_files())
             if name not in tracked]
    if extra:
        sys.exit("Not built: git doesn't track these files, and they would be in the bundle:\n  "
                 + '\n  '.join(extra)
                 + '\nAdd them to git if they are part of the app. Otherwise move them away.')


def copy_app(dest):
    """Copy the app. A test compares the result with the files in git."""
    for source in app_files():
        target = dest / source.relative_to(ROOT)
        if source.suffix in TEXT:
            write_text(source, target)
        else:                                              # such as a model: exactly as it is
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


def install_libs(dest, bundle):
    command = [sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check',
               '--target', str(dest), '--only-binary=:all:', '--no-compile',
               '--implementation', 'cp', '--python-version', bundle['python'],
               '-r', str(ROOT / 'requirements.txt'),
               '-c', str(PACKAGING / 'constraints.txt')]
    for platform in bundle['platforms']:
        command += ['--platform', platform]
    subprocess.run(command, check=True)
    # Command-line wrappers, hard-wired to the build machine's Python.
    for name in ('bin', 'Scripts'):
        shutil.rmtree(dest / name, ignore_errors=True)


def install_python(dest, triple, sha256):
    url = PYTHON_URL.format(release=PYTHON_RELEASE, version=PYTHON_VERSION, triple=triple)
    print(f'Downloading {url}', flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / 'python.tar.gz'
        with urllib.request.urlopen(url, timeout=120) as response, archive.open('wb') as out:
            shutil.copyfileobj(response, out)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest != sha256:
            sys.exit(f'Checksum mismatch for {url}\n  expected {sha256}\n  got      {digest}')
        with tarfile.open(archive) as tar:
            # Only needed to compile extensions, plus the terminal database.
            unused = ('python/include/', 'python/libs/', 'python/share/')
            members = [m for m in tar.getmembers() if not m.name.startswith(unused)]
            tar.extractall(tmp, members=members, filter='data')
        shutil.move(Path(tmp) / 'python', dest)


def make_zip(folder, archive):
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9,
                         strict_timestamps=False) as out:
        for path in [folder, *sorted(folder.rglob('*'))]:
            out.write(path, path.relative_to(folder.parent))


def make_tar_gz(folder, archive):
    def as_root(info):
        info.uid = info.gid = 0
        info.uname = info.gname = 'root'
        return info
    with tarfile.open(archive, 'w:gz') as out:
        out.add(folder, folder.name, filter=as_root)


def build_bundle(target, version, stage, out):
    bundle = BUNDLES[target]
    folder = stage / bundle['folder']
    newline = '\r\n' if target == 'windows' else '\n'
    copy_app(folder / 'app')
    launcher = folder / bundle['launcher']
    write_text(PACKAGING / target / bundle['launcher'], launcher, version, newline)
    launcher.chmod(0o755)
    write_readme(bundle['readme'], folder / 'READ ME.txt', version, newline)
    write_text(ROOT / 'LICENSE', folder / 'LICENSE', newline=newline)
    install_libs(folder / 'libs', bundle)
    if 'runtime' in bundle:
        install_python(folder / 'python', *bundle['runtime'])
    archive = out / bundle['archive'].format(version=version)
    (make_zip if archive.suffix == '.zip' else make_tar_gz)(folder, archive)
    return archive


def build_source(version, stage, out):
    # Named after the major version alone when it can be: photo-curator-7.zip.
    folder = stage / ('photo-curator-' + re.sub(r'^(\d+)\.0(?=-|$)', r'\1', version))
    copy_app(folder)
    # README.md says how to install and start it, and its command needs both lists of libraries.
    for name in ('README.md', 'LICENSE', 'requirements.txt', 'packaging/constraints.txt'):
        write_text(ROOT / name, folder / name)
    archive = out / f'{folder.name}.zip'
    make_zip(folder, archive)
    return archive


def main():
    parser = argparse.ArgumentParser(description='Build a Photo Curator release artifact.')
    parser.add_argument('target', choices=[*BUNDLES, 'source'])
    parser.add_argument('--version', help="default: the app's own version")
    parser.add_argument('--out', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()

    version = resolve_version(args.version)
    check_app_files()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        if args.target == 'source':
            archive = build_source(version, Path(tmp), args.out)
        else:
            archive = build_bundle(args.target, version, Path(tmp), args.out)
    print(f'Built {archive} ({archive.stat().st_size / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
