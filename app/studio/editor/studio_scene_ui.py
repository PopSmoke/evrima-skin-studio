"""Scene tools live outside the skin document and its Undo history."""
from pathlib import Path
import tkinter as tk
from tkinter import colorchooser, filedialog
from PIL import Image, ImageTk, ImageOps
from studio_workspace import block, button, check, combo, label, scale, line, MINT, BG, MUTED, TEXT, EDGE, PANEL, SURFACE, SELECT
from studio_scene import PLATES, STUDIOS, STAGES, CLEARING, SUNLIT, DEFAULTS, read_local, gradient
from skin_document import export_filename
from skin_workflow_ui import output_dir


class SceneTile(tk.Canvas):
    """Use the same action for pointer, keyboard and accessibility shortcuts."""
    def __init__(self,parent,action,**kw):
        super().__init__(parent,**kw)
        self.invoke=action
        for sequence in ('<Button-1>','<Return>','<space>'):
            self.bind(sequence,lambda ev:self.invoke())


class ScenePanel:
    def __init__(self, workspace, box):
        self.ui=workspace
        self.editor=workspace.e
        self.scene=self.editor.scene
        self.preview_window=None
        self.tiles={}
        self.loaded=False
        self.pictures={}
        self.previous=None
        self.syncing=False
        self.brightness=tk.IntVar(value=100)
        self.blur=tk.IntVar(value=2)
        self.zoom=tk.IntVar(value=100)
        self.drag=None
        self.editor.canvas.bind('<ButtonPress-3>',self.start_pan)
        self.editor.canvas.bind('<B3-Motion>',self.pan)
        self.editor.canvas.bind('<ButtonRelease-3>',self.end_pan)
        self.shadow=tk.BooleanVar(value=True)
        header=block(box)
        header.pack(fill='x',pady=(4,8))
        label(header,'Backdrop',TEXT,13,True).pack(side='left')
        button(header,'Reset',self.reset,fg=MINT,bg=PANEL,py=3).pack(side='right')
        self.caption=label(header,'',MUTED,10)
        self.caption.pack(side='left',padx=10)
        self.row(box,STAGES,84)
        self.clearing=self.tiles[CLEARING]
        self.sunlit=self.tiles[SUNLIT]
        self.row(box,PLATES,75)
        self.row(box,STUDIOS,52)
        row=block(box)
        row.pack(fill='x',pady=(0,6))
        self.solid=button(row,'Solid color…',self.choose_color)
        self.solid.pack(side='left',fill='x',expand=True,padx=(0,4))
        self.image=button(row,'Local image…',self.choose_image)
        self.image.pack(side='left',fill='x',expand=True)
        self.description=label(box,'',MUTED,9,wraplength=330,height=2)
        self.description.pack(fill='x',pady=(0,5))
        self.adjustments={}
        for name,title,var,start,stop in [('brightness','Background brightness',self.brightness,25,175),
                                          ('blur','Background blur',self.blur,0,16),
                                          ('zoom','Background zoom',self.zoom,100,200)]:
            row=block(box)
            row.pack(fill='x',pady=(4,0))
            label(row,title,TEXT,10).pack(side='left')
            if name=='zoom':
                self.fit=button(row,'Fit',self.fit_photo,fg=MINT,bg=PANEL,py=0)
                self.fit.pack(side='left',padx=6)
            value=label(row,'',MINT,10)
            value.pack(side='right')
            slider=scale(box,from_=start,to=stop,resolution=1,variable=var,
                         command=lambda n,key=name:self.adjust(key,int(float(n))))
            slider.pack(fill='x',pady=(2,5))
            self.adjustments[name]=(value,slider)
        row=block(box)
        row.pack(fill='x',pady=(4,0))
        self.shadow_box=check(row,'Ground shadow',self.shadow,lambda:self.update(shadow=self.shadow.get()))
        self.shadow_box.pack(side='left')
        self.neutral=button(row,'Check on gray',self.check_gray,fg=MINT,px=5,py=4)
        self.neutral.pack(side='right',fill='x',expand=True,padx=(6,0))
        line(box)
        label(box,'Photography',TEXT,12,True).pack(anchor='w')
        row=block(box)
        row.pack(fill='x',pady=(6,0))
        self.cinema_button=button(row,'Cinematic still…',self.cinema,bg=MINT,fg=BG)
        self.cinema_button.pack(side='left',fill='x',expand=True,padx=(0,4))
        self.turntable_button=button(row,'Turntable…',self.turntable,fg=MINT)
        self.turntable_button.pack(side='left',fill='x',expand=True)
        line(box)
        label(box,'Save a portrait',TEXT,12,True).pack(anchor='w')
        label(box,'Fits the current pose and angle to a 16:9 PNG.',MUTED,9).pack(anchor='w',pady=(3,7))
        self.resolution=tk.StringVar(value='1920 × 1080')
        self.transparent=tk.BooleanVar(value=False)
        row=block(box)
        row.pack(fill='x')
        from studio_portrait import SIZES
        combo(row,self.resolution,SIZES,lambda:None,14).pack(side='left')
        check(row,'Transparent',self.transparent).pack(side='right')
        row=block(box)
        row.pack(fill='x',pady=(9,6))
        button(row,'Preview…',self.preview,fg=MINT).pack(side='left',padx=(0,5))
        button(row,'Save portrait PNG…',self.save,bg=MINT,fg=BG).pack(fill='x',expand=True)
        label(box,'1080p smooth renders at 4K first to soften jagged edges. Preview shows the fitted frame.',
              MUTED,9,wraplength=330).pack(fill='x',pady=4)
        self.sync()

    def turntable(self):
        from studio_turntable import open_turntable
        if self.ui.inspect.mode:self.ui.inspect.clear()
        return open_turntable(self.editor)

    def cinema(self):
        from studio_cinema import open_cinema
        if self.ui.inspect.mode:self.ui.inspect.clear()
        return open_cinema(self.editor)

    def cycle(self,step=1):
        # Reuse normal scene selection. Local pictures are never pulled into
        # a full-screen presentation by a shortcut.
        names=(*STAGES,*PLATES,*STUDIOS)
        current=self.scene.settings['name']
        i=names.index(current) if current in names else (-1 if step>0 else 0)
        return self.update(name=names[(i+step)%len(names)])

    def row(self,box,names,height):
        row=block(box)
        row.pack(fill='x',pady=(0,6))
        for i,name in enumerate(names):
            row.columnconfigure(i,weight=1,uniform='tile')
            tile=SceneTile(row,lambda key=name:self.update(name=key),height=height,width=1,highlightthickness=1,highlightcolor=MINT,
                           highlightbackground=EDGE,takefocus=True,bg=SURFACE,cursor='hand2',bd=0)
            tile.grid(row=0,column=i,sticky='ew',padx=(0,4 if i+1<len(names) else 0))
            self.tiles[name]=tile
            tile.bind('<Configure>',lambda ev,key=name:self.paint(key))

    def reveal(self):
        if self.loaded:return
        self.loaded=True
        # Small thumbnail files are independent of the full export image.
        # Do not load several 4K textures just to populate the side panel.
        filenames={name:Path(item[0]).stem+'-tile.webp' for name,item in PLATES.items()}
        for name,filename in {**filenames,**STAGES}.items():
            try:
                path=Path(__file__).resolve().parent/'scenes'/filename
                with Image.open(path) as im:self.pictures[name]=im.convert('RGB')
            except (ValueError,OSError):
                self.pictures[name]=None
        self.sync()

    def paint(self,name):
        tile=self.tiles[name]
        w,h=tile.winfo_width(),tile.winfo_height()
        if w<5 or h<30:return
        active=name==self.scene.settings['name']
        tile.configure(highlightbackground=MINT if active else EDGE,bg=SELECT if active else SURFACE)
        tile.delete('all')
        size=(w-2,h-26)
        picture=self.pictures.get(name)
        if name in STUDIOS:picture=gradient(name,size)
        if picture is not None:
            tile.photo=ImageTk.PhotoImage(ImageOps.fit(picture,size),master=tile)
            tile.create_image(1,1,image=tile.photo,anchor='nw')
        if name in STAGES:
            tile.create_rectangle(5,5,30,22,fill=BG,outline='')
            tile.create_text(17,13,text='3D',fill=MINT,font=('Segoe UI',8,'bold'))
        tile.create_text(w//2,h-13,text=name,fill=MINT if active else TEXT,
                         font=('Segoe UI',9,'bold' if active else 'normal'))
        if active:
            tile.create_oval(w-21,5,w-5,21,fill=MINT,outline=BG)
            tile.create_text(w-13,13,text='✓',font=('Segoe UI',9,'bold'),fill=BG)

    def sync(self):
        self.syncing=True
        try:
            cfg=self.scene.settings
            name=cfg['name']
            self.caption.configure(text=name)
            for key in self.tiles:self.paint(key)
            self.brightness.set(cfg['brightness'])
            self.blur.set(cfg['blur'])
            self.zoom.set(cfg['zoom'])
            self.shadow.set(cfg['shadow'])
            self.adjustments['brightness'][0].configure(text=str(cfg['brightness'])+'%')
            self.adjustments['blur'][0].configure(text=str(cfg['blur']))
            self.adjustments['zoom'][0].configure(text=str(cfg['zoom'])+'%')
            natural=name in PLATES or name in STAGES or name=='Local image'
            for key in ('blur','zoom'):
                self.adjustments[key][1].configure(state='normal' if natural else 'disabled',
                                                    troughcolor='#344957' if natural else SURFACE)
            self.fit.configure(state='normal' if natural else 'disabled')
            self.shadow_box.configure(state='disabled' if name=='Classic' else 'normal')
            self.solid.configure(text=cfg['color']+'…' if name=='Solid color' else 'Solid color…',
                                 bg=SELECT if name=='Solid color' else SURFACE)
            self.image.configure(bg=SELECT if name=='Local image' else SURFACE)
            if name=='Local image':
                note='Right-drag to position. This session-only picture appears in saved images and cards.'
            elif name in STAGES:
                note='Drag to orbit. Background zoom adjusts the scenery. Use View to light the model.'
            elif name in PLATES:
                note='Right-drag to position the scenery. Increase background zoom for more room to move.'
            elif name=='Classic':
                note='The original Studio backdrop. Use 100% brightness to match the earlier preview.'
            else:
                note='Lighting and skin colors stay fixed. Choose scenery or a picture to adjust blur and zoom.'
            self.description.configure(text=note)
            self.neutral.configure(text='Return to '+self.previous['name'] if self.previous else 'Check on gray')
        finally:self.syncing=False

    def update(self,**changes):
        if self.syncing:return False
        if 'name' in changes and self.scene.settings['name']=='Local image' and changes['name']!='Local image':
            for key in ('zoom','anchor_x','anchor_y'):changes.setdefault(key,DEFAULTS[key])
        try:self.scene.configure(**changes)
        except (OSError,ValueError,Image.DecompressionBombError) as error:
            self.editor.status.set('Could not load backdrop. '+str(error))
            return False
        self.previous=None
        self.sync()
        self.editor.schedule_draw()
        return True

    def adjust(self,key,n):
        if self.syncing or n==self.scene.settings[key]:return
        self.scene.configure(**{key:n})
        self.adjustments[key][0].configure(text=str(n)+('' if key=='blur' else '%'))
        self.previous=None
        self.neutral.configure(text='Check on gray')
        self.editor.schedule_draw()

    def fit_photo(self):
        self.update(zoom=100,anchor_x=50,anchor_y=50 if self.scene.settings['name']=='Local image' else 70)

    def start_pan(self,event):
        e=self.editor
        cfg=self.scene.settings
        self.drag=None
        if e.image is None or cfg['name'] not in (*PLATES,'Local image') or e.workspace.picker:return
        _,_,travel=self.scene.framing(e.image.size)
        if max(travel)<1:
            e.status.set('Increase Background zoom in Scene to reposition the picture.')
            return
        if self.ui.inspect.mode:self.ui.inspect.clear()
        self.drag=event.x,event.y,cfg['anchor_x'],cfg['anchor_y'],travel
        e.canvas.configure(cursor='fleur')

    def pan(self,event):
        if self.drag is None:return
        x,y,ax,ay,(dx,dy)=self.drag
        # Positive mouse movement shifts the source crop in the opposite
        # direction. Normalize to the spare area, never expose blank edges.
        def shift(anchor,distance,travel):
            if travel<1:return anchor
            return max(0,min(100,round(anchor-100*distance/travel)))
        nx,ny=shift(ax,event.x-x,dx),shift(ay,event.y-y,dy)
        cfg=self.scene.settings
        if (nx,ny)!=(cfg['anchor_x'],cfg['anchor_y']):
            self.scene.configure(anchor_x=nx,anchor_y=ny)
            self.editor.schedule_draw()

    def end_pan(self,event):
        if self.drag is not None:
            self.editor.canvas.configure(cursor='crosshair')
            self.drag=None

    def reset(self):
        self.update(**DEFAULTS)

    def check_gray(self):
        if self.previous:
            self.update(**self.previous)
        else:
            before=self.scene.settings.copy()
            if self.update(name='Neutral gray',brightness=100,shadow=False):
                self.previous=before
                self.sync()

    def choose_color(self):
        _,color=colorchooser.askcolor(parent=self.editor.root,title='Studio background color',
                                     initialcolor=self.scene.settings['color'])
        if color:self.update(name='Solid color',color=color.upper(),brightness=100)

    def choose_image(self):
        path=filedialog.askopenfilename(parent=self.editor.root,title='Choose a background image',
                                        filetypes=[('Pictures','*.jpg *.jpeg *.png *.webp')])
        if not path:return
        try:picture=read_local(path)
        except (OSError,ValueError,Image.DecompressionBombError) as error:
            self.editor.status.set('Could not open picture. '+str(error))
            return
        self.scene.local=picture
        self.update(name='Local image',brightness=100,zoom=100,anchor_x=50,anchor_y=50)

    def portrait_ready(self):
        e=self.editor
        if e.root.grab_current() is not None or not e.apply_controls():return False
        if (e.image is None or e.render_generation!=e.generation or e.compare.get()
                or e.pending or e.scene_revision!=self.scene.revision):
            e.status.set('Let the preview finish or turn off original-only view before saving.')
            return False
        return True

    def preview(self):
        if self.preview_window is not None:
            self.preview_window.window.lift()
            return self.preview_window
        if not self.portrait_ready():return
        from studio_portrait import PortraitPreview
        self.preview_window=PortraitPreview(self)
        return self.preview_window

    def save(self):
        if not self.portrait_ready():return
        e=self.editor
        from studio_portrait import render_portrait
        cutout=self.transparent.get()
        # Capture before opening a native file dialog. Playback can continue
        # while the user picks a filename, but the chosen pose stays fixed.
        try:
            picture=render_portrait(e.scene,e,self.resolution.get(),cutout)
        except (OSError,RuntimeError,ValueError) as error:
            e.status.set('Could not render portrait. '+str(error))
            return
        self.write_portrait(picture,e.root)

    def write_portrait(self,picture,parent):
        """Save the exact rendered pixels. None indicates a cancelled dialog."""
        e=self.editor
        cutout=picture.mode=='RGBA'
        try:
            suffix='-cutout.png' if cutout else '-portrait.png'
            path=filedialog.asksaveasfilename(parent=parent,title='Save portrait PNG',
                initialdir=output_dir(e),initialfile=export_filename(e.doc['name'])[:-5]+suffix,
                defaultextension='.png',filetypes=[('PNG image','*.png')])
            if not path:return
            target=Path(path).resolve()
            if target.suffix.lower()!='.png':raise ValueError('Choose a .png filename.')
            if any(p and target==Path(p).resolve() for p in (e.path,e.recovery.path)):
                raise ValueError('Choose a separate file for the portrait.')
            picture.save(target,format='PNG')
            e.status.set(f'Saved {target.name}  ·  {picture.width} x {picture.height}')
            return True
        except (OSError,RuntimeError,ValueError) as error:
            e.status.set('Could not save portrait. '+str(error))
            return False
