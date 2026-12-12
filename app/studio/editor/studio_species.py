"""Browse species without loading meshes into the active editor's material cache."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageOps, ImageTk
from studio_bindings import watch
from studio_workspace import block, button, field, label, BG, PANEL, SELECT, EDGE, MINT, MUTED, TEXT

# Fixed tile IDs prevent an added species or a partial catalog from silently
# shifting every following portrait. Each row contains five 220 x 100 tiles.
TILES = """
Allosaurus Austroraptor Avaceratops Baryonyx Beipiaosaurus
Camarasaurus Carnotaurus Ceratosaurus Compsognathus Deinosuchus
Diabloceratops Dilophosaurus Dryosaurus Gallimimus Herrerasaurus
Hypsilophodon Kentrosaurus Maiasaura Omniraptor Oviraptor
Pachycephalosaurus Psittacosaurus Pteranodon Pterodactylus Stegosaurus
Tenontosaurus Triceratops Troodon Tyrannosaurus
""".split()
ALIASES = {'Tyrannosaurus':'trex tyrannosaurusrex', 'Triceratops':'trike',
           'Omniraptor':'utah utahraptor', 'Pteranodon':'ptera',
           'Deinosuchus':'croc crocodile', 'Compsognathus':'compy'}
ROW = 158


def pictures(master):
    result = {}
    try:
        with Image.open(Path(__file__).with_name('species.webp')) as source:
            if source.size != (1100,600):
                return result
            sheet = source.convert('RGBA')
    except (OSError, ValueError, Image.DecompressionBombError):
        return result
    gray = Image.radial_gradient('L').resize((220,100))
    backdrop = ImageOps.colorize(gray, '#82979b', '#304551')
    for i,name in enumerate(TILES):
        x,y = i%5*220,i//5*100
        tile = sheet.crop((x,y,x+220,y+100))
        photo = backdrop.copy()
        photo.paste(tile, mask=tile.getchannel('A'))
        result[name] = ImageTk.PhotoImage(photo, master=master)
    return result


class SpeciesBrowser:
    def __init__(self, workspace):
        self.ui = workspace
        e = workspace.e
        root = e.root
        win = self.window = tk.Toplevel(root, bg=BG)
        win.withdraw()
        win.title('Skin Studio | Browse species')
        win.transient(root)
        win.protocol('WM_DELETE_WINDOW', self.close)
        width = min(992, root.winfo_screenwidth()-48)
        height = min(704, root.winfo_screenheight()-100)
        win.minsize(560,420)
        x = root.winfo_rootx() + (root.winfo_width()-width)//2
        y = root.winfo_rooty() + (root.winfo_height()-height)//2
        win.geometry(f'{width}x{height}{max(0,x):+d}{max(0,y):+d}')
        self.current = e.doc['species']
        self.selection = self.current
        self.query = tk.StringVar(master=win)
        self.photos = pictures(win)
        self.counts = {
            name: sum(bool(p.get('available',True)) for p in profile['body']['patterns'])
            for name,profile in sorted(e.assets.profiles.items())
        }
        self.matches = []
        self.columns = 4
        self.items = {}
        top = block(win)
        top.pack(fill='x',padx=20,pady=(14,6))
        label(top,'Choose a species',TEXT,16,True).pack(side='left')
        self.count = label(top,color=MUTED)
        self.count.pack(side='right')
        search = block(win)
        search.pack(fill='x',padx=20,pady=(4,12))
        label(search,'Search',MUTED).pack(side='left',padx=(0,9))
        button(search,'Clear',self.clear,fg=MINT,bg=BG,py=4).pack(side='right')
        self.entry = field(search,self.query)
        self.entry.pack(side='left',fill='x',expand=True)
        footer = block(win,PANEL)
        footer.pack(side='bottom',fill='x',pady=(10,0))
        self.confirm = button(footer,'Use species',self.apply,bg=MINT,fg=BG,px=15)
        self.confirm.pack(side='right',padx=(8,18),pady=12)
        button(footer,'Cancel',self.close).pack(side='right')
        self.detail = label(footer,color=TEXT,size=10,wraplength=310)
        self.detail.pack(side='left',padx=18)
        middle = block(win)
        middle.pack(fill='both',expand=True,padx=(16,8))
        grid = self.grid = tk.Canvas(middle,width=1,height=1,bg=BG,highlightthickness=0,
                                     yscrollincrement=1,takefocus=True)
        scroll = ttk.Scrollbar(middle,orient='vertical',command=grid.yview,
                               style='Studio.Vertical.TScrollbar')
        scroll.pack(side='right',fill='y',padx=(5,0))
        grid.pack(fill='both',expand=True)
        grid.configure(yscrollcommand=scroll.set)
        grid.bind('<Configure>',self.draw)
        grid.bind('<Button-1>',self.click)
        grid.bind('<Double-Button-1>',self.activate)
        grid.bind('<Motion>',lambda ev:grid.configure(cursor='hand2' if self.hit(ev) else ''))
        win.bind('<MouseWheel>',lambda ev:grid.yview_scroll(-int(ev.delta*ROW/120),'units'))
        win.bind('<Escape>',lambda ev:self.close())
        win.bind('<Control-f>',lambda ev:self.search())
        for widget in (grid,self.entry):
            widget.bind('<Return>',lambda ev:self.apply())
            widget.bind('<Up>',lambda ev:self.move(-self.columns))
            widget.bind('<Down>',lambda ev:self.move(self.columns))
        grid.bind('<Left>',lambda ev:self.move(-1))
        grid.bind('<Right>',lambda ev:self.move(1))
        grid.bind('<space>',lambda ev:self.apply())
        watch(win,self.query,self.filter)
        self.filter()
        win.deiconify()
        win.grab_set()
        self.entry.focus_set()

    def search(self):
        self.entry.focus_set()
        self.entry.selection_range(0,'end')
        return 'break'

    def clear(self):
        self.query.set('')
        self.search()

    def filter(self,*_):
        term = ''.join(c for c in self.query.get().casefold() if c.isalnum())
        self.matches = [n for n in self.counts if term in n.casefold() or term in ALIASES.get(n,'')]
        # A search always offers its first result. Clearing it restores the
        # current species rather than retaining a now-hidden selection.
        self.selection = (self.current if not term else self.matches[0] if self.matches else None)
        self.count.configure(text=f'{len(self.matches)} of {len(self.counts)} species')
        self.grid.yview_moveto(0)
        self.draw()

    def draw(self,event=None):
        g = self.grid
        g.delete('all')
        self.items.clear()
        w = g.winfo_width()
        # Defer the initial scroll until Tk knows the window size. The
        # one-pixel placeholder canvas otherwise scrolls past the first row.
        if w<2:return
        self.columns = max(1,w//232)
        rows = (len(self.matches)+self.columns-1)//self.columns
        g.configure(scrollregion=(0,0,w,max(rows*ROW,g.winfo_height())))
        if not self.matches:
            g.create_text(w//2,65,text='No matching species',fill=TEXT,font=('Segoe UI',14,'bold'))
            g.create_text(w//2,98,text='Try a shorter name or clear the search.',fill=MUTED,font=('Segoe UI',10))
        for i,name in enumerate(self.matches):
            x = self.center(i)
            y = i//self.columns*ROW+4
            if name in self.photos:
                g.create_image(x,y+51,image=self.photos[name])
            else:
                g.create_text(x,y+51,text='Preview unavailable',fill=MUTED)
            bg = g.create_rectangle(x-110,y+101,x+110,y+150,fill=PANEL,outline='')
            outline = g.create_rectangle(x-111,y,x+111,y+150,outline=EDGE)
            text = g.create_text(x-100,y+115,text=name,fill=TEXT,anchor='w',font=('Segoe UI',10,'bold'))
            count = self.counts[name]
            desc = str(count)+(' pattern' if count==1 else ' patterns')
            g.create_text(x-100,y+136,text=desc,fill=MUTED,anchor='w',font=('Segoe UI',9))
            if name==self.current:
                g.create_text(x+100,y+136,text='Current',fill=MINT,anchor='e',font=('Segoe UI',9))
            self.items[name] = (bg,outline,text)
        self.select(self.selection)

    def center(self,index):
        return round((index%self.columns+.5)*self.grid.winfo_width()/self.columns)

    def hit(self,event):
        y = self.grid.canvasy(event.y)
        col = event.x*self.columns//max(1,self.grid.winfo_width())
        index = int(y//ROW)*self.columns + col
        if (0<=col<self.columns and 0<=index<len(self.matches) and
                4<=y%ROW<=154 and abs(event.x-self.center(index))<=111):
            return self.matches[index]

    def click(self,event):
        name = self.hit(event)
        if name:
            self.grid.focus_set()
            self.select(name,reveal=False)

    def activate(self,event):
        if self.hit(event)==self.selection and self.selection:
            self.apply()

    def move(self,delta):
        if self.matches:
            index = self.matches.index(self.selection)+delta
            self.select(self.matches[max(0,min(len(self.matches)-1,index))])
        return 'break'

    def select(self,name,reveal=True):
        g = self.grid
        if self.selection in self.items:
            bg,outline,text = self.items[self.selection]
            g.itemconfigure(bg,fill=PANEL)
            g.itemconfigure(outline,outline=EDGE,width=1)
            g.itemconfigure(text,fill=TEXT)
        if name not in self.items:
            self.selection = None
            self.confirm.configure(state='disabled')
            self.detail.configure(text='No species selected')
            return
        self.selection = name
        bg,outline,text = self.items[name]
        g.itemconfigure(bg,fill=SELECT)
        g.itemconfigure(outline,outline=MINT,width=2)
        g.itemconfigure(text,fill=MINT)
        self.confirm.configure(state='normal')
        self.detail.configure(text=name+'\n'+('Current species' if name==self.current else 'Keep colors and switch to pattern 1.'))
        if reveal:
            top = self.matches.index(name)//self.columns*ROW
            offset = int(g.canvasy(0))
            if top<offset:g.yview_scroll(top-offset,'units')
            elif top+ROW>offset+g.winfo_height():
                g.yview_scroll(top+ROW-offset-g.winfo_height(),'units')

    def apply(self):
        name = self.selection
        if name not in self.matches:return
        self.close()
        # Use the same validation, design history and material generation as
        # the quick selector. Re-selecting the active species keeps its pattern.
        if name!=self.ui.e.doc['species']:
            self.ui.e.species.set(name)
            self.ui.change_species()

    def close(self):
        self.ui.species_browser = None
        self.window.destroy()
        self.photos.clear()
        if not self.ui.e.closed:self.ui.browse_button.focus_set()
