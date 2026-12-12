"""Render a reviewed selection from the Library, one design at a time."""
from collections import deque
from pathlib import Path
from threading import Event
import copy
import tkinter as tk
from tkinter import ttk, filedialog

from PIL import Image, ImageTk

from skin_workflow_ui import output_dir
from studio_batch_files import NAMING, plan, publish
from studio_cinema import finish
from studio_composition import EXTENSION, FORMATS, Frame, read, validate
from studio_presets import builtins
from studio_scene import Scene
from studio_sheet import LIMIT, compose, prepare, tile_size
from studio_workspace import BG, EDGE, PANEL, SELECT, MINT, MUTED, TEXT, WARM
from studio_workspace import block, button, check, combo, label


def open_batch(editor, parent, rows, title):
    if not rows or editor.closed or parent.grab_current() not in (None,parent):
        return
    return Batch(editor, parent, rows, title)


def prepare_row(assets, idles, doc, settings, scene):
    """The shared single worker serializes mesh, texture and idle cache access."""
    setup=settings['setup']
    if scene is None:
        scene=Scene()
        scene.configure(**setup['scene'])
        scene.smooth=settings['smooth']
    points, material, mesh=prepare(assets,idles,doc,settings['detail'],settings['pose'])
    return Frame(scene,points,material,mesh,setup)


def complete(image, settings, target, stop, keep_tile):
    """Grade, encode and publish away from Tk. The worker never touches GL."""
    if stop.is_set():return None,None
    image=finish(image,settings['look'],settings['vignette'])
    # Only small, graded tiles survive between jobs. Do this before the
    # atomic save so a completed file is always reported as saved.
    tile=image.resize(tile_size(image.size),Image.Resampling.LANCZOS) if keep_tile else None
    return publish(target,image,cancelled=stop.is_set),tile


def save_sheet(folder, tiles, title, stop):
    if stop.is_set():return None
    target,=plan(folder,[{'document':{'name':'Contact sheet'}}])
    image=compose(tiles,tiles[0][2].size,title)
    return publish(target,image,cancelled=stop.is_set)


class Batch:
    def __init__(self,editor,parent,rows,title):
        self.e=editor
        self.parent=parent
        # Snapshot only the intended designs. Notes, tags, and source filenames
        # are never part of the rendering or output naming pipeline.
        self.rows=[{'document':copy.deepcopy(row['document'])} for row in rows]
        self.selected=set(range(len(rows)))
        self.saved={}
        self.failed={}
        self.paths={}
        self.folder=None
        self.index=0
        self.running=self.closed=self.closing=False
        self.future=self.timer=self.scene=self.photo=None
        self.stop=Event()
        self.pending=deque()
        self.presets=list(builtins())
        self.settings=validate(self.presets[0]['data'])
        self.controls=[]
        w=self.window=tk.Toplevel(parent,bg=BG)
        w.withdraw()
        w.title('Skin Studio  /  Batch render')
        w.transient(parent)
        w.protocol('WM_DELETE_WINDOW',self.close)
        w.bind('<Escape>',lambda ev:self.cancel() if self.running else self.close())
        w.bind('<Destroy>',self.dispose)
        width=max(840,min(1170,parent.winfo_width()-36,w.winfo_screenwidth()-40))
        height=max(520,min(780,parent.winfo_height()-54,w.winfo_screenheight()-92))
        x=max(0,min(parent.winfo_rootx()+(parent.winfo_width()-width)//2,w.winfo_screenwidth()-width))
        y=max(0,min(parent.winfo_rooty()+(parent.winfo_height()-height)//2,w.winfo_screenheight()-height-52))
        w.geometry(f'{width}x{height}+{x}+{y}')
        w.minsize(840,520)
        top=block(w,PANEL)
        top.pack(fill='x')
        label(top,'Batch render',TEXT,15,True).pack(side='left',padx=16,pady=11)
        self.count=label(top,'',MINT,10,True)
        self.count.pack(side='right',padx=16)
        label(top,title,MUTED,10,width=1).pack(side='left',expand=True,fill='x')

        options=block(w)
        options.pack(fill='x',padx=16,pady=(12,4))
        options.columnconfigure(1,weight=1)
        self.preset=tk.StringVar(w,self.presets[0]['name'])
        self.preset_box=combo(options,self.preset,[item['name'] for item in self.presets],
                              self.choose_preset,12)
        self.preset_box.grid(row=0,column=1,sticky='ew')
        label(options,'Composition',MUTED).grid(row=0,column=0,sticky='w',padx=(0,14))
        actions=block(options)
        actions.grid(row=0,column=2,sticky='e')
        self.browse_button=button(actions,'Browse…',self.browse,fg=MINT,py=5)
        self.browse_button.pack(side='left',padx=(7,0))
        self.open_button=button(actions,'Open composition…',self.open_composition,py=5)
        self.open_button.pack(side='left',padx=(7,0))
        self.controls.extend((self.browse_button,self.open_button))
        label(options,'Output folder',MUTED).grid(row=1,column=0,sticky='w',padx=(0,14),pady=(7,0))
        self.destination=tk.StringVar(w,'Choose where to save your PNGs')
        path=tk.Entry(options,textvariable=self.destination,state='readonly',readonlybackground=PANEL,
                      relief='flat',bd=7,fg=TEXT,selectbackground=SELECT,font=('Segoe UI',10),width=10)
        path.grid(row=1,column=1,sticky='ew',pady=(7,0))
        path.bind('<Configure>',lambda ev:path.xview_moveto(1) if self.folder else None)
        self.path_entry=path
        self.folder_button=button(options,'Choose folder…',self.choose_folder,fg=MINT,py=5)
        self.folder_button.grid(row=1,column=2,sticky='ew',padx=(7,0),pady=(7,0))
        self.controls.append(self.folder_button)

        tools=block(w)
        tools.pack(fill='x',padx=16,pady=(9,8))
        for text,fn in [('All',lambda:self.select('all')),('None',lambda:self.select('none')),
                        ('Unfinished',lambda:self.select('unfinished'))]:
            item=button(tools,text,fn,px=9,py=4)
            item.pack(side='left',padx=(0,5))
            self.controls.append(item)
        self.unfinished_button=item
        self.include_sheet=tk.BooleanVar(w,False)
        self.sheet_box=check(tools,f'Contact sheet (2–{LIMIT})',self.include_sheet)
        self.sheet_box.pack(side='left',padx=7)
        self.naming=tk.StringVar(w,NAMING[0])
        self.naming_box=combo(tools,self.naming,NAMING,self.refresh,25)
        self.naming_box.pack(side='right')
        label(tools,'Filenames',MUTED).pack(side='right',padx=9)

        bottom=block(w,PANEL)
        bottom.pack(side='bottom',fill='x')
        self.action=button(bottom,'Render PNGs',self.start,fg=BG,bg=MINT,px=14,py=8)
        self.action.pack(side='right',padx=(4,16),pady=12)
        self.exit_button=button(bottom,'Close',self.close,py=8)
        self.exit_button.pack(side='right',padx=5)
        self.status=label(bottom,'',MUTED,10,width=1,wraplength=535,height=2)
        self.status.pack(side='left',fill='x',expand=True,padx=16)
        self.progress=tk.Canvas(w,height=4,bd=0,highlightthickness=0,bg=EDGE)
        self.progress.pack(side='bottom',fill='x')
        self.progress.bind('<Configure>',lambda ev:self.paint_progress())

        body=block(w)
        body.pack(fill='both',expand=True,padx=16,pady=(0,12))
        rail=block(body,PANEL,width=252)
        rail.pack(side='right',fill='y',padx=(12,0))
        rail.pack_propagate(False)
        self.preview_name=label(rail,'',TEXT,11,True,width=1)
        self.preview_name.pack(fill='x',padx=10,pady=(9,4))
        self.info=label(rail,'',MUTED,9,width=1)
        self.info.pack(fill='x',padx=10,pady=(0,7))
        self.detail=label(rail,'',MUTED,9,wraplength=230,height=3,width=1)
        self.detail.pack(side='bottom',fill='x',padx=10,pady=(4,7))
        self.canvas=tk.Canvas(rail,bg=PANEL,width=1,height=1,bd=0,highlightthickness=0)
        self.canvas.pack(fill='both',expand=True,padx=8)
        self.canvas.bind('<Configure>',lambda ev:self.paint())

        style=ttk.Style(w)
        style.configure('Batch.Treeview',background=BG,fieldbackground=BG,foreground=TEXT,
                        rowheight=31,borderwidth=0,font=('Segoe UI',10))
        style.map('Batch.Treeview',background=[('selected',SELECT)],foreground=[('selected',MINT)])
        style.configure('Batch.Treeview.Heading',background=PANEL,foreground=MUTED,
                        borderwidth=0,relief='flat',padding=6,font=('Segoe UI',9,'bold'))
        style.map('Batch.Treeview.Heading',background=[('active',PANEL)])
        cols=('check','design','species','file','state')
        tree=self.table=ttk.Treeview(body,columns=cols,show='headings',selectmode='browse',
                                   style='Batch.Treeview',height=4)
        for column,heading,width in zip(cols,('✓','Design','Species','PNG filename','Status'),(36,112,122,144,78)):
            center=column in ('check','state')
            tree.column(column,width=width,minwidth=width if center else 85,
                        anchor='center' if center else 'w',stretch=column=='file')
            tree.heading(column,text=heading,anchor='center' if center else 'w')
        tree.tag_configure('skip',foreground='#8396a5')
        tree.tag_configure('failed',foreground=WARM)
        tree.tag_configure('saved',foreground=MINT)
        scroll=ttk.Scrollbar(body,orient='vertical',command=tree.yview,style='Studio.Vertical.TScrollbar')
        scroll.pack(side='right',fill='y')
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(fill='both',expand=True)
        tree.bind('<Button-1>',self.click)
        tree.bind('<space>',lambda ev:self.toggle(self.index))
        tree.bind('<<TreeviewSelect>>',self.focus_row)
        for i in range(len(rows)):tree.insert('','end',iid=str(i))
        self.thumbnail=None
        w.deiconify()
        w.grab_set()
        tree.focus_set()
        self.focus(0)
        self.refresh()

    def click(self,ev):
        i=self.table.identify_row(ev.y)
        if self.running:return 'break'
        if i and self.table.identify_column(ev.x)=='#1':
            self.focus(int(i))
            return self.toggle(int(i))

    def focus(self,i):
        self.index=i
        self.table.selection_set(str(i))
        self.table.focus(str(i))
        self.table.see(str(i))

    def focus_row(self,ev):
        if self.running:return
        selection=self.table.selection()
        if selection and self.index!=int(selection[0]):
            self.index=int(selection[0])
            self.preview()

    def toggle(self,i):
        if not self.running:
            self.selected.symmetric_difference_update({i})
            self.refresh()
        return 'break'

    def select(self,which):
        if self.running:return
        if which=='unfinished':
            self.selected.difference_update(self.saved)
        else:
            self.selected=set(range(len(self.rows))) if which=='all' else set()
        self.refresh()

    def choose_folder(self):
        if self.running:return
        path=filedialog.askdirectory(parent=self.window,title='Choose an output folder',
                                     initialdir=str(self.folder or output_dir(self.e)),mustexist=True)
        if not path:return
        self.folder=Path(path)
        self.destination.set(str(self.folder))
        self.path_entry.xview_moveto(1)
        self.refresh()

    def browse(self):
        if self.running:return
        from studio_browser import open_browser
        return open_browser(self.e,self.window,self.use,self.rows[self.index]['document'])

    def open_composition(self):
        if self.running:return
        path=filedialog.askopenfilename(parent=self.window,title='Open composition',
                                         filetypes=[('Composition','*'+EXTENSION)])
        if not path:return
        try:
            self.use(Path(path).name[:-len(EXTENSION)] or 'Custom', read(path))
        except (ValueError,OSError,KeyError,TypeError,OverflowError,RecursionError) as exc:
            self.status.configure(text='Could not open. '+str(exc),fg=WARM)

    def choose_preset(self):
        i=self.preset_box.current()
        if not self.running and i>=0:
            item=self.presets[i]
            self.use(item['name'],item['data'])

    def use(self,name,data):
        if self.closed or self.running:return
        self.settings=validate(data)
        self.scene=None
        # Keep loaded compositions available for the life of this dialog,
        # including any that share a name with a built-in.
        names={item['name']:item['data'] for item in self.presets}
        base=name
        n=2
        while name in names and names[name]!=self.settings:
            name=f'{base} ({n})'
            n+=1
        if name not in names:
            self.presets.append(dict(name=name,data=self.settings))
            self.preset_box.configure(values=[item['name'] for item in self.presets])
        self.preset.set(name)
        self.refresh()

    def describe(self,i,state='Ready'):
        doc=self.rows[i]['document']
        chosen=i in self.selected
        target=self.saved.get(i,self.paths.get(i))
        tag='skip' if not chosen else 'saved' if i in self.saved else 'failed' if i in self.failed else ''
        values=('✓' if chosen else '□',' '.join(doc['name'].split()) or 'Untitled',doc['species'],
                target.name if target else '—',state if chosen else '—')
        self.table.item(str(i),values=values,tags=(tag,))

    def refresh(self,preview=True):
        if self.closed or self.running:return
        self.stop.clear()
        self.saved.clear()
        self.failed.clear()
        self.sheet_path=None
        self.sheet_error=''
        self.tiles=[]
        self.paths={}
        order=sorted(self.selected)
        try:
            if order:
                targets=plan(self.folder,[self.rows[i] for i in order],self.naming.get())
                self.paths=dict(zip(order,targets))
            self.status.configure(text='Tick rows to include them. Existing files are kept and new names are numbered.',fg=MUTED)
        except (ValueError,OSError) as exc:
            self.status.configure(text=str(exc),fg=WARM)
        for i in range(len(self.rows)):self.describe(i)
        self.count.configure(text=f'{len(order)} of {len(self.rows)} selected')
        self.controls_state()
        self.paint_progress()
        if preview:self.preview()

    def controls_state(self):
        allowed=2<=len(self.selected)<=LIMIT
        if not allowed:self.include_sheet.set(False)
        self.sheet_box.configure(state='normal' if allowed and not self.running else 'disabled')
        for control in self.controls:control.configure(state='disabled' if self.running else 'normal')
        retry=not self.running and self.selected.difference(self.saved) and (self.saved or self.failed or self.stop.is_set())
        self.unfinished_button.configure(state='normal' if retry else 'disabled')
        for box in (self.preset_box,self.naming_box):
            box.configure(state='disabled' if self.running else 'readonly')
        ready=self.folder and self.paths and self.selected
        self.action.configure(state='normal' if ready and not self.running else 'disabled')
        self.exit_button.configure(text='Cancel' if self.running else 'Close',
                                   command=self.cancel if self.running else self.close)

    def paint_progress(self):
        bar=self.progress
        bar.delete('all')
        if self.selected:
            fraction=(len(self.saved)+len(self.failed))/len(self.selected)
            bar.create_rectangle(0,0,round(bar.winfo_width()*fraction),4,fill=MINT,width=0)

    def preview(self):
        self.stop_preview()
        doc=self.rows[self.index]['document']
        self.thumbnail=None
        self.paint()
        self.preview_name.configure(text=' '.join(doc['name'].split()) or 'Untitled')
        spec=self.settings
        w,h=FORMATS[spec['frame']]
        self.info.configure(text=f"{w} × {h}   ·   {spec['setup']['scene']['name']}")
        target=self.saved.get(self.index,self.paths.get(self.index))
        summary=f"{doc['species']}   ·   Pattern {doc['pattern']+1}"
        if target:summary+='\n'+target.name
        self.detail.configure(text=self.failed.get(self.index,summary),
                              fg=WARM if self.index in self.failed else MUTED)
        self.timer=self.window.after(100,self.preview_start)

    def paint(self):
        c=self.canvas
        c.delete('all')
        w,h=c.winfo_width(),c.winfo_height()
        if self.thumbnail is None:
            c.create_text(w//2,h//2,text='Preparing preview…',fill=MUTED,font=('Segoe UI',9))
            return
        im=self.thumbnail
        scale=min(w/im.width,h/im.height)
        size=tuple(max(1,round(n*scale)) for n in im.size)
        self.photo=ImageTk.PhotoImage(im.resize(size,Image.Resampling.LANCZOS),master=c)
        c.create_image(w//2,h//2,image=self.photo)

    def stop_preview(self):
        if self.timer is not None:self.window.after_cancel(self.timer)
        if self.future is not None:self.future.cancel()
        self.timer=self.future=None

    def submit(self,i):
        self.future=self.e.pool.submit(prepare_row,self.e.assets,self.e.idles,self.rows[i]['document'],
                                       self.settings,self.scene)

    def preview_start(self):
        self.timer=None
        self.submit(self.index)
        self.timer=self.window.after(20,self.preview_poll)

    def preview_poll(self):
        self.timer=None
        if not self.future.done():
            self.timer=self.window.after(20,self.preview_poll)
            return
        task,self.future=self.future,None
        try:
            frame=task.result()
            self.scene=frame.scene
            size=tuple(x//3 for x in FORMATS[self.settings['frame']])
            self.thumbnail=finish(frame.shoot(self.e.renderer,size,self.settings['zoom'],self.settings['shift'],draft=True),
                                  self.settings['look'],self.settings['vignette'])
            self.paint()
        except Exception as exc:
            self.canvas.delete('all')
            self.detail.configure(text='Preview unavailable. '+str(exc),fg=WARM)

    def start(self):
        if self.closed or self.running or not self.folder or not self.selected:return
        self.stop_preview()
        # Repeat the plan at the point of use. A new file may have appeared
        # since the folder was first selected. Publishing also handles races.
        self.refresh(preview=False)
        if not self.paths:
            self.preview()
            return
        self.running=True
        self.stop=Event()
        self.controls_state()
        self.pending=deque(self.paths)
        for i in self.pending:self.describe(i,'Queued')
        self.next_row()

    def next_row(self):
        self.timer=None
        if not self.pending or self.stop.is_set():
            # Never label a partial run as a complete collection. Completed
            # individual files are still available if the sheet fails.
            if self.include_sheet.get() and not self.stop.is_set() and not self.failed:
                self.status.configure(text='Saving contact sheet…',fg=TEXT)
                self.phase='sheet'
                title=self.settings['frame']+'   /   '+self.settings['look']
                self.future=self.e.pool.submit(save_sheet,self.folder,self.tiles,title,self.stop)
                self.timer=self.window.after(20,self.poll)
                return
            self.finish()
            return
        i=self.pending.popleft()
        self.focus(i)
        self.describe(i,'Rendering')
        self.preview_name.configure(text=self.rows[i]['document']['name'])
        self.detail.configure(text=f'{len(self.selected)-len(self.pending)} of {len(self.selected)}',fg=MUTED)
        self.status.configure(text='Rendering '+self.paths[i].name,fg=TEXT)
        self.thumbnail=None
        self.paint()
        self.phase='render'
        self.submit(i)
        self.timer=self.window.after(15,self.poll)

    def poll(self):
        self.timer=None
        if not self.future.done():
            self.timer=self.window.after(20,self.poll)
            return
        task,self.future=self.future,None
        i=self.index
        if self.phase=='sheet':
            try:self.sheet_path=task.result()
            except Exception as exc:self.sheet_error=str(exc) or type(exc).__name__
            self.finish()
            return
        try:
            if self.phase=='render':
                if self.stop.is_set():
                    self.pending.appendleft(i)
                    self.finish()
                    return
                frame=task.result()
                self.scene=frame.scene
                spec=self.settings
                size=FORMATS[spec['frame']]
                # Only the editor thread owns the GL context. The previous
                # file must finish before preparing another large texture.
                image=frame.shoot(self.e.renderer,size,spec['zoom'],spec['shift'])
                self.thumbnail=finish(image.resize(tuple(n//3 for n in size),Image.Resampling.BILINEAR),
                                      spec['look'],spec['vignette'])
                self.paint()
                self.phase='save'
                self.future=self.e.pool.submit(complete,image,spec,self.paths[i],self.stop,self.include_sheet.get())
                self.timer=self.window.after(20,self.poll)
                return
            path,tile=task.result()
            if path is None:
                self.pending.appendleft(i)
            else:
                self.saved[i]=path
                if tile is not None:
                    doc=self.rows[i]['document']
                    self.tiles.append((doc['name'],doc,tile))
                self.describe(i,'Saved')
        except Exception as exc:
            self.failed[i]=str(exc) or type(exc).__name__
            self.describe(i,'Failed')
        self.paint_progress()
        self.timer=self.window.after(10,self.next_row)

    def cancel(self):
        if self.running:
            self.stop.set()
            self.exit_button.configure(state='disabled')
            self.status.configure(text='Cancelling… Completed PNGs will stay in the folder.',fg=MUTED)

    def finish(self):
        self.running=False
        self.tiles=[]
        for i in self.pending:self.describe(i,'Stopped')
        self.pending.clear()
        text='Stopped. ' if self.stop.is_set() else 'Complete. '
        text+=f'{len(self.saved)} saved, {len(self.failed)} failed.'
        if self.failed:text+=' Select a failed row for details.'
        if self.sheet_path:text+=' Saved '+self.sheet_path.name
        elif self.sheet_error:text+=' Sheet failed. '+self.sheet_error
        elif self.include_sheet.get():text+=' No sheet for partial batches.'
        self.status.configure(text=text,fg=WARM if self.failed or self.sheet_error else MINT)
        self.exit_button.configure(state='normal')
        self.controls_state()
        if self.closing:
            self.close()
            return
        self.preview()

    def dispose(self,ev):
        if ev.widget is not self.window:return
        self.closed=True
        self.stop.set()
        self.stop_preview()
        self.thumbnail=self.photo=self.scene=None

    def close(self):
        if self.running:
            self.closing=True
            self.cancel()
            return
        if not self.closed:
            self.window.destroy()
            if self.parent.winfo_exists():
                self.parent.grab_set()
                self.parent.focus_set()
