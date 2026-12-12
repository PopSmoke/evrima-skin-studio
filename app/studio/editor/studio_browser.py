"""Preview portable compositions on a held animal. No persistent path history."""
import copy
import math
import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog

from PIL import Image, ImageTk

from studio_cinema import finish
from studio_composition import EXTENSION, FORMATS, Frame, pose_points, read, validate
from studio_inspect import auxiliary_material
from studio_presets import builtins
from studio_scene import Scene
from studio_workspace import BG, PANEL, SURFACE, SELECT, EDGE, TEXT, MINT, MUTED, WARM
from studio_workspace import block, button, field, label


PAGE = 6


def local_files(folder):
    """List direct children only. Read the actual data one visible card at a time."""
    with os.scandir(folder) as files:
        names = [f.name for f in files if f.name.lower().endswith(EXTENSION)
                 and f.is_file(follow_symlinks=False)]
    return [dict(name=name[:-len(EXTENSION)] or 'Untitled', path=folder/name)
            for name in sorted(names, key=str.casefold)]


def prepare(row):
    data = read(row['path']) if 'path' in row else validate(row['data'])
    scene = Scene()
    scene.configure(**data['setup']['scene'])
    scene.smooth = data['smooth']
    return data, scene


def subject(assets, idles, doc):
    # Batch can preview a different species from the active editor. One
    # auxiliary material serves every card without changing the main texture.
    material = auxiliary_material(assets, doc, 512)
    mesh = assets.mesh
    shape = assets.shape(doc)
    species = doc['species']
    clip = idles.load(species, mesh, assets.profiles[species]['mesh']['sha256'])
    return mesh, material, shape, clip


def open_browser(editor, parent, callback, doc=None):
    if editor.closed or parent.grab_current() != parent:
        return
    return Browser(editor, parent, callback, doc)


class Browser:
    def __init__(self, editor, parent, callback, doc):
        self.e, self.parent, self.callback = editor, parent, callback
        self.closed = False
        self.folder = self.future = self.timer = self.search_timer = None
        self.page = self.selected = 0
        self.rows = self.visible = []
        self.data, self.images, self.failed = {}, {}, {}
        self.model = None
        self.model_task = None
        if doc is None:
            doc = editor.render_document
            self.model = editor.render_mesh, editor.material, editor.render_shape, editor.render_idle
        else:
            self.model_task = editor.pool.submit(subject, editor.assets, editor.idles, copy.deepcopy(doc))

        self.window = w = tk.Toplevel(parent, bg=BG)
        w.withdraw()
        w.title('Skin Studio  /  Composition presets')
        w.transient(parent)
        width = min(1100, max(860, parent.winfo_width()), w.winfo_screenwidth()-40)
        height = min(780, max(558, parent.winfo_height()), w.winfo_screenheight()-80)
        x = min(w.winfo_screenwidth()-width, parent.winfo_rootx() + (parent.winfo_width()-width)//2)
        y = min(w.winfo_screenheight()-height-52, parent.winfo_rooty() + (parent.winfo_height()-height)//2)
        w.geometry(f'{width}x{height}+{max(0,x)}+{max(0,y)}')
        w.resizable(False,False)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Destroy>', self.dispose)
        w.bind('<Escape>', lambda ev:self.close())
        w.bind('<Return>', lambda ev:self.apply())
        w.bind('<Prior>', lambda ev:self.turn(-1))
        w.bind('<Next>', lambda ev:self.turn(1))
        w.bind('<F5>', lambda ev:self.refresh())
        w.bind('<Control-f>', lambda ev:self.search.focus_set())

        top = block(w,PANEL)
        top.pack(fill='x')
        label(top,'Composition presets',TEXT,14,True).pack(side='left',padx=(16,12),pady=10)
        label(top,doc['species'],MINT,11).pack(side='left')
        label(top,'Preview detail   ·   Apply for full quality',MUTED,9).pack(side='right',padx=16)
        bar=block(w)
        bar.pack(fill='x',padx=14,pady=10)
        self.builtin_button=button(bar,'Built-in',self.show_builtins,py=4)
        self.builtin_button.pack(side='left')
        self.folder_button=button(bar,'Choose folder…',self.choose_folder,py=4)
        self.folder_button.pack(side='left',padx=5)
        self.refresh_button=button(bar,'Refresh',self.refresh,py=4)
        self.refresh_button.pack(side='left')
        self.query=tk.StringVar(w)
        self.search=field(bar,self.query,19)
        self.search.pack(side='right')
        self.filter_text=''
        self.query_trace=self.query.trace_add('write',self.filter_changed)
        label(bar,'Search',MUTED,10).pack(side='right',padx=7)
        self.source=label(bar,'',MINT,9,width=1)
        self.source.pack(side='left',fill='x',expand=True,padx=12)

        foot=block(w,PANEL)
        foot.pack(side='bottom',fill='x')
        self.apply_button=button(foot,'Apply preset',self.apply,bg=MINT,fg=BG,state='disabled')
        self.apply_button.pack(side='right',padx=(0,14),pady=10)
        button(foot,'Cancel',self.close).pack(side='right',padx=8)
        self.note=label(foot,'',MUTED,10,width=1,height=2,wraplength=width-295)
        self.note.pack(side='left',fill='x',expand=True,padx=16)
        nav=block(w)
        nav.pack(side='bottom',fill='x',padx=14,pady=8)
        self.total=label(nav,'',MUTED,9)
        self.total.pack(side='left')
        self.next_button=button(nav,'Next  ›',lambda:self.turn(1),py=3,px=12)
        self.next_button.pack(side='right')
        self.page_label=label(nav,'',TEXT,10)
        self.page_label.pack(side='right',padx=12)
        self.prev_button=button(nav,'‹  Previous',lambda:self.turn(-1),py=3,px=12)
        self.prev_button.pack(side='right')
        self.body=body=block(w)
        body.pack(fill='both',expand=True,padx=10)
        self.empty=label(body,'',MUTED,11)
        self.empty.configure(anchor='center',justify='center')
        for col in range(3):body.columnconfigure(col,weight=1,uniform='card')
        for row in range(2):body.rowconfigure(row,weight=1,uniform='card')
        self.cards=[]
        for i in range(PAGE):
            tile=tk.Canvas(body,width=1,height=1,bg=PANEL,highlightthickness=1,
                           highlightbackground=EDGE,highlightcolor=MINT,bd=0,
                           takefocus=True,cursor='hand2')
            tile.grid(row=i//3,column=i%3,sticky='nsew',padx=4,pady=4)
            tile.bind('<Button-1>',lambda ev,n=i:self.select(n,True))
            tile.bind('<Double-Button-1>',lambda ev,n=i:self.apply(n))
            tile.bind('<FocusIn>',lambda ev,n=i:self.select(n))
            tile.bind('<space>',lambda ev,n=i:self.apply(n))
            for seq,delta in (('Left',-1),('Right',1),('Up',-3),('Down',3)):
                tile.bind('<'+seq+'>',lambda ev,d=delta:self.select(self.selected+d,True))
            self.cards.append(tile)
        w.deiconify()
        w.grab_set()
        w.update_idletasks()
        self.show_builtins()
        self.cards[0].focus_set()

    def abandon(self):
        # Switching folders, pages or filters invalidates the old callback
        # even when a running file read cannot be interrupted immediately.
        if self.future is not None:self.future.cancel()
        for timer in (self.timer,self.search_timer):
            if timer is not None:self.window.after_cancel(timer)
        self.timer=self.search_timer=self.future=None
        self.data.clear()
        self.images.clear()
        self.failed.clear()
        if not self.closed:
            self.apply_button.configure(state='disabled')

    def show_builtins(self):
        self.folder=None
        self.query.set('')
        self.refresh()

    def choose_folder(self):
        path=filedialog.askdirectory(parent=self.window,title='Choose a folder of .composition.json files',
                                     mustexist=True,initialdir=str(self.folder) if self.folder else None)
        if path:
            self.folder=Path(path)
            self.query.set('')
            self.refresh()

    def refresh(self):
        self.abandon()
        self.page=0
        local=self.folder is not None
        self.builtin_button.configure(bg=SURFACE if local else SELECT,fg=TEXT if local else MINT)
        self.folder_button.configure(bg=SELECT if local else SURFACE,fg=MINT if local else TEXT)
        self.source.configure(text=(self.folder.name or self.folder.drive) if local else 'Studio collection')
        if not local:
            self.rows=builtins()
            self.show_page()
            return
        self.rows=[]
        self.show_page('Looking for compositions…')
        self.search.configure(state='disabled')
        self.future=self.e.pool.submit(local_files,self.folder)
        self.timer=self.window.after(16,self.found)

    def found(self):
        if not self.future.done():
            self.timer=self.window.after(20,self.found)
            return
        task,self.future,self.timer=self.future,None,None
        self.search.configure(state='normal')
        try:
            self.rows=task.result()
        except OSError:
            self.show_page('Folder unavailable. Choose another folder or refresh.')
            return
        self.show_page()

    def filter_changed(self,*_):
        if self.query.get()==self.filter_text:return
        self.page=0
        self.abandon()
        self.search_timer=self.window.after(110,self.show_page)

    def turn(self,step):
        if 0<=self.page+step<self.pages:
            self.page+=step
            self.show_page()

    def show_page(self,empty_message=None):
        self.abandon()
        self.search.configure(state='normal')
        self.filter_text=self.query.get()
        query=self.filter_text.casefold().strip()
        hits=[row for row in self.rows if query in row['name'].casefold()]
        self.pages=max(1,math.ceil(len(hits)/PAGE))
        self.page=min(self.pages-1,self.page)
        self.page_label.configure(text=f'{self.page+1} / {self.pages}')
        self.total.configure(text=f'{len(hits)} preset' + ('s' if len(hits)!=1 else ''))
        self.prev_button.configure(state='normal' if self.page else 'disabled')
        self.next_button.configure(state='normal' if self.page+1<self.pages else 'disabled')
        self.visible=hits[self.page*PAGE:(self.page+1)*PAGE]
        self.selected=0
        for i,card in enumerate(self.cards):
            if i<len(self.visible):
                card.grid()
                self.paint(i)
            else:
                card.grid_remove()
        if not self.visible:
            fallback='No matching names.' if self.rows else 'No .composition.json files here.\nChoose another folder or try Built-in.'
            self.empty.configure(text=empty_message or fallback)
            self.empty.place(relx=.5,rely=.5,anchor='center')
            self.note.configure(text='Browse saved compositions without changing your design.',fg=MUTED)
            return
        self.empty.place_forget()
        self.describe()
        self.timer=self.window.after(20,self.next_preview)

    def next_preview(self):
        self.timer=None
        if self.model_task is not None:
            if not self.model_task.done():
                self.timer=self.window.after(30,self.next_preview)
                return
            task,self.model_task=self.model_task,None
            try:self.model=task.result()
            except Exception:
                self.model=None
        todo=[i for i in range(len(self.visible)) if i not in self.failed and i not in self.data]
        if todo:
            i=self.selected if self.selected in todo else todo[0]
            self.future=self.e.pool.submit(prepare,self.visible[i])
            self.timer=self.window.after(12,self.draw_one,i)

    def draw_one(self,i):
        if not self.future.done():
            self.timer=self.window.after(18,self.draw_one,i)
            return
        task,self.future,self.timer=self.future,None,None
        try:
            data,scene=task.result()
            if self.model is None:raise RuntimeError('No preview subject')
            mesh,material,shape,clip=self.model
            points=pose_points(shape,clip,data['pose'])
            frame=Frame(scene,points,material,mesh,data['setup'])
            # Use the saved aspect and crop. Restrict GL to the Tk thread and
            # one visible card per turn; never retain source plates or frames.
            size=tuple(n//3 for n in FORMATS[data['frame']])
            raw=frame.shoot(self.e.renderer,size,data['zoom'],data['shift'])
            picture=finish(raw,data['look'],data['vignette'])
            w,h=self.dimensions(i)
            picture.thumbnail((w,h-54),Image.Resampling.LANCZOS)
            self.images[i]=ImageTk.PhotoImage(picture,master=self.window)
            self.data[i]=data
        except FileNotFoundError:
            self.failed[i]='File missing. Refresh this folder.'
        except (ValueError,KeyError,TypeError,RecursionError,OverflowError,OSError):
            self.failed[i]='Unreadable composition or missing scenery.'
        except RuntimeError:
            self.failed[i]='Unable to render this preview.'
        self.paint(i)
        if i==self.selected:self.describe()
        self.next_preview()

    def dimensions(self,i):
        card=self.cards[i]
        return card.winfo_width()-2,card.winfo_height()-2

    def paint(self,i):
        card=self.cards[i]
        card.delete('all')
        active=self.selected==i
        w,h=self.dimensions(i)
        card.configure(bg=SELECT if active else PANEL,highlightbackground=MINT if active else EDGE)
        card.create_rectangle(0,0,w,h-54,fill='#0b131b',outline='')
        if i in self.images:
            card.create_image(w//2,(h-54)//2,image=self.images[i])
        else:
            card.create_text(w//2,(h-54)//2,text='Unavailable' if i in self.failed else 'Preparing…',
                             font=('Segoe UI',10),fill=WARM if i in self.failed else MUTED)
        name=self.visible[i]['name']
        cap=max(12,(w-45)//9)
        card.create_text(12,h-37,text=name if len(name)<=cap else name[:cap-1]+'…',
                         font=('Segoe UI',10,'bold'),fill=MINT if active else TEXT,anchor='w')
        if active:card.create_text(w-17,h-37,text='✓',font=('Segoe UI',10,'bold'),fill=MINT)
        if i in self.data:
            data=self.data[i]
            caption=f"{data['frame'].split()[0]}    ·    {data['setup']['scene']['name']}    ·    {data['look']}"
        else:caption='Check file' if i in self.failed else 'Composition'
        card.create_text(12,h-16,text=caption,fill=MUTED,font=('Segoe UI',9),anchor='w')

    def select(self,i,focus=False):
        if not 0<=i<len(self.visible):return
        old,self.selected=self.selected,i
        self.paint(old)
        self.paint(i)
        self.describe()
        if focus:self.cards[i].focus_set()

    def describe(self):
        i=self.selected
        name=self.visible[i]['name']
        if i in self.data:
            data=self.data[i]
            width,height=FORMATS[data['frame']]
            self.note.configure(text=f"{name[:56]}   ·   {width} × {height}   ·   {data['zoom']}% zoom",fg=TEXT)
        else:
            self.note.configure(text=self.failed.get(i,'Preparing preview…'),fg=WARM if i in self.failed else MUTED)
        self.apply_button.configure(state='normal' if i in self.data else 'disabled')

    def apply(self,index=None):
        if index is not None:self.select(index)
        i=self.selected
        if self.closed or i not in self.data:return
        row=self.visible[i]
        data=self.data[i]
        if 'path' in row:
            try:
                if read(row['path'])!=data:
                    self.refresh()
                    self.note.configure(text='The composition changed. Review the new preview.',fg=WARM)
                    return
            except (ValueError,TypeError,OSError,RecursionError,OverflowError):
                self.failed[i]='File missing or changed. Refresh this folder.'
                self.data.pop(i)
                self.images.pop(i)
                self.paint(i)
                self.describe()
                return
        callback=self.callback
        self.close()
        callback(row['name'],data)

    def dispose(self,ev):
        if ev.widget is not self.window:return
        self.closed=True
        self.query.trace_remove('write',self.query_trace)
        if self.model_task is not None:self.model_task.cancel()
        self.abandon()
        self.model=self.model_task=self.folder=self.callback=None
        self.rows=self.visible=[]

    def close(self):
        if self.closed:return
        self.window.destroy()
        if self.parent.winfo_exists():
            self.parent.grab_set()
            self.parent.focus_set()
