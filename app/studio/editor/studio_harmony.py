"""Generate a palette around the design's body color without editing it in place."""
import colorsys
import copy
import tkinter as tk
from tkinter import colorchooser

from PIL import Image, ImageTk

from skin_document import SLOTS, as_hex, hex_color
from studio_bindings import watch
from studio_preview import PreviewRequest
from studio_workspace import BG, PANEL, TEXT, MUTED, MINT, WARM, EDGE, SELECT, SURFACE, block, button, field, label, combo, scale


# The darker marking and brighter display use the accent hues. Keeping the
# underside closer to the base avoids a competing second focal point.
REGIONS = ('b', 'f', 'u', 'm', 'md', 'd')
SCHEMES = {
    'Analogous': (0, -24, 16, -35, 35, -10),
    'Complementary': (0, 0, 0, 180, 180, 0),
    'Split complementary': (0, 0, 0, 150, -150, 0),
    'Triadic': (0, -120, 0, -120, 120, 120),
    'Monochrome': (0, 0, 0, 0, 0, 0),
}
LIGHTNESS = (0, -.18, .57, -.53, .34, -.68)
CHROMA = (1, .84, .42, .77, 1.25, .55)
STRENGTHS = {0: 'Original', 25: '25%', 50: '50%', 75: '75%', 100: 'Full'}


def harmonize(source, locked, seed, scheme, contrast):
    """Map hue in display sRGB and blend lightness toward black or white.

    Only generated RGB passes through a color conversion. Even the seed
    must keep its original full-precision values if the text is unedited.
    """
    base = source['colors']['b']
    if 'b' in locked:
        seed = as_hex(base)
    rgb = hex_color(seed)
    display = as_hex(rgb)
    h, light, saturation = colorsys.rgb_to_hls(*(v / 255 for v in bytes.fromhex(display[1:])))
    # Reserve space for accents even if the seed itself is pure black or
    # white. This affects the surrounding shades only, never the body.
    light = min(.90, max(.10, light))
    result = copy.deepcopy(source)
    for i, key in enumerate(REGIONS):
        if key in locked:
            continue
        if key == 'b':
            if display != as_hex(base):
                result['colors'][key][:3] = rgb[:3]
            continue
        hue = (h + SCHEMES[scheme][i] / 360) % 1
        delta = LIGHTNESS[i] * contrast / 100
        value = light + delta * (light if delta < 0 else 1 - light)
        channels = colorsys.hls_to_rgb(hue, value, min(1, saturation * CHROMA[i]))
        color = ''.join(f'{round(v * 255):02X}' for v in channels)
        result['colors'][key][:3] = hex_color(color)[:3]
    return result


def blend_palette(source, target, locked, strength):
    """Mix raw linear RGB from the initial design, never from the last drag.

    Only the display chips use hex. Negative channels and HDR values can
    survive a partial blend even when the chips appear clipped.
    """
    if not 0 <= strength <= 100:
        raise ValueError('Choose a palette strength between 0 and 100%.')
    result = copy.deepcopy(source)
    if strength == 0:
        return result
    weight = strength / 100
    for key in REGIONS:
        if key in locked:
            continue
        rgba = result['colors'][key]
        for channel, value in enumerate(target['colors'][key][:3]):
            current = rgba[channel]
            if current != value:
                rgba[channel] = value if strength == 100 else current * (1 - weight) + value * weight
    return result


def open_harmony(editor):
    if editor.closed or editor.root.grab_current() is not None or editor.workspace.picker:
        return
    if editor.apply_controls():
        return HarmonyDialog(editor)


class HarmonyDialog:
    """Stage edits locally and reuse the cancellable thumbnail renderer."""
    def __init__(self, editor):
        self.editor = editor
        self.source = copy.deepcopy(editor.doc)
        self.locked = {key for key in REGIONS if editor.workspace.locks[key].get()}
        self.candidate = self.image = None
        self.target = self.stream = None
        self.closed = False
        self.request = PreviewRequest(editor, self.received, self.failed)
        self.window = w = tk.Toplevel(editor.root, bg=BG)
        w.title('Skin Studio  ·  Color harmony')
        w.transient(editor.root)
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Escape>', lambda event: self.close())
        w.bind('<Control-Return>', lambda event: self.apply())
        w.bind('<Destroy>', self.destroyed, add='+')
        self.seed = tk.StringVar(w, as_hex(self.source['colors']['b']))
        self.scheme = tk.StringVar(w, 'Analogous')
        self.contrast = tk.IntVar(w, 72)
        self.strength = tk.IntVar(w, 100)
        self.message = tk.StringVar(w)
        top = block(w, PANEL)
        top.pack(fill='x')
        label(top, 'Color harmony', TEXT, 15, True).pack(side='left', padx=17, pady=6)
        label(top, self.source['species'], MUTED, 11).pack(side='right', padx=17)

        controls = block(w)
        controls.pack(fill='x', padx=18, pady=(6, 4))
        label(controls, 'Body color · sRGB', MUTED).grid(row=0, column=0, sticky='w')
        base = block(controls)
        base.grid(row=1, column=0, sticky='ew', pady=4)
        self.chip = button(base, '', self.choose, width=3, py=4)
        self.chip.pack(side='left', padx=(0, 6))
        self.entry = field(base, self.seed, 10)
        self.entry.pack(side='left')
        if 'b' in self.locked:
            self.chip.configure(state='disabled', cursor='arrow')
            self.entry.configure(state='disabled')
        label(controls, 'Harmony', MUTED).grid(row=0, column=1, sticky='w', padx=18)
        self.choices = combo(controls, self.scheme, SCHEMES, self.refresh, 21)
        self.choices.grid(row=1, column=1, sticky='ew', padx=18)
        label(controls, 'Contrast', MUTED).grid(row=0, column=2, sticky='w')
        self.level = label(controls, color=MINT)
        self.level.grid(row=0, column=2, sticky='e')
        controls.columnconfigure(2, weight=1)
        scale(controls, variable=self.contrast, from_=0, to=100, resolution=1,
              command=self.refresh).grid(row=1, column=2, sticky='ew')

        self.picture = tk.Canvas(w, width=660, height=294, bg=BG,
                                 highlightthickness=1, highlightbackground=EDGE, bd=0)
        self.picture.pack(padx=18)
        mix = block(w)
        mix.pack(fill='x', padx=18, pady=(7, 4))
        label(mix, 'Palette strength', TEXT, 10, True).pack(side='left')
        self.percent = label(mix, color=MINT, width=5)
        self.percent.pack(side='right')
        self.slider = scale(mix, variable=self.strength, from_=0, to=100, resolution=1)
        self.slider.pack(side='left', fill='x', expand=True, padx=12)
        comparisons = block(w)
        comparisons.pack(fill='x', padx=18)
        self.samples = {}
        for col, (amount, title) in enumerate(STRENGTHS.items()):
            comparisons.columnconfigure(col, weight=1, uniform='mix')
            choice = button(comparisons, title, lambda n=amount: self.strength.set(n),
                            compound='bottom', px=2, py=3, size=9, takefocus=True)
            choice.configure(highlightthickness=1, highlightcolor=MINT)
            choice.grid(row=0, column=col, sticky='ew', padx=(0, 4 if amount < 100 else 0))
            self.samples[amount] = choice
        row = block(w)
        row.pack(fill='x', padx=18, pady=(8, 6))
        self.swatches = {}
        for column, key in enumerate(REGIONS):
            row.columnconfigure(column, weight=1, uniform='region')
            box = block(row)
            box.grid(row=0, column=column, sticky='ew', padx=(0, 4 if column < 5 else 0))
            chip = block(box, height=25, highlightthickness=1, highlightbackground=EDGE)
            chip.pack(fill='x')
            label(box, SLOTS[key][0], TEXT, 10).pack(anchor='w', pady=(3, 0))
            value = label(box, color=MINT if key in self.locked else MUTED, size=9)
            value.pack(anchor='w')
            self.swatches[key] = chip, value
        bottom = block(w, PANEL)
        bottom.pack(fill='x')
        self.use = button(bottom, 'Apply palette', self.apply, bg=MINT, fg=BG)
        self.use.pack(side='right', padx=(8, 18), pady=12)
        button(bottom, 'Cancel', self.close).pack(side='right')
        self.note = label(bottom, textvariable=self.message, color=MUTED, size=9,
                          wraplength=420, height=2)
        self.note.pack(side='left', padx=18)
        watch(w, self.seed, self.refresh)
        watch(w, self.strength, self.refresh)
        self.refresh()
        w.grab_set()
        (self.choices if 'b' in self.locked else self.entry).focus_set()

    def choose(self):
        start = self.seed.get().strip()
        try:
            initial = as_hex(hex_color(start))
        except ValueError:
            initial = as_hex(self.source['colors']['b'])
        _, color = colorchooser.askcolor(parent=self.window, initialcolor=initial,
                                        title='Choose the body color')
        if color:
            self.seed.set(color.upper())

    def refresh(self, *_):
        if self.closed:
            return
        self.level.configure(text=f'{self.contrast.get()}%')
        amount = self.strength.get()
        self.percent.configure(text=f'{amount}%')
        try:
            target = harmonize(self.source, self.locked, self.seed.get().strip(),
                               self.scheme.get(), self.contrast.get())
        except ValueError:
            self.candidate = None
            self.request.invalidate()
            self.use.configure(state='disabled')
            self.chip.configure(bg=EDGE)
            self.message.set('Enter a six-digit body color such as #397F81.')
            self.note.configure(fg=WARM)
            self.picture.delete('pending')
            return
        # Rebuild the five reference strips only when the endpoints change.
        # The renderer can share a drag stream until a new palette is chosen.
        if target != self.target:
            self.target = target
            self.stream = object()
            for n, choice in self.samples.items():
                sample = blend_palette(self.source, target, self.locked, n)
                strip = Image.new('RGB', (114, 12))
                for i, key in enumerate(REGIONS):
                    strip.paste(as_hex(sample['colors'][key]), (19*i, 0, 19*(i+1), 12))
                choice.photo = ImageTk.PhotoImage(strip, master=choice)
                choice.configure(image=choice.photo)
        for n, choice in self.samples.items():
            choice.configure(bg=SELECT if n == amount else SURFACE, fg=MINT if n == amount else TEXT,
                             highlightbackground=MINT if n == amount else EDGE)
        candidate = blend_palette(self.source, target, self.locked, amount)
        self.note.configure(fg=MUTED)
        self.candidate = candidate
        for key, (chip, value) in self.swatches.items():
            color = as_hex(candidate['colors'][key])
            chip.configure(bg=color)
            value.configure(text=color + ('  Locked' if key in self.locked else ''))
        self.chip.configure(bg=as_hex(target['colors']['b']))
        changed = candidate != self.source
        self.use.configure(state='normal' if changed else 'disabled')
        if len(self.locked) == len(REGIONS):
            message = 'All six body regions are locked. Unlock a color in the editor to change it.'
        elif amount == 0:
            message = 'Showing your original design. Increase Palette strength to blend in the new colors.'
        elif not changed:
            message = 'This palette already matches your design.'
        elif self.editor.assets.profiles[candidate['species']].get('body_kernel') == 'legacy-painted':
            message = 'This species has fixed painted textures. The palette will save with your design.'
        elif len(set(bytes.fromhex(as_hex(target['colors']['b'])[1:]))) == 1:
            message = 'A gray body generates neutral shades. Choose a colored base for hue variations.'
        else:
            message = 'Eye color, locked regions and all alpha values stay unchanged. Undo restores the previous palette.'
        self.message.set(message)
        self.picture.delete('pending')
        self.picture.create_text(12, 12, anchor='nw', text='Updating preview…',
                                 fill=MUTED, tags='pending')
        self.request.request(candidate, delay=45, stream=self.stream)

    def received(self, image):
        self.picture.delete('all')
        self.image = ImageTk.PhotoImage(image, master=self.picture)
        self.picture.create_image(0, 0, anchor='nw', image=self.image)

    def failed(self, detail):
        self.picture.delete('all')
        self.picture.create_text(330, 147, text='Preview unavailable. ' + detail, fill=WARM, width=540)

    def apply(self):
        if self.closed or self.candidate is None or self.candidate == self.source:
            return
        if self.editor.doc != self.source:
            self.message.set('Your design changed. Close and reopen Color harmony.')
            self.use.configure(state='disabled')
            return
        self.editor.commit(self.candidate, show_design=True)
        self.close()

    def destroyed(self, event):
        if event.widget is self.window:
            self.closed = True
            self.request.close()
            self.image = None
            for choice in self.samples.values():
                choice.photo = None

    def close(self):
        if not self.closed:
            self.window.grab_release()
            self.window.destroy()

