"""A held-pose orbit. All model draws stay on the editor's OpenGL thread."""
import copy
import io
import math
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import filedialog

import numpy as np
from PIL import Image, ImageDraw, ImageTk

from skin_document import export_filename
from skin_workflow_ui import output_dir
from studio_camera import Camera
from studio_scene import STAGES
from studio_export import face
from studio_workspace import BG, MINT, MUTED, PANEL, TEXT, WARM, block, button, combo, label, scale

SIZE = (960, 540)
COUNTS = (24, 48, 72, 96)
SECONDS = (4, 6, 8)
VIEWS = 8


def orbit_fit(points, pitch):
    """Enclose all yaws at once. Re-fitting each frame makes end views grow."""
    center = (points.max(0) + points.min(0)) * .5
    radius = np.hypot(points[:, 0] - center[0], points[:, 1] - center[1])
    # At fixed pitch a vertex can move vertically by at most radius*sin(pitch).
    # Center the union of all the vertical intervals, including long tails.
    slope = abs(math.sin(math.radians(pitch)))
    lift = math.cos(math.radians(pitch))
    z = points[:, 2] * lift
    low, high = (z - radius * slope).min(), (z + radius * slope).max()
    center[2] = (low + high) * .5 / lift
    span = max(1., float(high - low), float(2 * radius.max() * 9 / 16)) * 1.10
    return center.tolist(), span


class Encoder:
    """Consume one finished RGB image per job, without retaining the raw sequence."""
    def __init__(self, sheet, count, seconds, species):
        self.sheet = sheet
        self.count = VIEWS if sheet else count
        self.duration = 1000 * seconds
        self.species = species
        self.output = None

    def add(self, index, image, yaw):
        # No reference to an editor, Tk widget or GL context may cross into
        # the encoding worker. Only one frame is submitted at a time.
        if self.sheet:
            return self.tile(index, image, yaw)
        if not index:
            # The bundled Pillow 12.3 encoder exposes the incremental WebP
            # interface. Image.save(save_all=True) retains the entire input list.
            from PIL import _webp
            self.output = _webp.WebPAnimEncoder(SIZE, 0, 0, False, 3, 5, False, False)
        stamp = round(self.duration * index / self.count)
        self.output.add(image.getim(), stamp, False, 90, 100, 3)
        if index + 1 == self.count:
            self.output.add(None, self.duration, False, 90, 100, 0)
            data = self.output.assemble('', b'', b'')
            if not data:
                raise OSError('The animation encoder returned no frames.')
            return data

    def tile(self, index, image, yaw):
        if not index:
            self.output = Image.new('RGB', (2640, 960), BG)
            draw = ImageDraw.Draw(self.output)
            draw.text((28, 35), 'SKIN STUDIO     /     TURNTABLE', fill=MINT, font=face(23, True), anchor='lm')
            draw.text((2612, 35), self.species, fill=TEXT, font=face(31, True), anchor='rm')
        x, y = 16 + (index % 4) * 656, 74 + (index // 4) * 440
        self.output.paste(image.resize((640, 360), Image.Resampling.LANCZOS), (x, y))
        draw = ImageDraw.Draw(self.output)
        draw.text((x + 12, y + 388), f'{index + 1:02}    /    Yaw {yaw % 360:.1f}°',
                  fill=TEXT, font=face(23), anchor='lm')
        if index + 1 == self.count:
            buffer = io.BytesIO()
            self.output.save(buffer, format='PNG', compress_level=3)
            return buffer.getvalue()


def write_result(target, data):
    # Delay all disk work until success. Cancel and encoder failures leave a
    # previous export at the same path untouched.
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix='.tmp') as handle:
            temp = Path(handle.name)
            handle.write(data)
        os.replace(temp, target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def open_turntable(editor):
    if editor.closed or editor.root.grab_current() is not None or editor.workspace.picker:
        return
    if not editor.workspace.scenes.portrait_ready():
        return
    if editor.workspace.inspect.mode:
        editor.workspace.inspect.clear()
    return Turntable(editor)


class Turntable:
    def __init__(self, editor):
        self.e = e = editor
        self.points = e.last_points.copy()
        self.mesh, self.material = e.render_mesh, e.material
        self.pitch = e.last_camera.pitch
        self.yaw = e.last_camera.yaw
        self.center, self.span = orbit_fit(self.points, self.pitch)
        self.generation, self.light = e.generation, e.rendered_lighting
        # Cache the fixed-size background privately, sharing only immutable
        # source pixels. A loop export never replaces the viewport depth mask.
        self.scene = copy.copy(e.scene)
        self.scene.settings = e.scene.settings.copy()
        self.scene.key = self.scene.cached = self.scene.model_mask = None
        self.timer = self.job = self.future = self.photo = None
        self.playing = self.closed = False
        self.frame = 0
        self.nframes = 72
        self.was_playing = e.idle_playing.get()
        self.window = w = tk.Toplevel(e.root, bg=PANEL)
        w.title('Skin Studio  /  Turntable')
        w.transient(e.root)
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Escape>', self.escape)
        w.bind('<Destroy>', self.release)
        self.count = tk.StringVar(w, '72')
        self.seconds = tk.StringVar(w, '6')
        self.position = tk.IntVar(w, 0)
        header = block(w)
        header.pack(fill='x', padx=16, pady=(10, 8))
        label(header, 'Turntable', TEXT, 15, True).pack(side='left')
        label(header, e.doc['species'], MUTED, 11).pack(side='left', padx=12)
        label(header, '360°   /   Pose held', MINT).pack(side='right')
        unit = min(60, max(1, (w.winfo_screenwidth() - 64) // 16),
                   max(1, (w.winfo_screenheight() - 298) // 9))
        self.size = (16 * unit, 9 * unit)
        self.view = tk.Canvas(w, width=self.size[0], height=self.size[1], bg=BG, bd=0, highlightthickness=0)
        self.view.pack()
        self.item = self.view.create_image(0, 0, anchor='nw')
        bar = block(w)
        bar.pack(fill='x', padx=16, pady=(10, 5))
        self.play = button(bar, 'Play', self.toggle, fg=MINT, width=7, py=4)
        self.play.pack(side='left')
        self.angle = label(bar, '', TEXT, 10, width=9)
        self.angle.pack(side='right')
        self.slider = scale(bar, from_=0, to=71, variable=self.position, command=self.seek)
        self.slider.pack(side='left', expand=True, fill='x', padx=12)
        options = block(w)
        options.pack(fill='x', padx=16, pady=(5, 7))
        label(options, 'Frames', MUTED).pack(side='left')
        self.frames = combo(options, self.count, COUNTS, self.reset, 4)
        self.frames.pack(side='left', padx=(6, 14))
        label(options, 'Seconds', MUTED).pack(side='left')
        self.speed = combo(options, self.seconds, SECONDS, self.reset, 3)
        self.speed.pack(side='left', padx=6)
        self.loop_button = button(options, 'Save loop…', lambda: self.export(False), bg=MINT, fg=BG, px=8)
        self.loop_button.pack(side='right')
        self.sheet_button = button(options, '8 views…', lambda: self.export(True), px=8)
        self.sheet_button.pack(side='right', padx=6)
        self.controls = (self.play, self.slider, self.frames, self.speed, self.loop_button, self.sheet_button)
        foot = block(w, BG)
        foot.pack(fill='x')
        self.exit = button(foot, 'Close', self.close, px=10, py=5)
        self.exit.pack(side='right', padx=12, pady=8)
        self.status = label(foot, '', MUTED, 9, wraplength=max(200, self.size[0] - 135), height=2)
        self.status.pack(side='left', padx=16, pady=6)
        self.idle_status()
        x = max(0, min(w.winfo_screenwidth() - self.size[0] - 16,
                       e.root.winfo_rootx() + (e.root.winfo_width() - self.size[0]) // 2))
        y = max(0, min(w.winfo_screenheight() - self.size[1] - 264,
                       e.root.winfo_rooty() + (e.root.winfo_height() - self.size[1] - 190) // 2))
        w.geometry(f'+{x}+{y}')
        e.idle_playing.set(False)
        w.grab_set()
        w.focus_set()
        self.show()

    def idle_status(self):
        self.status.configure(fg=MUTED, text='960 × 540 WebP loop or 8-view PNG sheet. Both start at the displayed angle.')

    def cancel_timer(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None

    def stop(self):
        self.cancel_timer()
        self.playing = False
        self.play.configure(text='Play')

    def render(self, yaw, exporting=False):
        e = self.e
        if (e.closed or e.generation != self.generation or e.renderer.lighting_label != self.light
                or e.scene.revision != self.scene.revision):
            raise ValueError('The view changed. Reopen Turntable.')
        camera = Camera(self.center, yaw, self.pitch, self.span)
        # Keep scrubbing fast. Oversample exports to reduce edge shimmer as
        # fine spines and thin markings pass through individual pixels.
        size = (1920, 1080) if exporting else SIZE
        result = self.scene.render(e.renderer, self.mesh, self.material, self.points, camera, size,
                                   cache=self.scene.settings['name'] not in STAGES)
        if e.renderer._surface_error:
            raise ValueError(str(e.renderer._surface_error))
        return result.resize(SIZE, Image.Resampling.BOX) if exporting else result

    def display(self, image, yaw):
        if image.size != self.size:
            image = image.resize(self.size, Image.Resampling.BILINEAR)
        self.photo = ImageTk.PhotoImage(image, master=self.window)
        self.view.itemconfigure(self.item, image=self.photo)
        self.angle.configure(text=f'{yaw % 360:6.1f}°')

    def current_yaw(self):
        return self.yaw + 360 * self.frame / int(self.count.get())

    def show(self):
        self.timer = None
        try:
            yaw = self.current_yaw()
            self.display(self.render(yaw), yaw)
        except Exception as error:
            self.stop()
            self.status.configure(fg=WARM, text='Preview unavailable. ' + str(error))

    def toggle(self):
        if self.job:
            return
        if self.playing:
            self.stop()
            return
        self.cancel_timer()
        self.playing = True
        self.play.configure(text='Pause')
        self.tick()

    def tick(self):
        self.timer = None
        start = time.monotonic()
        n = int(self.count.get())
        self.frame = (self.frame + 1) % n
        self.position.set(self.frame)
        self.show()
        if self.playing:
            delay = 1000 * (int(self.seconds.get()) / n - (time.monotonic() - start))
            self.timer = self.window.after(max(8, round(delay)), self.tick)

    def seek(self, value):
        if self.job:
            return
        index = int(float(value))
        if index == self.frame:
            return
        self.stop()
        self.frame = index
        self.timer = self.window.after(18, self.show)

    def reset(self):
        if self.job:
            return
        self.stop()
        count = int(self.count.get())
        self.frame = round(self.frame * count / self.nframes) % count
        self.nframes = count
        self.slider.configure(to=count - 1)
        self.position.set(self.frame)
        self.idle_status()
        self.show()

    def export(self, sheet=False):
        if self.job:
            return
        self.stop()
        self.show()
        suffix, title = ('.png', '8 views') if sheet else ('.webp', 'turntable')
        e = self.e
        filename = export_filename(e.doc['name'])[:-5] + '-' + title.replace(' ', '-') + suffix
        path = filedialog.asksaveasfilename(parent=self.window, title='Save ' + title,
            initialdir=output_dir(e), initialfile=filename, defaultextension=suffix,
            filetypes=[('PNG contact sheet' if sheet else 'Animated WebP', '*' + suffix)])
        if not path:
            return
        try:
            self.target = target = Path(path).resolve()
            if target.suffix.lower() != suffix:
                raise ValueError('Choose a filename ending in ' + suffix + '.')
            if any(p and Path(p).resolve() == target for p in (e.path, e.recovery.path, e.library_path)):
                raise ValueError('Choose a separate export file.')
        except (OSError, ValueError, RuntimeError) as error:
            self.status.configure(fg=WARM, text=str(error))
            return
        self.job = Encoder(sheet, int(self.count.get()), int(self.seconds.get()), e.doc['species'])
        self.start_yaw, self.index = self.current_yaw(), 0
        for control in self.controls:
            control.configure(state='disabled')
        self.exit.configure(text='Cancel', command=self.cancel)
        self.step()

    def step(self):
        self.timer = None
        try:
            # Poll a single outstanding worker job. Never queue an entire
            # movie, block Tk on compression, or draw GL on the worker.
            if self.future is not None:
                if not self.future.done():
                    self.timer = self.window.after(14, self.step)
                    return
                data = self.future.result()
                self.future = None
                if data is not None:
                    write_result(self.target, data)
                    self.finish('Saved ' + self.target.name)
                    return
            count = self.job.count
            yaw = self.start_yaw + 360 * self.index / count
            image = self.render(yaw, exporting=True)
            self.display(image, yaw)
            self.future = self.e.pool.submit(self.job.add, self.index, image, yaw)
            self.index += 1
            self.status.configure(fg=MINT, text=f'Exporting   {self.index} / {count}    ·    Esc cancels')
            self.timer = self.window.after(14, self.step)
        except Exception as error:
            self.finish('Export failed. ' + str(error), WARM)

    def finish(self, text, color=MINT):
        self.cancel_timer()
        if self.future is not None:
            self.future.cancel()
        self.job = self.future = None
        for control in self.controls:
            control.configure(state='readonly' if control in (self.frames, self.speed) else 'normal')
        self.exit.configure(text='Close', command=self.close)
        self.status.configure(fg=color, text=text)
        self.show()

    def cancel(self):
        if self.job:
            self.finish('Export cancelled. No file was changed.', MUTED)

    def escape(self, event):
        if self.job:
            self.cancel()
        else:
            self.close()
        return 'break'

    def close(self):
        if not self.closed:
            self.window.destroy()

    def release(self, event):
        if event.widget is not self.window:
            return
        self.closed = True
        self.cancel_timer()
        if self.future is not None:
            self.future.cancel()
        self.future = self.job = self.photo = self.scene = None
        self.mesh = self.material = self.points = None
        if self.was_playing and not self.e.closed:
            self.e.idle_last = time.monotonic()
            self.e.idle_playing.set(True)
