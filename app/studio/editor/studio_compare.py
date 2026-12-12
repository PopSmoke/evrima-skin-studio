"""Inspect two versions without changing the live design, pose or camera."""
from collections import OrderedDict
from decimal import Decimal
from pathlib import Path
import copy
import json
import time
import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import Image, ImageTk
from skin_document import FORMAT, SLOTS, as_hex, normalize_json_whitespace
from studio_camera import preview_camera
from studio_inspect import auxiliary_material
from studio_workspace import BG, PANEL, SURFACE, EDGE, MINT, SELECT, TEXT, MUTED, WARM, ORDER
from studio_workspace import block, button, label, combo


def open_compare(editor, selected=None):
    if editor.closed or editor.root.grab_current() is not None or editor.workspace.picker:
        return
    editor.cancel_live_colors()
    if editor.apply_controls():
        return Comparison(editor, selected)


def open_library_transfer(editor, parent, source_doc):
    """Keep a library item read-only while previewing it on the open project."""
    if (editor.closed or editor.workspace.picker or editor.root.grab_current() != parent
            or editor.skin_library is None or editor.skin_library.window != parent):
        return
    # Library already committed the editor controls when it opened. Reapplying
    # them here could create a separate Undo step before any colors are chosen.
    source = copy.deepcopy(source_doc)
    editor.assets.validate_document(source)
    return Comparison(editor, source, library=editor.skin_library)


def versions(editor, current):
    rows = [('Current', current)]
    rows.extend((f'Snapshot {i}   ·   {row["name"]}', row['document'])
                for i, row in enumerate(editor.checkpoints, 1))
    for title, stack in [('Undo', editor.history), ('Redo', editor.redo_history)]:
        rows.extend((f'{title} {i}', d) for i, d in enumerate(reversed(stack), 1))
    original = copy.deepcopy(current)
    original.update(colors=copy.deepcopy(editor.assets.defaults(current['species'])),
                    default_eyes=True, extra_overrides={})
    rows.append(('Original colors', original))
    return rows


def changed_channels(a, b):
    # Two identical display chips may hide different alpha, negative or
    # over-range channels. Compare stored numbers before display conversion.
    return ''.join(c for c,x,y in zip('RGBA', a, b) if x != y)


def prepare(assets, doc):
    """Runs serially on the existing material worker, without Tk or OpenGL."""
    material = auxiliary_material(assets, doc, 512)
    shape = assets.shape(doc)
    return assets.mesh, material, shape['points']


class Comparison:
    def __init__(self, editor, selected, library=None):
        self.e = e = editor
        self.library = library
        self.applied = False
        parent = library.window if library else editor.root
        self.previous_focus = parent.focus_get() if library else None
        self.current = copy.deepcopy(e.doc)
        self.rows = ([('Current',self.current), ('Library',selected)] if library
                     else versions(e, self.current))
        self.locked = {k for k in ORDER if e.workspace.locks[k].get()}
        # Prefer the selected history row even when two snapshots have
        # identical values but represent different decisions by the author.
        right = next((i for i, (_, d) in enumerate(self.rows) if d is selected), None)
        if right is None:
            right = next((i for i, (_, d) in enumerate(self.rows) if d != self.current), len(self.rows)-1)
        self.playing = e.idle_playing.get()
        e.idle_playing.set(False)
        self.timer = self.future = self.region = None
        self.cache = OrderedDict()
        self.closed = False
        self.photos = [None, None]
        self.angles = {'Current': (e.yaw, e.pitch), 'Side': (-90, 6), 'Front': (0, 6),
                       'Three-quarter': (-40, 10), 'Rear': (180, 6), 'Above': (-90, 75)}
        self.window = w = tk.Toplevel(parent, bg=BG)
        w.withdraw()
        w.title('Skin Studio   /   Transfer colors' if library else 'Skin Studio   /   Compare versions')
        w.transient(parent)
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.close)
        self.panel = None
        self.imported = 0
        w.bind('<Escape>', lambda ev: self.panel.back() if self.panel else self.close())
        w.bind('<Destroy>', self.dispose)
        top = block(w, PANEL)
        top.pack(fill='x')
        self.title = label(top, 'Compare versions', TEXT, 14, True)
        self.title.pack(side='left', padx=14, pady=8)
        self.angle = tk.StringVar(w, 'Current')
        self.view = combo(top, self.angle, self.angles, self.change_angle, 14)
        self.view.pack(side='right', padx=(6,14))
        label(top, 'Angle', MUTED).pack(side='right')
        label(top, 'Same lighting   ·   Standard pose   ·   Fit each model', MUTED, 9).pack(side='left', padx=6)

        self.selectors, self.pictures, self.captions = [], [], []
        self.heads, self.preview_names = [], []
        frames = block(w)
        frames.pack(fill='x', padx=12, pady=(8, 0))
        width = max(400, min(560, (parent.winfo_width()-92)//2))
        height = max(142, min(int(width*.48), parent.winfo_height()-485))
        self.size = (width, height)
        self.options = options = []
        for title,doc in self.rows:
            name = ' '.join(doc["name"].split()) or 'Untitled'
            options.append((title if title.endswith('·   '+name) else f'{title}   /   {name}')[:84])
        for i, side in enumerate('AB'):
            box = block(frames)
            box.pack(side='left', padx=4)
            head = block(box)
            head.pack(fill='x', pady=(0,6))
            self.heads.append(head)
            self.preview_names.append(label(box, '', MINT, 11, True, width=1))
            label(head, side, MINT, 12, True).pack(side='left', padx=(2,10))
            button(head, 'Open project…', lambda index=i:self.open_project(index),
                   fg=MINT, size=9, py=3, px=6).pack(side='right', padx=(5,0))
            pick = combo(head, tk.StringVar(w), options, self.refresh, 1)
            pick.pack(side='left', fill='x', expand=True)
            pick.current(right if i else 0)
            self.selectors.append(pick)
            canvas = tk.Canvas(box, bg=PANEL, width=width, height=height, bd=0,
                               highlightthickness=1, highlightbackground=EDGE)
            canvas.pack()
            self.pictures.append(canvas)
            info = label(box, '', MUTED, 9, width=1)
            info.pack(fill='x', pady=(3,0))
            self.captions.append(info)

        self.standard = block(w)
        self.standard.pack(fill='x')
        bar = block(self.standard)
        bar.pack(fill='x', padx=16, pady=(7,4))
        self.count = label(bar, '', TEXT, 10, True)
        self.count.pack(side='left')
        label(bar, 'Select a region for raw values. Upper swatch A, lower swatch B.', MUTED, 9).pack(side='right')
        tiles = block(self.standard)
        tiles.pack(fill='x', padx=14)
        self.tiles = {}
        for i,k in enumerate(ORDER):
            tiles.columnconfigure(i, weight=1, uniform='region')
            tile = tk.Canvas(tiles, bg=PANEL, width=1, height=82, cursor='hand2', bd=0,
                             highlightthickness=1, highlightbackground=EDGE, highlightcolor=MINT, takefocus=True)
            tile.grid(row=0, column=i, sticky='ew', padx=2)
            for seq in ('<Button-1>', '<Return>', '<space>'):
                tile.bind(seq, lambda ev,key=k: self.choose(key))
            tile.bind('<Configure>', lambda ev,key=k: self.paint(key))
            self.tiles[k] = tile

        grid = block(self.standard)
        grid.pack(fill='x', padx=16, pady=(6,8))
        self.cells = []
        for j, title in enumerate(('Raw channel','Red','Green','Blue','Alpha')):
            if j:
                grid.columnconfigure(j, weight=1, uniform='value')
            label(grid, title, MUTED, 9).grid(row=0, column=j, sticky='w', padx=(0,10))
        for i,title in enumerate(('A','B','B − A')):
            label(grid, title, MINT if i==2 else TEXT, 9, True).grid(row=i+1, column=0, sticky='w')
            cells = []
            for j in range(4):
                value = tk.StringVar(w)
                # Read-only entries keep long raw values selectable and
                # horizontally scrollable even on the smallest supported window.
                inp = tk.Entry(grid, textvariable=value, width=1, font=('Consolas',9),
                               state='readonly', readonlybackground=BG, bd=0,
                               fg=MINT if i==2 else TEXT, selectbackground=SELECT)
                inp.grid(row=i+1, column=j+1, sticky='ew', padx=(0,6))
                cells.append(value)
            self.cells.append(cells)

        foot = block(self.standard, PANEL)
        foot.pack(fill='x')
        button(foot, 'Close', self.close).pack(side='right', padx=(0,14), pady=9)
        self.actions = []
        for i, side in enumerate('AB'):
            action = button(foot, 'Restore '+side, lambda index=i:self.restore(index), fg=BG, bg=MINT)
            self.actions.append(action)
        for action in reversed(self.actions):
            action.pack(side='right', padx=(0,6))
        self.transfer_button = button(foot, 'Transfer colors…', self.transfer, fg=MINT)
        self.transfer_button.pack(side='right',padx=(0,6))
        self.note = label(foot, '', MUTED, 9, height=2, wraplength=width+20)
        self.standard_note = self.note
        self.note.pack(side='left', padx=16)
        if library:
            # Start directly in transfer mode. The target always stays the
            # current project, even if both versions have the same title.
            self.docs = [self.current,selected]
            self.transfer()
        else:
            self.refresh()
        w.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width()-w.winfo_reqwidth())//2
        y = parent.winfo_rooty() + (parent.winfo_height()-w.winfo_reqheight())//2
        w.geometry(f'+{max(0,min(x,w.winfo_screenwidth()-w.winfo_reqwidth()))}'
                   f'+{max(0,min(y,w.winfo_screenheight()-w.winfo_reqheight()-55))}')
        w.deiconify()
        w.grab_set()
        if library:self.view.focus_set()
        else:self.selectors[1].focus_set()

    def open_project(self, index):
        """Read a comparison source without replacing the active project or its path."""
        path = filedialog.askopenfilename(parent=self.window, title='Choose an editable skin project',
                                          filetypes=[('Skin Studio project','*.json')])
        if not path:return
        try:
            if Path(path).stat().st_size > 1024*1024:
                raise ValueError('Project exceeds 1 MB.')
            text = Path(path).read_text(encoding='utf-8-sig')
            data = json.loads(normalize_json_whitespace(text))
            if not isinstance(data,dict) or data.get('format') != FORMAT:
                raise ValueError('Choose an editable Skin Studio project.')
            doc = self.e.assets.import_document(text,self.current)
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError) as error:
            messagebox.showerror('Cannot compare project',str(error),parent=self.window)
            return
        try:
            row = next(i for i,(_, d) in enumerate(self.rows) if d == doc)
        except StopIteration:
            self.imported += 1
            title = f'Project {self.imported}'
            row = len(self.rows)
            self.rows.append((title,doc))
            name = ' '.join(doc['name'].split()) or 'Untitled'
            self.options.append(f'{title}   /   {name}'[:84])
            for selector in self.selectors:selector.configure(values=self.options)
        self.selectors[index].current(row)
        self.refresh()
        self.note.configure(text='Project loaded for comparison. The active project is unchanged.')

    def transfer(self):
        if not self.panel:
            from studio_transfer import TransferPanel
            self.standard.pack_forget()
            self.title.configure(text='Transfer colors')
            for i, title in enumerate(('Current design', 'Transfer preview')):
                self.heads[i].pack_forget()
                self.preview_names[i].configure(text=title)
                self.preview_names[i].pack(before=self.pictures[i],fill='x',pady=(2,8))
            self.panel = TransferPanel(self)
            self.note = self.panel.note
            self.panel.refresh()
        return self.panel

    def change_angle(self):
        if self.panel:self.panel.refresh()
        else:self.refresh()

    def refresh(self):
        indexes = [selector.current() for selector in self.selectors]
        self.docs = [self.rows[index][1] for index in indexes]
        for i,d in enumerate(self.docs):
            self.actions[i].configure(state='normal' if d != self.current else 'disabled',
                                      bg=MINT if d != self.current else SURFACE)
        self.colors = [d['colors'] for d in self.docs]
        self.diffs = {k:changed_channels(self.colors[0][k], self.colors[1][k]) for k in ORDER}
        changed = [k for k in ORDER if self.diffs[k]]
        self.count.configure(text=f'{len(changed)} of 7 regions differ')
        self.choose(self.region if self.region in changed else next(iter(changed), 'b'))
        note = 'Restoring replaces the entire design in one Undo step and clears Redo.'
        if self.docs[0] == self.docs[1]:
            note = 'These designs match. Choose another version or create a snapshot in History.'
        self.note.configure(text=note, fg=MUTED)
        self.preview(self.docs,indexes)

    def preview(self,docs,tokens):
        # Both modes share the same serial material queue. A result is valid
        # only when the selection and camera still match its original job.
        self.failed = set()
        self.keys = [(token,self.angle.get()) for token in tokens]
        self.preview_docs = docs
        for i,d in enumerate(docs):
            eyes = 'Default eyes' if d['default_eyes'] else 'Custom eyes'
            self.captions[i].configure(text=f'{d["species"]}   ·   Pattern {d["pattern"]+1}   ·   '
                                       f'{"Female" if d["female"] else "Male"}   ·   {d["growth"]:.1%}   ·   {eyes}')
        for i,key in enumerate(self.keys):
            if key in self.cache:
                self.show(i, self.cache[key])
            else:
                self.message(i,'Preparing preview…')
        if self.timer is None:
            self.timer = self.window.after(65, self.poll)

    def choose(self, k):
        self.region = k
        for key in ORDER:
            self.paint(key)
        a,b = (c[k] for c in self.colors)
        for i,values in enumerate((a,b)):
            for cell, value in zip(self.cells[i], values):
                cell.set(repr(value))
        for cell,x,y in zip(self.cells[2],a,b):
            # A subtraction can exceed the float range even when both
            # endpoints are finite. Keep the exact stored rows above.
            if x == y:
                cell.set('—')
            else:
                cell.set(f'{Decimal(y)-Decimal(x):+.6g}')

    def paint(self,k):
        if not hasattr(self,'diffs'):return
        tile = self.tiles[k]
        active = k == self.region
        tile.configure(bg=SELECT if active else PANEL, highlightbackground=MINT if active else EDGE)
        tile.delete('all')
        width = tile.winfo_width()-2
        tile.create_text(width/2,12,text=SLOTS[k][0],fill=MINT if active else TEXT,font=('Segoe UI',9))
        for i,c in enumerate(self.colors):
            tile.create_rectangle(6,24+i*17,width-4,39+i*17,fill=as_hex(c[k]),outline='')
        detail = self.diffs[k] or 'Same'
        if k in self.locked:detail += '  ·  Locked'
        tile.create_text(width/2,69,text=detail,fill=MINT if self.diffs[k] else MUTED,font=('Segoe UI',8))

    def message(self,i,text):
        panel=self.pictures[i]
        panel.delete('all')
        panel.create_text(self.size[0]/2,self.size[1]/2,text=text,fill=MUTED,
                          font=('Segoe UI',10),width=self.size[0]-32)

    def show(self,i,image):
        self.photos[i] = ImageTk.PhotoImage(image, master=self.window)
        self.pictures[i].delete('all')
        self.pictures[i].create_image(1,1,anchor='nw',image=self.photos[i])

    def poll(self):
        """One worker job at a time. Ignore stale results after a selection change."""
        self.timer = None
        if self.closed or self.e.closed:return
        if self.future is not None and self.future.done():
            future,self.future = self.future,None
            if self.job in self.keys:
                try:
                    mesh, material, points = future.result()
                    size = tuple(n*2 for n in self.size)
                    camera = preview_camera(points, points, *self.angles[self.job[1]], *size, .91)
                    image = self.e.scene.render(self.e.renderer,mesh,material,points,camera,size,cache=False)
                    image = image.resize(self.size, Image.Resampling.LANCZOS)
                    self.cache[self.job] = image
                    if len(self.cache)>8:self.cache.popitem(last=False)
                except Exception as error:
                    image = None
                    self.failed.add(self.job)
                    self.note.configure(text='Preview unavailable. '+str(error), fg=WARM)
                for i,key in enumerate(self.keys):
                    if key == self.job:
                        if image is not None:self.show(i,image)
                        else:self.message(i,'Unable to draw this version.')
        if self.future is None:
            for i,key in enumerate(self.keys):
                if key not in self.cache and key not in self.failed:
                    self.job = key
                    self.future = self.e.pool.submit(prepare, self.e.assets, self.preview_docs[i])
                    break
        if self.future is not None:
            self.timer = self.window.after(16,self.poll)
        elif self.panel and not self.failed:
            self.panel.ready()

    def restore(self,i):
        e = self.e
        doc = self.docs[i]
        if doc == self.current:return
        if e.doc != self.current:
            self.note.configure(text='The design has changed. Reopen Compare versions.',fg=WARM)
            return
        affected = [SLOTS[k][0] for k in ORDER if k in self.locked and
                    (doc['colors'][k]!=self.current['colors'][k] or
                     (k=='e' and doc['default_eyes']!=self.current['default_eyes']))]
        if affected and not messagebox.askyesno('Restore locked colors?',
                'This version replaces locked regions including '+', '.join(affected)+'.\n\n'
                'Restore the entire design? Undo returns to your current version.',
                parent=self.window,default='no'):
            return
        e.commit(doc,show_design=True)
        self.close()

    def dispose(self,ev):
        if ev.widget is not self.window:return
        self.closed = True
        self.panel = None
        if self.timer is not None:self.window.after_cancel(self.timer)
        if self.future is not None:self.future.cancel()
        self.future = self.timer = None
        self.photos.clear()
        self.cache.clear()
        if self.playing and not self.e.closed:
            self.e.idle_last = time.monotonic()
            self.e.idle_playing.set(True)

    def close(self):
        if not self.closed:
            self.window.grab_release()
            self.window.destroy()
            if self.library and not self.library.closed and not self.e.closed:
                parent = self.library.window
                parent.grab_set()
                focus = self.previous_focus
                if not focus or not focus.winfo_exists() or focus.winfo_toplevel() != parent:
                    focus = parent
                focus.focus_set()
