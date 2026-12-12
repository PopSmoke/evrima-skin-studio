"""Inspect visible silhouette contrast on a single rendered Studio frame."""
import tkinter as tk
import numpy as np
from PIL import Image, ImageFilter, ImageTk

from studio_scene import PLATES, Scene
from studio_workspace import BG, MINT, MUTED, PANEL, TEXT, WARM, block, button, check, combo, label


# Linearize the final display bytes. Averaging sRGB values directly would
# understate the contribution from bright patches of sky behind foliage.
_srgb = np.arange(256, dtype=np.float64) / 255
_LINEAR = np.where(_srgb <= .04045, _srgb / 12.92, ((_srgb + .055) / 1.055) ** 2.4)
BACKDROPS = (*PLATES, 'Neutral gray')


def _luminance(rgb):
    values = _LINEAR[rgb]
    return values[:, 0] * .2126 + values[:, 1] * .7152 + values[:, 2] * .0722


def edge_contrast(model, backdrop, mask):
    """Return one ratio per visible model pixel bordering the background.

    Only four direct neighbors count. A crop against the viewport boundary
    is not a silhouette, and a corner touching two sides counts just once.
    """
    inside = np.asarray(mask, dtype=bool)
    edge = np.zeros_like(inside)
    edge[1:] |= ~inside[:-1]
    edge[:-1] |= ~inside[1:]
    edge[:, 1:] |= ~inside[:, :-1]
    edge[:, :-1] |= ~inside[:, 1:]
    edge &= inside
    y, x = np.nonzero(edge)
    if not x.size:
        raise ValueError('No visible outline. Use Fit view and try again.')

    skin = _luminance(np.asarray(model)[y, x])
    scene = np.asarray(backdrop)
    h, w = inside.shape
    total = np.zeros_like(skin)
    count = np.zeros_like(skin)
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        # Clamping a missing neighbor points to the model itself, so it
        # cannot introduce background from the opposite side of the image.
        yy, xx = (y + dy).clip(0, h - 1), (x + dx).clip(0, w - 1)
        exposed = ~inside[yy, xx]
        total[exposed] += _luminance(scene[yy[exposed], xx[exposed]])
        count[exposed] += 1
    reference = total / count
    ratio = (np.maximum(skin, reference) + .05) / (np.minimum(skin, reference) + .05)
    return y, x, ratio


def _snapshot(e):
    if e.compare.get() or e.workspace.inspect.mode or e.workspace.picker:
        raise ValueError('Return to your design before inspecting its outline.')
    if (e.image is None or e.render_generation != e.generation or e.hex_pending
            or e.pending or e.future or e.poll_id or e.scene_revision != e.scene.revision
            or e.rendered_lighting != e.renderer.lighting_label):
        raise ValueError('Wait for your design to finish rendering, then try again.')

    # Reuse the depth mask captured alongside the viewport. Model pixels
    # are pasted unchanged so the report needs no second OpenGL render.
    size = e.image.size
    raw = e.scene.unsmoothed if e.scene.unsmoothed is not None else e.image
    mask = e.scene.model_mask
    if mask is None or mask.size != size:
        raise ValueError('Wait for the current view and try again.')
    # Do not sample the composited ground shadow around the feet. Use the
    # same shadow-free scene for both measurement and the displayed picture.
    backdrop = e.scene.background(size, cache=False,camera=e.last_camera,points=e.last_points,renderer=e.renderer)
    samples = edge_contrast(raw, backdrop, mask)
    return Image.composite(raw, backdrop, mask), samples


def open_inspector(editor):
    """Open a read-only, fixed-pose report. No skin edits or history entries."""
    if editor.closed or editor.root.grab_current() is not None:
        return None
    try:
        frame, samples = _snapshot(editor)
    except (OSError, RuntimeError, ValueError) as error:
        editor.status.set('Skin Inspector. ' + str(error))
        return None
    return ContrastReport(editor, frame, samples)


def _fit(frame, samples, size):
    """Measure at viewport resolution and map only the overlay to the smaller image."""
    y, x, ratio = samples
    scale = min(size[0] / frame.width, size[1] / frame.height)
    fw, fh = max(1, round(frame.width * scale)), max(1, round(frame.height * scale))
    left, top = (size[0] - fw) // 2, (size[1] - fh) // 2
    preview = Image.new('RGB', size, BG)
    preview.paste(frame.resize((fw, fh), Image.Resampling.LANCZOS), (left, top))
    px = left + np.floor((x + .5) * fw / frame.width).astype(int)
    py = top + np.floor((y + .5) * fh / frame.height).astype(int)
    return preview, py, px, ratio


def _scene_sample(name, frame, mask, size):
    # Independent CPU-only job. Never edit the live scene or touch Tk or OpenGL
    # from the worker. Only small thumbnails and edge values leave this job.
    scene = Scene()
    scene.configure(name=name, shadow=False)
    backdrop = scene.background(frame.size, cache=False)
    samples = edge_contrast(frame, backdrop, mask)
    backdrop.paste(frame, (0, 0), mask)
    return _fit(backdrop, samples, size)


def _highlight(preview, y, x, low, visible, small=False):
    if not visible or not low.any():
        return preview
    dots = np.zeros((preview.height, preview.width), dtype=np.uint8)
    dots[y[low], x[low]] = 255
    marks = Image.fromarray(dots)
    image = preview.copy()
    image.paste(BG, (0, 0, *image.size), marks.filter(ImageFilter.MaxFilter(3 if small else 5)))
    image.paste(WARM, (0, 0, *image.size), marks if small else marks.filter(ImageFilter.MaxFilter(3)))
    return image


class ContrastReport:
    def __init__(self, editor, frame, samples):
        self.editor = editor
        self.playing = editor.idle_playing.get()
        self.frame, self.mask = frame, editor.scene.model_mask
        self.comparing = False
        self.results, self.cards = {}, {}
        self.task = self.timer = None
        w = self.window = tk.Toplevel(editor.root, bg=BG)
        w.title('Skin Studio  /  Skin Inspector')
        w.transient(editor.root)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Escape>', self.close)

        header = block(w, PANEL)
        header.pack(fill='x')
        label(header, 'Skin Inspector', TEXT, 16, True).pack(side='left', padx=16, pady=10)
        self.species = editor.doc['species']
        self.context = self.species + '   /   ' + editor.scene.settings['name']
        self.heading = label(header, self.context, MUTED)
        self.heading.pack(side='left')
        close = button(header, 'Close', self.close)
        close.pack(side='right', padx=14)
        self.compare = button(header, 'Compare scenes', self.toggle, fg=MINT)
        self.compare.pack(side='right')
        page = block(w)
        page.pack(fill='both', expand=True, padx=16, pady=12)
        stats = block(page)
        stats.pack(fill='x', pady=(0, 10))
        self.summary = label(stats, '', WARM, 12, True)
        self.summary.pack(side='left')
        self.detail = label(stats, '', MUTED)
        self.detail.pack(side='right')
        width = min(930, max(690, min(editor.root.winfo_width(), w.winfo_screenwidth()) - 90))
        height = min(460, max(240, min(editor.root.winfo_height(), w.winfo_screenheight()) - 288))
        self.preview, self.y, self.x, self.ratio = _fit(frame, samples, (width, height))
        self.single_detail = f'Median {np.median(self.ratio):.2f}:1     /     {len(self.ratio):,} edge pixels'
        area = block(page, BG, width=width, height=height)
        area.pack()
        self.view = tk.Label(area, bg=BG, bd=0, highlightthickness=0)
        self.view.place(x=0, y=0)
        self.grid = block(area, BG)
        cw, ch = (width - 10) // 2, (height - 10) // 2
        self.thumb_size = cw, ch - 30
        for i, name in enumerate(BACKDROPS):
            tile = block(self.grid, PANEL)
            tile.place(x=(i % 2) * (cw + 10), y=(i // 2) * (ch + 10), width=cw, height=ch)
            top = block(tile)
            top.pack(fill='x', padx=8)
            label(top, name, TEXT, 10, True).pack(side='left', pady=4)
            metric = label(top, '', WARM, 9)
            metric.pack(side='right')
            picture = tk.Label(tile, bg=BG, bd=0, fg=MUTED, text='Preparing preview…')
            picture.pack(fill='both', expand=True)
            self.cards[name] = picture, metric
        bar = block(page)
        bar.pack(fill='x', pady=(10, 8))
        self.visible = tk.BooleanVar(w, value=True)
        self.threshold = tk.StringVar(w, value='1.5:1')
        check(bar, 'Highlight low contrast in orange', self.visible, self.paint).pack(side='left')
        combo(bar, self.threshold, ('1.25:1', '1.5:1', '2:1', '3:1'), self.paint, 7).pack(side='right')
        label(bar, 'Highlight below', MUTED).pack(side='right', padx=9)
        self.single_note = ('Each edge pixel is compared with the brightness of the scenery beside it. '
                'A ratio of 1:1 means equal brightness. This snapshot excludes the ground shadow. '
                'Hue, movement and in-game lighting can change visibility.')
        self.note = label(page, '', MUTED, 10, wraplength=width, height=2)
        self.note.pack(fill='x')
        self.paint()
        editor.idle_playing.set(False)
        w.grab_set()
        close.focus_set()

    def toggle(self):
        self.comparing = not self.comparing
        self.compare.configure(text='Current scene' if self.comparing else 'Compare scenes')
        self.heading.configure(text=self.species if self.comparing else self.context)
        if self.comparing:
            self.grid.place(x=0, y=0, relwidth=1, relheight=1)
            self.grid.lift()
            self.next_scene()
        else:
            self.grid.place_forget()
        self.paint()

    def next_scene(self):
        if self.task is not None or not self.comparing or len(self.results) == len(BACKDROPS):
            return
        name = BACKDROPS[len(self.results)]
        self.task = self.editor.pool.submit(_scene_sample, name, self.frame, self.mask, self.thumb_size)
        self.timer = self.window.after(35, self.poll)

    def poll(self):
        if not self.task.done():
            self.timer = self.window.after(35, self.poll)
            return
        name = BACKDROPS[len(self.results)]
        try:
            self.results[name] = self.task.result()
        except (OSError, ValueError, RuntimeError, MemoryError):
            self.results[name] = None
            self.cards[name][0].configure(text='Backdrop unavailable. Check the installation.')
        self.timer = self.task = None
        if self.comparing:
            self.paint()
            self.next_scene()

    def paint_grid(self):
        self.note.configure(text='Lower percentages mean more of the outline stands out. The pose and lighting stay fixed. '
                                  'Each backdrop uses 100% brightness, default framing and blur, and no ground shadow.')
        self.summary.configure(text='Outline below ' + self.threshold.get())
        self.detail.configure(text=f'{len(self.ratio):,} edge pixels per scene')
        threshold = float(self.threshold.get().split(':')[0])
        for name, result in self.results.items():
            if result is None:
                continue
            preview, y, x, ratio = result
            low = ratio < threshold
            picture, metric = self.cards[name]
            metric.configure(text=f'{low.mean():.1%} low    /    Median {np.median(ratio):.2f}:1')
            image = _highlight(preview, y, x, low, self.visible.get(), small=True)
            picture.photo = ImageTk.PhotoImage(image, master=self.window)
            picture.configure(image=picture.photo)

    def paint(self):
        if self.comparing:
            return self.paint_grid()
        self.detail.configure(text=self.single_detail)
        self.note.configure(text=self.single_note)
        low = self.ratio < float(self.threshold.get().split(':')[0])
        self.summary.configure(text=f'{low.mean():.1%} of the outline below {self.threshold.get()}')
        image = _highlight(self.preview, self.y, self.x, low, self.visible.get())
        self.photo = ImageTk.PhotoImage(image, master=self.window)
        self.view.configure(image=self.photo)

    def close(self, event=None):
        if self.window is None:
            return
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.task.cancel()
        self.timer = self.task = self.frame = self.mask = None
        self.cards.clear()
        self.results.clear()
        self.window.grab_release()
        self.window.destroy()
        self.window = self.preview = self.photo = None
        if self.playing and not self.editor.closed:
            self.editor.idle_playing.set(True)
            self.editor.toggle_idle()

