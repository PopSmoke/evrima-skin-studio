"""Workspace lighting controls. No light values enter a skin document."""
import tkinter as tk
from skin_lighting import DEFAULT_RIG, RIG_PRESETS, RIM_DIRECTIONS, RIM_TONES, validate_rig
from studio_bindings import watch
from studio_workspace import MINT, MUTED, TEXT, SELECT, SURFACE, block, button, combo, label, scale


class RimControls:
    def __init__(self, editor, parent):
        self.editor = editor
        self.key = tk.IntVar(parent, 100)
        self.fill = tk.IntVar(parent, 100)
        self.strength = tk.IntVar(parent, 0)
        self.direction = tk.StringVar(parent, 'Top')
        self.tone = tk.StringVar(parent, 'Neutral')
        body = block(parent)
        body.pack(fill='x', pady=(9, 2))
        label(body, 'Light setups', TEXT, 11, True).pack(anchor='w')
        presets = block(body)
        presets.pack(fill='x', pady=(5, 7))
        self.buttons = {}
        for i, name in enumerate(RIG_PRESETS):
            presets.columnconfigure(i, weight=1, uniform='setups')
            b = button(presets, name, lambda selected=name: self.apply_preset(selected), px=2, py=5)
            b.grid(row=0, column=i, sticky='ew', padx=(4 if i else 0, 0))
            self.buttons[name] = b

        amounts = block(body)
        amounts.pack(fill='x', pady=(2, 3))
        self.sliders, self.readouts = {}, {}
        for i, (name, variable) in enumerate((('Key', self.key), ('Fill', self.fill))):
            amounts.columnconfigure(i, weight=1, uniform='amounts')
            cell = block(amounts)
            cell.grid(row=0, column=i, sticky='ew', padx=(12*i, 0))
            header = block(cell)
            header.pack(fill='x')
            label(header, name, TEXT).pack(side='left')
            readout = label(header, '100%', MINT)
            readout.pack(side='right')
            slider = scale(cell, variable=variable, from_=0, to=200, resolution=1, command=self.change)
            slider.pack(fill='x', pady=(4, 0))
            self.sliders[name] = slider
            self.readouts[name] = readout
        label(body, 'Key shapes the highlights. Fill lifts the shadows.',
              MUTED, 9, wraplength=307).pack(fill='x', pady=(2, 9))
        header = block(body)
        header.pack(fill='x')
        label(header, 'Rim light', TEXT, 11, True).pack(side='left')
        self.value = label(header, 'Off', MINT)
        self.value.pack(side='left', padx=8)
        self.toggle = button(header, 'Turn on', self.toggle_rim, fg=MINT, py=3)
        self.toggle.pack(side='right')
        self.slider = scale(body, variable=self.strength, from_=0, to=100, resolution=1,
                            command=self.change)
        self.slider.pack(fill='x', pady=(6, 8))
        row = block(body)
        row.pack(fill='x')
        for i,(name,variable,choices) in enumerate((('Direction', self.direction, RIM_DIRECTIONS),
                                                   ('Tone', self.tone, RIM_TONES))):
            row.columnconfigure(i, weight=1, uniform='rim')
            cell = block(row)
            cell.grid(row=0, column=i, sticky='ew', padx=(8*i, 0))
            label(cell, name, MUTED, 9).pack(anchor='w')
            combo(cell, variable, choices, self.change, 9).pack(fill='x', pady=(3, 0))
        label(body, 'Light the edges of the body for portraits. Turn off for color checks.',
              MUTED, 9, wraplength=315).pack(fill='x', pady=(5, 0))
        self.last_strength = 45
        for variable in (editor.light_preset, editor.light_direction, editor.light_strength):
            watch(body, variable, self.mark_preset)

    def capture(self):
        return validate_rig(dict(key=self.key.get(), fill=self.fill.get(), rim=self.strength.get(),
                                 direction=self.direction.get(), tone=self.tone.get()))

    def restore(self, data):
        """Set the complete rig. The caller applies the main light and draws once."""
        settings = validate_rig(data)
        self.editor.renderer.set_rig(settings)
        self.key.set(settings['key'])
        self.fill.set(settings['fill'])
        self.strength.set(settings['rim'])
        self.direction.set(settings['direction'])
        self.tone.set(settings['tone'])
        self.refresh()

    def apply_preset(self, name):
        e = self.editor
        if e.closed or e.root.grab_current() is not None:
            return
        preset, direction, rig = RIG_PRESETS[name]
        e.light_preset.set(preset)
        e.light_direction.set(direction)
        e.light_strength.set('1')
        self.restore(rig)
        e.change_lighting()

    def mark_preset(self, *_):
        e = self.editor
        if e.closed:
            return
        current = (e.light_preset.get(), e.light_direction.get(), self.capture())
        for name, b in self.buttons.items():
            active = current == RIG_PRESETS[name] and e.light_strength.get() in ('1', '1.0')
            b.configure(bg=SELECT if active else SURFACE, fg=MINT if active else TEXT)

    def refresh(self):
        self.readouts['Key'].configure(text=f'{self.key.get()}%')
        self.readouts['Fill'].configure(text=f'{self.fill.get()}%')
        self.mark_preset()
        n = self.strength.get()
        self.value.configure(text=f'{n}%' if n else 'Off')
        self.toggle.configure(text='Turn off' if n else 'Turn on')
        if n:
            self.last_strength = n

    def change(self, *_):
        e = self.editor
        if e.closed:
            return
        previous = e.renderer.lighting_label
        e.renderer.set_rig(self.capture())
        self.refresh()
        # Changing the direction while off should not invalidate previews.
        if e.renderer.lighting_label != previous:
            e.change_lighting()

    def toggle_rim(self):
        self.strength.set(0 if self.strength.get() else self.last_strength)
        self.change()

    def reset(self):
        # SkinEditor.reset_lighting schedules a single redraw for both lights.
        self.last_strength = 45
        self.restore(DEFAULT_RIG)


def build_lights(editor, parent):
    editor.rim_controls = RimControls(editor, parent)
    return editor.rim_controls
