"""Preview selected source channels on a copy of the current design."""
import copy
import tkinter as tk

from skin_document import SLOTS, as_hex
from studio_workspace import BG, PANEL, MINT, SELECT, TEXT, MUTED, WARM, EDGE, ORDER
from studio_workspace import block, button, label, combo, check


def unavailable(profiles, current, source, locked, alpha):
    """Do not transfer a fallback iris or the hidden colors of painted assets."""
    profiles = [profiles[d['species']] for d in (current,source)]
    skipped = {}
    for k in ORDER:
        if k in locked:
            skipped[k] = 'Locked'
        elif k == 'md' and (current['female'] or source['female']):
            skipped[k] = 'Male only'
        elif k == 'e' and any(p['eye']['kernel']=='source-texture' for p in profiles):
            skipped[k] = 'Fixed eyes'
        elif k == 'e' and (current['default_eyes'] or source['default_eyes']):
            skipped[k] = 'Default eyes'
        elif k != 'e' and any(p.get('body_kernel')=='legacy-painted' for p in profiles):
            skipped[k] = 'Painted'
        else:
            a,b = current['colors'][k],source['colors'][k]
            if a==b:
                skipped[k] = 'Same'
            elif not alpha and a[:3]==b[:3]:
                skipped[k] = 'Alpha only'
    return skipped


def transfer(current,source,selected,skipped,alpha):
    # Never copy another skin's metadata, model, or material overrides.
    # Swatches are display-only. Use the unrounded linear values directly.
    result = copy.deepcopy(current)
    count = 4 if alpha else 3
    for k in ORDER:
        if k in selected and k not in skipped:
            result['colors'][k][:count] = source['colors'][k][:count]
    return result


class TransferPanel:
    def __init__(self, owner):
        self.owner = owner
        self.e = owner.e
        w = self.frame = block(owner.window)
        w.pack(fill='x')
        self.alpha = tk.BooleanVar(w,False)
        self.selected = set()
        self.tiles = {}
        self.choice = None

        bar = block(w)
        bar.pack(fill='x',padx=16,pady=(9,6))
        if owner.library:
            doc = owner.docs[1]
            title = ' '.join(doc['name'].split()) or 'Untitled'
            label(bar,'From library',TEXT,10,True).pack(side='left',padx=(0,8))
            label(bar,f"{doc['species']}   /   {title}",MINT,width=1).pack(side='left',fill='x',expand=True)
            self.source = None
        else:
            label(bar,'From',TEXT,10,True).pack(side='left',padx=(0,8))
            items = [f'{side}   /   {pick.get()}' for side,pick in zip('AB',owner.selectors)]
            self.source = combo(bar,tk.StringVar(w),items,self.refresh,12)
            self.source.pack(side='left',fill='x',expand=True)
            self.source.current(1 if owner.docs[1]!=owner.current else 0)
        check(bar,'Include alpha',self.alpha,self.refresh).pack(side='left',padx=12)
        button(bar,'Select all',self.all,fg=MINT,py=4).pack(side='left',padx=(0,6))
        button(bar,'Clear',self.clear,py=4).pack(side='left')
        row = block(w)
        row.pack(fill='x',padx=16,pady=(2,5))
        self.summary = label(row,'',TEXT,10,True)
        self.summary.pack(side='left')
        label(row,'Upper swatch is current. Lower swatch is source. Select regions to copy.',MUTED,9).pack(side='right')
        strip = block(w)
        strip.pack(fill='x',padx=14)
        for i,k in enumerate(ORDER):
            strip.columnconfigure(i,weight=1,uniform='tile')
            tile = tk.Canvas(strip,width=1,height=89,bg=PANEL,bd=0,highlightthickness=1,
                             highlightbackground=EDGE,highlightcolor=MINT,takefocus=True)
            self.tiles[k] = tile
            tile.grid(row=0,column=i,padx=2,sticky='ew')
            for seq in ('<Button-1>','<Return>','<space>'):
                tile.bind(seq,lambda ev,key=k:self.toggle(key))
            tile.bind('<Configure>',lambda ev,key=k:self.paint(key))
        self.help = label(w,'',MUTED,9)
        self.help.pack(fill='x',padx=16,pady=(7,9))
        foot = block(w,PANEL)
        foot.pack(fill='x')
        self.action = button(foot,'Apply colors',self.apply,bg=MINT,fg=BG,state='disabled')
        self.action.pack(side='right',padx=(6,14),pady=9)
        button(foot,'Cancel' if owner.library else 'Back',self.back).pack(side='right')
        self.note = label(foot,'',MUTED,9,height=2,wraplength=owner.size[0]+108)
        self.note.pack(side='left',padx=16)
        if self.source is not None:self.source.focus_set()

    def refresh(self):
        owner = self.owner
        idx = 1 if owner.library else self.source.current()
        self.doc = owner.docs[idx]
        self.locked = {k for k in ORDER if self.e.workspace.locks[k].get()}
        self.skipped = unavailable(self.e.assets.profiles,owner.current,self.doc,self.locked,self.alpha.get())
        self.available = [k for k in ORDER if k not in self.skipped]
        if idx != self.choice:
            self.choice = idx
            self.selected = {owner.region} if owner.region in self.available else set(self.available[:1])
        self.selected.intersection_update(self.available)
        self.candidate = transfer(owner.current,self.doc,self.selected,self.skipped,self.alpha.get())
        self.summary.configure(text=f'{len(self.selected)} of {len(self.available)} available selected')
        for k in ORDER:self.paint(k)
        detail = 'Copies raw RGBA.' if self.alpha.get() else 'Copies raw RGB and keeps current alpha.'
        if 'Default eyes' in self.skipped.values():
            detail += ' Both designs need custom eyes to transfer the iris.'
        elif 'Alpha only' in self.skipped.values():
            detail += ' Turn on Include alpha for regions with only alpha changes.'
        self.help.configure(text=detail)
        self.note.configure(text='Preparing the transfer preview.',fg=MUTED)
        self.action.configure(state='disabled')
        # Use an immutable cache key. Multiple rapid selections can have
        # outstanding work for different combinations of the same regions.
        token = ('mix',idx, frozenset(self.selected), self.alpha.get(),
                 owner.selectors[idx].current()) if self.selected else 0
        owner.preview([owner.current,self.candidate],[0,token])

    def ready(self):
        if self.selected:
            self.action.configure(state='normal')
            msg = 'Apply changes only the selected colors in your current design. One Undo restores them.'
        elif self.available:
            msg = 'Select at least one region to preview a transfer.'
        elif self.owner.library:
            msg = 'No eligible differences. Check locked regions or choose a different library design.'
        else:
            msg = 'No available changes from this version. Choose another source.'
        self.note.configure(text=msg,fg=MUTED)

    def paint(self,k):
        if not hasattr(self,'skipped'):return
        tile = self.tiles[k]
        active = k in self.selected
        enabled = k in self.available
        tile.configure(bg=SELECT if active else PANEL,highlightbackground=MINT if active else EDGE,
                       cursor='hand2' if enabled else 'arrow',takefocus=enabled)
        tile.delete('all')
        mid = (tile.winfo_width()-2)/2
        tile.create_text(mid,13,text=SLOTS[k][0],fill=TEXT if enabled else MUTED,font=('Segoe UI',9))
        for i,d in enumerate((self.owner.current,self.doc)):
            tile.create_rectangle(6,25+i*18,mid*2-4,41+i*18,fill=as_hex(d['colors'][k]),outline='')
        text = self.skipped.get(k,'✓  Copy' if active else 'Select')
        tile.create_text(mid,73,text=text,fill=MINT if active else TEXT if enabled else MUTED,
                         font=('Segoe UI',9,'bold' if active else 'normal'))

    def toggle(self,k):
        if k in self.available:
            self.selected.symmetric_difference_update({k})
            self.refresh()

    def all(self):
        self.selected = set(self.available)
        self.refresh()

    def clear(self):
        self.selected.clear()
        self.refresh()

    def apply(self):
        owner = self.owner
        if self.action['state']!='normal' or not self.selected or self.e.doc!=owner.current:
            return
        if self.locked!={k for k in ORDER if self.e.workspace.locks[k].get()}:
            self.refresh()
            return
        self.e.commit(self.candidate,show_design=True)
        owner.applied = True
        if owner.library:
            # Keep current design and compact imports in the open Library
            # must use the updated project. Never replace the selected row.
            owner.library.source = copy.deepcopy(self.e.doc)
            count = len(self.selected)
            regions = 'region' if count==1 else 'regions'
            owner.library.status.set(f'Applied {count} color {regions} to the current project. '
                                     'Library designs are unchanged. Close the library to undo.')
        owner.close()

    def back(self):
        owner = self.owner
        if owner.library:
            owner.close()
            return
        self.frame.destroy()
        owner.panel = None
        owner.note = owner.standard_note
        owner.title.configure(text='Compare versions')
        for i,head in enumerate(owner.heads):
            owner.preview_names[i].pack_forget()
            head.pack(before=owner.pictures[i],fill='x',pady=(0,6))
        owner.standard.pack(fill='x')
        owner.refresh()
        owner.transfer_button.focus_set()
