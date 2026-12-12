"""Mount the editing and photography tools after the core workspace exists."""
import tkinter as tk
from studio_workspace import button, block, check, MINT
from studio_lights import build_lights
from studio_photo import PhotoMode


def install(editor):
    ui=editor.workspace
    sections=ui.sections
    # Keep the supporting windows lazy. Their widgets and analysis arrays
    # belong to a single use of the tool and should not slow normal startup.
    def harmonies():
        from studio_harmony import open_harmony
        return open_harmony(editor)

    def photo_palette():
        from studio_reference import open_reference
        return open_reference(editor)

    def inspect():
        from studio_inspector import open_inspector
        if ui.inspect.mode:ui.inspect.clear()
        return open_inspector(editor)

    def angles():
        from studio_angles import open_angles
        if ui.inspect.mode:ui.inspect.clear()
        return open_angles(editor)

    def history():
        from studio_history import open_history
        if ui.inspect.mode:ui.inspect.clear()
        return open_history(editor)

    def compare():
        from studio_compare import open_compare
        if ui.inspect.mode:ui.inspect.clear()
        return open_compare(editor)

    def smoothing():
        # This is a display preference. Leave the skin and Undo stack alone.
        editor.scene.smooth=ui.smooth_var.get()
        editor.scene.revision+=1
        editor.schedule_draw()

    ui.harmony_button=button(ui.harmony_panel,'Color harmonies…',harmonies,fg=MINT,py=4)
    ui.harmony_button.pack(side='left',fill='x',expand=True,pady=(4,0),padx=(0,4))
    ui.reference_button=button(ui.harmony_panel,'Photo palette…',photo_palette,fg=MINT,py=4)
    ui.reference_button.pack(side='left',fill='x',expand=True,pady=(4,0))
    row=block(ui.inspector_panel)
    row.pack(fill='x',pady=3)
    ui.inspector_button=button(row,'Skin Inspector',inspect,fg=MINT)
    ui.inspector_button.pack(side='left',fill='x',expand=True,padx=(0,4))
    ui.angle_button=button(row,'Angle analysis',angles,fg=MINT)
    ui.angle_button.pack(side='left',fill='x',expand=True)
    row=block(ui.inspector_panel)
    row.pack(fill='x',pady=3)
    ui.history_button=button(row,'History',history,fg=MINT)
    ui.history_button.pack(side='left',fill='x',expand=True,padx=(0,4))
    ui.compare_button=button(row,'Compare versions',compare,fg=MINT)
    ui.compare_button.pack(side='left',fill='x',expand=True)
    editor.root.bind('<Control-h>',lambda ev:ui.shortcut(ev,history) if ui.chrome_visible else None)
    ui.file_menu.insert_command(ui.file_menu.index('end'),label='History',accelerator='Ctrl+H',command=history)
    ui.smooth_var=tk.BooleanVar(master=editor.root,value=editor.scene.smooth)
    ui.smooth_button=check(sections['View'],'Smooth silhouette',ui.smooth_var,smoothing)
    ui.smooth_button.pack(before=ui.rim_panel,anchor='w',pady=4)
    build_lights(editor,ui.rim_panel)
    editor.photo_mode=PhotoMode(editor)
    editor.photo_mode.build(sections['Scene'])
    ui.file_menu.insert_command(ui.file_menu.index('end'),label='Full screen',
                                accelerator='F11',command=editor.photo_mode.toggle)
    from studio_recent import RecentProjects
    editor.recent_projects=RecentProjects(editor)
    # StudioSetups retains an index to toggle Return to previous setup.
    # Insert earlier File menu items before handing the menu to it.
    from studio_setups import StudioSetups
    editor.setups=StudioSetups(editor)
