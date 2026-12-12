"""Portable staging presets deliberately omit documents, personal files and paths."""
from pathlib import Path
from tkinter import filedialog
from skin_document import finite
from skin_workflow import read_json, write_json
from skin_workflow_ui import output_dir
from skin_lighting import DIRECTIONS, PRESETS
from studio_scene import validated

FORMAT = 'skin-studio-setup'
EXTENSION = '.studio.json'


def snapshot(e):
    """Capture display settings only. Never include the active model or its file."""
    return dict(format=FORMAT,version=1,scene=e.scene.settings.copy(),
                preset=e.light_preset.get(),direction=e.light_direction.get(),
                strength=float(e.light_strength.get()),rig=e.rim_controls.capture(),
                camera=[e.yaw,e.pitch,e.zoom])


def validate_setup(data):
    from skin_lighting import validate_rig
    fields={'format','version','scene','preset','direction','strength','rig','camera'}
    if (not isinstance(data,dict) or set(data)!=fields or data['format']!=FORMAT
            or type(data['version']) is not int or data['version']!=1):
        raise ValueError('Select a Skin Studio setup file.')
    scene=validated(data['scene'])
    if scene['name']=='Local image':
        raise ValueError('Choose a built-in backdrop or a solid color before saving a studio setup.')
    if (not isinstance(data['preset'],str) or data['preset'] not in PRESETS
            or not isinstance(data['direction'],str) or data['direction'] not in DIRECTIONS
            or not finite(data['strength']) or not 0<=data['strength']<=2):
        raise ValueError('Invalid studio lighting.')
    angles=data['camera']
    if (not isinstance(angles,list) or len(angles)!=3 or not all(finite(v) for v in angles)
            or abs(angles[0])>1_000_000 or not -80<=angles[1]<=80 or not .2<=angles[2]<=4):
        raise ValueError('Invalid studio camera position.')
    return {**data,'scene':scene,'rig':validate_rig(data['rig']),'camera':angles.copy()}


class StudioSetups:
    def __init__(self,editor):
        self.e=editor
        self.previous=None
        self.menu=editor.workspace.file_menu
        index=self.menu.index('end')
        self.menu.insert_separator(index)
        self.menu.insert_command(index+1,label='Open studio setup…',command=self.open)
        self.menu.insert_command(index+2,label='Save studio setup…',command=self.save)
        self.back=index+3
        self.menu.insert_command(self.back,label='Return to previous setup',command=self.restore,state='disabled')
        self.menu.insert_command(index+4,label='Workspace settings…',command=self.preferences)
        self.menu.insert_separator(index+5)

    def preferences(self):
        window=self.e.open_design_tools()
        if window:window.notebook.select(window.tabs['Workspace'])

    def save(self):
        e=self.e
        try:
            data=validate_setup(snapshot(e))
            name=filedialog.asksaveasfilename(parent=e.root,initialdir=output_dir(e),
                title='Save camera, lighting and backdrop',initialfile='My studio'+EXTENSION,
                defaultextension=EXTENSION,filetypes=[('Studio setup','*'+EXTENSION)])
            if not name:return
            target=Path(name).resolve()
            if not target.name.lower().endswith(EXTENSION):
                raise ValueError('Use a filename ending in .studio.json.')
            protected=(e.preferences_path,e.recovery.path,e.library_path,e.path,e.presets_path)
            if any(path and target==Path(path).resolve() for path in protected):
                raise ValueError('Keep your studio setup separate from your design and data files.')
            write_json(target,data)
            e.status.set('Saved studio setup · '+target.name)
        except (ValueError,OSError,RuntimeError) as error:
            e.status.set('Setup not saved. '+str(error))

    def apply(self,data):
        e=self.e
        # Loading the image is the fallible step. Scene.configure reads and
        # verifies the file before committing it, so do this before the lights.
        e.scene.configure(**data['scene'])
        e.workspace.scenes.previous=None
        e.workspace.scenes.sync()
        e.light_preset.set(data['preset'])
        e.light_direction.set(data['direction'])
        e.light_strength.set(f"{data['strength']:g}")
        e.rim_controls.restore(data['rig'])
        e.yaw,e.pitch,e.zoom=data['camera']
        e.change_lighting()

    def open(self):
        e=self.e
        name=filedialog.askopenfilename(parent=e.root,title='Open studio setup',
             initialdir=output_dir(e),filetypes=[('Studio setup','*'+EXTENSION)])
        if not name:return
        try:
            data=validate_setup(read_json(name))
            old=snapshot(e)
            # Retain only the active photo for one-level return. This in-memory
            # reference is never included in a setup or workspace preference.
            photo=e.scene.local if old['scene']['name']=='Local image' else None
            self.apply(data)
            self.previous=(old,photo)
            self.menu.entryconfigure(self.back,state='normal')
            e.status.set('Opened '+Path(name).name+' · Use File to return to the previous setup.')
        except (ValueError,OSError,RuntimeError,TypeError,OverflowError,RecursionError) as error:
            e.status.set('Could not open studio setup. '+str(error))

    def restore(self):
        if self.previous is None:return
        data,photo=self.previous
        try:
            if photo is not None:self.e.scene.local=photo
            self.apply(data)
            self.previous=None
            self.menu.entryconfigure(self.back,state='disabled')
            self.e.status.set('Previous studio setup restored.')
        except (ValueError,OSError,RuntimeError) as error:
            self.e.status.set('Could not restore previous setup. '+str(error))
