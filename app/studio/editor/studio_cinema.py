"""Compose a still on an independent camera. Only the preview carries guides."""
import copy
import io
from pathlib import Path
import time
import tkinter as tk
from tkinter import filedialog

import numpy as np
from PIL import Image, ImageTk, ImageOps

from skin_document import export_filename
from skin_workflow_ui import output_dir
from studio_composition import EXTENSION, FORMAT, FORMATS, LOOKS, Frame, pose_points, read, validate, write
from studio_inspect import auxiliary_material
from studio_scene import Scene
from studio_setups import snapshot
from studio_turntable import write_result
from studio_workspace import BG, MINT, MUTED, PANEL, TEXT, WARM, block, button, check, combo, label, scale


def finish(image, look, amount):
    """Keep grading in the photo pipeline, outside the editor's color values."""
    if look == 'Silver':
        image = ImageOps.colorize(image.convert('L'), '#10161d', '#fffdf6')
    elif look in ('Amber', 'Glacier'):
        # Lift the deepest shadows, then tone the highlights independently.
        black, white = ((8, 6, 8), (255, 240, 211)) if look == 'Amber' else ((3, 9, 17), (223, 248, 255))
        image = image.point([round(low + (high - low) * (i / 255) ** .92)
                             for low, high in zip(black, white) for i in range(256)])
    if amount:
        # A normalized ellipse gives both square and scope frames the same
        # corner falloff. Keep the center at its original exposure.
        x = np.linspace(-1, 1, image.width, dtype='f')
        y = np.linspace(-1, 1, image.height, dtype='f')
        radial = np.clip((x * x + (y * y)[:, None] - .15) / 1.85, 0., 1.)
        mask = Image.fromarray((radial * radial * (3 - 2 * radial) * (amount * 2.55)).astype('B'))
        image = image.copy()
        image.paste((0, 0, 0), mask=mask)
    return image


def open_cinema(editor):
    if editor.closed or editor.root.grab_current() is not None or editor.workspace.picker:
        return
    if not editor.workspace.scenes.portrait_ready():
        return
    if editor.workspace.inspect.mode:
        editor.workspace.inspect.clear()
    return Cinema(editor)


class Cinema:
    def __init__(self, editor):
        self.e = e = editor
        self.was_playing = e.idle_playing.get()
        self.light, self.generation = e.rendered_lighting, e.generation
        scene = copy.copy(e.scene)
        scene.settings = e.scene.settings.copy()
        scene.key = scene.cached = scene.model_mask = scene.unsmoothed = None
        self.pose = (None if e.render_idle is None or e.idle_reference else
                     [float(e.idle_seconds), float(e.render_idle.duration)])
        self.detail = e.render_quality
        setup = snapshot(e)
        setup['camera'] = [float(e.last_camera.yaw), float(e.last_camera.pitch), float(e.zoom)]
        self.frame = Frame(scene, e.last_points.copy(), e.material, e.render_mesh, setup)
        self.load_timer = self.load_future = None
        self.shift = np.zeros(2)
        self.closed = False
        self.picture = self.photo = self.raw = self.key = None
        self.timer = self.drag = self.bounds = self.resize_timer = self.draft_timer = None

        self.window = w = tk.Toplevel(e.root, bg=PANEL)
        w.title('Skin Studio  /  Cinematic still')
        w.transient(e.root)
        w.minsize(740, 500)
        width = min(1140, e.root.winfo_width() - 40, w.winfo_screenwidth() - 50)
        height = min(760, e.root.winfo_height() - 60, w.winfo_screenheight() - 95)
        x = max(0, min(w.winfo_screenwidth() - width, e.root.winfo_rootx() + (e.root.winfo_width() - width) // 2))
        y = max(0, min(w.winfo_screenheight() - height - 55, e.root.winfo_rooty() + (e.root.winfo_height() - height) // 2))
        w.geometry(f'{width}x{height}+{x}+{y}')
        self.format = tk.StringVar(w, next(iter(FORMATS)))
        self.look = tk.StringVar(w, LOOKS[0])
        self.zoom = tk.IntVar(w, 100)
        self.vignette = tk.IntVar(w, 0)
        self.grid = tk.BooleanVar(w, True)
        header = block(w)
        header.pack(fill='x', padx=16, pady=(12, 10))
        label(header, 'Cinematic still', TEXT, 15, True).pack(side='left')
        self.browse_button = button(header, 'Browse presets…', self.browse, fg=BG, bg=MINT, py=4)
        self.save_composition_button = button(header, 'Save composition…', self.save_composition, fg=MINT, py=4)
        self.save_composition_button.pack(side='right')
        self.open_composition_button = button(header, 'Open composition…', self.open_composition, fg=MINT, py=4)
        self.open_composition_button.pack(side='right', padx=6)
        self.browse_button.pack(side='right')
        label(header, e.doc['species'], MUTED, 11, width=1).pack(side='left', fill='x', expand=True, padx=14)
        footer = block(w)
        footer.pack(side='bottom', fill='x', padx=16, pady=12)
        self.save_button = button(footer, 'Save PNG…', self.save, bg=MINT, fg=BG, state='disabled')
        self.save_button.pack(side='right')
        button(footer, 'Close', self.close).pack(side='right', padx=8)
        self.sheet_button = button(footer, 'Contact sheet…', self.contact_sheet, fg=MINT)
        self.sheet_button.pack(side='right')
        self.note = label(footer, '', MUTED, 10, width=1)
        self.note.pack(side='left', fill='x', expand=True)
        bar = block(w)
        bar.pack(side='right', fill='y', padx=16)
        row = block(bar)
        row.pack(fill='x', pady=(4, 5))
        label(row, 'Frame', TEXT, 10, True).pack(side='left')
        self.pixels = label(row, '', MINT)
        self.pixels.pack(side='right')
        combo(bar, self.format, FORMATS, self.reset, 23).pack(fill='x')
        self.zoom_label = self.slider(bar, 'Zoom', self.zoom, 70, 350)
        button(bar, 'Reset framing', self.reset, fg=MINT, py=4).pack(fill='x', pady=(10, 0))
        label(bar, 'Look', TEXT, 10, True).pack(anchor='w', pady=(16, 5))
        combo(bar, self.look, LOOKS, self.render, 23).pack(fill='x')
        self.vig_label = self.slider(bar, 'Vignette', self.vignette, 0, 75)
        check(bar, 'Thirds grid', self.grid, self.guides).pack(anchor='w', pady=(16, 3))
        label(bar, 'Guides stay out of the PNG.', MUTED, 9).pack(anchor='w')
        self.inputs = [self.browse_button, self.save_composition_button, self.open_composition_button,
                       self.sheet_button, self.save_button]
        self.inputs.extend(child for child in bar.winfo_children()
                           if child.winfo_class() in ('TCombobox', 'Scale', 'Checkbutton', 'Button'))
        self.canvas = c = tk.Canvas(w, bg=BG, cursor='fleur', highlightthickness=0, bd=0, takefocus=True)
        c.pack(fill='both', expand=True)
        self.item = c.create_image(0, 0, anchor='nw')
        c.bind('<Configure>', self.resize)
        c.bind('<ButtonPress-1>', self.start)
        c.bind('<B1-Motion>', self.move)
        c.bind('<ButtonRelease-1>', self.release)
        c.bind('<MouseWheel>', self.wheel)
        for key, dx, dy in [('Left', -1, 0), ('Right', 1, 0), ('Up', 0, -1), ('Down', 0, 1)]:
            c.bind('<'+key+'>', lambda ev, a=dx, b=dy: self.nudge(a, b))
        w.bind('<Escape>', lambda ev: self.close())
        w.bind('<Control-s>', lambda ev: self.save())
        w.bind('<Control-Shift-S>', lambda ev: self.save_composition())
        w.bind('<Control-o>', lambda ev: self.open_composition())
        w.bind('<Control-b>', lambda ev: self.browse())
        w.bind('<Destroy>', self.dispose)
        w.protocol('WM_DELETE_WINDOW', self.close)
        e.idle_playing.set(False)
        w.grab_set()
        c.focus_set()
        self.render()

    def slider(self, bar, title, var, low, high):
        row = block(bar)
        row.pack(fill='x', pady=(13, 5))
        label(row, title, TEXT, 10, True).pack(side='left')
        value = label(row, '', MINT)
        value.pack(side='right')
        scale(bar, variable=var, from_=low, to=high, command=self.queue).pack(fill='x')
        return value

    def reset(self):
        self.shift[:] = 0
        self.zoom.set(100)
        self.render()

    def start(self, ev):
        if self.load_future is not None:
            return
        self.canvas.focus_set()
        if self.bounds:
            x, y, w, h = self.bounds
            if x <= ev.x < x+w and y <= ev.y < y+h:
                self.drag = ev.x, ev.y, self.shift.copy(), w, h

    def move(self, ev):
        if self.drag:
            x, y, start, w, h = self.drag
            self.shift = np.clip(start + [(ev.x-x)/w, (ev.y-y)/h], -.48, .48)
            self.queue()

    def release(self, ev):
        if self.drag:
            self.move(ev)
            self.drag = None
            self.render()

    def nudge(self, dx, dy):
        if self.load_future is not None:
            return
        self.shift = np.clip(self.shift + np.array([dx, dy]) * .01, -.48, .48)
        self.queue()

    def wheel(self, ev):
        if self.load_future is not None:
            return
        self.zoom.set(max(70, min(350, self.zoom.get() + (5 if ev.delta > 0 else -5))))
        self.queue()

    def queue(self, *_):
        # Coalesce slider input. Disable saving while the displayed frame
        # still represents a previous position or zoom.
        if self.closed:
            return
        self.save_button.configure(state='disabled')
        self.values()
        if self.timer is not None:
            self.window.after_cancel(self.timer)
        self.timer = self.window.after(110, self.render)
        if self.draft_timer is None:
            self.draft_timer = self.window.after(12, self.draft)

    def values(self):
        self.zoom_label.configure(text=f'{self.zoom.get()}%')
        self.vig_label.configure(text=f'{self.vignette.get()}%')
        w, h = FORMATS[self.format.get()]
        self.pixels.configure(text=f'{w} × {h}')

    def shoot(self, size, draft=False):
        return self.frame.shoot(self.e.renderer, size, self.zoom.get(), self.shift, draft)

    def draft(self):
        # Limit intermediate frames to the preview canvas. Only the final
        # full-size pass can populate picture or enable Save.
        self.draft_timer = None
        try:
            size = tuple(n // 3 for n in FORMATS[self.format.get()])
            self.paint(finish(self.shoot(size, draft=True), self.look.get(), self.vignette.get()))
        except (ValueError, RuntimeError, OSError):
            pass  # The pending final render reports any persistent error.

    def render(self):
        if self.closed:
            return
        if self.draft_timer is not None:
            self.window.after_cancel(self.draft_timer)
            self.draft_timer = None
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.values()
        self.picture = None
        self.save_button.configure(state='disabled')
        e = self.e
        try:
            if e.generation != self.generation or self.light != e.renderer.lighting_label:
                raise ValueError('The design changed. Reopen Cinematic still.')
            size = FORMATS[self.format.get()]
            key = (size, self.zoom.get(), *self.shift)
            if key != self.key:
                self.raw = self.shoot(size)
                self.key = key
            self.picture = finish(self.raw, self.look.get(), self.vignette.get())
            self.paint()
            self.note.configure(text='Drag to compose. Scroll to zoom. Use arrow keys to nudge.', fg=MUTED)
            self.save_button.configure(state='normal')
        except (ValueError, RuntimeError, OSError) as err:
            self.canvas.itemconfigure(self.item, image='')
            self.canvas.delete('guides')
            self.note.configure(text=str(err), fg=WARM)

    def resize(self, ev):
        if self.resize_timer is not None:
            self.window.after_cancel(self.resize_timer)
        self.resize_timer = self.window.after(50, self.resized)

    def resized(self):
        self.resize_timer = None
        self.paint()

    def paint(self, image=None):
        if image is None:
            image = self.picture
        if image is None:
            return
        c = self.canvas
        width, height = c.winfo_width(), c.winfo_height()
        if min(width, height) < 32:
            return
        pw, ph = image.size
        factor = min((width-20)/pw, (height-20)/ph)
        w, h = round(pw*factor), round(ph*factor)
        x, y = (width-w)//2, (height-h)//2
        self.bounds = x, y, w, h
        self.photo = ImageTk.PhotoImage(image.resize((w, h), Image.Resampling.LANCZOS), master=c)
        c.coords(self.item, x, y)
        c.itemconfigure(self.item, image=self.photo)
        self.guides()

    def guides(self):
        c = self.canvas
        c.delete('guides')
        if self.bounds and self.grid.get() and self.picture is not None:
            x, y, w, h = self.bounds
            for i in (1, 2):
                a, b = x + i*w//3, y + i*h//3
                for color, offset in [('#152531', 1), ('#d3ecdf', 0)]:
                    c.create_line(a+offset, y, a+offset, y+h, fill=color, stipple='gray50', tags='guides')
                    c.create_line(x, b+offset, x+w, b+offset, fill=color, stipple='gray50', tags='guides')

    def contact_sheet(self):
        if self.load_future is not None:
            return
        if self.timer is not None:
            self.render()
        if self.picture is not None:
            from studio_sheet import open_sheet
            return open_sheet(self)

    def values_to_save(self):
        return validate(dict(format=FORMAT, version=1, setup=self.frame.setup,
                             detail=self.detail, smooth=self.frame.scene.smooth, pose=self.pose,
                             frame=self.format.get(), zoom=self.zoom.get(), shift=self.shift.tolist(),
                             look=self.look.get(), vignette=self.vignette.get(), grid=self.grid.get()))

    def save_composition(self):
        if self.load_future is not None:
            return
        try:
            if self.timer is not None:
                self.render()
            if self.picture is None:
                return
            data = self.values_to_save()
            path = filedialog.asksaveasfilename(parent=self.window, title='Save composition',
                initialdir=output_dir(self.e), initialfile='My shot'+EXTENSION,
                defaultextension=EXTENSION, filetypes=[('Composition', '*'+EXTENSION)])
            if path:
                write(path, data, self.e)
                self.note.configure(text='Saved '+Path(path).name, fg=MINT)
        except (ValueError, OSError, RuntimeError) as err:
            self.note.configure(text=str(err), fg=WARM)

    def browse(self):
        if self.load_future is not None:
            return
        if self.timer is not None:
            self.render()
        from studio_browser import open_browser
        return open_browser(self.e, self.window, self.use_preset)

    def open_composition(self):
        if self.load_future is not None:
            return
        if self.timer is not None:
            self.render()
        path = filedialog.askopenfilename(parent=self.window, title='Open composition',
            initialdir=output_dir(self.e), filetypes=[('Composition', '*'+EXTENSION)])
        if not path:
            return
        try:
            data = read(path)
        except (ValueError, TypeError, OverflowError, RecursionError, OSError) as err:
            self.note.configure(text='Could not open. '+str(err), fg=WARM)
            return
        self.use_preset(Path(path).name, data)

    def use_preset(self, name, data):
        # Open and Browse share the same full-resolution material path.
        e = self.e
        try:
            scene = Scene()
            scene.configure(**data['setup']['scene'])
            scene.smooth = data['smooth']
            if data['detail'] == e.render_quality:
                self.apply_composition(data, scene, e.material)
            else:
                # Resolution is part of a reproducible shot. Use the editor's
                # worker and keep both its active material and quality intact.
                self.load_future = e.pool.submit(auxiliary_material, e.assets, copy.deepcopy(e.render_document), data['detail'])
                # Keep Close available while the saved texture size is baked.
                self.drag = None
                self.previous_states = [str(widget['state']) for widget in self.inputs]
                for widget in self.inputs:
                    widget.configure(state='disabled')
                self.canvas.configure(cursor='watch')
                self.note.configure(text='Preparing texture detail…', fg=MINT)
                self.load_timer = self.window.after(16, self.poll_load, data, scene)
        except (ValueError, TypeError, OverflowError, RecursionError, RuntimeError, OSError) as err:
            self.note.configure(text='Could not open. '+str(err), fg=WARM)

    def poll_load(self, data, scene):
        if not self.load_future.done():
            self.load_timer = self.window.after(16, self.poll_load, data, scene)
            return
        future, self.load_timer, self.load_future = self.load_future, None, None
        for widget, state in zip(self.inputs, self.previous_states):
            widget.configure(state=state)
        self.canvas.configure(cursor='fleur')
        try:
            self.apply_composition(data, scene, future.result())
        except (ValueError, RuntimeError, OSError, KeyError) as err:
            self.note.configure(text='Could not open. '+str(err), fg=WARM)

    def apply_composition(self, data, scene, material):
        e = self.e
        if e.generation != self.generation or self.light != e.renderer.lighting_label:
            raise ValueError('The design changed. Reopen Cinematic still.')
        pose = data['pose'] if e.render_idle is not None else None
        points = pose_points(e.render_shape, e.render_idle, pose)
        candidate = Frame(scene, points, material, e.render_mesh, data['setup'])
        size = FORMATS[data['frame']]
        # Test the new scene and material at output resolution first. A missing
        # backdrop or failed draw must leave the previous photograph usable.
        raw = candidate.shoot(e.renderer, size, data['zoom'], data['shift'])
        self.frame, self.detail, self.pose = candidate, data['detail'], pose
        self.drag = None
        self.shift = np.array(data['shift'], dtype=float)
        self.format.set(data['frame'])
        self.zoom.set(data['zoom'])
        self.look.set(data['look'])
        self.vignette.set(data['vignette'])
        self.grid.set(data['grid'])
        self.raw, self.key = raw, (size, self.zoom.get(), *self.shift)
        self.render()
        self.note.configure(text='Composition applied to this photo. Your design is unchanged.', fg=MINT)

    def save(self):
        if self.load_future is not None:
            return
        if self.timer is not None:
            self.render()
        if self.picture is None:
            return
        e = self.e
        name = export_filename(e.doc['name'])[:-5] + '-' + self.format.get().split()[0].lower() + '.png'
        path = filedialog.asksaveasfilename(parent=self.window, title='Save cinematic still',
            initialdir=output_dir(e), initialfile=name, defaultextension='.png', filetypes=[('PNG image', '*.png')])
        if not path:
            return
        try:
            target = Path(path).resolve()
            if target.suffix.lower() != '.png':
                raise ValueError('Choose a PNG filename.')
            for p in (e.path, e.recovery.path, e.library_path, e.preferences_path):
                if p and (Path(p).resolve() == target or (target.exists() and Path(p).exists() and target.samefile(p))):
                    raise ValueError('Choose a separate file for the still.')
            buffer = io.BytesIO()
            self.picture.save(buffer, format='PNG', compress_level=4)
            write_result(target, buffer.getvalue())
            self.note.configure(text='Saved ' + target.name, fg=MINT)
        except (OSError, RuntimeError, ValueError) as err:
            self.note.configure(text='Could not save. ' + str(err), fg=WARM)

    def dispose(self, ev):
        if ev.widget is not self.window:
            return
        self.closed = True
        for timer in (self.timer, self.resize_timer, self.draft_timer, self.load_timer):
            if timer is not None:
                self.window.after_cancel(timer)
        if self.load_future is not None:
            self.load_future.cancel()
        self.load_future = self.load_timer = None
        self.frame = self.photo = self.raw = self.picture = None
        if self.was_playing and not self.e.closed:
            self.e.idle_last = time.monotonic()
            self.e.idle_playing.set(True)

    def close(self):
        if not self.closed:
            self.window.destroy()
