"""Standalone local skin studio. UI depends on the document and asset adapters."""
import copy
from concurrent.futures import ThreadPoolExecutor
import json
import re
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from skin_document import SLOTS, as_hex, hex_color, new_document, import_json, export_skin, export_filename, save_json, validate, RAW_MODE, BYTE_HEX_MODE, format_color, parse_color, raw_number, importer_range_notes, normalize_json_whitespace
from skin_assets import SkinAssets, HERE
from skin_lighting import StudioRenderer as GLRenderer, PRESETS, DIRECTIONS
from studio_camera import preview_camera
from skin_animations import AnimationLibrary
from skin_recovery import DraftRecovery
from skin_workflow_ui import output_dir
from skin_help import CREDIT, StudioHelp

MODES = ('Game hex (sRGB)', BYTE_HEX_MODE, RAW_MODE)


class SkinEditor:
    def __init__(self, root, visible=True):
        self.root = root
        if not visible:
            root.withdraw()
        root.title('Evrima Skin Studio')
        root.geometry('1320x880')
        root.minsize(960, 650)
        self.assets = SkinAssets()
        self.doc = new_document('Carnotaurus', self.assets.defaults('Carnotaurus'))
        self.saved = copy.deepcopy(self.doc)
        self.path = None
        self.history = []
        self.redo_history = []
        self.experiment_lab = None
        self.skin_comparison = None
        self.pattern_audition = None
        self.help_window = None
        self.skin_library = None
        self.skin_influence = None
        self.library_rows = []
        self.library_saved = []
        self.library_path = None
        self.workflow_window = None
        self.preset_browser = None
        self.palette_browser = None
        self.workflow_presets = []
        self.presets_saved = []
        self.presets_path = None
        self.preferences_path = HERE / 'workspace-preferences.json'
        self.remember_workspace = False
        self.export_folder = ''
        self.checkpoints = []
        self.closed = False
        self.recovery_status = tk.StringVar(value='Recovery is off. Choose a separate JSON file to keep a local draft.')
        self.recovery = DraftRecovery(root, self.recovery_status.set)
        self.renderer = GLRenderer(1800, 1200)
        from studio_scene import Scene
        self.scene = Scene()
        self.scene_revision = -1
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='skin-bake')
        self.future = None
        self.generation = 0
        self.render_mesh = self.material = self._image = self.photo = None
        self._orbit_active = False
        self._orbit_timer = self._orbit_scene = None
        self._orbit_pose = None
        self.orbit_quality = 'Balanced'
        self.render_shape = None
        self.idles = AnimationLibrary()
        self.idle_edition = self.idles.data.get('edition') == 'idle-only'
        if self.idle_edition:
            root.title('Evrima Skin Studio 1.14.0 Preview - Idle Edition')
        self.render_document = None
        self.rendered_lighting = None
        self.render_quality = None
        self.render_used = None
        self.render_animation_id = None
        self.animation_species = None
        self.animation_id = None
        self.animation_name = tk.StringVar()
        self.animation_filter = tk.StringVar()
        self.animation_count = tk.StringVar()
        self.animation_loop = tk.BooleanVar(value=True)
        self.animation_speed = tk.StringVar(value='1')
        self.animation_position = tk.DoubleVar(value=0.)
        self.animation_time = tk.StringVar(value='0.00 s')
        self.updating_timeline = False
        self.render_idle = None
        self.idle_species = None
        self.idle_seconds = 0.
        self.idle_reference = False
        self.idle_last = time.monotonic()
        self.idle_timer = None
        self.idle_playing = tk.BooleanVar(value=True)
        self.idle_label = tk.StringVar(value='Preparing animation…')
        self.idle_camera = None
        self.render_generation = -1
        self.pending = self.poll_id = None
        self.hex_pending = None
        self.syncing_colors = False
        self.yaw, self.pitch, self.zoom = -74., 8., .88
        self.drag = None

        self.name = tk.StringVar(value=self.doc['name'])
        self.species = tk.StringVar(value=self.doc['species'])
        self.pattern = tk.StringVar()
        self.sex = tk.StringVar(value='Male')
        self.growth = tk.StringVar(value='100')
        self.variation = tk.StringVar(value='8')
        self.default_eyes = tk.BooleanVar(value=True)
        self.prime = tk.BooleanVar(value=False)
        self.mode = tk.StringVar(value=MODES[0])
        self.quality = tk.StringVar(value='512')
        self.light_preset = tk.StringVar(value='Studio')
        self.light_direction = tk.StringVar(value='Original')
        self.light_strength = tk.StringVar(value='1')
        self.light_label = tk.StringVar(value='Light: ' + self.renderer.lighting_label)
        self.compare = tk.BooleanVar(value=False)
        self.colors = {k: tk.StringVar() for k in SLOTS}
        self.raw_colors = {k: [tk.StringVar() for _ in range(4)] for k in SLOTS}
        self.show_alpha = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value='Preparing model…')
        self.preview_label = tk.StringVar(value='Your design')
        for alias, variable in self.colors.items():
            variable.trace_add('write', lambda *_, a=alias: self.color_text_changed(a))
            for channel in self.raw_colors[alias]:
                channel.trace_add('write', lambda *_, a=alias: self.raw_color_changed(a))

        from studio_workspace import Workspace
        self.workspace = Workspace(self, MODES)
        # A Windows expose can restore the older Tk canvas image over a
        # transient drag frame. Settle the current view if it is uncovered.
        self.canvas.bind('<Expose>', lambda ev: self.finish_orbit() if self._orbit_timer else None, add='+')
        from studio_features import install
        install(self)
        self.sync_controls()
        if visible:
            from skin_workflow import load_workspace
            load_workspace(self)
        self.request_preview()
        self.idle_timer = self.root.after(50, self.tick_idle)

    def open_help(self, page='Getting started'):
        if self.help_window is None:
            self.help_window = StudioHelp(self, page)
        else:
            self.help_window.show(page)
        return self.help_window

    def open_design_tools(self):
        for active in (self.workflow_window,self.experiment_lab,self.skin_comparison,self.pattern_audition,self.skin_library,self.skin_influence):
            if active is not None:
                active.window.lift()
                return active if active is self.workflow_window else None
        self.cancel_live_colors()
        if not self.apply_controls():return None
        from skin_workflow_ui import DesignTools
        self.workflow_window=DesignTools(self)
        return self.workflow_window

    def open_experiments(self):
        if self.workflow_window is not None:
            self.workflow_window.window.lift();return None
        if self.skin_influence is not None:
            self.skin_influence.window.lift()
            return None
        if self.skin_library is not None:
            self.skin_library.window.lift()
            return None
        if self.pattern_audition is not None:
            self.pattern_audition.window.lift()
            return None
        if self.skin_comparison is not None:
            self.skin_comparison.window.lift()
            return None
        if self.experiment_lab is not None:
            self.experiment_lab.window.lift()
            return self.experiment_lab
        self.cancel_live_colors()
        if not self.apply_controls():
            return None
        from skin_experiment_ui import ExperimentLab
        self.experiment_lab = ExperimentLab(self)
        return self.experiment_lab

    def open_comparison(self):
        if self.workflow_window is not None:
            self.workflow_window.window.lift();return None
        if self.skin_influence is not None:
            self.skin_influence.window.lift()
            return None
        if self.skin_library is not None:
            self.skin_library.window.lift()
            return None
        if self.pattern_audition is not None:
            self.pattern_audition.window.lift()
            return None
        if self.experiment_lab is not None:
            self.experiment_lab.window.lift()
            return None
        if self.skin_comparison is not None:
            self.skin_comparison.window.lift()
            return self.skin_comparison
        self.cancel_live_colors()
        if not self.apply_controls():
            return None
        from skin_compare_ui import SkinComparison
        self.skin_comparison = SkinComparison(self)
        return self.skin_comparison

    def open_patterns(self):
        if self.workflow_window is not None:
            self.workflow_window.window.lift();return None
        for active in (self.experiment_lab, self.skin_comparison, self.skin_library, self.skin_influence):
            if active is not None:
                active.window.lift()
                return None
        if self.pattern_audition is not None:
            self.pattern_audition.window.lift()
            return self.pattern_audition
        self.cancel_live_colors()
        if not self.apply_controls():
            return None
        from skin_pattern_audition import PatternAudition
        self.pattern_audition = PatternAudition(self)
        return self.pattern_audition

    def open_library(self):
        if self.workflow_window is not None:
            self.workflow_window.window.lift();return None
        for active in (self.experiment_lab, self.skin_comparison, self.pattern_audition, self.skin_influence):
            if active is not None:
                active.window.lift()
                return None
        if self.skin_library is not None:
            self.skin_library.window.lift()
            return self.skin_library
        self.cancel_live_colors()
        if not self.apply_controls():
            return None
        from skin_library_ui import SkinLibrary
        self.skin_library = SkinLibrary(self)
        return self.skin_library

    def open_influence(self):
        if self.workflow_window is not None:
            self.workflow_window.window.lift();return None
        for active in (self.experiment_lab, self.skin_comparison, self.pattern_audition, self.skin_library):
            if active is not None:
                active.window.lift()
                return None
        if self.skin_influence is not None:
            self.skin_influence.window.lift()
            return self.skin_influence
        self.cancel_live_colors()
        if not self.apply_controls():
            return None
        from skin_influence_ui import SkinInfluence
        self.skin_influence = SkinInfluence(self)
        return self.skin_influence

    def open_palettes(self):
        try:
            from skin_palettes import open_browser
            return open_browser(self)
        except (ValueError, OSError, KeyError) as error:
            messagebox.showerror('Palette library', str(error), parent=self.root)

    def combo(self, parent, title, variable, values, callback):
        ttk.Label(parent, text=title).pack(anchor='w')
        box = ttk.Combobox(parent, textvariable=variable, values=values, state='readonly')
        box.pack(fill='x', pady=(2, 7))
        box.bind('<<ComboboxSelected>>', lambda e: callback())
        return box

    def patterns(self):
        patterns = self.assets.profiles[self.doc['species']]['body']['patterns']
        self.pattern_indices = [i for i, p in enumerate(patterns) if p.get('available', True)]
        return [('Asset: ' + patterns[i]['name']) if patterns[i].get('origin') == 'asset-preview'
                else f'{i + 1}: {patterns[i]["name"]}' for i in self.pattern_indices]

    def sync_controls(self):
        self.name.set(self.doc['name'])
        self.species.set(self.doc['species'])
        self.sync_animations()
        names = self.patterns()
        self.pattern_box.configure(values=names)
        self.pattern.set(names[self.pattern_indices.index(self.doc['pattern'])])
        self.sex.set('Female' if self.doc['female'] else 'Male')
        self.growth.set(f'{self.doc["growth"] * 100:g}')
        self.variation.set(f'{self.doc["variation"]:g}')
        self.default_eyes.set(self.doc['default_eyes'])
        self.prime.set(self.doc.get('prime', False))
        full = self.assets.shapes.full_support(self.doc['species'])
        elder = self.assets.shapes.elder_support(self.doc['species'])
        self.prime_box.configure(text='Prime' if full else 'Prime (limited preview)' if elder else 'Prime preview unavailable', state='normal' if full or elder else 'disabled')
        profile = self.assets.profiles[self.doc['species']]
        notice = 'This dinosaur uses painted body textures. Body colors are saved, but do not recolor its preview.' if profile.get('body_kernel') == 'legacy-painted' else ''
        pattern = profile['body']['patterns'][self.doc['pattern']]
        if pattern.get('local_preview'):
            notice = pattern['note']
        elif self.assets.changes.report and any(self.assets.changes.report['textures'].get(k, {}).get('status') == 'legacy'
                                               for k in pattern['textures'].values()):
            notice = 'This design uses a saved texture missing from the installed build.'
        self.material_notice.configure(text=notice)
        note = self.assets.shapes.support_note(self.doc['species'])
        if full or elder:
            note += ' Prime differences begin above 75% growth.'
        if profile.get('material_support') == 'experimental':
            note += '\nExperimental material preview: original textures; species-specific shader differences are not fully verified.'
        if profile['eye']['kernel'] == 'source-texture':
            note += '\nLegacy eyes: source texture only. Eye tint preview is unavailable; imported colors remain saved.'
        if len(names) < len(profile['body']['patterns']):
            note += f'\n{len(names)} of {len(profile["body"]["patterns"])} patterns have recovered textures.'
        selected_pattern = profile['body']['patterns'][self.doc['pattern']]
        if selected_pattern.get('origin') == 'asset-preview':
            note += '\nAsset texture preview only: no verified game pattern index. Save as a studio project to retain this selection.'
        elif selected_pattern.get('origin') == 'stored-material':
            note += '\nThis model has no recovered game pattern table; showing its stored material.'
        self.shape_note.configure(text=note)
        self.workspace.changed()
        self.refresh_colors()

    def sync_animations(self):
        species = self.doc['species']
        if self.animation_species != species:
            self.animation_species = species
            self.animation_rows = self.idles.choices(species)
            row = self.animation_rows[0]
            self.animation_id = row['id']
            self.animation_name.set(row['label'])
            self.animation_loop.set(row['default_loop'])
            self.animation_filter.set('')
        self.filter_animations()

    def filter_animations(self):
        rows = getattr(self, 'animation_rows', [])
        query = self.animation_filter.get().strip().lower()
        visible = [r for r in rows if query in r['label'].lower()]
        self.animation_box.configure(values=[r['label'] for r in visible])
        excluded = len(self.idles.data['models'].get(self.animation_species, {}).get('excluded', []))
        self.animation_count.set('One idle per dinosaur • compact portable edition' if self.idle_edition else f'{len(visible)} of {len(rows)} clips • {excluded} layers or incompatible clips excluded')

    def change_animation(self):
        row = next((r for r in self.animation_rows if r['label'] == self.animation_name.get()), None)
        if row is None or row['id'] == self.animation_id:
            return
        self.animation_id = row['id']
        self.animation_loop.set(row['default_loop'])
        self.idle_playing.set(True)
        self.idle_reference = False
        self.request_preview()
        self.idle_label.set('Loading animation…')
        self.status.set('Loading selected animation…')

    def update_timeline(self):
        duration = self.render_idle.duration if self.render_idle is not None else 1.
        self.updating_timeline = True
        try:
            self.animation_position.set(self.idle_seconds / duration)
            self.animation_time.set(f'{self.idle_seconds:.2f} / {duration:.2f} s')
        finally:
            self.updating_timeline = False

    def scrub_animation(self, value):
        if self.updating_timeline or self.render_idle is None or self.render_generation != self.generation:
            return
        self.idle_playing.set(False)
        self.idle_reference = False
        self.idle_seconds = float(value) * self.render_idle.duration
        self.idle_label.set('Paused')
        self.update_timeline()
        self.schedule_draw()

    def restart_animation(self):
        if self.render_idle is None or self.render_generation != self.generation:
            return
        self.idle_seconds = 0.
        self.idle_playing.set(True)
        self.toggle_idle()
        self.update_timeline()

    def refresh_colors(self):
        self.cancel_live_colors()
        self.syncing_colors = True
        defaults = self.assets.defaults(self.doc['species'])
        try:
            for alias in SLOTS:
                color = defaults[alias] if alias == 'e' and self.doc['default_eyes'] else self.doc['colors'][alias]
                self.colors[alias].set(format_color(color, self.mode.get()))
                self.swatches[alias].configure(bg=as_hex(color))
                self.raw_swatches[alias].configure(bg=as_hex(color))
                for variable, value in zip(self.raw_colors[alias], color):
                    # Keep valid spelling/cursor position while the user types,
                    # e.g. 1e22, rather than rewriting it to 1e+22 after a bake.
                    try:
                        unchanged = raw_number(variable.get()) == value
                    except ValueError:
                        unchanged = False
                    if not unchanged:
                        variable.set(repr(value))
        finally:
            self.syncing_colors = False
        for widget in self.eye_widgets:
            widget.configure(state='disabled' if self.doc['default_eyes'] or self.assets.profiles[self.doc['species']]['eye']['kernel'] == 'source-texture' else 'normal')
        if self.mode.get() == RAW_MODE:
            self.hex_frame.pack_forget()
            self.raw_frame.pack(fill='x')
        else:
            self.raw_frame.pack_forget()
            self.hex_frame.pack(fill='x')

    def toggle_alpha(self):
        for column in (2, 3, 4, 5):
            visible = column != 5 or self.show_alpha.get()
            self.raw_grid.columnconfigure(column, weight=1 if visible else 0, uniform='channels' if visible else '')
            # grid_slaves omits removed widgets, so keep the full list once.
        if not hasattr(self, 'alpha_widgets'):
            self.alpha_widgets = self.raw_grid.grid_slaves(column=5)
        for widget in self.alpha_widgets:
            widget.grid() if self.show_alpha.get() else widget.grid_remove()

    def raw_color_changed(self, alias):
        if not self.syncing_colors:
            self.colors[alias].set(', '.join(v.get() for v in self.raw_colors[alias]))

    def color_text_changed(self, alias):
        if self.syncing_colors:
            return
        if self.mode.get() == RAW_MODE:
            pieces = self.colors[alias].get().split(',')
            if len(pieces) in (3, 4):
                self.syncing_colors = True
                try:
                    for variable, piece in zip(self.raw_colors[alias], pieces):
                        if variable.get() != piece.strip():
                            variable.set(piece.strip())
                finally:
                    self.syncing_colors = False
        self.queue_live_colors()

    def commit(self, doc, show_design=False):
        self.assets.validate_document(doc)
        was_comparing = self.compare.get()
        if doc != self.doc or show_design:
            self.compare.set(False)
        if doc != self.doc:
            # Never conceal an edit behind the original-material comparison.
            self.history.append(copy.deepcopy(self.doc))
            self.history = self.history[-30:]
            self.redo_history.clear()
            self.redo_button.configure(state='disabled')
            self.doc = copy.deepcopy(doc)
            self.recovery.queue(self.doc)
            self.sync_controls()
            self.request_preview()
        elif show_design and was_comparing:
            self.request_preview()

    def cancel_live_colors(self):
        if self.hex_pending is not None:
            self.root.after_cancel(self.hex_pending)
            self.hex_pending = None

    def queue_live_colors(self, *_):
        if self.closed or self.syncing_colors:
            return
        self.cancel_live_colors()
        # Raw entries may pause at a valid partial decimal or exponent.
        delay = 350 if self.mode.get() == RAW_MODE else 130
        self.workspace.undo.configure(state='normal')
        self.hex_pending = self.root.after(delay, self.apply_live_colors)

    def apply_live_colors(self):
        self.hex_pending = None
        # Leave incomplete typing intact. Apply the fields together, never one
        # field followed by a control refresh that discards another pending edit.
        for alias, variable in self.colors.items():
            if alias == 'e' and self.doc['default_eyes']:
                continue
            try:
                parse_color(variable.get(), self.mode.get(), self.doc['colors'][alias])
            except ValueError as error:
                self.status.set(str(error) + ' The last valid skin is still displayed.')
                return
        self.apply_controls()

    def apply_controls(self):
        try:
            doc = copy.deepcopy(self.doc)
            doc.update(name=self.name.get(), pattern=self.pattern_indices[self.pattern_box.current()], female=self.sex.get() == 'Female',
                default_eyes=self.default_eyes.get(), prime=self.prime.get())
            # Unedited rounded displays must not quantize saved model settings.
            if self.growth.get() != f'{self.doc["growth"] * 100:g}':
                doc['growth'] = float(self.growth.get()) / 100
            if self.variation.get() != f'{self.doc["variation"]:g}':
                doc['variation'] = float(self.variation.get())
            for alias in SLOTS:
                if alias == 'e' and (self.doc['default_eyes'] or doc['default_eyes']):
                    continue
                entered = self.colors[alias].get()
                if entered != format_color(self.doc['colors'][alias], self.mode.get()):
                    c = parse_color(entered, self.mode.get(), doc['colors'][alias])
                    doc['colors'][alias] = c
            self.commit(doc)
            return True
        except (ValueError, KeyError) as error:
            self.status.set(str(error))
            return False

    def edit_hex(self, alias):
        if alias == 'e' and self.doc['default_eyes']:
            return
        # Merely leaving a rounded hex field must not quantize imported raw values.
        if self.colors[alias].get() == format_color(self.doc['colors'][alias], self.mode.get()):
            return
        self.cancel_live_colors()
        self.apply_controls()

    def pick(self, alias, raw=False):
        if self.workspace.picker or self.root.grab_current() is not None or self.closed:
            return
        # A finite project value can be too large for the 32-bit renderer.
        # Keep the numeric picker accessible without reusing a stale mesh.
        failed = (self.render_generation != self.generation and self.future is None
                  and self.poll_id is None and not self.compare.get())
        if failed:
            if not self.apply_controls() or self.future is not None:return
        elif not self.workspace.inspect.ready():
            return
        if alias == 'e' and (self.doc['default_eyes'] or
                             self.assets.profiles[self.doc['species']]['eye']['kernel']=='source-texture'):
            return
        from studio_color import ColorEditor
        return ColorEditor(self, alias, raw, live=not failed)

    def edit_raw(self, alias):
        return self.pick(alias, raw=True)

    def change_species(self):
        species = self.species.get()
        doc = copy.deepcopy(self.doc)
        doc.update(species=species, pattern=0)
        # Keep the design when trying it on another species; New/reset restores its defaults.
        self.commit(doc)

    def confirm_discard(self):
        return self.doc == self.saved or messagebox.askyesno('Unsaved design', 'Discard changes that have not been saved as an editor project?', parent=self.root)

    def reset(self):
        if self.apply_controls() and self.confirm_discard():
            self.commit(new_document(self.doc['species'], self.assets.defaults(self.doc['species'])))
            self.path = None
            self.saved = copy.deepcopy(self.doc)
            self.workspace.saved_state()

    def undo(self):
        if self.closed or self.root.grab_current() is not None:
            return
        self.cancel_live_colors()
        # Capture a complete edit still waiting for the live-update timer so it
        # can be redone. Incomplete input only reverts to the last valid design.
        if not self.apply_controls():
            self.sync_controls()
            self.status.set('Incomplete input cleared. The last valid design is restored.')
            return
        if self.history:
            self.redo_history.append(copy.deepcopy(self.doc))
            self.redo_history = self.redo_history[-30:]
            self.doc = self.history.pop()
            self.recovery.queue(self.doc)
            self.compare.set(False)
            self.redo_button.configure(state='normal')
            self.sync_controls()
            self.request_preview()

    def redo(self):
        if self.closed or self.root.grab_current() is not None:
            return
        self.cancel_live_colors()
        # A fresh edit creates a new history branch, including an edit that has
        # not reached the debounce timer yet. Invalid input stays editable.
        if not self.apply_controls():
            self.status.set('Finish or undo incomplete input before using Redo.')
            return
        if self.redo_history:
            self.history.append(copy.deepcopy(self.doc))
            self.history = self.history[-30:]
            self.doc = self.redo_history.pop()
            self.recovery.queue(self.doc)
            self.compare.set(False)
            self.redo_button.configure(state='normal' if self.redo_history else 'disabled')
            self.sync_controls()
            self.request_preview()

    def history_shortcut(self, event, forward):
        if self.closed or self.root.grab_current() is not None:
            return None
        # Text fields retain their own editing keys; modal tools never change
        # the main design through a shortcut behind their window.
        if event.widget.winfo_toplevel() is not self.root or event.widget.winfo_class() in ('Text', 'Entry', 'TEntry', 'TCombobox', 'Spinbox', 'TSpinbox'):
            return None
        self.redo() if forward else self.undo()
        return 'break'

    def open_file(self,path=None):
        if not self.apply_controls():return
        recent=path is not None
        if not recent:
            path = filedialog.askopenfilename(parent=self.root, title='Open skin or editor project', filetypes=[('Skin JSON', '*.json')])
        if not path:
            return
        try:
            if Path(path).stat().st_size > 1024 * 1024:
                raise ValueError('Skin file exceeds 1 MB')
            text=Path(path).read_text(encoding='utf-8-sig')
            doc = self.assets.import_document(text, self.doc)
            self.assets.validate_document(doc)
            project=json.loads(normalize_json_whitespace(text)).get('format') == 'evrima-skin-editor'
            if recent and not project:
                raise ValueError('Choose an editable Studio project. Use Open project or skin for compact colors.')
            if not self.confirm_discard():
                return
            self.commit(doc)
            self.path = path if project else None
            if self.recovery.path is not None and Path(path).resolve() == self.recovery.path.resolve():
                self.path = None  # An active rolling draft is not a manual save checkpoint.
            if doc.get('source_glitch', {}) and doc['source_glitch'].get('mode') == 'legacy_glitch':
                self.mode.set(RAW_MODE)
                self.refresh_colors()
            self.saved = copy.deepcopy(self.doc) if self.path else None
            self.workspace.saved_state()
            if self.path:self.recent_projects.record(self.path)
            return bool(self.path)
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
            messagebox.showerror('Cannot open skin', str(error), parent=self.root)

    def save_project(self):
        if not self.apply_controls():
            return
        path = filedialog.asksaveasfilename(parent=self.root, title='Save editable skin project', initialdir=output_dir(self), defaultextension='.skin-project.json', initialfile=Path(self.path).name if self.path else 'my-skin.skin-project.json', filetypes=[('Skin project', '*.json')])
        if path:
            try:
                if self.recovery.path is not None and Path(path).resolve() == self.recovery.path.resolve():
                    raise ValueError('Choose a project filename separate from the active recovery copy, or stop recovery first.')
                save_json(path, self.doc)
                self.path = path
                self.recent_projects.record(path)
                self.saved = copy.deepcopy(self.doc)
                self.workspace.saved_state()
                self.status.set('Project saved: ' + path)
            except (OSError, ValueError) as error:
                messagebox.showerror('Save failed', str(error), parent=self.root)

    def export_file(self):
        if not self.apply_controls():
            return
        path = filedialog.asksaveasfilename(parent=self.root, title='Export skin JSON', initialdir=output_dir(self), defaultextension='.json', initialfile=export_filename(self.doc['name']), filetypes=[('Skin JSON', '*.json')])
        if path:
            try:
                if self.recovery.path is not None and Path(path).resolve() == self.recovery.path.resolve():
                    raise ValueError('Choose an export filename separate from the active recovery copy, or stop recovery first.')
                exported = export_skin(self.doc, self.assets.defaults(self.doc['species']))
                save_json(path, exported)
                notes = importer_range_notes({k: list(v.values()) for k, v in exported['raw'].items()})
                self.status.set('Skin JSON exported: ' + Path(path).name + '. Raw values preserved without clamping. ' + (' '.join(notes) if notes else 'Compact JSON does not carry species, pattern, sex, variation or prime status.'))
            except (OSError, ValueError) as error:
                messagebox.showerror('Export failed', str(error), parent=self.root)

    def save_preview(self):
        if self.workspace.inspect.mode:
            self.status.set('Press Escape to return to your design before saving an image.')
            return
        if (self.image is None or self.render_generation != self.generation or self.rendered_lighting != self.renderer.lighting_label
                or self.scene_revision != self.scene.revision):
            self.status.set('Wait for the current design to finish previewing before saving an image.')
            return
        path = filedialog.asksaveasfilename(parent=self.root, title='Save studio preview', initialdir=output_dir(self), defaultextension='.png', initialfile='skin-preview.png', filetypes=[('PNG image', '*.png')])
        if path:
            try:
                from PIL.PngImagePlugin import PngInfo
                info = PngInfo()
                info.add_text('Studio lighting', self.rendered_lighting)
                info.add_text('Preview', 'Decoded materials; authored studio lighting, not live-game validation.')
                self.image.save(path, pnginfo=info)
                self.status.set('Saved current studio view: ' + path)
            except OSError as error:
                messagebox.showerror('Image save failed', str(error), parent=self.root)

    def enable_recovery(self):
        if self.closed or self.root.grab_current() is not None or not self.apply_controls():
            return
        path = filedialog.asksaveasfilename(parent=self.root, title='Choose a separate recovery copy (updated automatically this session)',
            initialfile=export_filename(self.doc['name'] + ' recovery'), defaultextension='.json', filetypes=[('Editable skin JSON', '*.json')])
        if not path: return
        try:
            if self.path is not None and Path(path).resolve() == Path(self.path).resolve():
                raise ValueError('Choose a separate recovery filename so your saved project is not overwritten by automatic updates.')
            self.recovery.enable(path, self.doc)
        except (ValueError, OSError) as error:
            messagebox.showerror('Cannot enable recovery', str(error), parent=self.root)

    def save_recovery(self):
        if self.closed or self.root.grab_current() is not None: return
        if self.recovery.path is None:
            self.enable_recovery(); return
        if self.apply_controls():
            self.recovery.queue(self.doc); self.recovery.flush()

    def stop_recovery(self):
        if self.closed or self.root.grab_current() is not None or self.recovery.path is None: return
        # Stopping retains the most recent valid design; a failed write leaves
        # recovery active so the user can retry instead of silently losing it.
        if self.recovery.flush(): self.recovery.stop()

    def request_preview(self):
        if self.closed:
            return
        if self.pattern_audition is not None:
            self.pattern_audition.editor_changed()
        self.workspace.inspect.clear()
        self.generation += 1
        self.preview_label.set(('Original colors' if self.compare.get() else 'Your design') + ' • updating…')
        self.status.set('Updating skin… You can keep editing.')
        if self.future is None:
            self.start_bake()

    def start_bake(self):
        doc = copy.deepcopy(self.doc)
        if self.compare.get():
            doc['colors'] = self.assets.defaults(doc['species'])
            doc['default_eyes'] = True
            doc['extra_overrides'] = {}
        size = int(self.quality.get())
        self.job_generation = self.generation
        self.job_document, self.job_quality = doc, size
        selection = self.animation_id
        # Switching animations must not rebake the same skin or discard draft inputs.
        reuse = (self.render_mesh, self.material, self.render_shape, self.render_used) if doc == self.render_document and size == self.render_quality else None
        self.job_reuses_material = reuse is not None
        def bake():
            if reuse is None:
                material = self.assets.material(doc, size)
                shape = self.assets.shape(doc)
                mesh, used = self.assets.mesh, copy.deepcopy(self.assets.used)
            else:
                mesh, material, shape, used = reuse
            clip = None
            camera_bounds = None
            idle_error = None
            try:
                clip = self.idles.load(doc['species'], mesh, self.assets.profiles[doc['species']]['mesh']['sha256'], selection)
                camera_bounds = clip.camera_bounds(shape)
            except (ValueError, OSError, KeyError) as error:
                clip = None
                idle_error = str(error)
            return mesh, material, used, shape, clip, camera_bounds, idle_error
        self.future = self.pool.submit(bake)
        self.poll_id = self.root.after(12, self.poll)

    def poll(self):
        self.poll_id = None
        if self.closed:
            return
        if not self.future.done():
            self.poll_id = self.root.after(12, self.poll)
            return
        future, self.future = self.future, None
        try:
            result = future.result()
            if self.job_generation == self.generation:
                previous = self.material
                # Only a yes/no result is displayed. Reused textures compare
                # by identity, avoiding a full-size difference buffer in Tk.
                same_body = same_eyes = False
                if previous is not None:
                    import numpy as np
                    same_body = (previous.skin_texture is result[1].skin_texture or
                                 np.array_equal(previous.skin_texture, result[1].skin_texture))
                    same_eyes = previous.eye_texture is result[1].eye_texture
                self.render_mesh, self.material, used, self.render_shape, self.render_idle, self.idle_camera, idle_error = result
                self.render_document, self.render_quality = self.job_document, self.job_quality
                self.render_used = used
                if self.idle_species != self.doc['species'] or self.render_animation_id != self.animation_id:
                    self.idle_seconds = 0.
                    self.idle_species = self.doc['species']
                    self.render_animation_id = self.animation_id
                self.idle_last = time.monotonic()
                self.update_timeline()
                self.idle_label.set('Animation unavailable' if idle_error else 'Reference pose' if self.idle_reference else 'Playing' if self.idle_playing.get() else 'Paused')
                if not self.draw():
                    return
                self.render_generation = self.generation
                self.workspace.strip.request()
                pattern_profile = self.assets.profiles[self.doc['species']]['body']['patterns'][self.doc['pattern']]
                experimental = self.assets.profiles[self.doc['species']].get('material_support') == 'experimental' or pattern_profile.get('origin') == 'asset-preview'
                self.preview_label.set('Original colors' if self.compare.get() else 'Your design • limited preview' if experimental else 'Your design')
                notes = list(self.doc.get('import_notes', []))
                notes.extend(importer_range_notes(self.doc['colors']))
                shape = self.render_shape
                notes.append(f'{self.doc["species"]} • {self.pattern.get()} • {shape["state"]} • elder shape {shape["elder_weight"]:.0%} • {"original material comparison" if self.compare.get() else "your colors"}.')
                notes.append(shape['note'])
                if self.render_idle is not None:
                    notes.append('Recovered clip: ' + self.render_idle.row['source'].split('.')[-1] + '. Plays on the displayed model/proportions with root travel held in place; game blending, effects and sounds are not reproduced.')
                    if self.render_idle.reference_components:
                        notes.append(f'{self.render_idle.reference_components} unstored bone components use the source skeleton reference values.')
                if idle_error:
                    notes.append('Animation unavailable: ' + idle_error + '. Showing the reference pose.')
                if experimental:
                    notes.append(self.assets.profiles[self.doc['species']]['material_note'])
                if pattern_profile.get('origin') == 'asset-preview':
                    notes.append(pattern_profile['note'])
                if self.doc.get('prime') and self.doc['growth'] <= .75:
                    notes.append('At this growth, toggling Prime has no model effect under the recovered shared rule.')
                notes.append(f'Color inputs use recovered source textures (up to {max(max(r["size"]) for r in used.values())} px); interactive color bake {self.quality.get()} px, normal preview up to 2048 px.')
                if any(any(v < 0 or v > 1 for v in c[:3]) for c in self.doc['colors'].values()):
                    notes.append('Some raw RGB values are outside 0–1. Preserved in the file; display highlights can clip. This does not prove glow in game.')
                self.details.configure(state='normal')
                self.details.delete('1.0', 'end')
                self.details.insert('1.0', '\n'.join(notes))
                self.details.configure(state='disabled')
                feedback = ''
                if self.job_reuses_material:
                    feedback = 'Animation updated. '
                elif same_body and not same_eyes:
                    feedback = 'Eyes updated. '
                elif same_body and previous.skin_texture is result[1].skin_texture:
                    feedback = 'Preview reused. '
                elif same_body:
                    feedback = 'No visible body-color change for this setting. '
                elif previous is not None:
                    feedback = 'Colors updated. '
                self.status.set(feedback + ('Animation unavailable; showing the still pose.' if idle_error else 'Ready.'))
        except Exception as error:
            if self.job_generation == self.generation:
                self.preview_label.set('PREVIEW UNAVAILABLE • raw values retained • previous image below')
                self.status.set('Preview failed: ' + str(error))
                self.details.configure(state='normal')
                self.details.delete('1.0', 'end')
                self.details.insert('1.0', 'This image is the last successful preview, not the current raw values. You can still save or export the current design.\n' + str(error))
                self.details.configure(state='disabled')
        if self.job_generation != self.generation:
            self.start_bake()

    @property
    def image(self):
        """Only expose native pixels, including to shortcuts during a drag."""
        if self._orbit_active:
            self.finish_orbit()
        return self._image

    def finish_orbit(self):
        if self._orbit_active and not self.closed:
            self.draw()

    def _orbit_frame(self, width, height, points, camera):
        """Show a light drag preview without touching the native hit mask."""
        from studio_scene import STAGES
        # A moving stage requires both passes. Static scenes reuse a cached
        # background, leaving room for a sharper model in the same budget.
        if self.orbit_quality == 'Full':
            return False
        fast = self.orbit_quality == 'Fast'
        if self.scene.settings['name'] in STAGES:
            budget = 200_000 if fast else 420_000
        else:
            budget = 360_000 if fast else 800_000
        if width * height <= budget * 1.15:
            return False
        scale = (budget / (width * height)) ** .5
        size = (round(width * scale), round(height * scale))
        if self._orbit_scene is None or self._orbit_scene.revision != self.scene.revision:
            self._orbit_scene = copy.copy(self.scene)
            self._orbit_scene.smooth = False
        draft = self._orbit_scene.render(self.renderer, self.render_mesh, self.material,
                                         points, camera, size)
        self.last_camera, self.last_points = camera, points
        self.workspace.inspect.present_draft(draft,(width,height))
        # Animation draws must not push back the settle deadline. Only
        # additional pointer input can extend the drag preview.
        if self._orbit_timer is None:
            self._orbit_timer = self.root.after(175, self.finish_orbit)
        return True

    def _end_preview(self):
        self._orbit_active = False
        self._orbit_scene = self._orbit_pose = None
        if self._orbit_timer is not None:
            self.root.after_cancel(self._orbit_timer)
            self._orbit_timer = None

    def schedule_draw(self, *, orbit=False):
        if not self.closed and self.workspace.inspect.mode:
            self.workspace.inspect.clear()
        if not self.closed and self.pattern_audition is not None:
            self.pattern_audition.editor_changed()
        if self.closed:
            return
        if orbit:
            self._orbit_active = True
            if self._orbit_timer is not None:
                self.root.after_cancel(self._orbit_timer)
                self._orbit_timer = None
        if self.pending is None:
            # Coalesce high-frequency motion without adding the ordinary
            # resize and slider debounce to every displayed camera update.
            self.pending = self.root.after(2 if orbit else 20, self.draw, orbit)

    def toggle_idle(self):
        if self.idle_playing.get():
            self.idle_reference = False
            if self.render_idle is not None and self.idle_seconds >= self.render_idle.duration:
                self.idle_seconds = 0.
        self.idle_last = time.monotonic()
        self.idle_label.set('Animation unavailable' if self.render_idle is None else 'Reference pose' if self.idle_reference else 'Playing' if self.idle_playing.get() else 'Paused')
        self.schedule_draw()

    def reference_pose(self):
        self.idle_playing.set(False)
        self.idle_reference = True
        self.idle_label.set('Reference pose')
        self.schedule_draw()

    def tick_idle(self):
        self.idle_timer = None
        if self.closed:
            return
        now = time.monotonic()
        # A minimized editor should not draw or advance the held pose.
        # Keep material jobs and file operations on their independent timers.
        if self.root.state() == 'iconic':
            self.idle_last = now
            self.idle_timer = self.root.after(200, self.tick_idle)
            return
        elapsed = now - self.idle_last
        self.idle_last = now
        if (not self.workspace.picker and not self.workspace.inspect.mode and self.idle_playing.get() and self.render_idle is not None
                and self.render_generation == self.generation and self.future is None):
            self.idle_seconds += elapsed * float(self.animation_speed.get())
            if self.animation_loop.get():
                self.idle_seconds %= self.render_idle.duration
            elif self.idle_seconds >= self.render_idle.duration:
                self.idle_seconds = self.render_idle.duration
                self.idle_playing.set(False)
                self.idle_label.set('Finished')
            self.update_timeline()
            if not self.draw(self._orbit_active):
                self.idle_playing.set(False)
                self.idle_label.set('Paused after display error')
        # Count drawing time toward the 50 ms frame budget, keeping a single
        # timer pending and leaving Tk time for input even on slower machines.
        wait = max(8, 50 - round(1000 * (time.monotonic() - now)))
        self.idle_timer = self.root.after(wait, self.tick_idle)

    def draw(self, orbit=False):
        if self.pending is not None:
            self.root.after_cancel(self.pending)
            self.pending = None
        if self.closed or self.material is None:
            self._end_preview()
            return
        orbit = orbit and self._orbit_active and self.drag is not None and not self.workspace.picker
        try:
            width = max(320, min(8192, self.canvas.winfo_width()))
            height = max(240, min(4096, 12_000_000 // width, self.canvas.winfo_height()))
            points = self.render_shape['points']
            if self.render_idle is not None and not self.idle_reference:
                # Turning a paused pose changes the camera, not the bones.
                # Keep just one posed vertex array for this drag. A new clip,
                # growth shape, playback time or settled draw always reskins.
                held = self._orbit_pose if orbit else None
                if (held and held[0] is self.render_idle and held[1] is self.render_shape
                        and held[2] == self.idle_seconds):
                    points = held[3]
                else:
                    points = self.render_idle.vertices(self.idle_seconds, points, self.render_shape['scale'])
                    if orbit:
                        self._orbit_pose = self.render_idle, self.render_shape, self.idle_seconds, points
            # Fit both states at the same growth so auto-fit cannot hide prime size changes.
            bounds = self.idle_camera if self.idle_camera is not None else (self.render_shape['camera_standard'], self.render_shape['camera_prime'])
            camera = preview_camera(bounds[0], bounds[1], self.yaw, self.pitch, width, height, self.zoom)
            from studio_scene import ClearingUnavailable
            if orbit and self._orbit_frame(width, height, points, camera):
                return True
            self._end_preview()
            def frame():
                return self.scene.render(self.renderer,self.render_mesh,self.material,points,camera,
                                         (width,height),viewport=True)
            try:
                self._image = frame()
            except ClearingUnavailable as error:
                # Recover once, including on startup from a remembered setup.
                # Export paths still report a failure instead of substituting scenery.
                self.scene.configure(name='Graphite')
                self.workspace.scenes.sync()
                self._image = frame()
                self.status.set('3D stage unavailable. Showing Graphite. '+str(error))
            self.scene_revision = self.scene.revision
            self.rendered_lighting = self.renderer.lighting_label
            self.last_camera, self.last_points = camera, points
            self.workspace.inspect.present(self._image)
            picker = self.workspace.picker
            if picker and picker.valid:
                picker.preview_frame = None
                picker.queue()
            return True
        except Exception as error:
            self._end_preview()
            if orbit:
                # A driver can reject an intermediate surface. Retry once
                # through the original full-size path and its driver fallback.
                return self.draw()
            self._image = None
            self.status.set('Display failed: ' + str(error))
            return False

    def reset_camera(self):
        self.yaw, self.pitch, self.zoom = -74., 8., .88
        self.schedule_draw()

    def change_lighting(self):
        if self.closed or self.root.grab_current() is not None:
            return False
        try:
            self.renderer.set_lighting(self.light_preset.get(), self.light_direction.get(), float(self.light_strength.get()))
        except ValueError as error:
            self.status.set(str(error)); return False
        self.light_label.set('Light: ' + self.renderer.lighting_label)
        if self.material is not None:
            self.workspace.strip.request()
        self.schedule_draw()
        return True

    def reset_lighting(self):
        if self.closed or self.root.grab_current() is not None:
            return
        self.light_preset.set('Studio'); self.light_direction.set('Original'); self.light_strength.set('1')
        self.rim_controls.reset()
        self.change_lighting()

    def rotate(self, event):
        if self.drag:
            x, y, yaw, pitch = self.drag
            self.yaw = yaw + (event.x - x) * .35
            self.pitch = max(-80, min(80, pitch + (event.y - y) * .25))
            self.schedule_draw(orbit=True)

    def wheel(self, event):
        self.zoom = max(.2, min(4., self.zoom * (.9 if event.delta > 0 else 1.1)))
        self.schedule_draw()

    def close(self, force=False):
        if self.closed:
            return
        if self.workspace.picker and not force:
            if not messagebox.askyesno('Discard color edit?', 'Discard the pending color and continue closing Studio?',parent=self.root):
                return
            self.workspace.picker.close()
        if not force:
            if self.preset_browser is not None and not self.preset_browser.flush():
                return
            self.cancel_live_colors()
            self.apply_controls()  # Preserve complete pending input before exit/recovery.
            if self.skin_library is not None and not self.skin_library.flush():
                return
            if not self.confirm_discard():
                return
            if self.library_rows != self.library_saved:
                parent = self.skin_library.window if self.skin_library is not None else self.root
                choice = messagebox.askyesnocancel('Unsaved skin library', 'Save your skin library before closing Studio?', parent=parent)
                if choice is None:
                    return
                if choice:
                    from skin_library_ui import save_library
                    if not save_library(self, parent):
                        return
        if not force and not self.recovery.close():
            if not messagebox.askyesno('Recovery copy not saved', 'The latest recovery write failed. Close anyway? The last successful recovery file is retained.', parent=self.root):
                return
        if not force and self.workflow_presets != self.presets_saved:
            choice=messagebox.askyesnocancel('Unsaved presets','Save your recipes and color presets before closing Studio?',parent=self.root)
            if choice is None:return
            if choice:
                from skin_workflow_ui import save_presets
                if not save_presets(self,self.root):return
        if self.photo_mode.active:
            self.photo_mode.toggle()
        if not force and self.remember_workspace:
            try:
                from skin_workflow import write_json,capture_preferences
                write_json(self.preferences_path,capture_preferences(self))
            except (ValueError,OSError) as error:
                if not messagebox.askyesno('Workspace settings not saved',str(error)+'\nClose anyway?',parent=self.root):return
        self.recovery.close(flush=False)
        self.closed = True
        self.workspace.close()
        if self.palette_browser is not None:
            self.palette_browser.close()
        if self.help_window is not None:
            self.help_window.close()
        if self.workflow_window is not None:
            self.workflow_window.close()
        if self.skin_influence is not None:
            self.skin_influence.close()
        if self.skin_library is not None:
            self.skin_library.close(force=True)
        if self.experiment_lab is not None:
            self.experiment_lab.close()
        if self.skin_comparison is not None:
            self.skin_comparison.close()
        if self.pattern_audition is not None:
            self.pattern_audition.close()
        self.cancel_live_colors()
        for pending in (self.pending, self.poll_id, self.idle_timer, self._orbit_timer):
            if pending is not None:
                self.root.after_cancel(pending)
        self.pool.shutdown(wait=False, cancel_futures=True)
        if getattr(self.renderer,'woodland',None) is not None:
            self.renderer.woodland.close()
        self.renderer.close()
        self.root.destroy()


def main(startup_check=None):
    root = tk.Tk()
    try:
        editor = SkinEditor(root)
        if startup_check is not None:
            deadline = time.monotonic() + 60
            def check():
                if editor.image is not None and editor.render_generation == editor.generation and root.winfo_viewable():
                    Path(startup_check).write_text(json.dumps(dict(passed=True,window=root.title(),
                        visible=bool(root.winfo_viewable()),species=editor.doc['species'],
                        idle_clips=len(editor.animation_rows),frame=list(editor.image.size))),encoding='utf-8')
                    editor.close(force=True)
                elif time.monotonic() >= deadline:
                    Path(startup_check).write_text(json.dumps(dict(passed=False,error=editor.status.get())),encoding='utf-8')
                    editor.close(force=True)
                else: root.after(100, check)
            root.after(100, check)
        root.mainloop()
    except Exception:
        import traceback
        log = HERE / 'last-error.txt'
        log.write_text(traceback.format_exc(), encoding='utf-8')
        messagebox.showerror('Skin Studio could not start', 'Details were saved to ' + str(log), parent=root)
        root.destroy()
        raise


if __name__ == '__main__':
    main()
