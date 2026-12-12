"""Shared, optional local texture overlay. Keep saved pattern indices stable."""
from collections import Counter
import hashlib
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image


FOLDER = Path(__file__).resolve().parent / 'texture-changes'
LABELS = {
    'unchanged': 'Matches the installed build',
    'previous_refresh': 'Refreshed from this build',
    'verified_2k': 'Verified 2K surface detail',
    'legacy': 'Older copy • absent from this build',
    'smaller_package': 'Older copy • installed package is smaller',
    'unverified': 'Older copy • match unverified',
}


def png_info(path):
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError('PNG must be smaller than 32 MB.')
    raw = path.read_bytes()
    with Image.open(BytesIO(raw), formats=['PNG']) as im:
        if im.width != im.height or im.width not in (256, 512, 1024, 2048, 4096):
            raise ValueError('Choose a square PNG from 256 to 4096 pixels at a power of two.')
        if im.mode not in ('RGB', 'RGBA') or getattr(im, 'is_animated', False):
            raise ValueError('Choose a single RGB or RGBA image.')
        im.verify()
        size = list(im.size)
    with Image.open(BytesIO(raw), formats=['PNG']) as im:
        im.load()
    return raw, dict(size=size, sha256=hashlib.sha256(raw).hexdigest())


class TextureChanges:
    def __init__(self, data, project, folder=FOLDER):
        self.folder = folder
        self.project = project.resolve()
        self.profiles = data['profiles']
        self.textures = data['textures']
        self.report = {}
        self.notes = {}
        self.loaded = set()
        self.distance = {}
        self.far = {}
        self.original = {}
        file = folder / 'comparison.json'
        if not file.is_file():
            return
        self.report = json.loads(file.read_text(encoding='utf-8'))
        for package, replacement in self.report['normal_maps'].items():
            if package not in self.textures:
                continue
            if self.textures[package]['sha256'] != self.report['textures'][package]['saved_sha256']:
                continue
            path = (self.project / replacement['file']).resolve()
            if path.is_relative_to(self.project) and path.is_file() and path.stat().st_size == 2048**2:
                self.original[package] = self.textures[package]
                self.textures[package] = dict(replacement, package=package, highest_stored_mip=True)
                self.loaded.add(package)
        for package, row in self.report.get('distance_maps', {}).items():
            base = self.original.get(package, self.textures.get(package, {}))
            if base.get('sha256') == self.report['textures'][package]['saved_sha256']:
                path = (self.project / row['file']).resolve()
                if path.is_relative_to(self.project) and path.is_file() and path.stat().st_size == row['verified_bytes']:
                    self.distance[package] = row
        for package, row in self.report.get('far_maps', {}).items():
            base = self.original.get(package, self.textures.get(package, {}))
            if base.get('sha256') != self.report['textures'][package]['saved_sha256']:
                continue
            path = (self.project / row['file']).resolve()
            if path.is_relative_to(self.project) and path.is_file() and path.stat().st_size < 16384:
                self.far[package] = row
        for species, spec in self.report['patterns'].items():
            path = self.export_path(spec)
            if not path.is_file() or species not in self.profiles:
                continue
            patterns = self.profiles[species]['body']['patterns']
            if len(patterns) != spec['slot']:
                self.notes[species] = 'The pattern list changed. Check the local PNG before using it.'
                continue
            try:
                _, info = png_info(path)
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
                self.notes[species] = 'Could not load the local PNG. ' + str(exc)
                continue
            key = '/LocalPreview/' + spec['stem']
            self.textures[key] = dict(info, package=key, file=path.relative_to(self.project).as_posix(),
                                      srgb=True, highest_stored_mip=False)
            # The new names alone do not establish age-stage bindings or game IDs.
            patterns.append(dict(name='Local • ' + spec['stem'], available=True, themes=[],
                textures=dict(patterns[0]['textures'], AdultTexture=key),
                origin='asset-preview', game_pattern_index=None, local_preview=True,
                note='Local PNG preview. Younger stages use the first pattern. Game selection is unverified.'))
            self.loaded.add(key)

    def pixels(self, row):
        path = (self.project / row['file']).resolve()
        if not path.is_relative_to(self.project):
            raise ValueError('Invalid texture path')
        width, height = row['size']
        raw = path.read_bytes()
        if (width != height or width not in (1024, 2048) or row['srgb'] or
                len(raw) != row['verified_bytes'] or hashlib.sha256(raw).hexdigest() != row['sha256']):
            raise ValueError('Surface data changed')
        return self.decode_numeric(raw, width, row['encoding'])

    @staticmethod
    def decode_numeric(raw, width, encoding):
        # These channels hold numeric surface data. A display gamma curve
        # would distort the normals, even if the image appeared plausible.
        if encoding == 'BC5':
            image = Image.frombytes('RGB', (width, width), raw, 'bcn', (5, 'BC5'))
        elif encoding == 'DXT1':
            image = Image.frombytes('RGBA', (width, width), raw, 'bcn', (1,))
        else:
            raise ValueError('Unknown surface encoding')
        return np.ascontiguousarray(image.convert('RGBA'))

    def far_levels(self, surface):
        """Keep small numeric levels in their native form until a species is used."""
        result = {}
        for unit, package in ((1, surface['textures']['4']), (4, surface['roughness'])):
            row = self.far.get(package)
            if row is None:
                continue
            try:
                raw = (self.project / row['file']).read_bytes()
                if hashlib.sha256(raw).hexdigest() != row['sha256']:
                    raise ValueError('Saved surface header changed')
                if [v['width'] for v in row['levels']] != [64, 32, 16, 8, 4, 2, 1]:
                    raise ValueError('Unexpected distance sizes')
                levels = {}
                for part in row['levels']:
                    width, start, size = part['width'], part['offset'], part['length']
                    block = 16 if row['encoding'] == 'BC5' else 8
                    if start < 0 or size != max(1, width//4)**2 * block or start+size > len(raw):
                        raise ValueError('Invalid level bounds')
                    levels[width] = self.decode_numeric(raw[start:start+size], width, row['encoding'])
                result[unit] = levels
            except (OSError, ValueError, KeyError, TypeError):
                self.far.pop(package, None)
        return result

    def distance_levels(self, surface):
        levels = {}
        for unit, package in ((1, surface['textures']['4']), (4, surface['roughness'])):
            if package in self.distance:
                try:
                    levels[unit] = self.pixels(self.distance[package])
                except (OSError, ValueError):
                    self.distance.pop(package, None)
        return levels

    def export_path(self, spec):
        name = spec['stem']
        if not name or not name.replace('_', '').isalnum():
            raise ValueError('Invalid pattern file name.')
        path = self.folder / 'patterns' / (name + '.png')
        if not path.resolve().is_relative_to(self.folder.resolve()) or not path.resolve().is_relative_to(self.project):
            raise ValueError('Pattern files must stay inside the local library.')
        return path

    def add_png(self, source):
        spec = next((r for r in self.report['patterns'].values()
                     if source.name.casefold() == (r['stem'] + '.png').casefold()), None)
        if spec is None:
            raise ValueError('File name does not match any of the six new patterns.')
        raw, _ = png_info(source)
        dest = self.export_path(spec)
        dest.parent.mkdir(exist_ok=True)
        if dest.is_file() and dest.read_bytes() == raw:
            return 'Already added'
        # Keep existing designs reproducible. Never overwrite an earlier mask.
        with dest.open('xb') as out:
            out.write(raw)
        return 'Added'

    def status(self, package):
        if package.startswith('/LocalPreview/'):
            return 'Local PNG • manual preview'
        row = self.report['textures'].get(package)
        if not row or (package not in self.loaded and self.textures[package]['sha256'] != row['saved_sha256']):
            return 'Not checked'
        if package in self.far:
            verified = (['2K'] if package in self.loaded else []) + (['1K'] if package in self.distance else [])
            return ('Verified ' + ', '.join(verified + ['64–1 px'])) if verified else 'Saved close-up • verified 64–1 px'
        if package in self.distance:
            return 'Verified 2K and 1K' if package in self.loaded else 'Older close-up • verified 1K at distance'
        if row['status'] == 'verified_2k' and package not in self.loaded:
            return 'Older copy • verified file unavailable'
        return LABELS[row['status']]

    def rows(self, species):
        profile = self.profiles[species]
        surface = profile['surface']
        yield 'Surface detail', surface['textures']['4']
        yield 'Roughness and shading', surface['roughness']
        yield 'Body mask', surface['textures']['6']
        yield 'Fine skin detail', surface['textures']['5']
        for package in profile['eye']['textures'].values():
            yield 'Eyes', package
        seen = set()
        for i, pattern in enumerate(profile['body']['patterns']):
            for stage, package in pattern['textures'].items():
                if package not in seen:
                    seen.add(package)
                    yield ('Local preview' if pattern.get('local_preview') else
                           stage.removesuffix('Texture') + ' • ' + str(i + 1)), package

    def palette_rows(self, species):
        """Group path changes without inferring new colors from folder names."""
        def paths(key):
            return [Path(p) for p in self.report[key] if '/Dinosaurs/' + species + '/' in p
                    and 'gradient' in p.lower()]
        added, removed = paths('added'), paths('removed')
        old = {p.name.casefold(): p for p in removed}
        groups = Counter()
        for path in added:
            previous = old.pop(path.name.casefold(), None)
            if previous is not None:
                groups['Same filenames in a new folder', previous.parent.name + ' → ' + path.parent.name] += 1
            else:
                groups['Added paths', path.parent.name] += 1
        for path in old.values():
            groups['Removed paths', path.parent.name] += 1
        for (status, group), count in sorted(groups.items()):
            yield 'Palette', f"{count} file" + ('s' if count != 1 else ''), status, group

    def show(self, parent, species, evidence=None):
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
        window = tk.Toplevel(parent)
        window.title('Dinosaur texture changes')
        window.geometry('1000x675')
        window.minsize(760, 500)
        pane = ttk.Frame(window, padding=16)
        pane.pack(fill='both', expand=True)
        ttk.Label(pane, text='Dinosaur textures', font=('Segoe UI', 17, 'bold')).pack(anchor='w')
        ttk.Label(pane, text=f"Steam build {self.report['build']} compared with the saved library from {self.report['baseline']}. "
                  'Source is the local image size. Status shows which levels match the installed build.', wraplength=830).pack(anchor='w', pady=(4, 12))
        selected = tk.StringVar(value=species)
        filters = ttk.Frame(pane)
        filters.pack(fill='x')
        picker = ttk.Combobox(filters, textvariable=selected, values=sorted(self.profiles), state='readonly', width=26)
        picker.pack(side='left')
        show_new = tk.BooleanVar(value=False)
        summary = tk.StringVar()
        ttk.Label(pane, textvariable=summary, wraplength=710).pack(anchor='w', pady=8)
        body = ttk.Frame(pane)
        body.pack(fill='both', expand=True)
        grid = ttk.Treeview(body, columns=('use', 'size', 'status', 'file'), show='headings')
        for key, label, width in [('use', 'Texture', 157), ('size', 'Source', 86),
                                  ('status', 'Status', 310), ('file', 'File or palette folder', 365)]:
            grid.heading(key, text=label, anchor='w')
            grid.column(key, width=width, minwidth=60, stretch=key in ('status', 'file'))
        scroll = ttk.Scrollbar(body, orient='vertical', command=grid.yview)
        horizontal = ttk.Scrollbar(body, orient='horizontal', command=grid.xview)
        grid.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        scroll.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        grid.grid(row=0, column=0, sticky='nsew')
        evidence_line = tk.StringVar()
        if evidence is not None:
            ttk.Label(pane, textvariable=evidence_line, wraplength=850, font=('Segoe UI',10,'bold')).pack(anchor='w',pady=(8,0))
        note = tk.StringVar()
        ttk.Label(pane, textvariable=note, wraplength=850).pack(anchor='w', pady=(10, 4))

        def refresh(*_):
            name = selected.get()
            grid.delete(*grid.get_children())
            for usage, package in self.rows(name):
                size = self.textures[package]['size']
                grid.insert('', 'end', values=(usage, str(size[0]) + ' px', self.status(package), Path(package).name))
            groups = list(self.palette_rows(name))
            for entry in groups:
                grid.insert('', 'end', values=entry)
            surface = self.profiles[name]['surface']
            if any(k in self.far for k in (surface['textures']['4'], surface['roughness'])):
                summary.set('The game dropped the 4K level. The remaining levels match the older archive. '
                            'The preview uses saved detail between verified levels.')
            else:
                summary.set('Palette changes appear below the textures. File names alone cannot confirm selectable colors.'
                            if groups else 'No palette paths were added or removed for this species.')
            evidence_line.set('')
            if evidence and name in evidence:
                match = evidence[name]
                if not match['actors']:
                    evidence_line.set('This F2 contains no ' + name + ' actors.')
                elif not match['indices']:
                    evidence_line.set('This F2 has no readable pattern numbers for ' + name + '.')
                else:
                    ids = ', '.join(map(str, match['indices']))
                    unknown = ', '.join(map(str, match['unmapped']))
                    evidence_line.set(f"This F2  •  Raw pattern indices {ids}  •  " +
                        (f'Unmapped indices {unknown}. No image assigned.' if unknown else 'All observed indices have saved mappings.'))
            spec = self.report['patterns'].get(name)
            text = 'No additional body pattern file found for this species.'
            if spec:
                file = self.export_path(spec)
                status = ('In Pattern menu' if '/LocalPreview/' + spec['stem'] in self.loaded else
                          'Restart to load' if file.is_file() else 'Matching PNG needed')
                title = 'Test filename' if spec.get('test_name') else 'New pattern file'
                text = f'{title}  •  {file.name}   •   {status}. ' + self.notes.get(name, '')
                if 'installed_bulk_id' in spec and not spec.get('matches_old_payload'):
                    text += 'No matching file in the older build. The game pattern number is unknown.'
            note.set(text + ' Added PNGs are manual previews only. Recorded skins keep their original mappings.')

        def add():
            paths = filedialog.askopenfilenames(parent=window, title='Add matching pattern exports',
                                                filetypes=[('Pattern PNGs', '*.png')])
            if not paths:
                return
            messages = []
            for filename in paths:
                path = Path(filename)
                try:
                    result = self.add_png(path)
                except FileExistsError:
                    result = 'A different copy is already saved'
                except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
                    result = str(exc)
                messages.append(path.name + ' — ' + result)
            refresh()
            messagebox.showinfo('Pattern exports', '\n'.join(messages) +
                '\n\nRestart Skin Studio to see added patterns in its Pattern menu.', parent=window)

        def filter_species():
            names = sorted(self.report['patterns'] if show_new.get() else self.profiles)
            picker.configure(values=names)
            if selected.get() not in names:
                selected.set(names[0])
            refresh()

        ttk.Checkbutton(filters, text='Only species with new pattern files', variable=show_new,
                        command=filter_species).pack(side='left', padx=12)
        picker.bind('<<ComboboxSelected>>', refresh)
        buttons = ttk.Frame(pane)
        buttons.pack(fill='x', pady=(6, 0))
        ttk.Button(buttons, text='Add pattern PNGs…', command=add).pack(side='left')
        ttk.Button(buttons, text='Close', command=window.destroy).pack(side='right')
        refresh()
        from studio_theme import prepare_window
        prepare_window(window,1010,695,(760,500))
        return window
