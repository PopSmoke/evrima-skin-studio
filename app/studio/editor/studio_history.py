"""Browse real undo states and persist chosen versions as Studio checkpoints."""
from collections import OrderedDict
import copy
from pathlib import Path
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import uuid

from PIL import Image, ImageTk
from skin_checkpoints import LIMIT, MAX_BYTES, add, decode, encode
from skin_document import SLOTS, as_hex
from skin_workflow import write_json
from skin_workflow_ui import output_dir
from studio_preview import PreviewRequest
from studio_workspace import BG, PANEL, TEXT, MUTED, MINT, EDGE, SELECT, SURFACE, WARM, ORDER
from studio_workspace import block, button, field, label


def open_history(editor):
    if editor.closed or editor.root.grab_current() is not None or editor.workspace.picker:
        return
    editor.cancel_live_colors()
    if editor.apply_controls():
        return History(editor)


def merge(editor, incoming):
    """Build the entire new set before touching the editor's shared checkpoints."""
    rows = copy.deepcopy(editor.checkpoints)
    by_name = {r['name'].casefold(): r for r in rows}
    for row in incoming:
        editor.assets.validate_document(row['document'])
        prior = by_name.get(row['name'].casefold())
        if prior:
            if prior['document'] != row['document']:
                raise ValueError('A different snapshot has the same name. No changes made.')
            continue
        # Sets from other sessions can reuse an ID. Names carry the user's
        # intent, while internal checkpoint IDs are local to this collection.
        rows.append(dict(row, id=uuid.uuid4().hex))
    encode(rows)
    return rows


def summary(current, design):
    changed = [SLOTS[k][0] for k in ORDER if current['colors'][k] != design['colors'][k]]
    if len(changed) > 2:
        changed = [f'{len(changed)} colors']
    for key, title in [('species', 'species'), ('pattern', 'pattern'), ('female', 'sex'),
                       ('growth', 'growth'), ('variation', 'variation'), ('prime', 'prime'),
                       ('default_eyes', 'eye mode'), ('extra_overrides', 'overrides')]:
        if current.get(key) != design.get(key):
            changed.append(title)
    if not changed and current != design:
        return 'Name or project details differ'
    return 'Changed  ·  ' + ', '.join(changed) if changed else 'Matches your current design'


class History:
    def __init__(self, editor):
        self.editor = e = editor
        self.current = copy.deepcopy(e.doc)
        # The redo stack pops from the end. Display each side nearest first.
        # Only selected entries get rendered and only eight previews stay hot.
        self.timeline = [('Current', self.current)]
        for title, stack in [('Undo', e.history), ('Redo', e.redo_history)]:
            self.timeline.extend((f'{title} {i}', d) for i, d in enumerate(reversed(stack), 1))
        self.cache = OrderedDict()
        self.request = PreviewRequest(e, self.received, self.failed)
        self.playing = e.idle_playing.get()
        e.idle_playing.set(False)
        self.is_set = False
        self.index = 0
        self.photo = None
        self.closed = False
        self.window = w = tk.Toplevel(e.root, bg=BG)
        w.withdraw()
        w.title('Skin Studio  ·  Design history')
        w.transient(e.root)
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Escape>', lambda ev: self.close())
        w.bind('<Control-s>', lambda ev: self.save_set())
        w.bind('<Destroy>', self.disposed)
        top = block(w, PANEL)
        top.pack(fill='x')
        label(top, 'Design history', TEXT, 15, True).pack(side='left', padx=16, pady=12)
        self.save = button(top, 'Save set…', self.save_set, fg=MINT)
        self.save.pack(side='right', padx=(5, 14))
        button(top, 'Open set…', self.load_set).pack(side='right')
        label(top, 'Snapshot files', MUTED, 9).pack(side='right', padx=10)

        bottom = block(w, PANEL)
        bottom.pack(side='bottom', fill='x')
        self.restore = button(bottom, 'Restore version', self.apply, bg=MINT, fg=BG)
        self.restore.pack(side='right', padx=(6, 14), pady=12)
        button(bottom, 'Close', self.close).pack(side='right')
        self.compare_button = button(bottom, 'Compare', self.compare, fg=MINT)
        self.compare_button.pack(side='right', padx=6)
        self.message = label(bottom, '', MUTED, 9, wraplength=460, height=2)
        self.message.pack(side='left', padx=14)

        left = block(w)
        left.pack(side='left', fill='y', padx=14, pady=12)
        self.tabs = []
        top = block(left)
        top.pack(fill='x', pady=(0, 7))
        for i, text in enumerate(('Timeline', 'Snapshots')):
            action = button(top, text, lambda mode=i: self.switch(bool(mode)), px=7, py=4)
            action.pack(side='left', expand=True, fill='x', padx=(0,3))
            self.tabs.append(action)
        listbox = block(left)
        listbox.pack(fill='both', expand=True)
        self.listing = c = tk.Canvas(listbox, bg=BG, bd=0, highlightthickness=1,
                                     highlightbackground=EDGE, highlightcolor=MINT, width=260,
                                     height=345, takefocus=True, cursor='hand2')
        c.pack(side='left', fill='y')
        bar = ttk.Scrollbar(listbox, orient='vertical', command=c.yview, style='Studio.Vertical.TScrollbar')
        bar.pack(side='right', fill='y')
        c.configure(yscrollcommand=bar.set)
        c.bind('<Button-1>', self.click)
        c.bind('<MouseWheel>', lambda ev: c.yview_scroll(-1 if ev.delta > 0 else 1, 'units'))
        for key, jump in [('Up', -1), ('Down', 1), ('Home', -100), ('End', 100)]:
            c.bind('<'+key+'>', lambda ev, step=jump: self.select(self.index+step))
        self.remove_button = button(left, 'Remove snapshot', self.remove, py=3)
        self.remove_button.pack(fill='x', pady=(6,0))

        right = block(w)
        right.pack(side='left', padx=(0,14), pady=12)
        self.title = label(right, '', TEXT, 12, True, width=1)
        self.title.pack(fill='x')
        self.details = label(right, '', MUTED, 9, width=1)
        self.details.pack(fill='x', pady=(2, 7))
        self.preview = tk.Canvas(right, bg=BG, width=514, height=228, bd=0,
                                 highlightthickness=1, highlightbackground=EDGE)
        self.preview.pack()
        self.swatches = tk.Canvas(right, bg=BG, width=514, height=32, bd=0, highlightthickness=0)
        self.swatches.pack(pady=(7,0))
        self.diff = label(right, '', MUTED, 9, width=1, height=2, wraplength=505)
        self.diff.pack(fill='x')
        row = block(right)
        row.pack(fill='x')
        self.name = tk.StringVar(w)
        self.entry = field(row, self.name, 19)
        self.entry.pack(side='left', expand=True, fill='x', ipady=2)
        self.entry.bind('<Return>', lambda ev: self.capture())
        self.keep = button(row, 'Add snapshot', self.capture, fg=MINT)
        self.keep.pack(side='right', padx=(7,0))
        label(right, 'Snapshots stay in this session until saved. Save set keeps them after closing Studio.',
              MUTED, 9, wraplength=510).pack(fill='x', pady=(6,0))
        self.switch(False)
        w.update_idletasks()
        x = e.root.winfo_rootx() + (e.root.winfo_width()-w.winfo_reqwidth())//2
        y = e.root.winfo_rooty() + (e.root.winfo_height()-w.winfo_reqheight())//2
        w.geometry(f'+{max(0,min(x,w.winfo_screenwidth()-w.winfo_reqwidth()))}'
                   f'+{max(0,min(y,w.winfo_screenheight()-w.winfo_reqheight()-50))}')
        w.deiconify()
        w.grab_set()
        c.focus_set()

    def switch(self, is_set, index=0):
        self.is_set = is_set
        rows = self.editor.checkpoints
        self.entries = [(r['name'], r['document']) for r in rows] if is_set else self.timeline
        self.tabs[1].configure(text=f'Snapshots  {len(rows)}/{LIMIT}')
        for i, widget in enumerate(self.tabs):
            widget.configure(bg=SELECT if i == is_set else SURFACE, fg=MINT if i == is_set else TEXT)
        self.save.configure(state='normal' if rows else 'disabled')
        self.remove_button.configure(state='normal' if is_set and rows else 'disabled')
        self.listing.yview_moveto(0)
        self.select(index)

    def click(self, ev):
        self.listing.focus_set()
        index = int(self.listing.canvasy(ev.y) // 62)
        if 0 <= index < len(self.entries):
            self.select(index)

    def paint_list(self):
        c = self.listing
        c.delete('all')
        total = max(1, len(self.entries)*62)
        c.configure(scrollregion=(0,0,260,total))
        if not self.entries:
            c.create_text(130, 72, text='No snapshots yet.\nSelect a timeline entry, name it\nand choose Add snapshot.',
                          fill=MUTED, font=('Segoe UI',10), justify='center')
        for i, (title, doc) in enumerate(self.entries):
            y = 62*i
            active = i == self.index
            c.create_rectangle(1,y+1,259,y+60, fill=SELECT if active else PANEL, outline=MINT if active else BG)
            name = title if self.is_set else f'{title}   ·   {doc["species"]}'
            note = doc['species'] if self.is_set else (doc['name'].strip() or 'Untitled')
            for line, text, color in [(14, name, MINT if active else TEXT), (33, note, MUTED)]:
                text = ' '.join(text.split())
                if len(text)>25:text=text[:24]+'…'
                c.create_text(10, y+line, anchor='w', text=text, fill=color, font=('Segoe UI',9))
            for j, key in enumerate(ORDER):
                x=10+34*j
                c.create_rectangle(x, y+45, x+33, y+53, fill=as_hex(doc['colors'][key]), outline='')
        if self.entries:
            start = self.index*62
            top, bottom = c.yview()
            if start < top*total:
                c.yview_moveto(start/total)
            elif start+62 > bottom*total:
                c.yview_moveto((start+62)/total - (bottom-top))

    def select(self, index):
        self.request.invalidate()
        self.compare_button.configure(state='normal' if self.entries else 'disabled')
        self.index = max(0, min(index,len(self.entries)-1))
        self.paint_list()
        self.preview.delete('all')
        self.photo = None
        self.swatches.delete('all')
        if not self.entries:
            for widget in (self.restore, self.keep, self.entry): widget.configure(state='disabled')
            for widget in (self.title, self.details, self.diff):widget.configure(text='')
            self.name.set('')
            self.message.configure(text='Open an existing set or return to Timeline.', fg=MUTED)
            return
        title, doc = self.entries[self.index]
        self.title.configure(text=' '.join((doc['name'] or 'Untitled skin').split()))
        self.details.configure(text=f'{doc["species"]}   ·   Pattern {doc["pattern"]+1}   ·   '
                               f'{"Female" if doc["female"] else "Male"}   ·   {doc["growth"]:.1%} growth')
        self.diff.configure(text=summary(self.current, doc))
        self.restore.configure(state='disabled' if doc == self.current else 'normal')
        for widget in (self.keep, self.entry):
            widget.configure(state='disabled' if len(self.editor.checkpoints)>=LIMIT else 'normal')
        for j, key in enumerate(ORDER):
            x = 74*j
            self.swatches.create_rectangle(x,0,x+70,13,fill=as_hex(doc['colors'][key]),outline='')
            self.swatches.create_text(x+35,23,text=SLOTS[key][0],fill=MUTED,font=('Segoe UI',8))
        taken = {r['name'].casefold() for r in self.editor.checkpoints}
        base = (' '.join(doc['name'].split()) or 'Untitled')[:68]
        self.name.set(next(f'{base} {i}' for i in range(1,LIMIT+2) if f'{base} {i}'.casefold() not in taken))
        self.message.configure(text=('Restore creates one Undo step and clears Redo.' if doc!=self.current else
                                     'Select a version to preview it. Browsing keeps your design unchanged.'),fg=MUTED)
        self.preview.create_text(257,114,text='Preparing preview…',fill=MUTED,font=('Segoe UI',10))
        # Rows stay alive during this request. Cache hits also check identity
        # because deleting or merging a set may replace any previous row.
        cached = self.cache.get(id(doc))
        if cached and cached[0] is doc:
            self.received(cached[1])
        else:
            self.request.request(copy.deepcopy(doc), delay=75)

    def received(self, image):
        doc = self.entries[self.index][1]
        if image.size != (514,228):
            image = image.resize((514,228),Image.Resampling.LANCZOS)
        self.cache[id(doc)] = (doc, image)
        self.cache.move_to_end(id(doc))
        if len(self.cache)>8:self.cache.popitem(last=False)
        self.preview.delete('all')
        self.photo = ImageTk.PhotoImage(image, master=self.window)
        self.preview.create_image(257,114,image=self.photo)

    def failed(self, detail):
        self.preview.delete('all')
        self.preview.create_text(257,114,text='Preview unavailable. '+detail,fill=WARM,width=475,
                                 font=('Segoe UI',10))

    def capture(self):
        if not self.entries:return
        try:
            doc = self.entries[self.index][1]
            rows = add(self.editor.checkpoints, self.name.get(), doc)
            # Snapshot labels are independent of project names. Preserve even
            # the title, so restoring a snapshot round-trips the whole design.
            rows[-1]['document']['name'] = doc['name']
            encode(rows)
            self.editor.checkpoints = rows
            self.switch(True,len(rows)-1)
            self.message.configure(text='Snapshot added. Save set to keep it after closing Studio.',fg=MINT)
        except ValueError as error:self.message.configure(text=str(error),fg=WARM)

    def remove(self):
        if not self.is_set or not self.entries:return
        if messagebox.askyesno('Remove snapshot', 'Remove this snapshot from the session? Saved files stay unchanged.',
                               parent=self.window):
            self.editor.checkpoints.pop(self.index)
            self.switch(True,self.index)

    def save_set(self):
        e = self.editor
        if not e.checkpoints:return
        path = filedialog.asksaveasfilename(parent=self.window, title='Save snapshot set',
            initialdir=output_dir(e), initialfile='Skin snapshots.json', defaultextension='.json',
            filetypes=[('Checkpoint set','*.json')])
        if not path:return
        try:
            target = Path(path).resolve()
            if target.suffix.lower()!='.json' or any(p and target==Path(p).resolve() for p in
                (e.preferences_path,e.recovery.path,e.library_path,e.path,e.presets_path)):
                raise ValueError('Choose a separate JSON file for snapshots.')
            write_json(target,encode(e.checkpoints))
            self.message.configure(text='Saved '+target.name,fg=MINT)
        except (ValueError,OSError,RuntimeError) as error:self.message.configure(text=str(error),fg=WARM)

    def load_set(self):
        path = filedialog.askopenfilename(parent=self.window, title='Open snapshot set',
            initialdir=output_dir(self.editor), filetypes=[('Checkpoint set','*.json')])
        if not path:return
        try:
            if Path(path).stat().st_size>MAX_BYTES:raise ValueError('Snapshot set exceeds 2 MB.')
            rows = merge(self.editor,decode(Path(path).read_text(encoding='utf-8-sig')))
            count = len(rows)-len(self.editor.checkpoints)
            self.editor.checkpoints = rows
            self.switch(True,len(rows)-count if count else 0)
            noun = 'snapshot' if count == 1 else 'snapshots'
            self.message.configure(text=f'Added {count} {noun}. Existing versions were kept.',fg=MINT)
        except (ValueError,OSError,TypeError,KeyError,OverflowError,RecursionError) as error:
            self.message.configure(text=str(error),fg=WARM)

    def compare(self):
        if not self.entries:return
        from studio_compare import open_compare
        selected = self.entries[self.index][1]
        self.close()
        return open_compare(self.editor, selected)

    def apply(self):
        if not self.entries:return
        doc = self.entries[self.index][1]
        if doc==self.current:return
        if self.editor.doc!=self.current:
            self.message.configure(text='The design changed. Reopen history to continue.',fg=WARM)
            return
        self.editor.commit(doc, show_design=True)
        self.close()

    def disposed(self, ev):
        if ev.widget is not self.window:return
        self.closed=True
        self.request.close()
        self.cache.clear()
        self.photo=None
        if self.playing and not self.editor.closed:
            self.editor.idle_last = time.monotonic()
            self.editor.idle_playing.set(True)

    def close(self):
        if not self.closed:
            self.window.grab_release()
            self.window.destroy()
