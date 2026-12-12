"""A temporary color edit. Only Apply commits a document or creates history."""
import colorsys
import copy
import time
import tkinter as tk
from studio_bindings import watch
import numpy as np
from PIL import Image, ImageTk

from skin_document import SLOTS, as_hex, hex_color, raw_number
from studio_preview import PreviewRequest
from studio_workspace import block, label, button, field, BG, PANEL, SURFACE, MINT, TEXT, EDGE, MUTED, WARM


class ColorEditor:
    def __init__(self, editor, slot, raw=False, live=True):
        self.e, self.slot = editor, slot
        self.live = live
        self.ui = editor.workspace
        self.source = copy.deepcopy(editor.doc)
        self.original = self.source['colors'][slot][:]
        self.value = self.original[:]
        self.closed = self.syncing = self.showing_original = False
        self.last_hue = self.preview_frame = None
        self.request = PreviewRequest(editor, self.rendered, self.failed)
        self.valid = True
        self.hue = 0.
        self.ui.inspect.clear()
        self.ui.picker = self
        self.ui.update_play()
        self.box = block(self.ui.rail, PANEL)
        self.box.place(x=0,y=0,relwidth=1,relheight=1)
        self.box.lift()
        self.notice = tk.StringVar()
        self.hex_text = tk.StringVar()
        self.raw = [tk.StringVar() for _ in range(4)]
        self.hsv_text = tk.StringVar()
        self.build()
        self.sync()
        self.explain()
        self.box.grab_set()
        target = self.entries[0] if raw else self.plane
        if raw:
            self.box.update_idletasks()
            self.scroll.yview_moveto(1.)
            target.selection_range(0,'end')
        target.focus_set()
        # Place the keyboard handlers before Entry class bindings. All
        # bindings are local to children of this temporary editor.
        self.attach(self.box)
        self.ui.hint.set('Editing ' + SLOTS[slot][0] + '. Hold Original to compare. Enter applies a value, Esc cancels.')
        if not live:
            self.old.configure(state='disabled')
            self.ui.hint.set('The previous image is shown. Correct the raw values and Apply to retry the preview.')

    def attach(self,widget):
        widget.bind('<Escape>',lambda ev:self.cancel())
        widget.bind('<Control-Return>',lambda ev:self.apply())
        widget.bind('<Tab>',self.traverse)
        widget.bind('<Shift-Tab>',self.traverse)
        widget.bind('<MouseWheel>',self.wheel)
        if isinstance(widget,tk.Entry):
            widget.bind('<Return>', lambda ev:self.apply())
        if isinstance(widget,tk.Button):
            widget.configure(highlightthickness=1,highlightbackground=PANEL,highlightcolor=MINT)
            widget.bind('<Return>',self.activate)
        for child in widget.winfo_children():
            self.attach(child)

    def activate(self,event):
        event.widget.invoke()
        return 'break'

    def traverse(self,event):
        # Tk's mouse grab leaves Tab free to reach the underlying document.
        # Keep tab order visual, including on short screens with a scrolled rail.
        order=[self.reset_button,self.old,self.plane,self.ribbon,self.hex_field,
               self.copy_button,*self.entries,*self.chips,self.cancel_button]
        if self.valid:order.append(self.apply_button)
        index=order.index(event.widget) if event.widget in order else -1
        target=order[(index+(-1 if event.state & 1 else 1))%len(order)]
        target.focus_set()
        if target not in (self.reset_button,self.cancel_button,self.apply_button):
            top=target.winfo_rooty()-self.scroll.winfo_rooty()
            bottom=top+target.winfo_height()-self.scroll.winfo_height()
            if top<0 or bottom>0:
                units=(top-8)//16 if top<0 else (bottom+23)//16
                self.scroll.yview_scroll(units,'units')
        return 'break'

    def build(self):
        top=block(self.box)
        top.pack(fill='x',padx=16,pady=(12,6))
        label(top,SLOTS[self.slot][0]+' color',TEXT,15,True).pack(side='left')
        self.reset_button=button(top,'Reset',self.reset,bg=PANEL,fg=MINT,py=4)
        self.reset_button.pack(side='right')
        bottom=block(self.box)
        bottom.pack(side='bottom',fill='x',padx=16,pady=(6,14))
        self.note_label=label(bottom,textvariable=self.notice,color=MUTED,size=9,height=2,wraplength=339)
        self.note_label.pack(fill='x',pady=(0,7))
        self.apply_button=button(bottom,'Apply color',self.apply,bg=MINT,fg=BG,px=16)
        self.apply_button.pack(side='right',fill='x',expand=True)
        self.cancel_button=button(bottom,'Cancel',self.cancel,px=22)
        self.cancel_button.pack(side='left',padx=(0,9))
        from tkinter import ttk
        self.scroll=tk.Canvas(self.box,highlightthickness=0,width=1,bg=PANEL,yscrollincrement=16)
        bar=ttk.Scrollbar(self.box,orient='vertical',command=self.scroll.yview,style='Studio.Vertical.TScrollbar')
        bar.pack(side='right',fill='y')
        self.scroll.pack(side='left',fill='both',expand=True)
        self.scroll.configure(yscrollcommand=bar.set)
        area=block(self.scroll,PANEL)
        pane=self.scroll.create_window((0,0),window=area,anchor='nw')
        area.bind('<Configure>',lambda ev:self.scroll.configure(scrollregion=self.scroll.bbox('all')))
        self.scroll.bind('<Configure>',lambda ev:self.scroll.itemconfigure(pane,width=ev.width))
        body=block(area)
        body.pack(fill='x',padx=16,pady=(2,6))
        row=block(body)
        row.pack(fill='x',pady=(0,8))
        self.old=button(row,'Original',lambda:None,py=10,width=14)
        self.old.pack(side='left',expand=True,fill='x',padx=(0,2))
        self.old.configure(bg=as_hex(self.original),fg=self.ink(self.original),
                           activebackground=as_hex(self.original),activeforeground=self.ink(self.original))
        for seq in ('<ButtonPress-1>','<KeyPress-space>'):
            self.old.bind(seq,lambda ev:self.compare(True))
        for seq in ('<ButtonRelease-1>','<KeyRelease-space>','<FocusOut>','<Leave>'):
            self.old.bind(seq,lambda ev:self.compare(False))
        self.new=label(row,'New',TEXT,10,True,width=14,pady=10)
        self.new.configure(anchor='center')
        self.new.pack(side='right',fill='x',expand=True)
        self.width,self.height=336,159
        self.plane=tk.Canvas(body,width=self.width,height=self.height,highlightthickness=1,
                             highlightcolor=MINT,highlightbackground=EDGE,bd=0,bg=BG,takefocus=True,cursor='crosshair')
        self.plane.pack(pady=(3,7))
        self.ribbon=tk.Canvas(body,width=self.width,height=18,highlightthickness=1,highlightbackground=EDGE,
                              highlightcolor=MINT,bd=0,bg=BG,takefocus=True,cursor='hand2')
        self.ribbon.pack()
        self.tint=ImageTk.PhotoImage(Image.fromarray(np.array([[self.hue_rgb(n/(self.width-1)) for n in range(self.width)]],dtype=np.uint8)).resize((self.width,18)))
        self.ribbon.create_image(1,1,image=self.tint,anchor='nw')
        for event in ('<ButtonPress-1>','<B1-Motion>'):
            self.plane.bind(event,self.choose_sv)
            self.ribbon.bind(event,self.choose_hue)
        for widget in (self.plane,self.ribbon):
            for arrow in ('Left','Right','Up','Down'):
                widget.bind('<'+arrow+'>',self.nudge)
        label(body,textvariable=self.hsv_text,color=MUTED,size=9).pack(anchor='w',pady=(4,7))
        row=block(body)
        row.pack(fill='x',pady=(0,8))
        label(row,'sRGB hex',TEXT,10,True).pack(side='left')
        self.hex_field=field(row,self.hex_text,12)
        self.hex_field.configure(font=('Consolas',11))
        self.hex_field.pack(side='left',padx=10)
        watch(self.box,self.hex_text,self.from_hex)
        self.copy_button=button(row,'Copy',self.copy_hex,py=4)
        self.copy_button.pack(side='right')
        label(body,'Exact RGBA',TEXT,11,True).pack(anchor='w',pady=(5,1))
        self.entries=[]
        for i,(name,var) in enumerate(zip(('R','G','B','A'),self.raw)):
            row=block(body)
            row.pack(fill='x',pady=2)
            label(row,name,('#ff9b91','#94e6c0','#9ec6ff',MUTED)[i],10,True,width=3).pack(side='left')
            entry=field(row,var,20)
            entry.configure(font=('Consolas',10))
            entry.pack(side='left',fill='x',expand=True)
            self.entries.append(entry)
            watch(self.box,var,self.from_raw)
        label(body,'Alpha is retained when choosing a new hue.',MUTED,9).pack(anchor='w',pady=(4,7))
        label(body,'Recent colors',TEXT,11,True).pack(anchor='w',pady=(6,5))
        row=block(body)
        row.pack(fill='x')
        self.chips=[]
        if self.ui.recent:
            for saved in self.ui.recent:
                chip=button(row,'',lambda c=saved:self.recall(c),px=0,py=4,width=3,bg=as_hex(saved))
                chip.configure(activebackground=as_hex(saved))
                chip.pack(side='left',padx=(0,4))
                self.chips.append(chip)
        else:
            label(row,'Applied colors appear here for this session.',MUTED,9).pack(anchor='w')

    def wheel(self,event):
        self.scroll.yview_scroll(-3 if event.delta>0 else 3,'units')
        return 'break'

    @staticmethod
    def ink(color):
        r,g,b=[max(0.,min(1.,v)) for v in color[:3]]
        return BG if .2126*r+.7152*g+.0722*b>.24 else 'white'

    @staticmethod
    def hue_rgb(h):
        return tuple(round(ch*255) for ch in colorsys.hsv_to_rgb(h,1.,1.))

    def draw(self):
        if self.last_hue!=self.hue:
            hue=np.array(self.hue_rgb(self.hue),dtype=np.float32)
            s=np.linspace(0.,1.,self.width,dtype=np.float32)[None,:,None]
            v=np.linspace(1.,0.,self.height,dtype=np.float32)[:,None,None]
            rgb=(255+(hue-255)*s)*v
            self.gradient=ImageTk.PhotoImage(Image.fromarray(np.rint(rgb).astype(np.uint8)))
            self.plane.delete('all')
            self.plane.create_image(1,1,image=self.gradient,anchor='nw')
            self.last_hue=self.hue
        x=1+round((self.width-1)*self.saturation)
        y=1+round((self.height-1)*(1-self.brightness))
        self.plane.delete('handle')
        for r,c in ((7,BG),(5,'white')):
            self.plane.create_oval(x-r,y-r,x+r,y+r,width=2,outline=c,tags='handle')
        x=1+round((self.width-1)*self.hue)
        self.ribbon.delete('handle')
        self.ribbon.create_rectangle(x-3,0,x+3,19,fill='white',outline=BG,width=2,tags='handle')
        self.hsv_text.set(f'Hue   {round(self.hue*360)}°       Saturation   {self.saturation:.0%}       Value   {self.brightness:.0%}')

    def choose_hue(self,event):
        self.ribbon.focus_set()
        self.hue=max(0.,min(1.,(event.x-1)/(self.width-1)))
        self.from_hsv()

    def choose_sv(self,event):
        self.plane.focus_set()
        self.saturation=max(0.,min(1.,(event.x-1)/(self.width-1)))
        self.brightness=max(0.,min(1.,1-(event.y-1)/(self.height-1)))
        self.from_hsv()

    def nudge(self,event):
        sign=1 if event.keysym in ('Right','Up') else -1
        if event.widget is self.ribbon:
            self.hue=(self.hue+sign/360)%1.
        elif event.keysym in ('Left','Right'):
            self.saturation=max(0.,min(1.,self.saturation+sign*.01))
        else:
            self.brightness=max(0.,min(1.,self.brightness+sign*.01))
        self.from_hsv()
        return 'break'

    def from_hsv(self):
        rgb=colorsys.hsv_to_rgb(self.hue,self.saturation,self.brightness)
        code=''.join(f'{round(v*255):02X}' for v in rgb)
        self.value=hex_color(code)[:3]+[self.value[3]]
        self.sync('hsv')
        self.queue(motion=True)

    def from_hex(self,*args):
        if self.syncing:return
        try:
            self.value=hex_color(self.hex_text.get().strip())[:3]+[self.value[3]]
        except ValueError:
            return self.invalid('Enter six hex digits, such as #E48D49.')
        self.sync('hex')
        self.queue()

    def from_raw(self,*args):
        if self.syncing:return
        try:
            # Preserve unchanged values even for colors beyond sRGB gamut.
            self.value=[old if var.get()==repr(old) else raw_number(var.get())
                        for var,old in zip(self.raw,self.value)]
        except (ValueError,OverflowError):
            return self.invalid('Complete all four decimal values. Scientific notation is supported.')
        self.sync('raw')
        self.queue()

    def invalid(self,text):
        self.request.invalidate()
        self.valid=False
        self.apply_button.configure(state='disabled')
        self.note_label.configure(fg=WARM)
        self.notice.set(text)

    def sync(self,source=None):
        self.syncing=True
        try:
            self.valid=True
            self.apply_button.configure(state='normal')
            code=as_hex(self.value)
            self.new.configure(bg=code,fg=self.ink(self.value))
            if source!='hex':self.hex_text.set(code)
            if source!='raw':
                for v,n in zip(self.raw,self.value):v.set(repr(n))
            if source!='hsv':
                hue,self.saturation,self.brightness=colorsys.rgb_to_hsv(*[v/255 for v in bytes.fromhex(code[1:])])
                if self.saturation:self.hue=hue
            self.draw()
        finally:
            self.syncing=False

    def explain(self):
        if not self.live:
            self.note_label.configure(fg=WARM)
            self.notice.set('Live preview unavailable. Apply a valid color to try rendering again.')
            return
        outside=any(v<0 or v>1 for v in self.value[:3])
        self.note_label.configure(fg=WARM if outside else MUTED)
        if outside:
            self.notice.set('Hex shows a clipped preview. Your exact RGBA values will be kept.')
        elif self.e.assets.profiles[self.source['species']].get('body_kernel')=='legacy-painted' and self.slot!='e':
            self.notice.set('This painted texture keeps its appearance. Studio still saves your color.')
        else:
            self.notice.set('Hold Original to compare. Apply saves one undoable change to your design.')

    def reset(self):
        self.value=self.original[:]
        self.sync()
        self.queue()

    def recall(self,saved):
        self.value=list(saved[:3])+[self.value[3]]
        self.sync()
        self.queue()

    def copy_hex(self):
        if not self.valid:return
        self.box.clipboard_clear()
        self.box.clipboard_append(as_hex(self.value))
        self.notice.set('Copied '+as_hex(self.value))

    def queue(self,motion=False):
        if self.closed:return
        if not self.live:
            self.explain()
            return
        if self.value==self.original:
            self.request.invalidate()
            self.preview_frame=None
            self.ui.inspect.present(self.e.image)
            self.explain()
            return
        self.notice.set('Updating preview…')
        self.note_label.configure(fg=MUTED)
        doc=copy.deepcopy(self.source)
        doc['colors'][self.slot]=self.value[:]
        e=self.e
        # Frame data is bound to this request. A resize issues a replacement
        # request before an old image can be displayed at the new dimensions.
        frame=(e.render_mesh,e.last_points,e.last_camera,e.image.size)
        # A continuous drag can display quick intermediate frames. Always
        # finish at the selected detail level, including for exact inputs.
        self.request.request(doc,e.render_quality,frame,delay=35 if motion else 55,
                             stream=e.image if motion else None)

    def rendered(self,image):
        self.preview_frame=image
        if not self.showing_original:self.ui.inspect.present(image)
        if self.request.pending is not None or self.request.refine is not None:
            self.notice.set('Live color preview. Full detail updates when you stop.')
        else:self.explain()

    def failed(self,error):
        self.preview_frame=None
        self.ui.inspect.present(self.e.image)
        self.note_label.configure(fg=WARM)
        self.notice.set('Preview unavailable. '+error)

    def compare(self,pressed):
        if self.closed or not self.live:return
        self.showing_original=pressed
        self.ui.inspect.present(self.e.image if pressed or self.preview_frame is None else self.preview_frame)

    def apply(self):
        if self.closed or not self.valid:return 'break'
        doc=copy.deepcopy(self.source)
        doc['colors'][self.slot]=self.value[:]
        if self.value!=self.original:
            recent=self.ui.recent
            color=tuple(self.value[:3])
            if color in recent:recent.remove(color)
            recent.insert(0,color)
            del recent[9:]
        self.close()
        self.e.commit(doc,show_design=True)
        return 'break'

    def cancel(self):
        self.close()
        return 'break'

    def close(self):
        if self.closed:return
        self.closed=True
        self.request.close()
        self.preview_frame = self.gradient = self.tint = None
        self.box.grab_release()
        self.box.destroy()
        self.ui.picker=None
        self.ui.update_play()
        self.e.idle_last=time.monotonic()
        self.ui.hint.set(self.ui.default_hint)
        if not self.e.closed:
            self.e.canvas.focus_set()
            if self.e.image is not None:self.ui.inspect.present(self.e.image)
