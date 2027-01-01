"""What the page asks of the computer: the folder dialog, the camera cards, and the list of recent
folders. Knows nothing about what the app remembers while it runs."""

import json
import logging
import os
import subprocess
from pathlib import Path

from curator import paths
from curator.folders import IMG_EXTS

logger = logging.getLogger(__name__)


def load_recents():
    """The paths of the recent folders. An empty list if there is no file, or if it can't be read
    or has something else in it."""
    try:
        recents = json.loads(paths.recents_file().read_text())
    except (OSError, ValueError, RecursionError):      # not JSON, not even text, or nested too deeply
        return []
    return [r for r in recents if isinstance(r, str)] if isinstance(recents, list) else []


def save_recent(folder):
    recents = [r for r in load_recents() if r != folder]
    recents.insert(0, folder)
    try:
        paths.recents_file().write_text(json.dumps(recents[:8]))
    except (OSError, ValueError) as e:
        logger.warning(f"save recents fail: {e}")


# DCIM folder-name hints -> camera brand label shown on the SD shortcut.
_BRAND_HINTS = (('CANON', 'Canon'), ('EOS', 'Canon'),
                ('NIKON', 'Nikon'), ('NCD', 'Nikon'), ('NCZ', 'Nikon'),
                ('MSDCF', 'Sony'), ('SONY', 'Sony'),
                ('FUJI', 'Fujifilm'), ('OLYMP', 'Olympus'), ('OMSYS', 'OM System'),
                ('PANA', 'Panasonic'), ('LUMIX', 'Panasonic'),
                ('PENTX', 'Pentax'), ('RICOH', 'Ricoh'), ('LEICA', 'Leica'),
                ('GOPRO', 'GoPro'), ('APPLE', 'iPhone'), ('DJI', 'DJI'))


def _brand_of(name):
    up = name.upper()
    for key, brand in _BRAND_HINTS:
        if key in up:
            return brand
    return None


def _has_images(d):
    """True if the directory directly contains at least one supported image
    (JPEG or RAW). Cheap: stops at the first hit."""
    try:
        for e in os.scandir(d):
            if (e.is_file() and not e.name.startswith('.')
                    and Path(e.name).suffix.lower() in IMG_EXTS):
                return True
    except OSError:
        pass
    return False


def _sd_roots():
    """Mount points that may hold a camera card, per OS.

    Windows: only drives the OS reports as removable or fixed (a USB card
    reader shows up as either) — probing all of A:..Z: blindly can stall on
    empty optical or disconnected network drives.
    macOS: /Volumes/*.  Linux: /media/<user>/*, /run/media/<user>/*,
    /media/* and /mnt/*.
    """
    roots = []
    if os.name == 'nt':
        import ctypes
        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
        for i in range(26):
            if not (mask >> i) & 1:
                continue
            letter = '%s:\\' % chr(65 + i)
            if k32.GetDriveTypeW(letter) in (2, 3):  # removable, fixed
                roots.append(Path(letter))
    else:
        user = os.environ.get('USER') or os.environ.get('LOGNAME') or ''
        bases = [Path('/Volumes')]
        if user:
            bases += [Path('/media') / user, Path('/run/media') / user]
        bases += [Path('/media'), Path('/mnt')]
        seen = set()
        for base in bases:
            try:
                if not base.is_dir():
                    continue
                for vol in sorted(base.iterdir()):
                    if vol.name.startswith('.') or not vol.is_dir():
                        continue
                    if str(vol) not in seen:
                        seen.add(str(vol))
                        roots.append(vol)
            except OSError:
                continue
    return roots


def detect_sd_cards(volumes_root=None):
    """Find camera folders on mounted cards for ALL brands.
    Every camera writes to DCIM/<something> (Canon 100CANON, Nikon 100NIKON,
    Sony 100MSDCF, Fuji 100_FUJI, ...). We list each DCIM subfolder that
    actually holds supported images (JPEG or RAW), look one level deeper for
    cameras that nest by date, skip hidden/junk entries, and label the brand.
    Returns [{'path': ..., 'brand': 'Nikon'|None}, ...]."""
    found = []
    if volumes_root is None:
        roots = _sd_roots()
    else:
        _vr = Path(volumes_root)
        roots = sorted(_vr.iterdir()) if _vr.is_dir() else []
    for vol in roots:
        dcim = vol / 'DCIM'
        if not dcim.is_dir():
            continue
        added = False
        try:
            subs = sorted(d for d in dcim.iterdir() if d.is_dir()
                          and not d.name.startswith('.')
                          and d.name.upper() != 'MISC')
        except OSError:
            continue
        for d in subs:
            if _has_images(d):
                found.append({'path': str(d), 'brand': _brand_of(d.name)})
                added = True
                continue
            # One level deeper — some cameras nest by date inside DCIM/<dir>.
            try:
                deeper = sorted(x for x in d.iterdir() if x.is_dir()
                                and not x.name.startswith('.'))
            except OSError:
                deeper = []
            for dd in deeper:
                if _has_images(dd):
                    found.append({'path': str(dd),
                                  'brand': _brand_of(d.name) or _brand_of(dd.name)})
                    added = True
        if not added and _has_images(dcim):
            found.append({'path': str(dcim), 'brand': None})
    return found


def native_folder_dialog(prompt="Select a folder", allow_new=False):
    """Ask for a folder with the system's own dialog; None if cancelled. With
    `allow_new`, the user can also create one (macOS always allows it)."""
    try:
        if os.name == 'nt':
            ps = (
                # Else accented folder names arrive in the console code page.
                "[Console]::OutputEncoding = [Text.Encoding]::UTF8;"
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
                f"$d.Description = '{prompt}';"
                f"$d.ShowNewFolderButton = ${'true' if allow_new else 'false'};"
                "if ($d.ShowDialog() -eq 'OK') { Write-Output $d.SelectedPath }"
            )
            out = subprocess.run(
                ['powershell', '-NoProfile', '-STA', '-Command', ps],
                capture_output=True, encoding='utf-8-sig', timeout=300,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            path = out.stdout.strip()
            if path:
                return str(Path(path))  # 'E:\\' must keep its backslash
            return None
        script = f'POSIX path of (choose folder with prompt "{prompt}")'
        out = subprocess.run(['osascript', '-e', script],
                             capture_output=True, text=True, timeout=120)
        path = out.stdout.strip()
        if path:
            return path.rstrip('/')
    except Exception as e:
        logger.warning(f"folder dialog fail: {e}")
    return None
