"""Recent project shortcuts. Paths stay in memory until explicitly enabled."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

LIMIT = 8


def valid_paths(items):
    # Workspace data is optional. Never probe a drive or share as a side
    # effect of opening the menu or restoring the window layout.
    if not isinstance(items,list) or len(items)>LIMIT:
        return False
    return all(isinstance(s,str) and len(s)<=1024 and s.isprintable()
               and Path(s).is_absolute() and Path(s).name for s in items)


class RecentProjects:
    def __init__(self,editor):
        self.editor=editor
        self.paths=[]
        self.persist=False
        files=editor.workspace.file_menu
        self.menu=tk.Menu(files,tearoff=False,postcommand=self.refresh)
        files.insert_cascade(2,label='Recent projects',menu=self.menu)

    def refresh(self):
        menu=self.menu
        menu.delete(0,'end')
        if not self.paths:
            menu.add_command(label='Open or save an editable project first',state='disabled')
            return
        for path in self.paths:
            p=Path(path)
            title=p.name.removesuffix('.skin-project.json')
            folder=p.parent.name or p.drive
            label=f'{title[:54]}    ·    {folder[:30]}'
            menu.add_command(label=label,command=lambda s=path:self.reopen(s))
        menu.add_separator()
        menu.add_command(label='Clear recent projects',command=self.clear)

    def record(self,path):
        path=str(Path(path).absolute())
        if valid_paths([path]):
            self.paths=[path]+[s for s in self.paths if Path(s)!=Path(path)][:LIMIT-1]

    def clear(self):
        self.paths=[]
        e=self.editor
        if self.persist and e.remember_workspace and e.preferences_path.exists():
            # Update only this field. Clearing a menu should not save unrelated
            # changes to lighting, layout or camera bookmarks.
            from skin_workflow import read_json,write_json
            try:
                data=read_json(e.preferences_path)
                if isinstance(data,dict) and 'recent_projects' in data:
                    data['recent_projects']=[]
                    write_json(e.preferences_path,data)
            except (OSError,ValueError) as err:
                e.status.set('List cleared in memory. Could not update workspace. '+str(err))
                return
        e.status.set('Recent projects cleared. Your project files are unchanged.')

    def reopen(self,path):
        e=self.editor
        if Path(path).is_file():
            return e.open_file(path)
        choice=messagebox.askyesnocancel('Project unavailable',
            f'Could not find {path}\n\nYes — locate the project\nNo — remove this shortcut\nCancel — keep the list unchanged',
            parent=e.root)
        if choice is None:return
        if choice:
            replacement=filedialog.askopenfilename(parent=e.root,title='Locate editable project',
                                                   filetypes=[('Skin project','*.json')])
            if not replacement or not e.open_file(replacement):return
        self.paths=[s for s in self.paths if Path(s)!=Path(path)]
