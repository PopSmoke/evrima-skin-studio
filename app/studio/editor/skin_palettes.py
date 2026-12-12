"""Rendered palette library, independent of the editor's graphics worker."""
import copy
import json
import hashlib
from pathlib import Path
from skin_document import validate

ROOT = Path(__file__).resolve().parent / 'palettes'


def load_library():
    path = ROOT / 'library.json'
    if not path.exists():
        raise ValueError('The tested palette library has not been built yet.')
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('format') != 'evrima-tested-palettes-1':
        raise ValueError('Unsupported palette library')
    project = ROOT.parents[2]
    stale = []
    for name, digest in data.get('provenance', {}).items():
        source = (project / name).resolve()
        if not source.is_relative_to(project.resolve()) or not source.exists() or hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            stale.append(name)
    data['_stale_sources'] = stale
    return data


def apply_palette(document, palette):
    """Apply six body colors; preserve species, pattern, growth and eye choices."""
    doc = copy.deepcopy(document)
    for slot in ('md', 'm', 'b', 'f', 'u', 'd'):
        doc['colors'][slot] = list(palette['colors'][slot])
    doc['name'] = palette['name']
    # Imported extra overrides can shadow the six palette colors.
    doc['extra_overrides'] = {}
    doc.pop('source_glitch', None)
    doc['import_notes'] = [
        'Palette: ' + palette['name'] + '. Tested in the decoded material preview; in-game emission is unverified.',
        'Reference tests: adult male, pattern 1, variation 8, standard, original eyes. Other settings require their own preview.'
    ]
    return validate(doc)


def evidence_matches(doc, test):
    settings = test['settings']
    return all(doc.get(key) == settings[key] for key in ('species', 'pattern', 'growth', 'female', 'variation', 'prime', 'default_eyes'))


def filter_palettes(data, species, query='', level='All ranges', vivid_only=False, order='Library order'):
    results = []
    for palette in data['palettes']:
        test = next((t for t in palette['tests'] if t['settings']['species'] == species), None)
        if test is None:
            continue
        m = test['metrics']
        if level != 'All ranges' and palette['range'] != level:
            continue
        if query.strip().lower() not in (palette['name'] + ' ' + m['observed_family']).lower():
            continue
        if vivid_only and not (m.get('vivid_percent', 0) >= 10 and m['white_percent'] <= 15):
            continue
        results.append((palette, test))
    if order == 'Most vivid first':
        results.sort(key=lambda pair: (-pair[1]['metrics'].get('vivid_percent', 0), pair[1]['metrics']['white_percent'], pair[0]['name']))
    elif order == 'Least white first':
        results.sort(key=lambda pair: (pair[1]['metrics']['white_percent'], -pair[1]['metrics'].get('vivid_percent', 0), pair[0]['name']))
    return [p for p, t in results]


def open_browser(editor):
    from studio_palettes import PaletteBrowser
    if editor.palette_browser:
        editor.palette_browser.window.lift()
        return editor.palette_browser.window
    if not editor.apply_controls():
        return None
    editor.palette_browser=PaletteBrowser(editor,load_library())
    return editor.palette_browser.window
