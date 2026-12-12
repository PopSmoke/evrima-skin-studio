"""A keyboard-navigable page of design cards for the local skin collection."""
import copy
from collections import OrderedDict
import tkinter as tk
from tkinter import font
from PIL import Image, ImageTk
from skin_document import as_hex
from studio_workspace import block, label, button, MINT, BG, PANEL, TEXT, MUTED, EDGE, WARM, SELECT, SURFACE
from studio_preview import PreviewRequest


def design_key(doc):
    """Match exact settings across imports even when JSON fields are reordered."""
    # Display hex loses alpha, HDR and negative values. Preserve every channel,
    # including latent eye colors, so distinct editable designs stay separate.
    def values(mapping):
        return tuple((name,tuple(rgba)) for name,rgba in sorted(mapping.items()))
    return (doc['species'],doc['pattern'],doc['growth'],doc.get('prime',False),doc['female'],
            doc['variation'],doc['default_eyes'],values(doc['colors']),values(doc.get('extra_overrides',{})))


def duplicate_groups(rows):
    """ID -> (group number, count) over the whole collection, before filters."""
    buckets={}
    for row in rows:
        buckets.setdefault(design_key(row['document']),[]).append(row['id'])
    groups=(ids for ids in buckets.values() if len(ids)>1)
    return {identity:(index,len(ids)) for index,ids in enumerate(groups,1) for identity in ids}


def fit_text(value, face, width):
    value = ' '.join(value.split())
    if face.measure(value) <= width:
        return value
    # Binary search keeps very long user names cheap to render on resize.
    low, high = 0, len(value)
    while low < high:
        mid = (low + high + 1) // 2
        if face.measure(value[:mid]+'…') <= width:
            low = mid
        else:
            high = mid - 1
    return value[:low]+'…'


class CollectionGrid:
    """Render the visible page lazily and retain at most 18 small RGB pictures."""
    def __init__(self, owner, parent):
        self.owner = owner
        self.rows = []
        self.page = 0
        self.columns, self.lines = 3, 2
        self.face = font.Font(family='Segoe UI', size=11, weight='bold')
        self.caption = font.Font(family='Segoe UI', size=9)
        self.cache = OrderedDict()
        self.bad = {}
        self.slots = {}
        self.request = PreviewRequest(owner.editor, self.received, self.failed)
        self.drawing = self.loading = None
        nav = block(parent)
        nav.pack(side='bottom', fill='x', padx=2, pady=(6,0))
        self.counter = label(nav, color=MUTED, size=10)
        self.counter.pack(side='left')
        self.forward = button(nav,'Next  ›',lambda:self.turn(1),py=4)
        self.forward.pack(side='right')
        self.back = button(nav,'‹  Previous',lambda:self.turn(-1),py=4)
        self.back.pack(side='right',padx=6)
        self.body = block(parent)
        self.body.pack(fill='both',expand=True)
        self.body.bind('<Configure>',self.resize)
        self.empty = block(self.body,PANEL)
        self.message = label(self.empty,color=TEXT,size=14,bold=True)
        self.message.pack(padx=16,pady=(20,7))
        self.explanation = label(self.empty,color=MUTED,size=10)
        self.explanation.pack(padx=16,pady=(0,15))
        self.action = button(self.empty,'Keep current design',owner.capture,bg=MINT,fg=BG)
        self.action.pack(pady=(0,20))

    @property
    def page_size(self):
        return self.columns*self.lines

    def resize(self,event):
        if self.drawing:
            self.body.after_cancel(self.drawing)
        self.drawing = self.body.after(65,self.layout)

    def layout(self):
        self.drawing = None
        if self.owner.closed:return
        columns = max(2,min(4,self.body.winfo_width()//265))
        lines = max(2,min(3,self.body.winfo_height()//205))
        if (columns,lines)!=(self.columns,self.lines):
            self.columns,self.lines = columns,lines
            self.set_rows(self.rows)

    def set_rows(self,rows):
        self.rows=rows
        self.page=next((i//self.page_size for i,row in enumerate(rows)
                        if row['id']==self.owner.selected),0)
        self.render()

    def turn(self,offset):
        page = self.page+offset
        if page<0 or page*self.page_size>=len(self.rows):return
        self.owner.choose(self.rows[page*self.page_size]['id'],focus=True)

    def select_relative(self,identity,step):
        first=next((i for i,r in enumerate(self.rows) if r['id']==identity),None)
        if first is not None and 0<=first+step<len(self.rows):
            self.owner.choose(self.rows[first+step]['id'],focus=True)
        return 'break'

    def key(self,doc):
        # Metadata edits do not invalidate a rendered skin. Document IDs may
        # recur in a different library, so an ID alone cannot be a cache key.
        return design_key(doc)

    def render(self):
        self.empty.place_forget()
        for tile,row in self.slots.values():
            tile.destroy()
        self.slots.clear()
        n=len(self.rows)
        start=self.page*self.page_size
        visible=self.rows[start:start+self.page_size]
        self.counter.configure(text=f'{start+1}–{start+len(visible)} of {n} designs' if n else '0 designs shown')
        self.back.configure(state='normal' if self.page else 'disabled')
        self.forward.configure(state='normal' if start+len(visible)<n else 'disabled')
        if not visible:
            filtered=bool(self.owner.editor.library_rows)
            self.message.configure(text='No matching designs' if filtered else 'Start your skin collection')
            self.explanation.configure(text='Try another name, species or tag.' if filtered else 'Keep your current design or open a saved library.')
            if filtered and self.owner.folder.get()!='All collections':
                self.explanation.configure(text='Try a different collection or clear the filters.')
            if filtered and self.owner.duplicates.get():
                self.message.configure(text='No matching duplicates')
                self.explanation.configure(text='Try clearing other filters.' if self.owner.groups else
                                           'All designs have distinct colors or settings.')
            self.action.configure(text='Clear filters' if filtered else 'Keep current design',
                                  command=self.owner.clear_filters if filtered else self.owner.capture)
            self.empty.place(relx=.5,rely=.5,anchor='center')
        for index,row in enumerate(visible):
            identity=row['id']
            card=tk.Canvas(self.body,bd=0,highlightthickness=1,highlightcolor=MINT,
                           highlightbackground=EDGE,bg=PANEL,cursor='hand2',takefocus=True)
            self.slots[identity]=(card,row)
            y,x=divmod(index,self.columns)
            card.place(relx=x/self.columns,rely=y/self.lines,relwidth=1/self.columns,
                       relheight=1/self.lines,x=4,y=4,width=-8,height=-8)
            card.bind('<Configure>',lambda ev,key=identity:self.paint(key))
            for seq in ('<Button-1>','<Return>','<space>'):
                card.bind(seq,lambda ev,key=identity:self.owner.choose(key,focus=True))
            for arrow,delta in [('Left',-1),('Right',1),('Up',-self.columns),('Down',self.columns)]:
                card.bind('<'+arrow+'>',lambda ev,d=delta,key=identity:self.select_relative(key,d))
        self.next_image()

    def paint(self,identity):
        if identity not in self.slots:return
        tile,row=self.slots[identity]
        w,h=tile.winfo_width(),tile.winfo_height()
        if min(w,h)<40:return
        tile.delete('all')
        doc=row['document']
        chosen=identity==self.owner.selected
        tile.configure(highlightbackground=MINT if chosen else EDGE)
        key=self.key(doc)
        group=self.owner.groups.get(identity)
        header=27 if group else 0
        if key in self.cache:
            im=self.cache[key].copy()
            im.thumbnail((w-12,max(22,h-71-header)),Image.Resampling.LANCZOS)
            tile.photo=ImageTk.PhotoImage(im,master=tile)
            tile.create_image(w//2,(h-66+header)//2,image=tile.photo)
            self.cache.move_to_end(key)
        else:
            tile.create_text(w//2,(h-66)//2,text='Preview unavailable' if key in self.bad else 'Preparing preview…',fill=MUTED,font=self.caption)
        if row['favorite']:
            tile.create_text(11,7,anchor='nw',text='★',font=('Segoe UI',13),fill=WARM)
        if group:
            number,count=group
            tile.create_text(34 if row['favorite'] else 9,9,anchor='nw',
                             text=f'Group {number}  ·  {count} copies',font=self.caption,fill=MINT)
        if row['status']!='Not tested in game':
            healthy=row['status']=='Tested in game'
            tile.create_text(w-8,9,anchor='ne',text='Tested' if healthy else 'Adjust',font=self.caption,fill=MINT if healthy else WARM)
        tile.create_rectangle(0,h-66,w,h,fill=SELECT if chosen else SURFACE,outline='')
        for i,k in enumerate(('m','f','b','u','md','d','e')):
            if k=='e' and doc['default_eyes']:
                c=self.owner.editor.assets.defaults(doc['species'])[k]
            else:c=doc['colors'][k]
            tile.create_rectangle(round(w*i/7),h-66,round(w*(i+1)/7),h-60,fill=as_hex(c),outline='')
        name=fit_text(doc['name'].strip() or 'Untitled skin',self.face,w-22)
        tile.create_text(11,h-45,text=name,font=self.face,fill=MINT if chosen else TEXT,anchor='w')
        pattern=self.owner.editor.assets.profiles[doc['species']]['body']['patterns'][doc['pattern']]
        tag={'asset-preview':'Preview','stored-material':'Stored'}.get(pattern.get('origin'),'Pattern')
        info=f'{doc["species"]}   ·   {tag} {doc["pattern"]+1}'
        tile.create_text(11,h-21,text=fit_text(info,self.caption,w-22),font=self.caption,fill=MUTED,anchor='w')

    def next_image(self):
        if self.owner.closed or self.loading is not None:return
        # Begin with the selected card. Moving through the list doesn't
        # launch a bake for every entry or write pictures to the library.
        rows=sorted(self.slots.values(),key=lambda pair:pair[1]['id']!=self.owner.selected)
        for tile,row in rows:
            key=self.key(row['document'])
            if key not in self.cache and key not in self.bad:
                self.loading=key
                self.request.request(copy.deepcopy(row['document']),resolution=256,delay=25)
                return

    def received(self,image):
        self.cache[self.loading]=image
        while len(self.cache)>18:self.cache.popitem(last=False)
        self.done()

    def failed(self,message):
        self.bad[self.loading]=message
        self.owner.status.set('One preview is unavailable. '+message)
        self.done()

    def done(self):
        for identity,(_,row) in self.slots.items():
            if self.key(row['document'])==self.loading:self.paint(identity)
        self.loading=None
        self.next_image()

    def close(self):
        if self.drawing:self.body.after_cancel(self.drawing)
        self.request.close()
        self.cache.clear()
        self.slots.clear()
        self.owner=None
