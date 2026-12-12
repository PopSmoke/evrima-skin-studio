"""Skin Studio's main window. Document validation and saving stay in SkinEditor."""
import tkinter as tk
from tkinter import ttk
import random
import copy
from skin_document import SLOTS, RAW_MODE, BYTE_HEX_MODE, hex_color, as_hex
from skin_lighting import PRESETS, DIRECTIONS
from studio_regions import popup
from studio_inspect import Inspector, PatternStrip, MINT, PANEL, BG, TEXT, MUTED, EDGE, WARM

SURFACE = '#202f3c'
DEEP = '#101921'
SELECT = '#20413d'
ORDER = ('b','f','u','m','md','d','e')
PALETTES = {
    'Ember Ridge':'EE5829 312129 D58143 934239 EFD498 2C1A15 FFBE42',
    'Tidepool':'7ED6D6 151F2D 388982 1B4858 E4CD9D 213344 BDE4B9',
    'Ghost Pine':'BC7650 2F3841 B5B9AF 6B757B FBE7C0 3D464F FFE99E',
    'Black Cherry':'F33B4B 1F151C 963B56 4C2137 ECC4A7 332235 F2984D',
    'Original':None
}


def block(parent, color=None, **kw):
    return tk.Frame(parent, bg=color or parent['bg'], **kw)


def label(parent, text='', color=TEXT, size=10, bold=False, **kw):
    return tk.Label(parent,text=text,fg=color,bg=parent['bg'],font=('Segoe UI',size,'bold' if bold else 'normal'),
                    anchor='w',justify='left',bd=0,**kw)


def button(parent, text, cmd, *, bg=SURFACE, fg=TEXT, size=10, px=10, py=6, **kw):
    return tk.Button(parent,text=text,command=cmd,bg=bg,fg=fg,activebackground='#355060' if bg!=MINT else '#b1f4d4',
                     activeforeground=fg,disabledforeground='#788b9a',cursor='hand2',relief='flat',
                     bd=0,highlightthickness=0,padx=px,pady=py,font=('Segoe UI',size,'bold' if bg==MINT else 'normal'),**kw)


def field(parent, var, width=12):
    return tk.Entry(parent, textvariable=var,bg=DEEP,fg=TEXT,insertbackground=MINT,disabledbackground='#15202a',
                    disabledforeground='#8299ac',relief='flat',bd=4,highlightthickness=1,highlightbackground=EDGE,
                    highlightcolor=MINT,selectbackground='#356359',width=width,font=('Segoe UI',10))


def check(parent, text, var, cmd=None):
    return tk.Checkbutton(parent,text=text,variable=var,command=cmd,anchor='w',bg=parent['bg'],fg=TEXT,
                          activebackground=parent['bg'],activeforeground=MINT,selectcolor=BG,bd=0,
                          disabledforeground=MUTED,font=('Segoe UI',10),cursor='hand2')


def line(parent):
    block(parent,EDGE,height=1).pack(fill='x',pady=11)


def combo(parent,var,values,fn,width=15):
    box=ttk.Combobox(parent,textvariable=var,values=tuple(values),state='readonly',width=width,
                     font=('Segoe UI',10),style='Studio.TCombobox')
    box.bind('<<ComboboxSelected>>',lambda ev:fn())
    box.bind('<MouseWheel>',lambda ev:'break')
    return box


def scale(parent, **kw):
    return tk.Scale(parent,orient='horizontal',showvalue=False,relief='flat',bd=0,bg='#6fbda6',
                    highlightthickness=0,troughcolor='#344957',fg=MINT,activebackground=MINT,
                    sliderlength=14,width=13,sliderrelief='flat',**kw)


class Workspace:
    def __init__(self,e,modes):
        self.e=e
        self.picker=None
        self.export_window=None
        self.species_browser=None
        self.recent=[]
        self.modes=modes
        root=e.root
        root.configure(bg=BG)
        root.title('Evrima Skin Studio 1.14.0 Preview')
        root.minsize(960,650)
        root.geometry(f'{min(1420,root.winfo_screenwidth()-36)}x{min(910,root.winfo_screenheight()-85)}')
        self.hint=tk.StringVar()
        self.default_hint='Click the model to find color regions. Drag to turn, scroll to zoom.'
        self.hint.set(self.default_hint)
        self.inspect=Inspector(e,self)
        self.strip=PatternStrip(e,self)
        self.locks={k:tk.BooleanVar(value=False) for k in ORDER}
        self.sections={}
        self.tabs={}
        self.region_buttons={}
        self.raw_buttons={}
        self.palette_rows={}
        self.growth_var=tk.DoubleVar(value=100.)
        self.play_text=tk.StringVar(value='Pause')
        e.idle_playing.trace_add('write',lambda *_:self.update_play())
        # Workspace and tool windows share colors but keep separate style
        # names so applying a dialog theme cannot resize the main editor.
        style=ttk.Style(root)
        style.theme_use('clam')
        style.configure('Studio.TCombobox',foreground=TEXT,arrowsize=13,arrowcolor=MINT,fieldbackground=BG,
                        background=SURFACE,padding=5,bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE)
        style.map('Studio.TCombobox',fieldbackground=[('readonly',BG)],foreground=[('readonly',TEXT)],
                  selectbackground=[('readonly',BG)],selectforeground=[('readonly',TEXT)],background=[('active',EDGE)])
        style.configure('Studio.Vertical.TScrollbar',troughcolor=PANEL,background=EDGE,bordercolor=PANEL,
                        arrowcolor=MUTED,darkcolor=PANEL,lightcolor=PANEL,arrowsize=11)
        style.map('Studio.Vertical.TScrollbar',background=[('disabled',SURFACE),('active','#496372'),('!active',EDGE)])
        self.header()
        block(root,EDGE,height=1).pack(fill='x')
        foot=block(root,PANEL)
        foot.pack(side='bottom',fill='x')
        button(foot,'Help  /  About',e.open_help,bg=PANEL,fg=MINT,size=9).pack(side='right',padx=12)
        label(foot,color=MUTED,size=9,textvariable=e.status,width=1).pack(side='left',fill='x',expand=True,padx=18)
        self.chrome_visible=True
        self.patterns_visible=True
        self.rail_preferred=383
        self.rail=block(root,PANEL,width=self.rail_preferred)
        self.rail.pack(side='right',fill='y')
        self.rail.pack_propagate(False)
        self.build_divider()
        self.scene_frame=block(root,BG)
        self.scene_frame.pack(fill='both',expand=True)
        self.viewport(self.scene_frame)
        self.sidebar()
        root.protocol('WM_DELETE_WINDOW',e.close)
        for key,fn in (('<Control-s>',e.save_project),('<Control-o>',e.open_file),('<Control-e>',self.export),
                       ('<Control-n>',e.reset),('<F1>',e.open_help),('<Control-k>',self.browse_species)):
            root.bind(key,lambda ev,f=fn:self.shortcut(ev,f))
        root.bind('<Escape>',lambda ev:self.shortcut(ev,self.inspect.clear) if self.chrome_visible else None)
        root.bind('<Control-z>',lambda ev:e.history_shortcut(ev,False))
        root.bind('<Control-y>',lambda ev:e.history_shortcut(ev,True))
        root.bind('<Control-Shift-Z>',lambda ev:e.history_shortcut(ev,True))
        root.bind('<MouseWheel>',self.scroll_rail,add='+')
        root.bind('<F4>',lambda ev:self.shortcut(ev,lambda:self.page('Scene')))
        # Small legacy controls still provide model notes for the Help dialog.
        e.details=tk.Text(root)
        e.animation_box=ttk.Combobox(root,textvariable=e.animation_name)
        self.page('Colors')

    def set_chrome_visible(self,visible):
        """Keep the OpenGL view and all editor controls alive in photography mode."""
        if visible==self.chrome_visible:return
        self.chrome_visible=visible
        if not visible:
            self.inspect.clear()
            self.e.canvas.focus_set()
            self.hidden_controls=[]
            # Restore pack order as well as dimensions. In particular, the
            # timeline must claim its space before the expanding viewport.
            for parent,view in ((self.e.root,self.scene_frame),(self.scene_frame,self.e.canvas)):
                for widget in parent.pack_slaves():
                    if widget is view:continue
                    options=widget.pack_info()
                    # Tk's "-in" overrides "-before" when both are supplied.
                    options.pop('in',None)
                    self.hidden_controls.append((widget,view,options))
                    widget.pack_forget()
        else:
            for widget,view,options in self.hidden_controls:
                widget.pack(before=view,**options)
            self.hidden_controls.clear()
            self.fit_sidebar()

    def build_divider(self):
        root=self.e.root
        self.rail_drag=None
        self.resize_hint=tk.StringVar(value='Drag to resize the sidebar. Double-click to reset its width.')
        self.divider=tk.Canvas(root,width=10,height=1,highlightthickness=0,bd=0,
                               bg=PANEL,takefocus=True,cursor='sb_h_double_arrow')
        grip=self.divider
        grip.pack(side='right',fill='y')
        grip.bind('<Configure>',self.paint_divider)
        grip.bind('<Enter>',lambda ev:self.divider_hint(True))
        grip.bind('<Leave>',lambda ev:self.divider_hint(False))
        grip.bind('<FocusIn>',self.paint_divider)
        grip.bind('<FocusOut>',self.paint_divider)
        grip.bind('<ButtonPress-1>',self.start_resize)
        grip.bind('<B1-Motion>',self.resize_sidebar)
        grip.bind('<ButtonRelease-1>',self.stop_resize)
        grip.bind('<Double-Button-1>',lambda ev:self.set_sidebar_width(383))
        grip.bind('<Home>',lambda ev:self.set_sidebar_width(383))
        for key,step in (('<Left>',16),('<Right>',-16)):
            grip.bind(key,lambda ev,n=step:self.set_sidebar_width(self.rail.winfo_width()+n))
        root.bind('<Configure>',lambda ev:self.fit_sidebar() if ev.widget is root else None,add='+')

    def divider_hint(self,active):
        self.paint_divider(active=active)
        self.hint_label.configure(textvariable=self.resize_hint if active and not self.inspect.mode else self.hint)

    def paint_divider(self,event=None,active=False):
        d=self.divider
        h=d.winfo_height()
        active=active or self.rail_drag is not None or d.tk.call('focus')==str(d)
        d.delete('all')
        d.create_line(0,0,0,h,fill=MINT if active else EDGE)
        for x in (4,7):
            d.create_line(x,h//2-18,x,h//2+18,fill=MINT if active else MUTED)

    def start_resize(self,event):
        self.divider.focus_set()
        self.rail_drag=event.x_root,self.rail.winfo_width()
        self.paint_divider()

    def resize_sidebar(self,event):
        if self.rail_drag is None:return
        start,width=self.rail_drag
        self.set_sidebar_width(width+start-event.x_root)

    def stop_resize(self,event):
        self.rail_drag=None
        self.paint_divider()

    def sidebar_limit(self):
        # Leave the species selector, comparison and playback controls usable.
        return min(580,max(360,self.e.root.winfo_width()-570))

    def set_sidebar_width(self,width):
        self.rail_preferred=max(360,min(width,self.sidebar_limit()))
        self.fit_sidebar()

    def fit_sidebar(self):
        # A smaller window may constrain a preferred width temporarily.
        # Expanding the window should recover the user's chosen width.
        if self.chrome_visible:
            width=min(self.rail_preferred,self.sidebar_limit())
            if width!=int(self.rail['width']):self.rail.configure(width=width)

    def shortcut(self,event,fn):
        if event.widget.winfo_toplevel()==self.e.root and self.e.root.grab_current() is None:
            fn()
            return 'break'

    def header(self):
        e=self.e
        h=block(e.root,PANEL)
        h.pack(fill='x',ipady=10)
        mark=tk.Canvas(h,width=34,height=32,bg=PANEL,highlightthickness=0)
        mark.pack(side='left',padx=(19,6))
        for n in (0,10,20):
            mark.create_polygon(n+1,29,n+7,8,n+15,3,n+7,24,fill=MINT)
        label(h,'Skin Studio',TEXT,15,True).pack(side='left',padx=(0,15))
        menu=tk.Menubutton(h,text='File  ▾',font=('Segoe UI',10),fg=TEXT,bg=PANEL,activebackground=EDGE,
                           activeforeground=TEXT,relief='flat',cursor='hand2')
        menu.pack(side='left')
        files=tk.Menu(menu,tearoff=False)
        self.file_menu=files
        for text,fn,key in [('New design',e.reset,'Ctrl+N'),('Open project or skin…',e.open_file,'Ctrl+O'),
                            ('Save project…',e.save_project,'Ctrl+S'),('Export skin colors…',self.export,'Ctrl+E'),
                            ('Save image…',e.save_preview,''),('Close',e.close,'')]:
            files.add_command(label=text,command=fn,accelerator=key)
        files.insert_command(2,label='Browse species…',command=self.browse_species,accelerator='Ctrl+K')
        menu.configure(menu=files)
        name=field(h,e.name,18)
        name.pack(side='left',padx=(12,5))
        self.bind_entry(name)
        self.dirty=label(h,'',WARM,9)
        self.dirty.pack(side='left')
        button(h,'Export skin',self.export,bg=MINT,fg='#102b25',px=16).pack(side='right',padx=(6,18))
        button(h,'Save project',e.save_project).pack(side='right',padx=3)
        e.redo_button=button(h,'Redo',e.redo,bg=PANEL,state='disabled')
        e.redo_button.pack(side='right',padx=(0,9))
        self.undo=button(h,'Undo',e.undo,bg=PANEL)
        self.undo.pack(side='right')
        button(h,'Library',e.open_library,bg=PANEL,fg=MINT).pack(side='right',padx=3)

    def export(self):
        e=self.e
        if self.export_window:
            self.export_window.window.lift()
            return self.export_window
        if not e.apply_controls():return
        from studio_export import ExportWindow
        self.export_window=ExportWindow(e)
        return self.export_window

    def bind_entry(self,widget):
        for seq in ('<Return>','<FocusOut>'):
            widget.bind(seq,lambda ev:self.e.apply_controls())

    def viewport(self,scene):
        e=self.e
        h=block(scene)
        h.pack(fill='x',padx=19,pady=(15,3))
        self.split=button(h,'Compare original',lambda:self.inspect.start('split'))
        self.split.pack(side='right')
        button(h,'Fit view',e.reset_camera,bg=BG,fg=MUTED).pack(side='right',padx=6)
        e.species_box=combo(h,e.species,sorted(e.assets.profiles),self.change_species,19)
        e.species_box.configure(font=('Segoe UI',14,'bold'))
        e.species_box.pack(side='left')
        self.browse_button=button(h,'Browse',self.browse_species,fg=MINT,px=7,py=6)
        self.browse_button.pack(side='left',padx=(6,0))
        self.meta=label(h,color=MUTED,size=10)
        self.meta.pack(side='left',padx=13)
        h.bind('<Configure>',lambda ev:self.update_meta(ev.width))
        pattern=block(scene,'#121d26')
        pattern.pack(side='bottom',fill='x')
        row=block(pattern)
        row.pack(fill='x',padx=19,pady=(8,4))
        label(row,'Patterns',TEXT,12,True).pack(side='left')
        self.strip_toggle=button(row,'Hide strip',self.toggle_patterns,bg=row['bg'],fg=MUTED,py=2,size=9)
        self.strip_toggle.pack(side='left',padx=5)
        self.pager_group=block(row)
        self.pager_group.pack(side='right')
        self.pagers=[]
        for step,txt in [(1,'›'),(-1,'‹')]:
            pg=button(self.pager_group,txt,lambda n=step:self.strip.page(n),size=12,px=10,py=0)
            pg.pack(side='right',padx=2)
            self.pagers.append(pg)
        self.pattern_gallery=button(row,'All patterns',e.open_patterns,bg=row['bg'],fg=MINT,py=2,size=9)
        self.pattern_gallery.pack(side='right',padx=5)
        self.cards=block(pattern)
        self.cards.pack(fill='x',padx=15,pady=(1,13))
        bar=block(scene)
        bar.pack(side='bottom',fill='x',padx=17,pady=(0,10))
        button(bar,'',self.play,textvariable=self.play_text,px=9,py=4,width=5).pack(side='left')
        button(bar,'Restart',e.restart_animation,bg=BG,fg=MUTED,px=6).pack(side='left')
        button(bar,'Pose',e.reference_pose,bg=BG,fg=MUTED,px=6).pack(side='left')
        combo(bar,e.animation_speed,['0.25','0.5','1','2'],lambda:None,4).pack(side='right',padx=4)
        label(bar,'Speed',MUTED,9).pack(side='right')
        check(bar,'Loop',e.animation_loop).pack(side='right',padx=4)
        label(bar,color=MUTED,size=9,textvariable=e.animation_time,width=17).pack(side='right',padx=5)
        scale(bar,from_=0.,to=1.,resolution=.001,variable=e.animation_position,command=e.scrub_animation).pack(fill='x',expand=True,side='left',padx=7)
        # Keep the canvas stable while the inspection controls appear. A
        # viewport resize invalidates the pixel coordinates of a held frame.
        info=block(scene,height=24)
        info.pack_propagate(False)
        info.pack(side='bottom',fill='x',padx=19,pady=4)
        label(info,color=MUTED,size=9,textvariable=e.light_label).pack(side='right')
        label(info,color=MINT,size=9,textvariable=e.preview_label).pack(side='left')
        self.return_button=button(info,'Back to edit   Esc',self.inspect.clear,fg=MINT,bg=BG,size=9,py=1)
        self.hover_button=button(info,'Hover regions',lambda:self.inspect.start('hover'),fg=MINT,bg=SURFACE,size=9,py=1)
        self.hover_button.pack(side='left',padx=(12,0))
        self.hint_label=label(scene,textvariable=self.hint,color=MUTED,size=10,wraplength=750,height=2)
        self.hint_label.pack(fill='x',padx=20,pady=(3,0))
        scene.bind('<Configure>',lambda ev:self.hint_label.configure(wraplength=max(320,ev.width-44)))
        e.canvas=tk.Canvas(scene,background=BG,highlightthickness=0,cursor='crosshair',width=1,height=1)
        e.canvas.pack(fill='both',expand=True)
        e.canvas.bind('<Motion>',self.inspect.hover_motion)
        e.canvas.bind('<Leave>',lambda ev:self.inspect.hover_motion())
        for seq,fn in [('<ButtonPress-1>',self.inspect.press),('<B1-Motion>',self.inspect.move),
                       ('<ButtonRelease-1>',self.inspect.release),('<MouseWheel>',e.wheel),
                       ('<Configure>',lambda ev:e.schedule_draw())]:
            e.canvas.bind(seq,fn)

    def toggle_patterns(self):
        self.patterns_visible=not self.patterns_visible
        if self.patterns_visible:
            self.cards.pack(fill='x',padx=15,pady=(1,13))
            self.pager_group.pack(side='right',before=self.pattern_gallery)
            self.strip_toggle.configure(text='Hide strip')
        else:
            self.cards.pack_forget()
            self.pager_group.pack_forget()
            self.strip_toggle.configure(text='Show strip')

    def update_play(self):
        if self.picker:
            self.play_text.set('Held')
            return
        moving=self.e.idle_playing.get() and not self.inspect.mode
        self.play_text.set('Pause' if moving else 'Play')

    def play(self):
        self.e.idle_playing.set(bool(self.inspect.mode) or not self.e.idle_playing.get())
        self.e.toggle_idle()

    def sidebar(self):
        e=self.e
        rail=self.rail
        tabs=block(rail)
        tabs.pack(fill='x',padx=13,pady=(16,9))
        self.scroll=tk.Canvas(rail,bg=PANEL,highlightthickness=0,width=1,yscrollincrement=18)
        sb=ttk.Scrollbar(rail,orient='vertical',command=self.scroll.yview,style='Studio.Vertical.TScrollbar')
        sb.pack(side='right',fill='y')
        self.scroll.pack(side='left',fill='both',expand=True)
        self.scroll.configure(yscrollcommand=sb.set)
        self.host=block(self.scroll,PANEL)
        self.pane=self.scroll.create_window((0,0),window=self.host,anchor='nw')
        self.host.bind('<Configure>',lambda ev:self.scroll.configure(scrollregion=self.scroll.bbox('all')))
        self.scroll.bind('<Configure>',self.size_sections)
        for name in ('Colors','Model','Scene','View','Tools'):
            self.tabs[name]=button(tabs,name,lambda n=name:self.page(n),px=6)
            self.tabs[name].pack(side='left',expand=True,fill='x',padx=2)
            self.sections[name]=block(self.host)
        self.colors(self.sections['Colors'])
        from studio_scene_ui import ScenePanel
        self.scenes=ScenePanel(self,self.sections['Scene'])
        box=self.sections['Model']
        label(box,'Model settings',TEXT,13,True).pack(fill='x',pady=(5,9))
        def control(parent,name,var,choices,fn):
            label(parent,name,MUTED).pack(fill='x',pady=(6,3))
            c=combo(parent,var,choices,fn)
            c.pack(fill='x',pady=(0,5))
            return c
        e.pattern_box=control(box,'Pattern',e.pattern,[],e.apply_controls)
        e.material_notice=label(box,color=WARM,wraplength=320)
        e.material_notice.pack(fill='x')
        control(box,'Sex',e.sex,['Male','Female'],e.apply_controls)
        for text,var in [('Growth (%)',e.growth),('Variation',e.variation)]:
            row=block(box)
            row.pack(fill='x',pady=(11,4))
            label(row,text).pack(side='left')
            entry=field(row,var,10)
            entry.pack(side='right')
            self.bind_entry(entry)
            if var is e.growth:
                self.slider=scale(box,from_=0,to=100,resolution=.1,variable=self.growth_var,command=self.growth_input)
                self.slider.pack(fill='x')
                self.slider.bind('<ButtonRelease-1>',lambda ev:e.root.after_idle(e.apply_controls))
                self.slider.bind('<KeyRelease>',lambda ev:e.root.after_idle(e.apply_controls))
        e.prime_box=check(box,'Prime',e.prime,e.apply_controls)
        e.prime_box.pack(fill='x',pady=10)
        e.shape_note=label(box,wraplength=319,color=MUTED)
        e.shape_note.pack(fill='x',pady=7)
        button(box,'Apply settings',e.apply_controls).pack(fill='x',pady=6)
        box=self.sections['View']
        label(box,'Lighting and detail',TEXT,13,True).pack(fill='x',pady=6)
        control(box,'Preview resolution (px)',e.quality,['256','512','1024'],e.request_preview)
        label(box,'Orbit quality',MUTED).pack(fill='x',pady=(7,4))
        orbit=block(box)
        orbit.pack(fill='x')
        self.orbit_buttons={}
        for i,choice in enumerate(('Fast','Balanced','Full')):
            orbit.columnconfigure(i,weight=1,uniform='quality')
            item=button(orbit,choice,lambda key=choice:self.set_orbit_quality(key),px=3,py=5)
            item.grid(row=0,column=i,sticky='ew',padx=(0,4 if i<2 else 0))
            self.orbit_buttons[choice]=item
        self.orbit_hint=label(box,'',MUTED,9,wraplength=308)
        self.orbit_hint.pack(fill='x',pady=(4,6))
        self.set_orbit_quality(e.orbit_quality)
        control(box,'Light color preset',e.light_preset,PRESETS,e.change_lighting)
        control(box,'Key direction',e.light_direction,DIRECTIONS,e.change_lighting)
        control(box,'Key + fill strength',e.light_strength,['0','0.25','0.5','1','1.5','2'],e.change_lighting)
        self.rim_panel=block(box)
        self.rim_panel.pack(fill='x')
        button(box,'Reset lighting',e.reset_lighting).pack(fill='x',pady=9)
        check(box,'Show only the original colors',e.compare,e.request_preview).pack(fill='x',pady=5)
        line(box)
        for title,fn in [('Save current image…',e.save_preview),('Preview details',lambda:e.open_help('Preview details')),
                         ('Texture changes',lambda:e.assets.changes.show(e.root,e.doc['species']))]:
            button(box,title,fn).pack(fill='x',pady=4)
        box=self.sections['Tools']
        label(box,'Design tools',TEXT,13,True).pack(fill='x',pady=6)
        self.inspector_panel=block(box)
        self.inspector_panel.pack(fill='x')
        for text,fn in [('Experiment Lab',e.open_experiments),('Compare skins and checkpoints',e.open_comparison),
                        ('My skin library',e.open_library),('Palettes',e.open_palettes),('Pattern gallery',e.open_patterns),
                        ('Presets and workspace',e.open_design_tools),('Detailed color tests',e.open_influence),
                        ('How these tools work',lambda:e.open_help('Tools explained'))]:
            button(box,text,fn,anchor='w',bg=SURFACE).pack(fill='x',pady=3)
        line(box)
        label(box,'Draft recovery',TEXT,12,True).pack(fill='x')
        label(box,textvariable=e.recovery_status,color=MUTED,wraplength=314).pack(fill='x',pady=9)
        button(box,'Choose recovery file…',e.enable_recovery).pack(fill='x',pady=3)
        row=block(box)
        row.pack(fill='x',pady=4)
        for txt,fn in [('Save copy now',e.save_recovery),('Stop recovery',e.stop_recovery)]:
            button(row,txt,fn).pack(side='left',expand=True,fill='x',padx=2)


    def size_sections(self,event):
        self.scroll.itemconfigure(self.pane,width=event.width)
        # Help text should follow the available width of the tab, including
        # when the user first opens a section after dragging the divider.
        wrap=max(1,event.width-36)
        for section in self.sections.values():
            for widget in section.winfo_children():
                if isinstance(widget,tk.Label) and str(widget['wraplength']) not in ('0',str(wrap)):
                    widget.configure(wraplength=wrap)

    def colors(self,box):
        e=self.e
        head=block(box)
        head.pack(fill='x',pady=(2,5))
        label(head,'Palette',TEXT,13,True).pack(side='left')
        button(head,'Browse 120  ›',e.open_palettes,fg=MINT,bg=PANEL,size=9,py=3).pack(side='right')
        for name in PALETTES:
            row=tk.Canvas(box,height=31,highlightthickness=1,highlightbackground=PANEL,bg=PANEL,
                          takefocus=True,highlightcolor=MINT,cursor='hand2')
            row.pack(fill='x',pady=1)
            self.palette_rows[name]=row
            for seq in ('<Button-1>','<Return>','<space>'):
                row.bind(seq,lambda ev,n=name:self.apply_palette(n))
            row.bind('<Configure>',lambda ev,n=name:self.paint_palette(n))
        self.harmony_panel=block(box)
        self.harmony_panel.pack(fill='x')
        line(box)
        header=block(box)
        header.pack(fill='x',pady=(0,7))
        label(header,'Color regions',TEXT,12,True).pack(side='left')
        self.mode_box=combo(header,e.mode,self.modes,e.refresh_colors,21)
        self.mode_box.pack(side='right')
        holder=block(box)
        holder.pack(fill='x')
        e.hex_frame=block(holder)
        e.raw_frame=block(holder)
        e.swatches={};e.raw_swatches={};e.raw_entries={};e.eye_widgets=[]
        for slot in ORDER:
            name=SLOTS[slot][0]
            row=block(e.hex_frame)
            row.pack(fill='x',pady=2)
            swatch=button(row,'',lambda k=slot:e.pick(k),width=3,px=2,py=3)
            swatch.pack(side='left',padx=(0,5))
            e.swatches[slot]=swatch
            region=button(row,name,lambda k=slot:self.inspect.start(k),anchor='w',px=4,py=4,bg=PANEL)
            region.pack(side='left',fill='x',expand=True)
            self.region_buttons[slot]=region
            lock=check(row,'',self.locks[slot])
            lock.pack(side='right')
            raw=button(row,'RGBA',lambda k=slot:e.edit_raw(k),size=8,px=6,py=5)
            raw.pack(side='right',padx=(4,1))
            value=field(row,e.colors[slot],10)
            value.configure(font=('Consolas',10))
            value.pack(side='right',ipady=1)
            for seq in ('<Return>','<FocusOut>'):
                value.bind(seq,lambda ev,k=slot:e.edit_hex(k))
            if slot=='e':
                e.eye_widgets=[swatch,value,raw]
        grid=block(e.raw_frame)
        grid.pack(fill='x')
        e.raw_grid=grid
        for column,title in enumerate('RGBA',2):
            label(grid,title,MUTED).grid(row=0,column=column)
        for index,slot in enumerate(ORDER,1):
            swatch=button(grid,'',lambda k=slot:e.pick(k),width=2,px=1,py=4)
            swatch.grid(row=index,column=0,padx=(0,2),pady=3)
            e.raw_swatches[slot]=swatch
            self.raw_buttons[slot]=button(grid,SLOTS[slot][0],lambda k=slot:self.inspect.start(k),bg=PANEL,size=9,px=1,py=3,anchor='w')
            self.raw_buttons[slot].grid(row=index,column=1,sticky='ew')
            check(grid,'',self.locks[slot]).grid(row=index,column=6)
            entries=[]
            for col,v in enumerate(e.raw_colors[slot],2):
                inp=field(grid,v,4)
                inp.configure(font=('Consolas',9))
                inp.grid(row=index,column=col,sticky='ew',padx=1)
                for seq in ('<Return>','<FocusOut>'):
                    inp.bind(seq,lambda ev,k=slot:e.edit_hex(k))
                entries.append(inp)
            e.raw_entries[slot]=entries
            if slot=='e':e.eye_widgets.extend([swatch,*entries])
        for controls in (e.swatches,e.raw_swatches,self.region_buttons,self.raw_buttons):
            for key,widget in controls.items():
                for sequence in ('<Button-3>','<Shift-F10>'):
                    widget.bind(sequence,lambda event,k=key:popup(e,k,event))
        check(e.raw_frame,'Show alpha',e.show_alpha,e.toggle_alpha).pack(anchor='w',pady=4)
        e.toggle_alpha()
        row=block(box)
        row.pack(fill='x',pady=(7,0))
        check(row,'Default eyes',e.default_eyes,e.apply_controls).pack(side='left')
        button(row,'Unlock all',self.unlock,bg=PANEL,fg=MINT,size=9,py=2).pack(side='right')
        label(box,'Click a name to highlight it. Right-click to copy, swap or reset. Check a box to lock a color for quick palettes and Shuffle.',MUTED,9,wraplength=319).pack(fill='x',pady=(5,8))
        row=block(box)
        row.pack(fill='x',pady=2)
        button(row,'Shuffle unlocked',lambda:self.apply_palette('Shuffle')).pack(side='left',fill='x',expand=True)
        button(row,'Color tips',lambda:e.open_help('Color interactions'),bg=PANEL,fg=MINT).pack(side='right')
        button(box,'Apply settings',e.apply_controls).pack(fill='x',pady=7)

    def unlock(self):
        for v in self.locks.values():v.set(False)

    def palette(self,name):
        if name=='Original':
            return self.e.assets.defaults(self.e.doc['species'])
        return {k:hex_color(c) for k,c in zip(('md','m','b','f','u','d','e'),PALETTES[name].split())}

    def paint_palette(self,name):
        row=self.palette_rows[name]
        colors=self.palette(name)
        d=self.e.doc
        current=all(d['colors'][k]==colors[k] for k in ORDER if k!='e')
        row.configure(bg=SELECT if current else PANEL,highlightbackground='#436758' if current else PANEL)
        row.delete('all')
        row.create_text(9,15,anchor='w',text=name,fill=MINT if current else TEXT,font=('Segoe UI',10))
        chip=max(20,(row.winfo_width()-150)//5)
        x=row.winfo_width()-5*chip-9
        for i,k in enumerate(('m','f','b','u','md')):
            row.create_rectangle(x+chip*i,7,x+chip*(i+1),24,fill=as_hex(colors[k]),outline='')

    def apply_palette(self,name):
        e=self.e
        if not e.apply_controls():return
        d=copy.deepcopy(e.doc)
        if name=='Shuffle':
            colors={k:hex_color('%06x'%random.randrange(1<<24)) for k in ORDER}
        else:
            colors=self.palette(name)
        for k in ORDER:
            if self.locks[k].get():continue
            if k=='e':
                if e.assets.profiles[d['species']]['eye']['kernel']=='source-texture':continue
                if name=='Shuffle' and d['default_eyes']:continue
                d['default_eyes']=name=='Original'
            d['colors'][k]=list(colors[k][:3])+[d['colors'][k][3]]
        e.commit(d,show_design=True)

    def browse_species(self):
        if self.species_browser:
            self.species_browser.window.lift()
            return self.species_browser
        if self.picker or not self.chrome_visible or self.e.root.grab_current() is not None:return
        from studio_species import SpeciesBrowser
        self.species_browser=SpeciesBrowser(self)
        return self.species_browser

    def change_species(self):
        e=self.e
        choice=e.species.get()
        if not e.apply_controls():
            e.species.set(e.doc['species'])
            return
        e.species.set(choice)
        e.change_species()

    def set_orbit_quality(self,quality):
        # Motion quality is local to the display, independent of the skin,
        # texture resolution, studio setup and exported composition.
        hints={'Fast':'Prioritize speed while dragging. Release for full detail.',
               'Balanced':'Adapt detail while dragging. Release for full detail.',
               'Full':'Keep full detail while dragging. Large views may be slower.'}
        self.orbit_hint.configure(text=hints[quality])
        self.e.orbit_quality=quality
        for key,item in self.orbit_buttons.items():
            item.configure(bg=SELECT if key==quality else SURFACE,fg=MINT if key==quality else TEXT,
                           text=('✓ ' if key==quality else '')+key)

    def page(self,name):
        if name=='Scene':self.scenes.reveal()
        for k,f in self.sections.items():
            f.pack_forget()
            self.tabs[k].configure(bg=SELECT if name==k else PANEL,fg=MINT if name==k else MUTED)
        self.sections[name].pack(fill='x',padx=16,pady=(0,16))
        self.scroll.yview_moveto(0)

    def scroll_rail(self,event):
        if self.picker:return
        if str(event.widget).startswith(str(self.host)) or event.widget is self.scroll:
            self.scroll.yview_scroll(-2 if event.delta>0 else 2,'units')

    def growth_input(self,value):
        if abs(float(value)-self.e.doc['growth']*100)>.000001:
            self.e.growth.set(f'{float(value):g}')

    def update_meta(self,width):
        d=self.e.doc
        sex='Female' if d['female'] else 'Male'
        summary=sex+f'   ·   {d["growth"]:.1%}'
        if width>770:summary+=f'   ·   Pattern {d["pattern"]+1}'
        if width<640:summary=f'{d["growth"]:.0%}'
        if width<590:summary=''
        self.meta.configure(text=summary)

    def changed(self):
        e=self.e
        d=e.doc
        self.update_meta(self.meta.master.winfo_width())
        self.default_hint=('Painted body texture. Body colors are saved but won’t change this preview.'
                           if e.assets.profiles[d['species']].get('body_kernel')=='legacy-painted'
                           else 'Click the model to find color regions. Drag to turn, scroll to zoom.')
        self.hint.set(self.default_hint)
        profile=e.assets.profiles[d['species']]
        fixed=profile.get('body_kernel')=='legacy-painted' and profile['eye']['kernel']=='source-texture'
        self.hover_button.configure(state='disabled' if fixed else 'normal')
        self.growth_var.set(d['growth']*100)
        self.undo.configure(state='normal' if e.history or e.hex_pending else 'disabled')
        self.saved_state()
        for name in self.palette_rows:self.paint_palette(name)

    def saved_state(self):
        self.dirty.configure(text='Unsaved' if self.e.doc!=self.e.saved else '')

    def inspect_style(self,mode):
        self.update_play()
        self.hover_button.configure(bg=SELECT if mode=='hover' else SURFACE,
                                    text='Hover on' if mode=='hover' else 'Hover regions')
        if mode=='hover':
            self.page('Colors')
            self.scroll.after_idle(self.reveal_regions)
        self.split.configure(bg=SELECT if mode=='split' else SURFACE,fg=MINT if mode=='split' else TEXT)
        self.e.canvas.configure(cursor='sb_h_double_arrow' if mode=='split' else 'crosshair')
        self.matches([mode] if mode in ORDER else [])
        if mode:
            self.return_button.pack(side='left',padx=12)
        else:
            self.return_button.pack_forget()

    def matches(self,slots,reveal=True):
        for buttons in (self.region_buttons,self.raw_buttons):
            for slot,b in buttons.items():
                b.configure(bg=SELECT if slot in slots else PANEL,fg=MINT if slot in slots else TEXT)
        if slots and reveal:
            self.page('Colors')
            self.scroll.after_idle(self.reveal_regions)

    def reveal_regions(self):
        if self.e.closed:return
        if self.scroll.winfo_height()<540:
            self.scroll.yview_moveto(195/max(1,self.host.winfo_height()))

    def close(self):
        if self.species_browser:self.species_browser.close()
        if self.export_window:self.export_window.close()
        if self.picker:self.picker.close()
        self.strip.cancel()
        self.inspect.clear(False)
