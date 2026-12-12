"""Browse historical test images and try a palette on today's design."""
from collections import OrderedDict
import copy
import hashlib
from io import BytesIO
import tkinter as tk
from tkinter import ttk, font
from PIL import Image, ImageTk
from skin_document import SLOTS, RAW_MODE
from skin_palettes import ROOT, apply_palette, evidence_matches, filter_palettes
from studio_bindings import watch
from studio_gallery import fit_text
from studio_preview import PreviewRequest
from studio_workspace import block, label, button, field, combo, check, BG, PANEL, EDGE, MINT, WARM, MUTED, TEXT, SELECT, SURFACE


class PaletteBrowser:
    def __init__(self, editor, data):
        self.editor, self.data = editor, data
        self.source = copy.deepcopy(editor.doc)
        self.closed = False
        self.task = PreviewRequest(editor, self.received, self.failed)
        self.display = self.live = self.reference = self.candidate = None
        self.visible = []
        self.index = None
        self.pending = self.redraw = None
        self.tiles = []
        self.images = OrderedDict()
        self.was_playing=editor.idle_playing.get()
        editor.idle_playing.set(False)
        editor.toggle_idle()
        self.window=w=tk.Toplevel(editor.root,bg=BG)
        w.title('Skin Studio  ·  Palette browser')
        w.geometry(f'{min(1220,w.winfo_screenwidth()-35)}x{min(786,w.winfo_screenheight()-90)}')
        w.minsize(950,640)
        w.transient(editor.root)
        w.protocol('WM_DELETE_WINDOW',self.close)
        w.bind('<Escape>',lambda ev:self.close())
        w.grab_set()
        self.search=tk.StringVar()
        self.species=tk.StringVar(value=self.source['species'])
        self.level=tk.StringVar(value='All ranges')
        self.vivid_only=tk.BooleanVar()
        self.order=tk.StringVar(value='Library order')
        self.match_locks=tk.BooleanVar()
        self.notice=tk.StringVar()
        self.show_test=False
        self.locked=[k for k in SLOTS if k!='e' and editor.workspace.locks[k].get()]
        self.title_font=font.Font(family='Segoe UI',size=10,weight='bold')
        self.body_font=font.Font(family='Segoe UI',size=9)
        head=block(w,PANEL)
        head.pack(fill='x')
        label(head,'Palette browser',TEXT,16,True).pack(side='left',padx=17,pady=13)
        self.count=label(head,color=MUTED)
        self.count.pack(side='left')
        button(head,'Close',self.close).pack(side='right',padx=16)
        line=block(w)
        line.pack(fill='x',padx=17,pady=(13,8))
        label(line,'Search',MUTED).pack(side='left')
        search=field(line,self.search,17)
        search.pack(side='left',expand=True,fill='x',padx=(6,10))
        self.search_box=search
        w.bind('<Control-f>',lambda ev:search.focus_set())
        ranges=['All ranges']+list(dict.fromkeys(p['range'] for p in data['palettes']))
        combo(line,self.level,ranges,self.refresh,16).pack(side='left')
        label(line,'Test model',MUTED).pack(side='left',padx=(12,5))
        combo(line,self.species,data['tested_species'],self.refresh,18).pack(side='left')
        combo(line,self.order,['Library order','Most vivid first','Least white first'],self.refresh,19).pack(side='left',padx=8)
        check(line,'Vivid only',self.vivid_only,self.refresh).pack(side='left')
        button(line,'Clear',self.reset,bg=BG,fg=MINT).pack(side='left')
        bottom=block(w,PANEL)
        bottom.pack(side='bottom',fill='x',pady=(10,0))
        self.use=button(bottom,'Apply palette',self.apply,bg=MINT,fg=BG,px=15)
        self.use.pack(side='right',padx=15,pady=11)
        if self.locked:
            check(bottom,'Keep locked body colors',self.match_locks,self.preview).pack(side='right',padx=6)
        self.status=label(bottom,textvariable=self.notice,color=MUTED,size=9,wraplength=520,height=2)
        self.status.pack(side='left',padx=16)
        area=block(w)
        area.pack(fill='both',expand=True,padx=15)
        left=block(area,PANEL,width=362)
        left.pack(side='left',fill='y')
        left.pack_propagate(False)
        label(left,'Reference tests',TEXT,11,True).pack(anchor='w',padx=12,pady=(10,3))
        self.note=label(left,color=MUTED,size=9)
        self.note.pack(anchor='w',padx=12,pady=(0,7))
        self.listing=tk.Canvas(left,bg=PANEL,highlightthickness=1,highlightbackground=PANEL,
                               highlightcolor=MINT,takefocus=True,bd=0,cursor='hand2',yscrollincrement=13)
        bar=ttk.Scrollbar(left,orient='vertical',command=self.listing.yview,style='Studio.Vertical.TScrollbar')
        bar.pack(side='right',fill='y')
        self.listing.pack(side='left',fill='both',expand=True)
        def scroll(first,last):
            bar.set(first,last)
            self.schedule()
        self.listing.configure(yscrollcommand=scroll)
        self.listing.bind('<Configure>',lambda ev:self.schedule())
        self.listing.bind('<MouseWheel>',lambda ev:self.listing.yview_scroll(-4 if ev.delta>0 else 4,'units'))
        self.listing.bind('<Button-1>',self.clicked)
        for key,delta in (('Up',-1),('Down',1),('Prior',-6),('Next',6)):
            self.listing.bind('<'+key+'>',lambda ev,d=delta:self.step(d))
        right=block(area)
        right.pack(side='left',fill='both',expand=True,padx=(17,0))
        tabs=block(right)
        tabs.pack(fill='x',pady=7)
        self.actual=button(tabs,'Your design',lambda:self.tab(False),py=4)
        self.test=button(tabs,'Test reference',lambda:self.tab(True),py=4)
        self.test.pack(side='right')
        self.actual.pack(side='right',padx=3)
        self.title=label(tabs,color=TEXT,size=13,bold=True,width=1)
        self.title.pack(side='left',fill='x',expand=True)
        self.context=label(right,color=MUTED,size=10,width=1)
        self.context.pack(fill='x')
        self.details=tk.Text(right,height=8,width=5,bg=PANEL,fg=MUTED,insertbackground=TEXT,font=('Segoe UI',10),
                             relief='flat',padx=11,pady=9,wrap='word',state='disabled',selectbackground=SELECT)
        self.details.pack(side='bottom',fill='x',pady=(5,0))
        self.picture=tk.Canvas(right,bg=BG,width=1,height=1,highlightthickness=0)
        self.picture.pack(fill='both',expand=True)
        self.picture.bind('<Configure>',lambda ev:self.paint())
        watch(w,self.search,self.search_later)
        self.refresh()
        search.focus_set()

    def search_later(self,*args):
        if self.pending:self.window.after_cancel(self.pending)
        self.pending=self.window.after(125,self.refresh)

    def reset(self):
        self.level.set('All ranges')
        self.search.set('')
        self.vivid_only.set(False)
        self.species.set(self.source['species'])
        self.order.set('Library order')
        self.refresh()

    def refresh(self):
        if self.pending:self.window.after_cancel(self.pending)
        self.pending=None
        self.visible=filter_palettes(self.data,self.species.get(),self.search.get(),self.level.get(),self.vivid_only.get(),self.order.get())
        self.listing.configure(scrollregion=(0,0,335,max(1,len(self.visible)*78)))
        self.listing.yview_moveto(0.)
        self.count.configure(text=f'{len(self.visible)} of {len(self.data["palettes"])} palettes')
        self.note.configure(text=self.species.get()+'   ·   Adult male   ·   Pattern 1')
        self.index=None
        if self.visible:
            self.choose(0)
        else:
            self.task.invalidate()
            self.reference=self.live=self.candidate=None
            self.use.configure(state='disabled')
            self.title.configure(text='No matches')
            self.context.configure(text='Clear filters or search another color.')
            self.notice.set('No palette selected.')
            self.set_details('')
            self.paint()
            self.schedule()

    def schedule(self):
        if not self.closed and not self.redraw:
            self.redraw=self.window.after(18,self.draw_rows)

    def case(self,index):
        return next(t for t in self.visible[index]['tests'] if t['settings']['species']==self.species.get())

    def read_picture(self,test):
        key=test['file_sha256']
        if key not in self.images:
            path=(ROOT/test['image']).resolve()
            if not path.is_relative_to(ROOT.resolve()):
                raise ValueError('Invalid reference path.')
            data=path.read_bytes()
            if hashlib.sha256(data).hexdigest()!=key:
                raise ValueError('The reference image changed after testing.')
            with Image.open(BytesIO(data)) as im:self.images[key]=im.convert('RGB')
            if len(self.images)>20:self.images.popitem(last=False)
        self.images.move_to_end(key)
        return self.images[key]

    def draw_rows(self):
        self.redraw=None
        c=self.listing
        c.delete('all')
        self.tiles.clear()
        top=max(0,int(c.canvasy(0)//78))
        for i in range(top,min(len(self.visible),top+c.winfo_height()//78+2)):
            t=self.case(i)
            p=self.visible[i]
            y=i*78
            selected=i==self.index
            c.create_rectangle(4,y+2,345,y+76,fill=SELECT if selected else PANEL,outline=MINT if selected else EDGE)
            try:
                image=self.read_picture(t).copy()
                image.thumbnail((102,68),Image.Resampling.LANCZOS)
                photo=ImageTk.PhotoImage(image,master=c)
                self.tiles.append(photo)
                c.create_image(60,y+39,image=photo)
            except (OSError,ValueError):
                c.create_text(60,y+39,text='Unavailable',font=self.body_font,fill=WARM)
            name=p['name'].split(' / ')[0]
            c.create_text(120,y+18,anchor='w',text=fit_text(name,self.title_font,212),font=self.title_font,fill=MINT if selected else TEXT)
            c.create_text(120,y+39,anchor='w',text=p['range'],font=self.body_font,fill=MUTED)
            m=t['metrics']
            c.create_rectangle(120,y+54,135,y+66,fill=m['highlight_hex'],outline='')
            c.create_text(141,y+60,anchor='w',text=f"{m.get('vivid_percent',0):.1f}% vivid   ·   {m['white_percent']:.1f}% white",font=self.body_font,fill=MUTED)

    def clicked(self,event):
        self.listing.focus_set()
        index=int(self.listing.canvasy(event.y)//78)
        if 0<=index<len(self.visible):self.choose(index)

    def step(self,delta):
        if self.index is not None:
            self.choose(min(len(self.visible)-1,max(0,self.index+delta)))
            y=self.index*78
            top=self.listing.canvasy(0)
            height=self.listing.winfo_height()
            if y<top or y+78>top+height:
                self.listing.yview_moveto(max(0,y-height//3)/(len(self.visible)*78))
        return 'break'

    def choose(self,index):
        self.index=index
        p=self.visible[index]
        t=self.case(index)
        self.title.configure(text=p['name'])
        self.schedule()
        self.ref_error=''
        try:self.reference=self.read_picture(t)
        except (ValueError,OSError) as exc:
            self.reference=None
            self.ref_error=str(exc)
        self.preview()

    def preview(self):
        if self.index is None:return
        p=self.visible[self.index]
        self.candidate=apply_palette(self.source,p)
        if self.match_locks.get():
            for k in self.locked:
                self.candidate['colors'][k]=self.source['colors'][k][:]
            if self.locked:self.candidate['import_notes'].append('Kept locked colors from the original design.')
        self.live=None
        self.error=''
        self.task.request(self.candidate,resolution=256,delay=110)
        self.use.configure(state='normal')
        self.tab(self.show_test)

    def received(self,image):
        self.live=image
        self.paint()

    def failed(self,message):
        self.live=None
        self.error=message
        self.paint()

    def tab(self,reference):
        self.show_test=reference
        for b,selected in ((self.actual,not reference),(self.test,reference)):
            b.configure(bg=SELECT if selected else SURFACE,fg=MINT if selected else TEXT)
        if self.index is None:return
        p=self.visible[self.index]
        t=self.case(self.index)
        if reference:
            self.context.configure(text=f'{self.species.get()}   ·   Pattern 1   ·   Adult male   ·   Variation 8   ·   Original eyes')
            m=t['metrics']
            lines=[f"Reference highlight   {m['highlight_hex']}   ·   {m['observed_family']}",
                   f"Bright area   {m['bright_percent']:.1f}%      Vivid   {m.get('vivid_percent',0):.1f}%      Near white   {m['white_percent']:.1f}%",
                   f"Samples outside the display range   {t['shader_metrics']['outside_display_percent']:.1f}%",
                   'Model settings match the test.' if evidence_matches(self.source,t) else 'This test uses different model settings.',
                   'The measurements apply only to this archived picture. They cannot verify in-game glow.']
            if self.data['_stale_sources']:lines.append('Earlier Studio build. Check Your design for a fresh render.')
            if t.get('same_render_as'):lines.append('Same picture as '+t['same_render_as']+'.')
            if t.get('material_support')=='experimental':lines.append('Experimental material preview.')
        else:
            d=self.source
            pattern=self.editor.assets.profiles[d['species']]['body']['patterns'][d['pattern']]
            tag={'asset-preview':'Preview','stored-material':'Stored'}.get(pattern.get('origin'),'Pattern')
            self.context.configure(text=f'{d["species"]}   ·   {tag} {d["pattern"]+1}   ·   {d["growth"]:.0%} growth   ·   {"Female" if d["female"] else "Male"}   ·   256 px')
            lines=['Exact body colors   ·   Raw RGBA']
            lines.extend(f'{SLOTS[k][0]}    '+', '.join(repr(v) for v in self.candidate['colors'][k]) for k in ('b','f','u','m','md','d'))
        self.set_details('\n'.join(lines+['',p['description']]))
        self.paint()

    def set_details(self,text):
        self.details.configure(state='normal')
        self.details.delete('1.0','end')
        self.details.insert('1.0',text)
        self.details.configure(state='disabled')

    def paint(self):
        c=self.picture
        c.delete('all')
        if self.index is None:return
        image=self.reference if self.show_test else self.live
        w,h=c.winfo_width(),c.winfo_height()
        if min(w,h)<12:return
        if image is not None:
            ratio=min(w/image.width,h/image.height,1.35)
            im=image.resize((max(1,round(image.width*ratio)),max(1,round(image.height*ratio))),Image.Resampling.LANCZOS)
            self.display=ImageTk.PhotoImage(im,master=c)
            c.create_image(w//2,h//2,image=self.display)
            if self.show_test:
                self.notice.set('Archived reference. Apply uses the palette on your current model.')
            elif self.editor.assets.profiles[self.source['species']].get('body_kernel')=='legacy-painted':
                self.notice.set('This painted texture keeps its appearance. The palette still saves with your design.')
            else:self.notice.set('Apply changes the design name and body colors. Eyes and model settings stay the same.')
        else:
            error=self.ref_error if self.show_test else self.error
            c.create_text(w//2,h//2,text=error or 'Rendering your design…',fill=WARM if error else MUTED,width=w-40)
            self.notice.set('Preview unavailable.' if error else 'Preparing this palette…')

    def apply(self):
        if self.candidate is None or self.closed:return
        self.editor.mode.set(RAW_MODE)
        self.editor.commit(self.candidate,show_design=True)
        self.editor.refresh_colors()
        self.close()

    def close(self):
        if self.closed:return
        self.closed=True
        self.task.close()
        for job in (self.pending,self.redraw):
            if job:self.window.after_cancel(job)
        self.images.clear()
        self.tiles.clear()
        self.window.grab_release()
        self.window.destroy()
        e=self.editor
        e.palette_browser=None
        if not e.closed:
            e.idle_playing.set(self.was_playing)
            e.toggle_idle()
