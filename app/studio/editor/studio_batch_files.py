"""Preview batch filenames and publish complete PNGs without replacing files."""
import os
from pathlib import Path
import re
import tempfile
import unicodedata


NAMING = ('Design name', 'Species + design', 'Number + design', 'Number + species + design')
_DEVICE = re.compile(r'(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|CLOCK\$|(?:COM|LPT)[0-9¹²³])', re.I)
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]')
_SUFFIX = re.compile(r' \(([1-9][0-9]{0,5})\)$')


def _label(text):
    text = _ILLEGAL.sub('_', unicodedata.normalize('NFC', text))
    return text.strip(' .')


def _key(filename):
    # Treat equivalent Unicode spellings and case variants as duplicates
    # even on removable drives which use a case-sensitive filesystem.
    return unicodedata.normalize('NFC', filename).casefold()


def _budget(folder):
    # Count UTF-16 code units rather than Python characters. Leave sufficient
    # room for a temporary sibling and work with standard Windows path limits.
    prefix = len(str(folder / '#').encode('utf-16-le')) // 2 - 1
    units = min(255, 259 - prefix)
    if units < 20:
        raise ValueError('Choose an output folder with a shorter path.')
    return units


def _filename(stem, number, units):
    ending = (f' ({number})' if number else '') + '.png'
    # Check for devices after shortening. For example, CON followed by a
    # space and a long title can become CON when the suffix is added.
    limit = units - len(ending)
    base = stem.encode('utf-16-le')[:2*limit].decode('utf-16-le', 'ignore').rstrip(' .')
    if _DEVICE.fullmatch(base.partition('.')[0].rstrip(' ')):
        base = '_' + base.encode('utf-16-le')[:2*(limit-1)].decode('utf-16-le', 'ignore').rstrip(' .')
    return (base or 'Skin') + ending


def _next_copy(stem):
    match = _SUFFIX.search(stem)
    return (stem[:match.start()], int(match[1])+1) if match else (stem, 2)


def plan(folder, rows, naming=NAMING[0]):
    """Return paths in selection order. With no folder, preview names only."""
    if naming not in NAMING:
        raise ValueError('Choose a filename format.')
    directory = Path(folder).resolve(strict=True) if folder else Path()
    units = _budget(directory)
    used = {_key(name) for name in os.listdir(directory)} if folder else set()
    next_number = {}
    paths = []
    for index, row in enumerate(rows, 1):
        doc = row['document']
        title = re.sub(r'(?:\.skin-project\.json|\.json|\.png)$', '', _label(doc['name']), flags=re.I)
        parts = []
        if naming in (NAMING[2], NAMING[3]):
            parts.append(f'{index:03}')
        if naming in (NAMING[1], NAMING[3]):
            parts.append(_label(doc['species']) or 'Unknown')
        parts.append(title.rstrip(' .') or 'Untitled Skin')
        stem = ' - '.join(parts)
        name = _filename(stem, None, units)
        if _key(name) in used:
            root, number = _next_copy(stem)
            key = _key(root)
            number = max(number, next_number.get(key, 2))
            while True:
                name = _filename(root, number, units)
                if _key(name) not in used:
                    break
                number += 1
            next_number[key] = number + 1
        used.add(_key(name))
        paths.append(directory / name)
    return paths


def publish(target, image, cancelled=None):
    """Write one RGB image or encoded PNG on a worker. Return its path or None.

    A review list does not reserve filenames. If another process wins a name
    during encoding, retain its file and publish our completed copy separately.
    """
    if cancelled and cancelled():
        return None
    target = Path(target)
    directory = target.parent.resolve(strict=True)
    units = _budget(directory)
    if (target.suffix.lower() != '.png' or _label(target.stem) != target.stem
            or _filename(target.stem, None, units) != target.name):
        raise ValueError('Choose a valid PNG filename.')
    destination = directory / target.name
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix='ss-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            if isinstance(image, (bytes, bytearray)):
                if not image.startswith(b'\x89PNG\r\n\x1a\n'):
                    raise ValueError('Expected an encoded PNG.')
                stream.write(image)
            else:
                # Keep incidental source metadata out of exported images.
                clean = image.copy()
                clean.info.clear()
                clean.save(stream, format='PNG', compress_level=4)
        stem, number = _next_copy(target.stem)
        while True:
            if cancelled and cancelled():
                return None
            try:
                if os.name == 'nt':
                    # Windows rename is atomic and fails for an existing name.
                    os.rename(temporary, destination)
                    temporary = None
                else:
                    # POSIX rename would replace an existing file.
                    os.link(temporary, destination)
                return destination
            except (FileExistsError, PermissionError) as exc:
                if isinstance(exc, PermissionError) and not os.path.lexists(destination):
                    raise
                destination = directory / _filename(stem, number, units)
                number += 1
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
