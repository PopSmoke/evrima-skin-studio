"""Experiment Lab layout, named section selectors and rendered result cards."""
import re
import tkinter as tk
from studio_bindings import watch
from tkinter import ttk, font
from PIL import Image, ImageTk
from skin_document import SLOTS
from studio_workspace import block, label, button, field, BG, PANEL, MINT, SURFACE, WARM, MUTED, TEXT, EDGE, SELECT
from studio_gallery import fit_text


from studio_theme import install_styles,theme_widgets


def result_title(row):
    """Use readable headings. Exact assignments stay in Details and exports."""
    label=row['label']
    if row.get('role'):
        parts=re.findall(r'\b(md|b|f|d|m|u|e)=\[',label)
        names=', '.join(SLOTS[key][0] for key in parts)
        return label.partition(':')[0]+('   ·   '+names if names else '')
    # Leave scientific notation untouched, including the "e" in 1e-12.
    label=re.sub(r'\b(md|b|f|d|m|u|e)\b',lambda m:SLOTS[m[0]][0],label)
    label=re.sub(r'\b[XYZ]{1,3}\b',lambda m:m[0].translate(str.maketrans('XYZ','RGB')),label)
    return label.replace('; ','    ·    ')


class SlotField(ttk.Combobox):
    """Map readable section names to the stable short keys stored in recipes."""
    def __init__(self,parent,variable,values):
        self.key=variable
        self.display=tk.StringVar()
        super().__init__(parent,textvariable=self.display,state='readonly')
        self.configure(values=values)
        watch(self,self.key,self.update_name)
        self.bind('<<ComboboxSelected>>',self.changed)

    def configure(self,cnf=None,**options):
        if 'values' in options:
            self.keys_for_values=list(options['values'])
            options['values']=[SLOTS[key][0] for key in self.keys_for_values]
        result=super().configure(cnf,**options)
        self.update_name()
        return result

    def update_name(self,*args):
        self.display.set(SLOTS.get(self.key.get(),('',))[0])

    def changed(self,event):
        if 0<=self.current()<len(self.keys_for_values):
            self.key.set(self.keys_for_values[self.current()])


class LabView:
    def header_area(self):
        window=self.window
        window.geometry(f'{min(1290,window.winfo_screenwidth()-30)}x{min(860,window.winfo_screenheight()-85)}')
        window.minsize(960,650)
        window.configure(bg=BG)
        install_styles(window)
        head=block(window,PANEL)
        head.pack(fill='x')
        label(head,'Experiment Lab',TEXT,16,True).pack(side='left',padx=(18,20),pady=13)
        button(head,'Close',self.close).pack(side='right',padx=15)
        self.source_label=label(head,self.source_summary(),MUTED,10,width=1)
        self.source_label.pack(side='left',fill='x',expand=True,padx=4)
        footer=block(window,PANEL)
        footer.pack(side='bottom',fill='x')
        self.status=tk.StringVar(value='Choose a section and run a batch. Your design stays unchanged until you apply a result.')
        self.progress=ttk.Progressbar(footer,maximum=1,value=0,length=145,style='Window.Horizontal.TProgressbar')
        self.progress.pack(side='right',padx=16)
        self.status_label=label(footer,textvariable=self.status,color=MUTED,size=9,height=2,wraplength=750)
        self.status_label.pack(side='left',fill='x',expand=True,padx=16,pady=4)
        footer.bind('<Configure>',lambda ev:self.status_label.configure(wraplength=max(450,ev.width-200)))
        area=block(window)
        area.pack(fill='both',expand=True)
        sidebar=block(area,PANEL,width=376)
        sidebar.pack(side='left',fill='y')
        sidebar.pack_propagate(False)
        controls=block(sidebar)
        controls.pack(side='bottom',fill='x',padx=13,pady=(6,9))
        scroller=block(sidebar)
        scroller.pack(fill='both',expand=True)
        canvas=tk.Canvas(scroller,highlightthickness=0,bg=PANEL,width=1,yscrollincrement=18)
        canvas.pack(side='left',fill='both',expand=True)
        self.control_scroll=canvas
        bar=ttk.Scrollbar(scroller,orient='vertical',style='Studio.Vertical.TScrollbar',command=canvas.yview)
        bar.pack(side='right',fill='y')
        canvas.configure(yscrollcommand=bar.set)
        left=block(canvas,PANEL)
        pane=canvas.create_window((0,0),window=left,anchor='nw')
        left.bind('<Configure>',lambda ev:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda ev:canvas.itemconfigure(pane,width=ev.width))
        def wheel(event):
            if event.widget is canvas or str(event.widget).startswith(str(left)):
                if canvas.bbox('all')[3]>canvas.winfo_height():
                    canvas.yview_scroll(-2 if event.delta>0 else 2,'units')
                return 'break'
        self.window.bind('<MouseWheel>',wheel,add='+')
        self.lock_toggle=button(left,'Channel locks',self.toggle_locks,anchor='w',fg=MINT,py=5)
        self.lock_toggle.pack(fill='x',padx=10,pady=(12,2))
        return area,left,controls

    def toggle_locks(self):
        if self.lockbox.winfo_manager():
            self.lockbox.pack_forget()
        else:
            self.lockbox.pack(fill='x',after=self.lock_toggle,padx=10,pady=(4,2))
        self.lock_caption()
        self.control_scroll.yview_moveto(0.)

    def lock_caption(self):
        count=sum(sum(values) for values in self.lock_values().values())
        marker='−' if self.lockbox.winfo_manager() else '+'
        text='Eyes locked' if count==3 and all(self.lock_values()['e']) else f'{count} of 21 locked'
        self.lock_toggle.configure(text=f'{marker}    Channel locks       ·       {text}')

    def build_results(self,area,left,controls):
        self.quality=tk.StringVar(value='256')
        info=block(controls)
        info.pack(fill='x')
        label(info,'Preview detail',MUTED,9).pack(side='left')
        detail=ttk.Combobox(info,textvariable=self.quality,values=('256','512'),width=5,state='readonly',style='Studio.TCombobox')
        detail.pack(side='left',padx=8)
        detail.bind('<MouseWheel>',lambda ev:'break')
        button(info,'Saved recipes…',self.open_recipes,bg=PANEL,fg=MINT,px=4,py=3,size=9).pack(side='right')
        jobs=block(controls)
        jobs.pack(fill='x',pady=(9,0))
        self.run_button=button(jobs,'Run batch',self.run,bg=MINT,fg=BG)
        self.run_button.pack(side='left',fill='x',expand=True)
        self.cancel_button=button(jobs,'Cancel',self.cancel,state='disabled')
        self.cancel_button.pack(side='left',padx=5)
        self.clear_button=button(jobs,'Clear',self.clear,state='disabled')
        self.clear_button.pack(side='left')
        right=block(area)
        right.pack(side='left',fill='both',expand=True,padx=15,pady=8)
        header=block(right)
        header.pack(fill='x',pady=(2,4))
        self.detail_toggle=button(header,'Details',self.toggle_details,px=8,py=4)
        self.detail_toggle.pack(side='right')
        self.compare_button=button(header,'Hold baseline',lambda:None,bg=BG,fg=MINT,py=4,state='disabled')
        self.compare_button.pack(side='right',padx=5)
        for event in ('<ButtonPress-1>','<KeyPress-space>'):
            self.compare_button.bind(event,lambda ev:self.hold(True))
        for event in ('<ButtonRelease-1>','<Leave>','<KeyRelease-space>','<FocusOut>'):
            self.compare_button.bind(event,lambda ev:self.hold(False))
        self.title=label(header,'Current design',TEXT,13,True,width=1)
        self.title.pack(side='left',fill='x',expand=True)
        self.subtitle=label(right,'Run a batch to compare variations in the same pose and light.',MUTED,9,width=1)
        self.subtitle.pack(fill='x')
        actions=block(right)
        actions.pack(side='bottom',fill='x',pady=(5,0))
        self.apply_button=button(actions,'Apply result',self.apply,bg=MINT,fg=BG,state='disabled',px=12)
        self.apply_button.pack(side='right')
        self.export_button=button(actions,'Export JSON…',self.export_selected,px=8,state='disabled')
        self.export_button.pack(side='right',padx=6)
        self.favorite_button=button(actions,'☆ Favorite',self.toggle_favorite,px=8,state='disabled')
        self.favorite_button.pack(side='left')
        self.refine_button=button(actions,'Refine',self.refine_selected,px=8,state='disabled')
        self.refine_button.pack(side='left',padx=6)
        self.more=ttk.Menubutton(actions,text='More',style='Window.TMenubutton')
        self.more.pack(side='left',ipady=3)
        self.name=tk.StringVar()
        watch(self.window,self.name,self.remember_name)
        name_row=block(right)
        name_row.pack(side='bottom',fill='x',pady=(8,0))
        label(name_row,'Result name',MUTED,9).pack(side='left',padx=(0,8))
        self.name_entry=field(name_row,self.name)
        self.name_entry.pack(side='left',fill='x',expand=True)
        self.name_entry.configure(state='disabled')
        self.strip=tk.Canvas(right,height=109,width=1,bg=BG,highlightthickness=0,takefocus=True)
        self.strip.pack(side='bottom',fill='x')
        self.strip.bind('<Button-1>',self.choose_by_mouse)
        self.strip.bind('<Configure>',lambda ev:self.render_strip())
        self.strip.bind('<Left>',lambda ev:self.step(-1))
        self.strip.bind('<Right>',lambda ev:self.step(1))
        self.strip.bind('<MouseWheel>',lambda ev:self.step(-1 if ev.delta>0 else 1))
        self.strip_photos=[]
        self.strip_face=font.Font(family='Segoe UI',size=9)
        self.index=None
        nav=block(right)
        nav.pack(side='bottom',fill='x',pady=(0,4))
        self.next_button=button(nav,'Next  ›',lambda:self.step(1),py=2,px=8)
        self.next_button.pack(side='right')
        self.prev_button=button(nav,'‹  Previous',lambda:self.step(-1),py=2,px=8)
        self.prev_button.pack(side='right',padx=4)
        self.counter=label(nav,'Results',TEXT,11,True)
        self.counter.pack(side='left')
        self.view=block(right,BG)
        self.view.pack(fill='both',expand=True,pady=4)
        self.canvas=tk.Canvas(self.view,highlightthickness=0,width=1,height=1,bg=BG)
        self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<Configure>',lambda ev:self.paint_picture())
        self.details=tk.Text(self.view,width=1,height=1,state='disabled',bg=PANEL,fg=TEXT,relief='flat',bd=0,
                             padx=12,pady=9,selectbackground=SELECT,wrap='word',font=('Consolas',10))
        self.details_scroll=ttk.Scrollbar(self.view,orient='vertical',command=self.details.yview,
                                          style='Studio.Vertical.TScrollbar')
        self.details.configure(yscrollcommand=self.details_scroll.set)
        self.details_open=self.holding=False
        self.setup_workflow(controls,actions)
        self.setup_discovery()
        theme_widgets(left)
        self.tabs.bind('<<NotebookTabChanged>>',lambda ev:self.control_scroll.yview_moveto(0.))
        self.lock_caption()
        self.render_strip()
        self.actions(False)

    def toggle_details(self):
        self.details_open=not self.details_open
        if self.details_open:
            self.details.place(relwidth=1,relheight=1,width=-16)
            self.details_scroll.place(relx=1,x=-16,width=16,relheight=1)
            self.details_scroll.lift()
            self.details.lift()
        else:
            self.details.place_forget()
            self.details_scroll.place_forget()
        self.detail_toggle.configure(text='Show preview' if self.details_open else 'Details')

    def hold(self,on):
        if self.closed or self.baseline is None:return
        if on and self.details_open:self.toggle_details()
        self.holding=on
        self.paint_picture()

    def paint_picture(self):
        if self.closed:return
        row=self.selected()
        image=self.baseline if self.holding else row.get('image') if row is not None else self.start_image
        self.canvas.delete('all')
        w,h=self.canvas.winfo_width(),self.canvas.winfo_height()
        if min(w,h)<12:return
        if image is None:
            self.canvas.create_text(w//2,h//2,text='Preview unavailable',fill=MUTED)
            return
        ratio=min(w/image.width,h/image.height)
        picture=image.resize((max(1,round(image.width*ratio)),max(1,round(image.height*ratio))),Image.Resampling.LANCZOS)
        self.photo=ImageTk.PhotoImage(picture)
        self.canvas.create_image(w//2,h//2,image=self.photo)
        if self.holding:
            self.canvas.create_text(9,8,text='Baseline',anchor='nw',fill=MINT,font=('Segoe UI',11,'bold'))

    def render_strip(self):
        if self.closed:return
        n=len(self.rows)
        index=self.index if self.index is not None else 0
        self.counter.configure(text=f'Results   ·   {max(0,n-1)}' if n else 'Results')
        self.prev_button.configure(state='normal' if n and index>0 else 'disabled')
        self.next_button.configure(state='normal' if n and index<n-1 else 'disabled')
        self.strip.delete('all')
        self.strip_photos.clear()
        width=self.strip.winfo_width()
        self.visible_count=max(3,min(7,width//130))
        self.card_width=width/self.visible_count
        if width<90:return
        self.start=index//self.visible_count*self.visible_count
        if not n:
            self.strip.create_rectangle(0,0,width,107,fill=PANEL,outline=EDGE)
            self.strip.create_text(width//2,53,text='Run a batch to see your results here.',fill=MUTED,font=self.strip_face)
            return
        for i,row in enumerate(self.rows[self.start:self.start+self.visible_count],self.start):
            x=round((i-self.start)*self.card_width)
            w=int(self.card_width)-6
            selected=i==self.index
            self.strip.create_rectangle(x+1,1,x+w,107,fill=BG,outline=MINT if selected else EDGE,width=2 if selected else 1)
            if 'image' in row:
                thumb=row['image'].copy()
                thumb.thumbnail((w-4,79),Image.Resampling.LANCZOS)
                photo=ImageTk.PhotoImage(thumb)
                self.strip_photos.append(photo)
                self.strip.create_image(x+w//2,41,image=photo)
            if row.get('favorite'):
                self.strip.create_text(x+8,4,anchor='nw',text='★',fill=WARM,font=('Segoe UI',11))
            self.strip.create_rectangle(x+2,81,x+w-1,106,fill=SELECT if selected else PANEL,outline='')
            summary='Baseline' if row.get('baseline') else f'{i:02d}   ·   '
            if not row.get('baseline'):
                m=row.get('metrics')
                summary+=('Unavailable' if 'error' in row else 'Identical' if m and m['same_as'] else f'{m["changed_percent"]:.1f}%' if m else 'No reference')
            self.strip.create_text(x+w//2,93,text=fit_text(summary,self.strip_face,w-7),font=self.strip_face,fill=MINT if selected else TEXT)

    def choose_by_mouse(self,event):
        if not self.rows:return
        self.strip.focus_set()
        index=self.start+int(event.x/self.card_width)
        if 0<=index<len(self.rows):
            self.select_result(index)

    def step(self,delta):
        if self.index is not None:
            self.select_result(max(0,min(len(self.rows)-1,self.index+delta)))
        return 'break'

    def select_result(self,index):
        if 0<=index<len(self.rows):
            self.index=index
            self.show()

    def selected(self):
        return self.rows[self.index] if self.index is not None and self.index<len(self.rows) else None

    def update_result(self,row):
        self.holding=False
        self.render_strip()
        self.paint_picture()
        favorite=row.get('favorite')
        self.favorite_button.configure(text='★ Favorite' if favorite else '☆ Favorite',fg=WARM if favorite else TEXT)
        m=row.get('metrics')
        message='No reference image available.'
        if row.get('baseline'):message='Original skin for this batch.'
        elif 'error' in row:message='Preview unavailable. Open Details for the error.'
        elif m:message=f'{m["changed_percent"]:.1f}% of visible model pixels changed from the baseline.'
        self.subtitle.configure(text=message+f'    ·    {self.batch_size} px    ·    {self.lighting_label}')
