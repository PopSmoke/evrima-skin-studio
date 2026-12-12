"""Camera bookmarks and an uncluttered view of the live editor canvas."""
import math
import tkinter as tk
from studio_workspace import block, button, combo, field, label, line, MINT, TEXT, PANEL, MUTED, WARM


# The model faces positive Y in the Studio viewer. Keep a small elevation
# for readable feet and tails while fitting each aspect ratio independently.
ANGLES = (('Front', 0., 4.), ('Side', -90., 5.), ('3/4', -45., 10.), ('Rear', 180., 4.))
HELP = ('Drag to turn   ·   Scroll to zoom   ·   1–4  Angles   ·   Space  Play / pause\n'
        'B  Backdrop   ·   Shift+B  Previous   ·   G  Gray check   ·   P  Save portrait\n'
        'R  Color reference   ·   H  Show controls   ·   Esc  Exit full screen')


def validate_views(data):
    """Validate all slots before replacing any active camera bookmarks."""
    if not isinstance(data, list) or len(data) != 3:
        raise ValueError('Expected three camera slots.')
    result = []
    for item in data:
        if item is None:
            result.append(None)
            continue
        if not isinstance(item, dict) or set(item) != {'name', 'yaw', 'pitch', 'zoom'}:
            raise ValueError('Invalid saved camera view.')
        name = item['name']
        if not isinstance(name, str) or not name.isprintable() or not 1 <= len(name.strip()) <= 24:
            raise ValueError('Choose a camera name of 1 to 24 characters.')
        # Dragging can move through several turns. Keep the actual angle so
        # recalling a view reproduces its original floating-point transform.
        for key, low, high in [('yaw', -1e9, 1e9), ('pitch', -80., 80.), ('zoom', .2, 4.)]:
            n = item[key]
            if type(n) not in (int, float) or not low <= n <= high or not math.isfinite(n):
                raise ValueError('Invalid camera ' + key + '.')
        result.append({**item, 'name': name.strip()})
    return result


class PhotoMode:
    def __init__(self, editor):
        self.e = editor
        self.active = False
        self.views = [None] * 3
        self.reference = None
        self.reference_doc = None
        self.timer = None
        self.tip = tk.Label(editor.canvas, text=HELP, fg=TEXT, bg=PANEL,
                            font=('Segoe UI', 10), padx=16, pady=8, bd=0)
        self.tip.bind('<Button-1>', lambda ev: self.hide_tip())
        root = editor.root
        root.bind('<F11>', lambda ev: editor.workspace.shortcut(ev, self.toggle), add='+')
        root.bind('<Escape>', self.escape, add='+')
        # Scope the special keys and click handling to this canvas during
        # presentation. Normal text fields, dialogs and Ctrl shortcuts keep
        # their original bindings. Never replace the inspector's callbacks.
        self.tag = 'StudioPhoto' + str(id(self))
        root.bind_class(self.tag, '<KeyPress>', self.key)
        root.bind_class(self.tag, '<ButtonRelease-1>', self.release)

    def build(self, parent):
        line(parent)
        top = block(parent)
        top.pack(fill='x', pady=(0, 7))
        label(top, 'Camera', TEXT, 12, True).pack(side='left')
        button(top, 'Full screen   F11', self.toggle, fg=MINT, py=4).pack(side='right')
        row = block(parent)
        row.pack(fill='x')
        for index, (name, _, _) in enumerate(ANGLES):
            row.columnconfigure(index, weight=1, uniform='angles')
            button(row, name, lambda i=index: self.preset(i), px=3).grid(
                row=0, column=index, sticky='ew', padx=(0, 4 if index < 3 else 0))
        self.slot = tk.StringVar(parent, 'View 1')
        row = block(parent)
        row.pack(fill='x', pady=(8, 4))
        self.choices = combo(row, self.slot, ['View 1', 'View 2', 'View 3'], self.refresh, 8)
        self.choices.pack(side='left', fill='x', expand=True)
        self.recall_button = button(row, 'Recall', self.recall, px=8)
        self.recall_button.pack(side='right')
        self.store = button(row, 'Store view', self.remember, px=8)
        self.store.pack(side='right', padx=5)
        row = block(parent)
        row.pack(fill='x', pady=(0, 4))
        label(row, 'Name', MUTED, 9).pack(side='left', padx=(0, 6))
        self.name = tk.StringVar(parent)
        entry = field(row, self.name, width=9)
        entry.pack(side='left', fill='x', expand=True)
        entry.bind('<Return>', lambda ev: self.rename() if self.views[self.choices.current()] else self.remember())
        self.rename_button = button(row, 'Rename', self.rename, px=6, py=4)
        self.rename_button.pack(side='left', padx=(5, 0))
        self.note = label(parent, '', MUTED, 9, wraplength=300)
        self.note.pack(fill='x')
        self.refresh()

    def preferences(self):
        return validate_views(self.views)

    def restore(self, data):
        self.views = validate_views(data)
        if hasattr(self, 'choices'):
            self.refresh()

    def refresh(self):
        index = max(0, self.choices.current())
        view = self.views[index]
        titles = [f"{i}  {v['name']}" if v else f'View {i}' for i, v in enumerate(self.views, 1)]
        self.choices.configure(values=titles)
        self.choices.current(index)
        self.name.set(view['name'] if view else '')
        for control in (self.recall_button, self.rename_button):
            control.configure(state='normal' if view else 'disabled')
        self.store.configure(text='Replace' if view else 'Store view')
        self.note.configure(fg=MUTED, text=('Turn on Remember workspace to keep views after closing.' if view else
                                           'Name this view and store the current angle and zoom.'))

    def set_slot(self, camera):
        index = self.choices.current()
        name = self.name.get().strip() or f'View {index + 1}'
        candidate = self.views.copy()
        candidate[index] = {**camera, 'name': name}
        try:
            self.restore(candidate)
        except ValueError as exc:
            self.note.configure(fg=WARM, text=str(exc))

    def remember(self):
        e = self.e
        self.set_slot(dict(yaw=e.yaw, pitch=e.pitch, zoom=e.zoom))

    def rename(self):
        view = self.views[self.choices.current()]
        if view:
            self.set_slot(view)

    def recall(self):
        view = self.views[self.choices.current()]
        if view:
            self.look(view['yaw'], view['pitch'], view['zoom'])

    def preset(self, index):
        name, yaw, pitch = ANGLES[index]
        self.look(yaw, pitch, .91)
        if self.active:
            self.show_tip(name, 900)

    def look(self, yaw, pitch, zoom):
        e = self.e
        e.yaw, e.pitch, e.zoom = yaw, pitch, zoom
        e.schedule_draw()

    def show_tip(self, text=HELP, delay=4500):
        self.hide_tip()
        self.tip.configure(text=text)
        self.tip.place(relx=.5, rely=1., anchor='s', y=-24)
        self.timer = self.e.root.after(delay, self.hide_tip)

    def hide_tip(self):
        if self.timer is not None:
            self.e.root.after_cancel(self.timer)
            self.timer = None
        self.tip.place_forget()

    def hide_reference(self):
        if self.reference is not None:
            self.reference.destroy()
            self.reference = self.reference_doc = None

    def refresh_reference(self):
        # The renderer publishes a fresh document when a material is ready.
        # Keep the strip tied to the displayed version during Undo or reload.
        doc = self.e.render_document
        if doc is None or doc is self.reference_doc:
            return
        from skin_document import SLOTS, as_hex
        from studio_workspace import ORDER
        self.hide_reference()
        self.reference_doc = doc
        bar = self.reference = block(self.e.canvas, PANEL, padx=7, pady=5)
        for key in ORDER:
            if key == 'md' and doc['female']:
                continue
            if key == 'e' and (doc['default_eyes'] or
                               self.e.assets.profiles[doc['species']]['eye']['kernel']=='source-texture'):
                continue
            cell = block(bar)
            cell.pack(side='left', padx=3)
            value = as_hex(doc['colors'][key])
            label(cell, SLOTS[key][0], MUTED, 9, width=12).pack(anchor='w')
            block(cell, value, height=14).pack(fill='x', pady=2)
            label(cell, value, TEXT, 9).pack(anchor='w')
        cell = block(bar)
        cell.pack(side='left', padx=(10,3))
        label(cell, 'Reference', MUTED, 9).pack(anchor='w')
        steps = block(cell)
        steps.pack(pady=2)
        for shade in ('00','40','77','BF','FF'):
            block(steps, '#'+shade*3, height=14, width=18).pack(side='left')
        label(cell, 'sRGB   ·   R  Hide', TEXT, 9).pack(anchor='w')
        # Tk widgets stay outside the renderer, depth buffer and saved PNG.
        bar.place(relx=.5, y=16, anchor='n')

    def release(self, event):
        # Dragging uses the editor's normal movement. A simple click hides
        # the help overlay without starting a color-region scan.
        self.e.drag = None
        self.e.finish_orbit()
        self.e.workspace.inspect.pressed = None
        self.hide_tip()
        return 'break'

    def escape(self, event):
        if self.active:
            return self.e.workspace.shortcut(event, self.toggle)

    def key(self, event):
        if not self.active or self.e.root.grab_current() is not None:
            return
        key = event.keysym.lower()
        if event.state & (0x4 | 0x8 | 0x20000):  # Ctrl or Alt on Windows
            return
        if key == 'escape':
            self.toggle()
        elif key == 'h':
            self.show_tip()
        elif key == 'r':
            self.hide_tip()
            if self.reference is None:
                self.refresh_reference()
            else:
                self.hide_reference()
        elif key in ('b','g'):
            scenes=self.e.workspace.scenes
            if key=='g':
                scenes.check_gray()
            elif not scenes.cycle(-1 if event.state & 1 else 1):
                self.show_tip(self.e.status.get(),2600)
                return 'break'
            self.show_tip(scenes.scene.settings['name'],900)
        elif key in ('1', '2', '3', '4'):
            self.preset(int(key) - 1)
        elif key == 'space':
            self.e.workspace.play()
            self.show_tip('Playing' if self.e.idle_playing.get() else 'Paused', 900)
        elif key == 'p':
            self.hide_tip()
            previous = self.e.status.get()
            self.e.workspace.scenes.save()
            if self.e.status.get() != previous:
                self.show_tip(self.e.status.get(), 2800)
        elif key == 'f4':
            self.toggle()
            self.e.workspace.page('Scene')
        elif key == 'tab':
            # Keep focus out of the hidden controls.
            pass
        else:
            return
        return 'break'

    def toggle(self):
        e = self.e
        root = e.root
        if e.closed or root.grab_current() is not None or e.workspace.picker:
            return
        if not self.active:
            if not e.apply_controls():
                return
            self.focus = root.focus_get()
            self.state = root.state()
            self.geometry = root.geometry()
            self.fullscreen = root.attributes('-fullscreen')
            e.workspace.inspect.clear()
            try:
                root.attributes('-fullscreen', True)
            except tk.TclError:
                e.status.set('Full screen is unavailable on this display.')
                return
            self.active = True
            e.workspace.set_chrome_visible(False)
            e.canvas.bindtags((self.tag, *e.canvas.bindtags()))
            e.canvas.focus_set()
            self.show_tip()
        else:
            self.active = False
            self.hide_tip()
            self.hide_reference()
            e.canvas.bindtags(tuple(tag for tag in e.canvas.bindtags() if tag != self.tag))
            root.attributes('-fullscreen', self.fullscreen)
            if self.state == 'normal':
                root.geometry(self.geometry)
            elif self.state == 'zoomed':
                root.state('zoomed')
            e.workspace.set_chrome_visible(True)
            if self.focus and self.focus.winfo_exists():
                self.focus.focus_set()
        e.drag = None
        e.workspace.inspect.pressed = None
        e.schedule_draw()
