"""Reference colors from a session-only picture. Only chosen RGB enters the design."""
import copy
import tkinter as tk
from tkinter import filedialog

from PIL import Image, ImageOps, ImageTk

from skin_document import SLOTS, as_hex, hex_color
from studio_harmony import REGIONS
from studio_preview import PreviewRequest
from studio_scene import read_local
from studio_workspace import BG, PANEL, SURFACE, SELECT, EDGE, TEXT, MINT, MUTED, WARM, block, button, label


def dominant_colors(picture):
    """Bound quantization cost and avoid adding intermediate colors at hard edges."""
    sample = picture
    if max(picture.size) > 260:
        scale = 260 / max(picture.size)
        sample = picture.resize(tuple(max(1, round(n * scale)) for n in picture.size),
                                Image.Resampling.NEAREST)
    indexed = sample.quantize(colors=24, method=Image.Quantize.MEDIANCUT)
    palette = indexed.getpalette()
    # Retain the most common shade first. A wider color separation gives
    # accents a chance to appear alongside large areas of similar foliage.
    shades = [palette[i*3:i*3+3] for count, i in sorted(indexed.getcolors(), reverse=True)]
    chosen = []
    for distance in (38, 19, 6, 1):
        for rgb in shades:
            if all(sum((a-b)**2 for a, b in zip(rgb, other)) >= distance**2 for other in chosen):
                chosen.append(rgb)
                if len(chosen) == 8:
                    break
        if len(chosen) == 8:
            break
    return ['#' + bytes(rgb).hex().upper() for rgb in chosen]


def suggestions(colors):
    """Favor a light underside, a bright display and dark fine details."""
    def brightness(color):
        r, g, b, _ = hex_color(color)
        return .2126*r + .7152*g + .0722*b

    def saturation(color):
        rgb = bytes.fromhex(color[1:])
        return max(rgb) - min(rgb)

    # Spread the dominant colors over distinct regions whenever possible.
    # Two-tone and solid pictures may need the same color in several places.
    remaining = list(colors)
    def take(key):
        if not remaining:
            remaining.extend(colors)
        color = max(remaining, key=key)
        remaining.remove(color)
        return color

    body = remaining.pop(0)
    underside = take(brightness)
    detail = take(lambda color: -brightness(color))
    display = take(saturation)
    markings = take(lambda color: abs(brightness(color) - brightness(body)))
    return dict(b=body, f=(remaining or colors)[0], u=underside, m=markings, md=display, d=detail)


def choose_picture(parent):
    path = filedialog.askopenfilename(parent=parent, title='Choose a reference picture',
                                      filetypes=[('Pictures', '*.png *.jpg *.jpeg *.webp')])
    if path:
        return read_local(path)


INVALID = 'Choose a still PNG, JPEG or WebP up to 48 MB, 32 megapixels and 12,000 pixels per side.'
IMAGE_ERRORS = (OSError, ValueError, Image.DecompressionBombError, SyntaxError)


def open_reference(editor):
    if editor.closed or editor.root.grab_current() is not None or editor.workspace.picker:
        return
    if not editor.apply_controls():
        return
    try:
        picture = choose_picture(editor.root)
    except IMAGE_ERRORS:
        editor.status.set(INVALID)
        return
    if picture is not None:
        return PhotoPalette(editor, picture)


class PhotoPalette:
    width, height = 392, 217

    def __init__(self, editor, picture):
        self.editor = editor
        self.source = copy.deepcopy(editor.doc)
        self.candidate = copy.deepcopy(self.source)
        self.locked = {k for k in REGIONS if editor.workspace.locks[k].get()}
        self.selected = next((k for k in REGIONS if k not in self.locked), None)
        self.closed = False
        self.request = PreviewRequest(editor, self.received, self.failed)
        self.window = w = tk.Toplevel(editor.root, bg=BG)
        w.title('Skin Studio  /  Photo palette')
        w.transient(editor.root)
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Escape>', lambda ev: self.close())
        w.bind('<Control-Return>', lambda ev: self.apply())
        w.bind('<Destroy>', self.destroyed, add='+')
        header = block(w, PANEL)
        header.pack(fill='x')
        label(header, 'Photo palette', TEXT, 15, True).pack(side='left', padx=16, pady=9)
        button(header, 'Change picture…', self.replace, fg=MINT, py=4).pack(side='right', padx=16)
        main = block(w)
        main.pack(fill='x', padx=16, pady=(10, 8))
        left = block(main)
        left.pack(side='left', padx=(0, 12))
        right = block(main)
        right.pack(side='right')
        self.sample = label(left, 'Click the picture to sample a color', MUTED, 10)
        self.sample.pack(anchor='w', pady=(0, 5))
        label(right, self.source['species'] + '   /   Palette preview', MUTED, 10).pack(anchor='w', pady=(0, 5))
        for parent in (left, right):
            canvas = tk.Canvas(parent, width=self.width, height=self.height, bg=BG, bd=0,
                               highlightthickness=1, highlightbackground=EDGE)
            canvas.pack()
            if parent is left:
                self.photo = canvas
            else:
                self.preview = canvas
        self.photo.configure(cursor='crosshair')
        self.photo.bind('<Motion>', self.hover)
        self.photo.bind('<Leave>', lambda ev: self.hover(None))
        self.photo.bind('<Button-1>', self.pick)
        row = block(w)
        row.pack(fill='x', padx=16, pady=(0, 4))
        self.tip = label(row, color=TEXT, size=10, bold=True)
        self.tip.pack(side='left')
        button(row, 'Suggest palette', self.suggest, fg=MINT, py=3).pack(side='right')
        self.chips = block(w)
        self.chips.pack(fill='x', padx=16)
        row = block(w)
        row.pack(fill='x', padx=16, pady=(8, 4))
        label(row, 'Color regions', TEXT, 11, True).pack(side='left')
        button(row, 'Reset all', self.reset, py=3).pack(side='right')
        self.restore = button(row, 'Reset region', self.reset_one, py=3)
        self.restore.pack(side='right', padx=6)
        row = block(w)
        row.pack(fill='x', padx=16, pady=(0, 11))
        self.regions = {}
        for n, key in enumerate(REGIONS):
            row.columnconfigure(n, weight=1, uniform='regions')
            base = block(row, SURFACE, highlightthickness=1, highlightbackground=EDGE)
            base.grid(row=0, column=n, sticky='ew', padx=(0, 5 if n < 5 else 0))
            color = block(base, height=16)
            color.pack(fill='x', padx=5, pady=(5, 1))
            action = button(base, '', lambda k=key: self.select(k), size=9, px=0, py=3)
            action.pack(fill='x')
            if key in self.locked:
                action.configure(state='disabled', cursor='arrow')
            else:
                color.configure(cursor='hand2')
                color.bind('<Button-1>', lambda ev,k=key: self.select(k))
            self.regions[key] = base, color, action
        foot = block(w, PANEL)
        foot.pack(fill='x')
        self.use = button(foot, 'Apply palette', self.apply, bg=MINT, fg=BG)
        self.use.pack(side='right', padx=(8,16), pady=11)
        button(foot, 'Cancel', self.close).pack(side='right')
        self.note = label(foot, color=MUTED, size=9, wraplength=560, height=2)
        self.note.pack(side='left', padx=16)
        self.show_picture(picture)
        self.refresh()
        w.grab_set()
        if self.selected:
            self.regions[self.selected][2].focus_set()

    def replace(self):
        try:
            picture = choose_picture(self.window)
        except IMAGE_ERRORS:
            self.note.configure(text=INVALID, fg=WARM)
            return
        if picture is not None:
            self.show_picture(picture)
            self.refresh(False)

    def show_picture(self, picture):
        # Keep the oriented source to sample its real pixels, independently
        # of resampling for the screen. No path or source metadata is saved.
        self.picture = picture
        self.colors = dominant_colors(picture)
        scale = min(self.width / picture.width, self.height / picture.height)
        self.size = tuple(max(1, round(n * scale)) for n in picture.size)
        self.left, self.top = (self.width-self.size[0])//2, (self.height-self.size[1])//2
        thumb = picture.resize(self.size, Image.Resampling.LANCZOS)
        self.picture_tk = ImageTk.PhotoImage(thumb, master=self.photo)
        self.photo.delete('all')
        self.photo.create_image(self.left, self.top, anchor='nw', image=self.picture_tk)
        for child in self.chips.winfo_children():
            child.destroy()
        for code in self.colors:
            cell = block(self.chips)
            cell.pack(side='left', expand=True, fill='x', padx=2)
            chip = button(cell, '', lambda c=code: self.choose(c), bg=code, py=0, px=0)
            chip.configure(activebackground=code, highlightthickness=1, highlightcolor=MINT,
                           highlightbackground=EDGE)
            chip.pack(fill='x')
            caption = label(cell, code, MUTED, 9, cursor='hand2')
            caption.pack()
            caption.bind('<Button-1>', lambda ev,c=code: self.choose(c))
        self.hover(None)

    def sample_at(self, event):
        x, y = event.x-self.left-1, event.y-self.top-1
        w, h = self.size
        if 0 <= x < w and 0 <= y < h:
            pixel = self.picture.getpixel((int((x+.5)*self.picture.width/w),
                                           int((y+.5)*self.picture.height/h)))
            return '#' + bytes(pixel).hex().upper()

    def hover(self, event):
        code = self.sample_at(event) if event else None
        self.sample.configure(text='Sample   ' + code if code else 'Click the picture to sample a color',
                              fg=MINT if code else MUTED)

    def pick(self, event):
        code = self.sample_at(event)
        if code and self.selected:
            self.choose(code)
            x, y = event.x-1, event.y-1
            for r, color in ((6, BG), (5, TEXT)):
                self.photo.create_oval(x-r, y-r, x+r, y+r, outline=color, width=2, tags='marker')

    def select(self, key):
        if key in REGIONS and key not in self.locked:
            self.selected = key
            self.refresh(False)

    def set_rgb(self, key, code):
        if key in REGIONS and key not in self.locked:
            self.candidate['colors'][key][:3] = hex_color(code)[:3]

    def choose(self, code):
        if self.selected:
            self.set_rgb(self.selected, code)
            self.refresh()

    def suggest(self):
        for key, code in suggestions(self.colors).items():
            self.set_rgb(key, code)
        self.refresh()

    def reset_one(self):
        if self.selected:
            self.candidate['colors'][self.selected] = self.source['colors'][self.selected].copy()
            self.refresh()

    def reset(self):
        self.candidate = copy.deepcopy(self.source)
        self.refresh()

    def refresh(self, render=True):
        self.photo.delete('marker')
        if self.selected:
            self.tip.configure(text='Choose a swatch or sample the picture for ' + SLOTS[self.selected][0])
        else:
            self.tip.configure(text='All regions locked')
        for key, (base, chip, action) in self.regions.items():
            active = key == self.selected
            value = as_hex(self.candidate['colors'][key])
            base.configure(highlightbackground=MINT if active else EDGE, bg=SELECT if active else SURFACE)
            chip.configure(bg=value)
            action.configure(text=SLOTS[key][0] + '\n' + ('Locked' if key in self.locked else value),
                             bg=SELECT if active else SURFACE, fg=MINT if active else TEXT)
        changed = self.candidate != self.source
        self.use.configure(state='normal' if changed else 'disabled')
        self.restore.configure(state='normal' if self.selected and self.candidate['colors'][self.selected]
                               != self.source['colors'][self.selected] else 'disabled')
        if not self.selected:
            note = 'Unlock a color in the editor before using the photo palette.'
        elif self.editor.assets.profiles[self.candidate['species']].get('body_kernel') == 'legacy-painted':
            note = 'This species has fixed painted textures. Color values will still save with your design.'
        else:
            note = 'Select a region below the swatches to edit it. Eyes, locks and alpha stay unchanged. Only colors are saved.'
        self.note.configure(text=note, fg=MUTED)
        if render:
            self.preview.delete('pending')
            self.preview.create_text(10, 10, anchor='nw', text='Updating preview…', fill=MUTED, tags='pending')
            # The worker may still be reading its input during the next edit.
            self.request.request(copy.deepcopy(self.candidate))

    def received(self, image):
        self.preview.delete('all')
        thumb = ImageOps.contain(image, (self.width, self.height), method=Image.Resampling.LANCZOS)
        self.image = ImageTk.PhotoImage(thumb, master=self.preview)
        self.preview.create_image(self.width//2, self.height//2, image=self.image)

    def failed(self, detail):
        self.preview.delete('all')
        self.preview.create_text(self.width//2, self.height//2, text='Preview unavailable. ' + detail,
                                 fill=WARM, width=self.width-30)

    def apply(self):
        if self.closed or self.source == self.candidate:
            return
        if self.editor.doc != self.source:
            self.note.configure(text='Your design changed. Reopen the photo palette.', fg=WARM)
            self.use.configure(state='disabled')
            return
        self.editor.commit(self.candidate, show_design=True)
        self.close()

    def destroyed(self, event):
        if event.widget is self.window:
            self.closed = True
            self.request.close()
            self.image = self.picture = self.picture_tk = None

    def close(self):
        if not self.closed:
            self.window.grab_release()
            self.window.destroy()
