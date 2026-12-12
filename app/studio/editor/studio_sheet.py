"""Build a matching, labeled proof sheet from the held cinematic frame."""
import copy
import io
from pathlib import Path
import tkinter as tk
from tkinter import filedialog

from PIL import Image, ImageDraw, ImageTk

from skin_document import as_hex, export_filename
from skin_workflow_ui import output_dir
from studio_cinema import finish
from studio_composition import FORMATS, Frame, pose_points
from studio_export import face
from studio_inspect import auxiliary_material
from studio_turntable import write_result
from studio_workspace import BG, PANEL, MINT, MUTED, TEXT, WARM, block, button, check, label

LIMIT = 12


def prepare(assets, idles, doc, detail, pose):
    """Use the editor's serial worker. Never touch Tk or GL on this thread."""
    material = auxiliary_material(assets, doc, detail)
    mesh = assets.mesh
    shape = assets.shape(doc)
    clip = None
    if pose is not None:
        species = doc['species']
        clip = idles.load(species, mesh, assets.profiles[species]['mesh']['sha256'])
    return pose_points(shape, clip, pose), material, mesh


def tile_size(size):
    # Cache only a small RGB tile for each version. Reuse those pixels for
    # the final PNG, regardless of window scaling and screen resolution.
    scale = min(880 / size[0], 810 / size[1])
    return tuple(round(n * scale) for n in size)


def compose(items, size, title):
    """Each item is a (snapshot title, skin document, rendered tile) tuple."""
    w,h = size
    count = len(items)
    cols = min(count, (4 if count>9 else 3) if w<=h else (1 if count<=2 and w>h*2 else 2 if count<=4 else 3))
    rows = (count + cols - 1)//cols
    pad, gap, head, caption = 24, 16, 78, 92
    width = 2*pad + cols*w + (cols-1)*gap
    height = head + rows*(h+caption+gap) + pad-gap
    sheet = Image.new('RGB', (width,height), BG)
    draw = ImageDraw.Draw(sheet)
    heading, small = face(27,True), face(20)
    for dx in (0,11,22):
        draw.polygon([(pad+dx,51),(pad+dx+6,30),(pad+dx+14,24),(pad+dx+8,45)],fill=MINT)
    draw.text((pad+50,38),'Skin Studio',font=heading,fill=TEXT,anchor='lm')
    draw.text((width-pad,38),title,font=small,fill=MINT,anchor='rm')
    for i,(name,doc,picture) in enumerate(items):
        x = pad+(i%cols)*(w+gap)
        y = head+(i//cols)*(h+caption+gap)
        if picture is not None:
            sheet.paste(picture,(x,y))
        else:
            draw.rectangle((x,y,x+w-1,y+h-1),fill=PANEL)
            draw.text((x+w//2,y+h//2),'Rendering…',font=heading,fill=MUTED,anchor='mm')
        y+=h
        draw.rectangle((x,y,x+w-1,y+caption-1),fill=PANEL)
        sw = min(32,w//24)
        maximum = w-6*sw-54
        name = ' '.join(name.split())[:80] or 'Untitled'
        while name and draw.textlength(name,font=heading)>maximum:
            name = name[:-2].rstrip()+'…'
        draw.text((x+18,y+27),name,font=heading,fill=TEXT,anchor='lm')
        text = f"{doc['species']}   /   Pattern {doc['pattern']+1}   /   {doc['growth']:.0%}"
        draw.text((x+18,y+62),text,font=small,fill=MUTED,anchor='lm')
        for j,key in enumerate(('b','f','u','m','md','d')):
            left = x+w-16-(6-j)*sw
            draw.rounded_rectangle((left,y+18,left+sw-4,y+40),radius=3,fill=as_hex(doc['colors'][key]))
    return sheet


def open_sheet(cinema):
    if cinema.closed or cinema.load_timer is not None:
        return
    if cinema.timer is not None:
        cinema.render()
    if cinema.picture is None or cinema.window.grab_current()!=cinema.window:
        return
    return Sheet(cinema)


class Sheet:
    def __init__(self, cinema):
        self.owner = c = cinema
        self.e = e = c.e
        self.size = tile_size(FORMATS[c.format.get()])
        self.rows = [(e.doc['name'],copy.deepcopy(e.doc))]
        self.rows.extend((r['name'],copy.deepcopy(r['document'])) for r in e.checkpoints)
        self.timer = self.future = self.picture = self.photo = self.job = None
        self.closed = False
        self.images = {0:c.picture.resize(self.size,Image.Resampling.LANCZOS)}
        self.window = w = tk.Toplevel(c.window,bg=BG)
        w.withdraw()
        w.transient(c.window)
        w.title('Skin Studio  /  Contact sheet')
        w.protocol('WM_DELETE_WINDOW',self.close)
        w.bind('<Destroy>',self.dispose)
        w.bind('<Escape>',lambda ev:self.close())
        w.bind('<Control-s>',lambda ev:self.save())
        width = max(760,min(1150,c.window.winfo_width()))
        height = max(524,min(790,c.window.winfo_height()))
        w.minsize(760,524)
        x = max(0,min(c.window.winfo_rootx(),w.winfo_screenwidth()-width))
        y = max(0,min(c.window.winfo_rooty(),w.winfo_screenheight()-height-52))
        w.geometry(f'{width}x{height}+{x}+{y}')
        top=block(w,PANEL)
        top.pack(fill='x')
        label(top,'Contact sheet',TEXT,14,True).pack(side='left',padx=14,pady=10)
        self.count=label(top,'',MINT)
        self.count.pack(side='right',padx=14)
        footer=block(w,PANEL)
        footer.pack(fill='x',side='bottom')
        self.save_button=button(footer,'Save PNG…',self.save,fg=BG,bg=MINT,state='disabled')
        self.save_button.pack(side='right',padx=(0,14),pady=10)
        button(footer,'Close',self.close).pack(side='right',padx=8)
        self.note=label(footer,'',MUTED,9,width=1,wraplength=475)
        self.note.pack(side='left',fill='x',expand=True,padx=12)
        rail=block(w,PANEL)
        rail.pack(side='left',fill='y')
        actions=block(rail)
        actions.pack(fill='x',padx=12,pady=(4,7))
        label(actions,'Designs',TEXT,11,True).pack(side='left')
        button(actions,'Clear',lambda:self.choose(False),py=3,px=7).pack(side='right')
        button(actions,'All',lambda:self.choose(True),py=3,px=7).pack(side='right',padx=5)
        self.checks=[]
        for i,(name,doc) in enumerate(self.rows):
            # A matching snapshot is still selectable, but initially show
            # the current design only once.
            chosen = i<LIMIT and (i==0 or doc!=self.rows[0][1])
            var=tk.BooleanVar(w,chosen)
            text=('Current · ' if not i else f'{i:02}   ')+' '.join(name.split())
            item=check(rail,text if len(text)<=29 else text[:28]+'…',var,lambda idx=i:self.refresh(idx))
            item.configure(width=29)
            item.pack(anchor='w',padx=10)
            self.checks.append(var)
        if len(self.rows)==1:
            label(rail,'Use History → Add snapshot to include more designs.',MUTED,10,
                  wraplength=210).pack(anchor='w',padx=14,pady=12)
        self.canvas = tk.Canvas(w,bg=BG,highlightthickness=0,width=1,height=1)
        self.canvas.pack(fill='both',expand=True,padx=8,pady=8)
        self.canvas.bind('<Configure>',lambda ev:self.paint())
        w.deiconify()
        w.grab_set()
        w.focus_set()
        self.refresh()

    def choose(self,value):
        for i,v in enumerate(self.checks):
            v.set(value and i<LIMIT)
        self.refresh()

    def refresh(self,idx=None):
        self.selected = [i for i,v in enumerate(self.checks) if v.get()]
        if len(self.selected)>LIMIT:
            self.checks[idx].set(False)
            self.selected.remove(idx)
            self.note.configure(text='Choose up to 12 designs. Clear another design first.',fg=WARM)
            return
        self.count.configure(text=f'{len(self.selected)} of {len(self.rows)} selected')
        self.save_button.configure(state='disabled')
        self.picture=None
        self.canvas.delete('all')
        if self.timer is not None:
            self.window.after_cancel(self.timer)
        self.timer=self.window.after(30,self.step)

    def step(self):
        self.timer=None
        if self.closed:return
        c=self.owner
        try:
            if self.future is not None:
                if not self.future.done():
                    self.timer=self.window.after(20,self.step)
                    return
                task,self.future=self.future,None
                if self.job in self.selected:
                    points,material,mesh=task.result()
                    frame=Frame(c.frame.scene,points,material,mesh,c.frame.setup)
                    size=FORMATS[c.format.get()]
                    raw=frame.shoot(self.e.renderer,size,c.zoom.get(),c.shift)
                    image=finish(raw,c.look.get(),c.vignette.get())
                    self.images[self.job]=image.resize(self.size,Image.Resampling.LANCZOS)
            if not self.selected:
                self.note.configure(text='Choose one or more designs.',fg=MUTED)
                return
            missing=[i for i in self.selected if i not in self.images]
            if missing:
                self.job=missing[0]
                self.future=self.e.pool.submit(prepare,self.e.assets,self.e.idles,
                                               self.rows[self.job][1],c.detail,c.pose)
                self.note.configure(text=f'Rendering {len(self.selected)-len(missing)+1} of {len(self.selected)}…',fg=MUTED)
                self.timer=self.window.after(16,self.step)
            items=[(*self.rows[i],self.images.get(i)) for i in self.selected]
            self.picture=compose(items,self.size,c.format.get().split()[0]+'   /   '+c.look.get())
            self.paint()
            if not missing:
                self.save_button.configure(state='normal')
                suffix='Includes your local background.' if c.frame.scene.settings['name']=='Local image' else 'Includes names and swatches.'
                self.note.configure(text=f'{self.picture.width} × {self.picture.height} PNG.  '+suffix,fg=MUTED)
        except Exception as err:
            self.note.configure(text='Unable to render this selection. '+str(err),fg=WARM)

    def paint(self):
        if self.closed or self.picture is None:return
        area=self.canvas
        factor=min(1.,area.winfo_width()/self.picture.width,area.winfo_height()/self.picture.height)
        if factor<=0:return
        size=tuple(max(1,round(d*factor)) for d in self.picture.size)
        self.photo=ImageTk.PhotoImage(self.picture.resize(size,Image.Resampling.LANCZOS),master=area)
        area.delete('all')
        area.create_image(area.winfo_width()//2,area.winfo_height()//2,image=self.photo)

    def save(self):
        if self.closed or self.save_button['state']!='normal' or self.picture is None:return
        e=self.e
        path=filedialog.asksaveasfilename(parent=self.window,title='Save contact sheet',initialdir=output_dir(e),
            initialfile=export_filename(e.doc['name'])[:-5]+'-sheet.png',defaultextension='.png',
            filetypes=[('PNG image','*.png')])
        if not path:return
        try:
            target=Path(path).resolve()
            if target.suffix.lower()!='.png':raise ValueError('Choose a PNG filename.')
            for origin in (e.path,e.recovery.path,e.library_path,e.preferences_path,e.presets_path):
                if origin and (target==Path(origin).resolve() or
                               (target.exists() and Path(origin).exists() and target.samefile(origin))):
                    raise ValueError('Choose a separate file for the sheet.')
            buffer=io.BytesIO()
            self.picture.save(buffer,format='PNG',compress_level=4)
            write_result(target,buffer.getvalue())
            self.note.configure(text='Saved '+target.name,fg=MINT)
        except (OSError,RuntimeError,ValueError) as err:
            self.note.configure(text=str(err),fg=WARM)

    def dispose(self,ev):
        if ev.widget is not self.window:return
        self.closed=True
        if self.timer is not None:self.window.after_cancel(self.timer)
        if self.future is not None:self.future.cancel()
        self.timer=self.future=self.picture=self.photo=None
        self.images.clear()

    def close(self):
        if not self.closed:
            self.window.destroy()
            if not self.owner.closed:
                self.owner.window.grab_set()
                self.owner.canvas.focus_set()
