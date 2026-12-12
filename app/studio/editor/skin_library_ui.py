"""Personal collections store documents and notes. Preview images stay in memory."""
from studio_workspace import block,label,button,field,check,combo,MINT,PANEL,SURFACE,SELECT,BG,MUTED,WARM,TEXT,EDGE
import copy
from tempfile import TemporaryDirectory
from pathlib import Path
import tkinter as tk
from studio_bindings import watch
from tkinter import ttk, filedialog, messagebox
from skin_document import save_json, export_skin, export_filename
from skin_checkpoints import on_model
from skin_library import LIMIT, MAX_BYTES, STATUSES, add_documents, encode, decode, matching, tags_from_text
from skin_library import ALL_COLLECTIONS, UNFILED, collections, organize
from skin_library import encode_collection
from skin_workflow_ui import output_dir


def save_library(editor, parent):
    path = filedialog.asksaveasfilename(parent=parent, title='Save skin library',
        initialfile=Path(editor.library_path).name if editor.library_path else 'My skins.skin-library.json',
        initialdir=str(Path(editor.library_path).parent) if editor.library_path else output_dir(editor),
        defaultextension='.json', filetypes=[('Skin library JSON', '*.json')])
    if not path: return False
    try:
        save_json(path, encode(editor.library_rows))
        editor.library_path = path; editor.library_saved = copy.deepcopy(editor.library_rows)
        return True
    except (ValueError, OSError) as error:
        messagebox.showerror('Library could not be saved', str(error), parent=parent)
        return False


class SkinLibrary:
    def __init__(self, editor):
        from studio_gallery import CollectionGrid
        self.editor=editor
        self.source=copy.deepcopy(editor.doc)
        self.selected=None
        self.closed=False
        self.filter_timer=None
        self.was_playing=editor.idle_playing.get()
        editor.idle_playing.set(False)
        editor.toggle_idle()
        self.window=tk.Toplevel(editor.root,bg=BG)
        w=min(1260,self.window.winfo_screenwidth()-30)
        h=min(815,self.window.winfo_screenheight()-86)
        self.window.geometry(f'{w}x{h}')
        self.window.minsize(960,640)
        self.window.title('Skin Studio  ·  My skin library')
        self.window.transient(editor.root)
        self.window.grab_set()
        self.window.protocol('WM_DELETE_WINDOW',self.close)
        self.window.bind('<Escape>',lambda ev:self.close())
        self.window.bind('<Control-s>',lambda ev:self.save())
        self.status=tk.StringVar()
        self.context=tk.StringVar()
        self.query=tk.StringVar()
        self.favorites=tk.BooleanVar()
        self.duplicates=tk.BooleanVar()
        self.groups={}
        self.filter_status=tk.StringVar(value='All statuses')
        self.folder=tk.StringVar(value=ALL_COLLECTIONS)
        self.order=tk.StringVar(value='Newest first')
        self.favorite=tk.BooleanVar()
        self.tags=tk.StringVar()
        self.title=tk.StringVar()
        self.test_status=tk.StringVar(value=STATUSES[0])
        header=block(self.window,PANEL)
        header.pack(fill='x')
        label(header,'My skin library',TEXT,16,True).pack(side='left',padx=(18,12),pady=14)
        self.dirty=label(header,color=WARM,size=9)
        self.dirty.pack(side='left')
        button(header,'Save library',self.save,bg=MINT,fg=BG,px=15).pack(side='right',padx=(6,16))
        for text,command in [('Open library…',self.open_library),('Import skins…',self.import_skins),('Keep current design',self.capture)]:
            button(header,text,command).pack(side='right',padx=3)
        tools=block(self.window)
        tools.pack(fill='x',padx=18,pady=(12,9))
        label(tools,'Search',MUTED).pack(side='left')
        self.search=field(tools,self.query,13)
        self.search.pack(side='left',fill='x',expand=True,padx=7)
        button(tools,'Clear',self.clear_filters,bg=BG,fg=MINT,px=6,py=4).pack(side='left')
        check(tools,'Favorites',self.favorites,self.refresh).pack(side='left',padx=(8,4))
        self.duplicate_filter=check(tools,'Duplicates',self.duplicates,self.refresh)
        self.duplicate_filter.pack(side='left',padx=4)
        combo(tools,self.filter_status,['All statuses',*STATUSES],self.refresh,20).pack(side='left',padx=5)
        combo(tools,self.order,['Newest first','Oldest first','Name A–Z','Species','Favorites first'],self.refresh,16).pack(side='left')
        self.window.bind('<Control-f>',lambda ev:self.search.focus_set())
        bottom=block(self.window,PANEL)
        bottom.pack(side='bottom',fill='x')
        self.actions=[]
        for title,fn in [('Restore design',lambda:self.apply(True)),('Apply all colors',lambda:self.apply(False)),
                         ('Transfer colors…',self.transfer_colors),('Export skin…',self.export)]:
            action=button(bottom,title,fn,px=8,bg=SELECT if fn==self.transfer_colors else SURFACE,
                          fg=MINT if fn==self.transfer_colors else TEXT)
            action.pack(side='left',padx=(14 if not self.actions else 0,6),pady=10)
            self.actions.append(action)
        self.transfer_button=self.actions[2]
        self.batch_button=button(bottom,'Batch render…',self.batch_render,bg=MINT,fg=BG,px=10)
        self.batch_button.pack(side='right',padx=(0,14))
        button(bottom,'Close',self.close,px=8).pack(side='right',padx=(4,8))
        self.export_group=button(bottom,'Export collection…',self.export_collection,px=8)
        self.export_group.pack(side='left')
        label(self.window,textvariable=self.status,color=MUTED,size=9,height=2,wraplength=909).pack(side='bottom',fill='x',padx=18,pady=(0,3))
        body=block(self.window)
        body.pack(fill='both',expand=True,padx=14,pady=(0,4))
        rail=block(body,PANEL,width=307)
        rail.pack(side='right',fill='y',padx=(10,2))
        rail.pack_propagate(False)
        listing=block(body)
        listing.pack(side='left',fill='both',expand=True)
        folders=block(listing)
        folders.pack(fill='x',padx=4,pady=(0,5))
        label(folders,'Collection',MUTED).pack(side='left',padx=(0,7))
        self.folder_menu=combo(folders,self.folder,[ALL_COLLECTIONS,UNFILED],self.refresh,12)
        self.folder_menu.pack(side='left',fill='x',expand=True)
        self.move_button=button(folders,'Move to…',self.edit_folder,fg=MINT,px=8,py=4)
        self.move_button.pack(side='left',padx=(7,4))
        self.rename_button=button(folders,'Rename collection…',lambda:self.edit_folder(True),px=8,py=4)
        self.rename_button.pack(side='left')
        self.actions.append(self.move_button)
        self.gallery=CollectionGrid(self,listing)
        self.empty=label(rail,'Select a skin to see its details.',MUTED,10,wraplength=260)
        self.details=block(rail)
        box=self.details
        row=block(box)
        row.pack(fill='x')
        label(row,'Design details',TEXT,12,True).pack(side='left')
        check(row,'Favorite',self.favorite,self.refresh).pack(side='right')
        label(box,'Name',MUTED,9).pack(anchor='w',pady=(5,1))
        field(box,self.title).pack(fill='x')
        label(box,textvariable=self.context,color=MUTED,size=9,wraplength=276).pack(anchor='w',pady=5)
        label(box,'Tags separated by commas',MUTED,9).pack(anchor='w',pady=(3,1))
        field(box,self.tags).pack(fill='x')
        label(box,'Your in-game test',MUTED,9).pack(anchor='w',pady=(6,1))
        combo(box,self.test_status,STATUSES,self.refresh).pack(fill='x')
        label(box,'Notes',MUTED,9).pack(anchor='w',pady=(6,1))
        actions=block(box)
        actions.pack(side='bottom',fill='x')
        button(actions,'Record in-game test…',self.record_test,py=4).pack(fill='x',pady=5)
        button(actions,'Duplicate',self.duplicate,py=3,px=6).pack(side='left')
        button(actions,'Remove',self.remove,bg=PANEL,fg='#ffac98',px=6,py=3).pack(side='right')
        button(actions,'Keep edits',self.refresh,bg=PANEL,fg=MINT,px=7,py=3).pack(side='left')
        self.notes=tk.Text(box,height=2,width=18,wrap='word',bg=BG,fg=TEXT,insertbackground=MINT,font=('Segoe UI',10),
                           bd=0,padx=6,pady=5,highlightthickness=1,highlightbackground=EDGE,highlightcolor=MINT,undo=True)
        self.notes.pack(fill='both',expand=True)
        watch(self.window,self.query,self.filter_later)
        for var in (self.title,self.tags):
            watch(self.window,var,self.mark_pending)
        self.notes.bind('<<Modified>>',self.changed_notes)
        self.refresh()

    def changed_notes(self,event):
        if self.notes.edit_modified():
            self.mark_pending()
            self.notes.edit_modified(False)

    def mark_pending(self,*args):
        if self.selected:self.dirty.configure(text='Unsaved edits')

    def filter_later(self,*args):
        self.stop_filter()
        self.filter_timer=self.window.after(145,self.refresh)

    def stop_filter(self):
        if self.filter_timer is not None:
            self.window.after_cancel(self.filter_timer)
            self.filter_timer=None

    def clear_filters(self):
        self.query.set('')
        self.folder.set(ALL_COLLECTIONS)
        self.filter_status.set('All statuses')
        self.favorites.set(False)
        self.duplicates.set(False)
        self.refresh()

    def move(self,destination,rename=False):
        if not self.flush():return False
        active=self.folder.get()
        self.editor.library_rows=organize(self.editor.library_rows,self.selected,destination,rename)
        target=self.row().get('collection',UNFILED)
        if active!=ALL_COLLECTIONS:self.folder.set(target)
        self.refresh()
        return True

    def edit_folder(self,rename=False):
        self.stop_filter()
        if not self.flush() or self.row() is None:return
        current=self.row().get('collection')
        if rename and current is None:return
        dialog=tk.Toplevel(self.window,bg=PANEL)
        dialog.title('Skin Studio')
        dialog.transient(self.window)
        dialog.resizable(False,False)
        panel=block(dialog)
        panel.pack(padx=20,pady=18)
        label(panel,'Rename collection' if rename else 'Move selected design',TEXT,13,True).pack(anchor='w')
        if rename:
            total=sum(r.get('collection')==current for r in self.editor.library_rows)
            hint=f'Changing “{current}” updates all {total} design'+('s.' if total!=1 else '.')
        else:
            hint='Current collection  ·  '+(current or UNFILED)+'\nChoose a collection or type a new name.'
        label(panel,hint,MUTED,10,wraplength=365).pack(fill='x',pady=(8,10))
        dest=tk.StringVar(dialog,current or '')
        entry=ttk.Combobox(panel,values=collections(self.editor.library_rows) if not rename else (),
                           textvariable=dest,width=41,font=('Segoe UI',10),style='Studio.TCombobox')
        entry.pack(fill='x')
        error=label(panel,'',WARM,9,wraplength=365,height=2)
        error.pack(fill='x',pady=(4,6))
        actions=block(panel)
        actions.pack(fill='x')
        def close():
            dialog.destroy()
            if not self.closed:
                self.window.grab_set()
                self.window.focus_set()
        def commit(value):
            try:
                if self.move(value,rename):close()
            except ValueError as exc:error.configure(text=str(exc))
        if current and not rename:
            button(actions,'Unfile',lambda:commit(None),fg=MINT).pack(side='left')
        button(actions,'Rename' if rename else 'Move',lambda:commit(dest.get()),bg=MINT,fg=BG).pack(side='right')
        button(actions,'Cancel',close).pack(side='right',padx=8)
        dialog.protocol('WM_DELETE_WINDOW',close)
        dialog.bind('<Escape>',lambda ev:close())
        entry.bind('<Return>',lambda ev:commit(dest.get()))
        dialog.update_idletasks()
        x=self.window.winfo_rootx()+(self.window.winfo_width()-dialog.winfo_width())//2
        y=self.window.winfo_rooty()+(self.window.winfo_height()-dialog.winfo_height())//2
        dialog.geometry(f'+{max(0,x)}+{max(0,y)}')
        dialog.grab_set()
        entry.selection_range(0,'end')
        entry.focus_set()
        return dialog

    def record_test(self):
        from skin_workflow_ui import test_record
        return test_record(self)

    def row(self):
        return next((r for r in self.editor.library_rows if r['id']==self.selected),None)

    def flush(self):
        row=self.row()
        if row is None:return True
        try:
            # Filtering and paging can happen on every keystroke. Validate
            # the entire collection only when the edited row really changed.
            patch=dict(favorite=self.favorite.get(),tags=tags_from_text(self.tags.get()),
                       status=self.test_status.get(),notes=self.notes.get('1.0','end-1c'))
            name=self.title.get()
            if name==row['document']['name'] and all(row[k]==v for k,v in patch.items()):
                return True
            updated=copy.deepcopy(row)
            updated.update(patch)
            updated['document']['name']=name
            encode([updated if r is row else r for r in self.editor.library_rows])
            # Keep the row identity so visible cards reflect the saved edits.
            row.update(updated)
            return True
        except (TypeError,ValueError) as error:
            self.status.set(str(error)+' Correct the details before continuing.')
            return False

    def refresh(self,*args):
        from studio_gallery import duplicate_groups
        if self.closed:return
        self.stop_filter()
        if not self.flush():return
        rows=matching(self.editor.library_rows,self.query.get(),self.favorites.get(),self.filter_status.get())
        choices=[ALL_COLLECTIONS,UNFILED,*collections(self.editor.library_rows)]
        self.folder_menu.configure(values=choices)
        if self.folder.get() not in choices:self.folder.set(ALL_COLLECTIONS)
        if self.folder.get()!=ALL_COLLECTIONS:
            rows=[row for row in rows if row.get('collection',UNFILED)==self.folder.get()]
        self.groups=duplicate_groups(self.editor.library_rows)
        if self.duplicates.get():
            rows=[row for row in rows if row['id'] in self.groups]
        order=self.order.get()
        if order=='Newest first':rows.reverse()
        elif order=='Name A–Z':rows.sort(key=lambda r:r['document']['name'].casefold())
        elif order=='Species':rows.sort(key=lambda r:(r['document']['species'],r['document']['name'].casefold()))
        elif order=='Favorites first':rows.sort(key=lambda r:not r['favorite'])
        if self.duplicates.get():
            # Preserve the chosen sort within a group, and use each group's
            # first matching entry to place the group in the overall order.
            grouped={}
            for row in rows:
                grouped.setdefault(self.groups[row['id']][0],[]).append(row)
            rows=[row for group in grouped.values() for row in group]
        if self.selected not in {row['id'] for row in rows}:
            self.selected=rows[0]['id'] if rows else None
        self.gallery.set_rows(rows)
        self.batch_button.configure(state='normal' if rows else 'disabled',
                                    text=f'Batch render ({len(rows)})…' if rows else 'Batch render…')
        self.load_details()
        self.summary()
        return True

    def summary(self):
        rows=self.editor.library_rows
        dirty=rows!=self.editor.library_saved
        self.dirty.configure(text='Unsaved changes' if dirty else '')
        name=Path(self.editor.library_path).name if self.editor.library_path else 'Current session'
        folder=self.folder.get()
        if folder not in (ALL_COLLECTIONS,UNFILED):
            count=sum(row.get('collection')==folder for row in rows)
            members='one design' if count==1 else f'all {count} designs'
            self.status.set(f'Batch render uses {len(self.gallery.rows)} matching designs across all pages. '
                            f'Export collection includes {members} in “{folder}” with notes, tags and test status.')
            return
        if self.duplicates.get():
            count=len(set(self.groups.values()))
            self.status.set(f'{count} duplicate group{"s" if count!=1 else ""} in this library. '
                            'Groups share exact colors and model settings. Counts include filtered designs. '
                            'Each copy keeps its own notes.')
            return
        if dirty:
            note='Choose Save library to keep changes after closing Studio.'
        else:
            note='Transfer colors previews selected regions. Batch render uses matching designs across all pages.'
        self.status.set(f'{name}    ·    {len(rows)} of {LIMIT} designs    ·    '+note)

    def choose(self,identity,focus=False):
        if self.closed or not self.flush():return
        previous=self.selected
        self.selected=identity
        if identity not in self.gallery.slots:
            self.gallery.set_rows(self.gallery.rows)
        else:
            self.gallery.paint(previous)
            self.gallery.paint(identity)
        self.load_details()
        self.summary()
        if focus and identity in self.gallery.slots:
            self.gallery.slots[identity][0].focus_set()

    def load_details(self):
        row=self.row()
        named=self.folder.get() not in (ALL_COLLECTIONS,UNFILED)
        self.export_group.configure(state='normal' if named else 'disabled')
        self.rename_button.configure(state='normal' if row and row.get('collection') else 'disabled')
        for b in self.actions:b.configure(state='normal' if row else 'disabled')
        self.details.pack_forget()
        self.empty.pack_forget()
        if not row:
            self.empty.pack(anchor='w',padx=16,pady=22)
            return
        self.details.pack(fill='both',expand=True,padx=13,pady=12)
        d=row['document']
        self.title.set(d['name'])
        self.tags.set(', '.join(row['tags']))
        self.favorite.set(row['favorite'])
        self.test_status.set(row['status'])
        self.notes.delete('1.0','end')
        self.notes.insert('1.0',row['notes'])
        self.notes.edit_reset()
        self.notes.edit_modified(False)
        p=self.editor.assets.profiles[d['species']]['body']['patterns'][d['pattern']]
        tag={'asset-preview':'Preview','stored-material':'Stored'}.get(p.get('origin'),'Pattern')
        self.context.set((row.get('collection',UNFILED)+'\n')+f'{d["species"]}   ·   {tag} {d["pattern"]+1}\n'+
                         f'{"Female" if d["female"] else "Male"}   ·   {d["growth"]:.0%} growth   ·   '+
                         ('Prime' if d.get('prime') else 'Standard')+f'   ·   Var {d["variation"]:g}')

    def keep(self,doc):
        try:
            self.editor.library_rows=add_documents(self.editor.library_rows,[doc])
            self.selected=self.editor.library_rows[-1]['id']
            self.load_details()
            self.clear_filters()
        except ValueError as error:self.status.set(str(error))

    def capture(self):
        if self.flush():self.keep(self.source)

    def duplicate(self):
        if not self.flush() or not self.row():return
        doc=copy.deepcopy(self.row()['document'])
        doc['name']=(doc['name'][:192] or 'Untitled')+' copy'
        self.keep(doc)
        self.status.set('Copied the design. The new entry starts with an empty test record.')

    def import_skins(self):
        if not self.flush(): return
        paths = filedialog.askopenfilenames(parent=self.window, title='Import skins or editor projects', filetypes=[('Skin JSON', '*.json')])
        if not paths: return
        try:
            if len(paths) + len(self.editor.library_rows) > LIMIT: raise ValueError(f'Library limit is {LIMIT} designs.')
            docs = []
            for path in paths:
                if Path(path).stat().st_size > 1024*1024: raise ValueError(Path(path).name + ' exceeds 1 MB.')
                docs.append(self.editor.assets.import_document(Path(path).read_text(encoding='utf-8-sig'), self.source))
            rows = add_documents(self.editor.library_rows, docs)
            self.editor.library_rows = rows; self.refresh()
            self.status.set(f'Imported {len(docs)} designs. Compact skins use the current dinosaur/settings where unspecified. Save library to keep them.')
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
            messagebox.showerror('Import failed — no files added', str(error), parent=self.window)

    def save(self):
        if not self.flush(): return False
        result = save_library(self.editor, self.window)
        if result: self.refresh()
        return result

    def open_library(self):
        if not self.flush(): return
        path = filedialog.askopenfilename(parent=self.window, title='Open skin library', filetypes=[('Skin library JSON', '*.json')])
        if not path: return
        try:
            if Path(path).stat().st_size > MAX_BYTES: raise ValueError('Library exceeds 8 MB.')
            rows = decode(Path(path).read_text(encoding='utf-8-sig'))
            for row in rows: self.editor.assets.validate_document(row['document'])
            if self.editor.library_rows != self.editor.library_saved:
                choice = messagebox.askyesnocancel('Unsaved library', 'Save the current library before opening another?', parent=self.window)
                if choice is None or (choice and not self.save()): return
            self.selected = None
            self.editor.library_rows = rows; self.editor.library_saved = copy.deepcopy(rows); self.editor.library_path = path
            self.clear_filters()
        except (ValueError, OSError, KeyError, TypeError) as error:
            messagebox.showerror('Cannot open library', str(error), parent=self.window)

    def remove(self):
        if not self.flush() or self.row() is None: return
        if not messagebox.askyesno('Remove design', 'Remove this entry from the library? The original imported file is unchanged.', parent=self.window): return
        self.editor.library_rows = [r for r in self.editor.library_rows if r['id'] != self.selected]
        self.selected = None; self.refresh()

    def apply(self, full):
        if not self.flush() or self.row() is None: return
        try:
            doc = copy.deepcopy(self.row()['document']) if full else on_model(self.row()['document'], self.source)
            if not full and any(var.get() and (doc['colors'][key]!=self.source['colors'][key] or
                    (key=='e' and doc['default_eyes']!=self.source['default_eyes']))
                    for key,var in self.editor.workspace.locks.items()):
                if not messagebox.askyesno('Replace locked colors?',
                        'Apply all colors also replaces locked regions. To keep your locks, choose No and use Transfer colors. Continue?',
                        parent=self.window,default='no'):return
            self.editor.commit(doc, show_design=True); self.close()
        except (ValueError, KeyError) as error: self.status.set(str(error))

    def transfer_colors(self):
        if self.closed or self.window.grab_current()!=self.window:return
        selected=self.selected
        if self.filter_timer is not None:
            # A pending search may hide the selected card. Do not silently
            # substitute the new first match as a color source.
            if not self.refresh() or self.selected!=selected:return
        if not self.flush() or not self.row():return
        from studio_compare import open_library_transfer
        return open_library_transfer(self.editor,self.window,self.row()['document'])

    def batch_render(self):
        if self.closed or self.window.grab_current()!=self.window:return
        # Re-evaluate search, metadata and sort order before taking the job
        # snapshot. gallery.rows spans every page, including offscreen cards.
        if not self.refresh() or not self.gallery.rows:return
        from studio_batch import open_batch
        title=self.folder.get()
        if self.query.get().strip() or self.favorites.get() or self.duplicates.get() or self.filter_status.get()!='All statuses':
            title+=' (filtered)'
        return open_batch(self.editor,self.window,copy.deepcopy(self.gallery.rows),title)

    def export_target(self,path):
        target=Path(path).resolve()
        if target.suffix.casefold()!='.json' or ':' in target.name:
            raise ValueError('Choose a .json filename.')
        # Windows may expose the same file via a different case or hard link.
        for current in (self.editor.library_path,self.editor.path,self.editor.recovery.path):
            if not current:continue
            source=Path(current).resolve()
            if target==source or (target.exists() and source.exists() and target.samefile(source)):
                raise ValueError('Choose a separate file from the open library, project and recovery copy.')
        return target

    def export_collection(self):
        if not self.flush():return False
        name=self.folder.get()
        try:
            data=encode_collection(self.editor.library_rows,name)
            count=len(data['designs'])
            members=f'{count} design'+('s' if count!=1 else '')
            path=filedialog.asksaveasfilename(parent=self.window,
                title=f'Export {name}  ·  {members} including notes and tags',
                initialdir=output_dir(self.editor),
                initialfile=export_filename(name)[:-5]+'.skin-library.json',
                defaultextension='.json',filetypes=[('Skin library JSON','*.json')])
            if not path:return False
            target=self.export_target(path)
            # Stage beside the destination so a pre-existing .tmp sidecar
            # (or an alias of the active library) cannot be overwritten.
            with TemporaryDirectory(dir=target.parent,prefix='studio-') as stage:
                staged=Path(stage)/'collection.json'
                save_json(staged,data)
                staged.replace(target)
            self.status.set(f'Exported {members} from {name}, including notes and tags. '
                            'Choose Open library to load the copy.')
            return True
        except (OSError,ValueError) as error:
            messagebox.showerror('Cannot export collection',str(error),parent=self.window)
            return False

    def export(self):
        if not self.flush() or self.row() is None: return
        doc = self.row()['document']
        path = filedialog.asksaveasfilename(parent=self.window, title='Export selected skin', initialdir=output_dir(self.editor), initialfile=export_filename(doc['name']), defaultextension='.json', filetypes=[('Skin JSON', '*.json')])
        if path:
            try:
                save_json(self.export_target(path), export_skin(doc, self.editor.assets.defaults(doc['species'])))
                self.status.set('Exported ' + Path(path).name + '. Compact JSON does not select dinosaur, pattern, growth or prime. Save library to retain those settings.')
            except (ValueError, OSError) as error: messagebox.showerror('Cannot export skin', str(error), parent=self.window)

    def close(self, force=False):
        if self.closed: return True
        if not force and not self.flush(): return False
        self.stop_filter()
        self.gallery.close()
        self.closed = True; self.window.grab_release(); self.window.destroy()
        self.editor.skin_library = None
        self.editor.idle_playing.set(self.was_playing)
        if not self.editor.closed: self.editor.toggle_idle(); self.editor.schedule_draw()
        return True
