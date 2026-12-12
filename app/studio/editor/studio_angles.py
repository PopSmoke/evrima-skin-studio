"""Compare the held silhouette from eight fitted cameras without moving the editor."""
import time
import tkinter as tk
import numpy as np
from PIL import Image, ImageTk

from studio_camera import preview_camera
from studio_inspector import edge_contrast, _fit, _highlight
from studio_scene import depth_mask
from studio_workspace import BG, PANEL, MINT, MUTED, TEXT, WARM, EDGE, SELECT
from studio_workspace import block, button, check, combo, label


# Opposite sides are deliberately included. Texture placement and the
# background can make their brightness contrast substantially different.
ANGLES = ((0, 'Front'), (-45, 'Front ¾'), (-90, 'Side'), (-135, 'Rear ¾'),
          (180, 'Rear'), (135, 'Rear ¾'), (90, 'Side'), (45, 'Front ¾'))
FIT_ZOOM = .91


def angle_label(i):
    yaw, title = ANGLES[i]
    return f'{title}   {yaw}°'


def open_angles(editor):
    if editor.closed or editor.root.grab_current() is not None:
        return None
    if editor.compare.get() or editor.workspace.inspect.mode or editor.workspace.picker:
        editor.status.set('Return to the design before comparing angles.')
        return None
    if (editor.image is None or editor.render_generation != editor.generation or editor.hex_pending
            or editor.pending or editor.future or editor.poll_id
            or editor.scene_revision != editor.scene.revision
            or editor.rendered_lighting != editor.renderer.lighting_label):
        editor.status.set('Wait for the current design before comparing angles.')
        return None
    return AngleReport(editor)


class AngleReport:
    def __init__(self, editor):
        self.editor = editor
        self.playing = editor.idle_playing.get()
        self.generation = editor.generation
        self.lighting = editor.rendered_lighting
        self.revision = editor.scene_revision
        self.pitch = editor.pitch
        self.points = editor.last_points.copy()
        self.bounds = editor.idle_camera if editor.idle_camera is not None else (
            editor.render_shape['camera_standard'], editor.render_shape['camera_prime'])
        self.results, self.cards = [], []
        self.best = self.selected = self.timer = None
        self.manual = False
        # Preserve the viewport's aspect ratio and scene crop. Bound the
        # analysis work independently of monitor resolution on large screens.
        width, height = editor.image.size
        factor = min(1., 1200 / width, 720 / height)
        self.size = round(width * factor), round(height * factor)

        w = self.window = tk.Toplevel(editor.root, bg=BG)
        w.transient(editor.root)
        w.title('Skin Studio  /  Compare angles')
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Escape>', self.close)
        w.resizable(False, False)
        cw = min(276, max(202, (min(editor.root.winfo_width(), w.winfo_screenwidth()) - 105) // 4))
        ch = min(166, max(104, (min(editor.root.winfo_height(), w.winfo_screenheight()) - 396) // 2))
        self.thumb = cw - 4, ch
        header = block(w, PANEL)
        header.pack(fill='x')
        label(header, 'Compare angles', TEXT, 15, True).pack(side='left', padx=16, pady=11)
        context = f"{editor.doc['species']}    /    {editor.scene.settings['name']}"
        label(header, context, MUTED).pack(side='left')
        label(header, 'Pose held', MINT).pack(side='right', padx=16)
        page = block(w)
        page.pack(padx=16, pady=12)
        row = block(page)
        row.pack(fill='x', pady=(0, 10))
        self.summary = label(row, 'Preparing views…', MINT, 11, True)
        self.summary.pack(side='left')
        self.visible = tk.BooleanVar(w, value=True)
        self.threshold = tk.StringVar(w, value='1.5:1')
        combo(row, self.threshold, ('1.25:1', '1.5:1', '2:1', '3:1'), self.paint, 7).pack(side='right')
        label(row, 'Below', MUTED).pack(side='right', padx=(12, 6))
        check(row, 'Highlight low contrast', self.visible, self.paint).pack(side='right')

        grid = block(page)
        grid.pack()
        for i in range(len(ANGLES)):
            card = block(grid, PANEL, highlightthickness=2, highlightbackground=EDGE,
                         highlightcolor=TEXT, takefocus=True, width=cw, height=ch + 60)
            card.grid(row=i // 4, column=i % 4, padx=(8 if i % 4 else 0, 0), pady=(8 if i >= 4 else 0, 0))
            card.pack_propagate(False)
            title = label(card, angle_label(i), TEXT, 10, True)
            title.pack(fill='x', padx=7, ipady=4)
            picture = tk.Label(card, bg=BG, fg=MUTED, text='Waiting…', bd=0, highlightthickness=0)
            picture.pack(fill='both', expand=True)
            metric = label(card, '', MUTED, 9)
            metric.pack(side='bottom', fill='x', padx=7, ipady=4)
            for control in (card, title, picture, metric):
                control.configure(cursor='hand2')
                control.bind('<Button-1>', lambda ev, index=i: self.choose(index))
                control.bind('<Double-Button-1>', lambda ev, index=i: self.apply(index))
            for key in ('<Return>', '<space>'):
                card.bind(key, lambda ev, index=i: self.choose(index))
            self.cards.append((card, title, picture, metric))

        note = ('Orange marks parts of the outline close in brightness to the backdrop. Lower percentages mean '
                'a clearer outline. All views share one pose, pitch and lighting setup. Ground shadows are excluded. '
                'In-game visibility may differ.')
        label(page, note, MUTED, 9, wraplength=4 * cw + 16).pack(fill='x', pady=10)
        foot = block(page)
        foot.pack(fill='x')
        self.detail = label(foot, 'Choose any finished view.', TEXT)
        self.detail.pack(side='left')
        self.use = button(foot, 'Apply fitted view', self.apply, bg=MINT, fg=BG, state='disabled')
        self.use.pack(side='right')
        cancel = button(foot, 'Cancel', self.close)
        cancel.pack(side='right', padx=7)
        self.pick_best = button(foot, 'Select clearest', lambda: self.choose(self.best), fg=MINT, state='disabled')
        self.pick_best.pack(side='right')
        editor.idle_playing.set(False)
        w.update_idletasks()
        root = editor.root
        x = root.winfo_rootx() + (root.winfo_width() - w.winfo_reqwidth()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - w.winfo_reqheight()) // 2
        w.geometry(f'+{max(0, x)}+{max(0, y)}')
        w.grab_set()
        cancel.focus_set()
        self.timer = w.after(15, self.step)

    def current(self):
        e = self.editor
        return (not e.closed and self.generation == e.generation == e.render_generation
                and self.lighting == e.renderer.lighting_label and self.revision == e.scene.revision)

    def sample(self, yaw):
        e = self.editor
        camera = preview_camera(*self.bounds, yaw, self.pitch, *self.size, FIT_ZOOM)
        # The GL surface is shared. Read depth before any backdrop pass and
        # keep the editor's own picking mask, frame and scene cache intact.
        raw = e.renderer.draw(e.render_mesh, [], camera, *self.size, models=[(e.material, self.points)])
        mask = depth_mask(e.renderer, self.size)
        backdrop = e.scene.background(self.size, cache=False, camera=camera,
                                      points=self.points, renderer=e.renderer)
        samples = edge_contrast(raw, backdrop, mask)
        return _fit(Image.composite(raw, backdrop, mask), samples, self.thumb)

    def step(self):
        self.timer = None
        if not self.current():
            self.summary.configure(text='The design changed. Reopen Compare angles.', fg=WARM)
            return
        i = len(self.results)
        try:
            self.results.append(self.sample(ANGLES[i][0]))
        except (OSError, ValueError, RuntimeError, MemoryError) as error:
            self.results.append(None)
            self.cards[i][2].configure(text='View unavailable')
            self.editor.status.set('Angle preview unavailable. ' + str(error))
        if self.results[i] is not None:
            self.paint_card(i)
        if len(self.results) < len(ANGLES):
            self.summary.configure(text=f'Checking angles   {i + 1} / {len(ANGLES)}')
            # Yield after each GL pass so Escape and dialog buttons stay live.
            self.timer = self.window.after(12, self.step)
        else:
            self.paint()

    def paint_card(self, i):
        preview, y, x, ratio = self.results[i]
        low = ratio < float(self.threshold.get().split(':')[0])
        picture = self.cards[i][2]
        picture.photo = ImageTk.PhotoImage(_highlight(preview, y, x, low, self.visible.get(), True),
                                         master=self.window)
        picture.configure(image=picture.photo)
        self.cards[i][3].configure(text=f'{low.mean():.1%} low    /    Median {np.median(ratio):.2f}:1')
        return low.mean(), -np.median(ratio), i

    def paint(self):
        # Re-score cached ratios without submitting another OpenGL frame.
        scores = [self.paint_card(i) for i, sample in enumerate(self.results) if sample is not None]
        if len(self.results) != len(ANGLES):
            return
        if not scores:
            self.summary.configure(text='No visible outline. Check the current view.', fg=WARM)
            return
        _, _, self.best = min(scores)
        self.summary.configure(text='Clearest    ' + angle_label(self.best))
        self.pick_best.configure(state='normal')
        if not self.manual:
            self.selected = self.best
        self.mark_selection()

    def choose(self, i):
        if i is None or i >= len(self.results) or self.results[i] is None:
            return
        self.manual, self.selected = True, i
        self.mark_selection()

    def mark_selection(self):
        for i, (card, title, _, metric) in enumerate(self.cards):
            color = SELECT if i == self.selected else PANEL
            card.configure(bg=color, highlightbackground=MINT if i == self.selected else EDGE)
            metric.configure(bg=color)
            title.configure(bg=color, fg=MINT if i == self.selected else TEXT,
                            text=angle_label(i) + ('    •    Best' if i == self.best else ''))
        self.detail.configure(text='Selected    ' + angle_label(self.selected))
        self.use.configure(state='normal')

    def apply(self, index=None):
        i = self.selected if index is None else index
        if i is None or i >= len(self.results) or self.results[i] is None:
            return
        if not self.current():
            self.summary.configure(text='The design changed. Reopen Compare angles.', fg=WARM)
            return
        e = self.editor
        e.yaw, e.pitch, e.zoom = ANGLES[i][0], self.pitch, FIT_ZOOM
        self.close()
        e.schedule_draw()

    def close(self, event=None):
        if self.window is None:
            return
        w = self.window
        if self.timer is not None:
            w.after_cancel(self.timer)
        self.window = self.timer = self.points = self.bounds = None
        w.grab_release()
        w.destroy()
        self.cards.clear()
        self.results.clear()
        if self.playing and not self.editor.closed:
            self.editor.idle_last = time.monotonic()
            self.editor.idle_playing.set(True)
