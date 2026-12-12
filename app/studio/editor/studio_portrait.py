"""Preview and save the same fitted 16:9 render, including transparent cutouts."""
from types import SimpleNamespace
import time
import tkinter as tk
from PIL import Image, ImageDraw, ImageTk
from studio_workspace import block, button, check, combo, label, MINT, MUTED, TEXT, BG, PANEL, WARM

SMOOTH = '1080p smooth'
SIZES = {'1920 × 1080': (1920, 1080), SMOOTH: (1920, 1080), '3840 × 2160': (3840, 2160)}


def render_portrait(scene, frame, resolution, cutout):
    """Use the same sampling for one-click save, preview and full-screen export."""
    choice=resolution.replace('x','×')
    if choice not in SIZES:
        raise ValueError('Select 1080p or 4K.')
    if choice==SMOOTH:
        # Four samples per pixel, with premultiplied alpha during reduction
        # so transparent background colors cannot bleed onto a cutout edge.
        picture=scene.portrait(frame,(3840,2160),cutout)
        return picture.resize(SIZES[choice],Image.Resampling.BOX)
    return scene.portrait(frame,SIZES[choice],cutout)


def display_image(picture, size):
    """Apply the transparency grid only to the small on-screen copy."""
    image = picture.resize(size, Image.Resampling.LANCZOS)
    if image.mode != 'RGBA':
        return image
    grid = Image.new('RGB', size, '#516271')
    draw = ImageDraw.Draw(grid)
    step = 16
    for y in range(0, size[1], step):
        for x in range((y // step % 2) * step, size[0], 2 * step):
            draw.rectangle((x, y, x + step - 1, y + step - 1), fill='#657886')
    grid.paste(image, mask=image.getchannel('A'))
    return grid


class PortraitPreview:
    def __init__(self, panel):
        self.panel = panel
        e = panel.editor
        self.picture = self.photo = self.resize_timer = None
        # Freeze the same pose for every resolution and transparency change.
        # Other Tk callbacks can still resize the main viewport behind us.
        self.frame = SimpleNamespace(**{key: getattr(e, key) for key in (
            'image', 'render_generation', 'generation', 'compare', 'renderer',
            'rendered_lighting', 'render_mesh', 'material', 'last_camera')})
        self.frame.last_points = e.last_points.copy()
        self.scene_revision = e.scene.revision
        self.window = w = tk.Toplevel(e.root)
        w.title('Skin Studio • Portrait preview')
        w.transient(e.root)
        w.configure(bg=PANEL)
        w.minsize(640, 435)
        width, height = min(1060, w.winfo_screenwidth() - 48), min(760, w.winfo_screenheight() - 90)
        x = max(0, min(w.winfo_screenwidth() - width, e.root.winfo_rootx() + (e.root.winfo_width() - width) // 2))
        y = max(0, min(w.winfo_screenheight() - height - 55, e.root.winfo_rooty() + (e.root.winfo_height() - height) // 2))
        w.geometry(f'{width}x{height}+{x}+{y}')
        header = block(w)
        header.pack(fill='x', padx=18, pady=(12, 9))
        label(header, 'Portrait preview', TEXT, 14, True).pack(side='left')
        label(header, '16:9   ·   Pose held', MINT, 10).pack(side='right')
        footer = block(w)
        footer.pack(side='bottom', fill='x', padx=18, pady=(9, 14))
        self.resolution = tk.StringVar(w, panel.resolution.get().replace('x', '×'))
        self.transparent = tk.BooleanVar(w, panel.transparent.get())
        combo(footer, self.resolution, SIZES, self.render, 14).pack(side='left', padx=(0, 10))
        check(footer, 'Transparent', self.transparent, self.render).pack(side='left')
        self.save_button = button(footer, 'Save PNG…', self.save, bg=MINT, fg=BG)
        self.save_button.pack(side='right')
        button(footer, 'Close', w.destroy).pack(side='right', padx=8)
        self.note = label(w, '', MUTED, 10, width=1)
        self.note.pack(side='bottom', fill='x', padx=18, pady=(8, 0))
        self.canvas = tk.Canvas(w, bg=BG, highlightthickness=0, bd=0)
        self.canvas.pack(fill='both', expand=True)
        self.item = self.canvas.create_image(0, 0)
        self.canvas.bind('<Configure>', self.resize)
        w.bind('<Escape>', lambda ev: w.destroy())
        w.bind('<Control-s>', lambda ev: self.save())
        w.bind('<Destroy>', self.release)
        w.grab_set()
        w.focus_set()
        self.was_playing = e.idle_playing.get()
        e.idle_playing.set(False)
        self.render()

    def render(self):
        self.picture = None
        self.save_button.configure(state='disabled')
        self.canvas.itemconfigure(self.item, image='')
        try:
            if self.panel.scene.revision != self.scene_revision:
                raise ValueError('The backdrop changed. Reopen the preview.')
            cutout = self.transparent.get()
            self.picture = render_portrait(self.panel.scene, self.frame, self.resolution.get(), cutout)
            self.paint()
            self.note.configure(fg=MUTED, text=(
                'The checkerboard marks transparent pixels. The PNG contains just the dinosaur.'
                if cutout else 'The portrait fits the whole dinosaur to the frame, independent of editor zoom.'))
            self.save_button.configure(state='normal')
        except (OSError, RuntimeError, ValueError) as error:
            self.picture = None
            self.note.configure(fg=WARM, text='Could not render portrait. ' + str(error))

    def resize(self, event):
        # Retain the full-resolution image. Dragging a window edge only
        # rescales the preview after the stream of Configure events settles.
        if self.resize_timer is not None:
            self.window.after_cancel(self.resize_timer)
        self.resize_timer = self.window.after(65, self.redraw)

    def redraw(self):
        self.resize_timer = None
        self.paint()

    def paint(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        unit = min(w // 16, h // 9)
        if unit < 1 or self.picture is None:
            return
        image = display_image(self.picture, (16 * unit, 9 * unit))
        self.photo = ImageTk.PhotoImage(image, master=self.canvas)
        self.canvas.coords(self.item, w // 2, h // 2)
        self.canvas.itemconfigure(self.item, image=self.photo)

    def save(self):
        if self.picture is None:
            return
        saved = self.panel.write_portrait(self.picture, self.window)
        if saved:
            self.panel.resolution.set(self.resolution.get())
            self.panel.transparent.set(self.transparent.get())
            self.window.destroy()
        elif saved is False:
            self.note.configure(fg=WARM, text=self.panel.editor.status.get())

    def release(self, event):
        if event.widget is not self.window:
            return
        if self.resize_timer is not None:
            self.window.after_cancel(self.resize_timer)
        self.frame = self.picture = self.photo = None
        self.panel.preview_window = None
        editor = self.panel.editor
        if self.was_playing and not editor.closed:
            editor.idle_last = time.monotonic()
            editor.idle_playing.set(True)
