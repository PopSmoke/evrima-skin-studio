"""Small, offline help and credits for Skin Studio."""
import tkinter as tk
from tkinter import ttk
from studio_bindings import watch

AUTHOR = 'Pops'
DISCORD = '_bruce.'
CREDIT = 'Created by Pops'

# Keep examples descriptive: preview findings are not promises for every game
# pattern or server. No new assets or online dependency are needed for help.
PAGES = {
    'Getting started': [
        ('Render a collection', 'Open Library and choose a collection. Search, filter or sort to narrow the list. Batch render includes matching designs from every page, in order. Check the designs you want, preview a composition, choose an output folder and review the PNG filenames. Existing files keep their names and new copies get a number.'),
        ('Finish a partial batch', 'Cancel keeps completed PNGs. Leave the batch window open, choose Unfinished and render again to pick up items that failed or were stopped. Use the same output folder and composition for a matching set.'),
        ('Make a contact sheet', 'In Batch render, select 2 to 12 designs and check Contact sheet. When all selected designs finish, Studio saves a labeled PNG with a swatch strip for each skin alongside the individual PNGs. A partial or cancelled batch keeps completed designs and skips the sheet.'),
        ('Browse compositions', 'Choose Browse presets in Scene > Cinematic still or Browse in Batch render. Preview the built-in looks on your design, or use Choose folder to browse your own .composition.json files. Choose Apply preset for the full rendering settings. Thumbnails use reduced detail.'),
        ('Borrow selected colors', 'Select a design in Library and choose Transfer colors. Preview the regions you want on your current design. Locked regions stay protected. Include alpha only when you want to copy it too. Apply the changes together or cancel to keep the original. Undo reverses the transfer in one step.'),
        ('Reuse a composition', 'In Scene > Cinematic still, choose Save composition (Ctrl+Shift+S). Open the same or a different project and use Open composition (Ctrl+O) in Cinematic still. Studio applies the saved pose, camera, lighting, framing, resolution and effects to this photo only. Across species, the idle pose follows the same phase of the new clip. Use a built-in backdrop or solid color to save a composition.'),
        ('Make a contact sheet', 'Press Ctrl+H and choose Add snapshot for each design you want to include. In Scene > Cinematic still, choose Contact sheet. Select up to 12 entries. Each picture uses the same framing and lighting. Save PNG includes the names, species, pattern, growth and body swatches. Check the names and background before sharing.'),
        ('Transfer selected colors', 'Open your destination design first. In Tools > Compare versions, choose a snapshot or use Open project beside A or B. Choose Transfer colors, pick the source and select regions. Include alpha copies the stored alpha channel too. Locked and unavailable colors stay protected. Apply colors makes one Undo step and keeps the current species and pattern.'),
        ('Reopen a project', 'File > Recent projects lists eight editable projects. If a file has moved, select its entry to locate it. To remember paths between sessions, select both checkboxes in Workspace settings and save. Clear recent projects removes the shortcuts and leaves the files intact.'),
        ('Blend palettes', 'Open Colors > Color harmonies. Compare the original and full palette or choose a strength in between. Locked colors stay fixed. Apply palette creates one Undo step.'),
        ('Share one collection', 'In Library, select a named collection and choose Export collection. The copy includes all members even when filtered, with their notes, tags and test details. Check these before sharing.'),
        ('Orbit a 3D stage', 'Press F4 to choose Sunlit glade or Clearing 3D. Drag to orbit. View > Orbit quality controls detail while moving. Fast favors speed, Balanced adapts to your window and Full keeps maximum detail. Pause or release to restore full resolution. Enable Remember workspace to keep this choice.'),
        ('Compose a cinematic still', 'In Scene, open Cinematic still to hold the pose. Choose a frame and drag to compose. Scroll to zoom or use arrow keys for small adjustments. Reset framing fits the animal. Looks and vignette affect the exported picture only. Ctrl+S saves a PNG without the thirds grid.'),
        ('Compare versions', 'In Tools, choose Compare versions. Select any two snapshots, Undo or Redo states, original colors or the current design. Both views share an angle, a standard pose and the same lighting. Inspect a region to see stored values. Restore A or B replaces the design in one Undo step.'),
        ('Share a rotation', 'Scene > Turntable holds the pose. Scrub to a starting angle and choose Save loop for an animated WebP or 8 views for a PNG sheet. Escape cancels an export.'),
        ('Browse species', 'Click Browse or press Ctrl+K to see all the species. Search for a name or try rex or trike. Use the arrow keys and Enter or double-click a picture. Studio carries your colors to the new model. Escape cancels.'),
        ('Sample a photo', 'In Colors, choose Photo palette. Pick a still PNG, JPEG or WebP. Select a color region and click the picture or a suggested swatch. Suggest palette fills the unlocked regions for you. Apply palette keeps the eyes and alpha values, with one Undo step. Only colors enter the design.'),
        ('Save a studio setup', 'Choose File > Save studio setup to keep an angle, zoom, built-in backdrop or solid color, and lighting together. File > Open studio setup reuses them with any design. Return to previous setup reverses the last load. The setup contains no personal photo, skin or animation pose.'),
        ('Preview a portrait', 'Choose Scene > Preview to hold the current pose in a fitted 16:9 frame. Select 1080p smooth to render at 4K and reduce to 1920 by 1080 with smoother edges. Transparent leaves out the scenery and shadow. Ctrl+S saves the held picture.'),
        ('Make room for the model', 'Drag the divider beside the sidebar to resize it. Double-click to reset, or focus the divider and use the arrow keys and Home. Hide strip makes the model area taller. Show strip restores the patterns.'),
        ('Edit on the model', 'Click a spot on the dinosaur. Choose a color from the small menu beside it to open the color picker. The strongest response appears first. Escape closes the menu. For the iris, turn off Default eyes if the species supports eye editing.'),
        ('Build a palette', 'Under Colors, choose Color harmonies. Select a body color and a scheme, then adjust contrast. The small preview shows the result from a standard angle. Apply makes one Undo step and keeps locked colors, alpha and the eyes.'),
        ('Full screen', 'F11 hides the controls. Use 1 through 4 for camera angles. Space toggles playback. B cycles built-in backgrounds and Shift+B goes back. G checks neutral gray and returns. R shows the design colors in sRGB beside neutral tones. This strip is a visual reference and stays out of saved portraits. P saves a portrait. H shows controls. Escape returns to the editor.'),
        ('Choose a backdrop', 'Press F4 or open Scene. Try Fern hollow for a cool forest or Golden hour for warm contrast. Drag Background blur to soften the trees. Brightness changes only the backdrop. Use View for model lighting.'),
        ('Check colors on gray', 'Choose Check on gray for an even gray background with the ground shadow off. Click Return to bring back your scene and adjustments. Choosing a new backdrop or adjusting the gray ends the temporary check.'),
        ('Save a portrait', 'Pause at a pose and rotate the dinosaur. In Scene, choose 1920 x 1080 or 3840 x 2160. Save portrait PNG fits the entire animal to the frame. Transparent exports a cutout without the backdrop or shadow. File > Save image keeps your current framing.'),
        ('Make a design', 'Choose a dinosaur and pattern. Drag the dinosaur to turn it and scroll over it to zoom. Click a color square to see changes directly on the model.'),
        ('Find a color region', 'Click the dinosaur to see which colors affect that spot. Turn on Hover regions to explore the same pose without clicking each time. Orange marks the strongest response and other rows can also contribute. Click to pin a spot. Escape returns to playback. Fixed painted textures may have no adjustable body regions.'),
        ('Edit a color', 'Drag in the square to choose saturation and brightness. The strip below sets the hue. Hold Original to check the difference. Reset restores the starting color. Apply color adds one change to Undo. Cancel or Escape discards the edit. Recent colors last for this session and keep the destination alpha.'),
        ('Exact colors', 'The hex field shows a six-digit sRGB color. Negative or very bright values can look identical in hex. Use Exact RGBA to keep the full numbers. Changing the hue or entering a new hex color replaces the RGB numbers and preserves A.'),
        ('Reuse a color', 'Right-click a color name or swatch, or focus it and press Shift+F10. Copy exact RGBA preserves negative and very bright values. Paste RGB accepts a six-digit hex color or three or four numbers. Paste RGBA replaces all four values. Swap RGB and Restore original RGB keep each region’s alpha.'),
        ('Compare original', 'Drag the divider across the held pose. Original colors are on the left and the design is on the right. Press Escape to finish. Save image is available in the normal view.'),
        ('Lock a color', 'Check the box at the end of a row to keep its color during quick palettes and shuffles. In the full palette browser, choose whether to honor those locks. Manual edits and imports can still replace a locked color. Experiment Lab has its own locks.'),
        ('Try different patterns', 'Open All patterns to see your colors on several patterns at once. Leave it open while you edit. Choose a card and Apply when you find one you like.'),
        ('Save or share', 'Save project retains the dinosaur, pattern, settings and exact colors. Export skin can save or copy compact skin JSON, save a project or create a 1920 × 1080 PNG skin card. Compact skins contain color data. A card is a picture for sharing. Keep a project for editing later.'),
        ('Keyboard controls', 'Use Ctrl+Z to undo and Ctrl+Y to redo design changes. In the color editor, Tab and Shift+Tab move between controls. Arrow keys adjust the color square or hue strip. Ctrl+Enter applies and Escape cancels. In Help, press Ctrl+F to search, Enter for next and Shift+Enter for previous.'),
        ('Numbers or color picker?', 'Use the color squares for familiar colors. Use Raw RGBA (numbers) for exact or unusual values. X is red, Y is green and Z is blue. You can type negatives, decimals or values such as 1e6. Finished entries update automatically.'),
        ('Model and eyes', 'Growth changes the size preview. Prime shows supported prime shapes; visible prime changes begin above 75% growth in the current preview. Default eyes keeps the original eye appearance. Turn it off to try your own eye colors.'),
        ('What to expect in game', 'Studio is a guide to your design. Lighting, species and patterns can change how it looks in game. Check a finished skin in game before treating the preview as a match.'),
    ],
    'Color interactions': [
        ('What we have found', 'These interactions were observed in our decoded preview tests. The result depends on the dinosaur, pattern, sex, growth and other colors. They are useful starting points, not universal in-game rules.'),
        ('Sections can overlap', 'Body and Flank, Body and Underbelly, and Flank and Markings can affect the same areas. Changing one section may reveal, darken or recolor parts of another. The labels do not describe separate painted areas on every dinosaur.'),
        ('Negative colors can reveal patterns', 'A negative value can cancel part of a neighboring color where they overlap. That can create dark gaps or broken, speckled edges. Some speckles already belong to the original pattern. Start with a modest change and compare it with the original.'),
        ('Red, green and blue stay separate', 'Changing X does not change how Y or Z is read in the tested body-color calculation. But removing green can make the remaining red and blue look more purple. A color can look stronger because another color has been reduced.'),
        ('Brighter is not always better', 'Huge values can wash a color toward white. Try raising one or two channels while keeping the others lower. Negative values are not a general brightness boost, and the same change may darken one pattern while revealing another.'),
        ('Pink and purple', 'Keep green lower than red and blue for stronger pink or purple. If a color is barely visible, check negative values in overlapping sections as well as the color itself. Increasing every number may lose the hue you wanted.'),
        ('Male display and Markings', 'These two sections can interact too. Some of our strongest extreme-number differences changed with sex. Try both sexes rather than assuming Male display has no effect on a female preview.'),
        ('Glow, gold and silver', 'Bright-looking color is not the same as light emission. Color values alone have not demonstrated a general glow switch. Gold and silver tints do not turn the skin into reflective metal.'),
        ('A repeatable way to experiment', 'Save a project or checkpoint first. Change one section, compare the result, then try the neighboring section. Experiment Lab can make a series of variations. Record your in-game result in My skin library.'),
    ],
    'Tools explained': [
        ('Angle analysis', 'Compare the outline of the same pose from eight directions. Orange marks low brightness contrast. Select clearest finds the smallest share of weak edges. Apply fitted view changes the camera only. Results depend on the lighting and backdrop in Studio.'),
        ('History', 'Ctrl+H opens a visual timeline. Restore version adds one Undo step and clears Redo. Add snapshot keeps up to 12 named versions. Use Save set before closing Studio, then Open set to bring snapshots back.'),
        ('Find duplicate designs', 'Check Duplicates in Library to group designs with matching model settings, exact colors and overrides. A group count includes copies hidden by your current filters. Names, notes and test results can differ. Review each entry before removing a copy.'),
        ('Store a camera angle', 'In Scene > Camera, choose a slot, enter a name and use Store view. Recall restores the angle and zoom. File > Workspace settings lets you keep the three slots, sidebar size, pattern strip, scene and lighting between sessions. Choose Save workspace settings to confirm.'),
        ('Lighting setups', 'Choose Flat color in View for checking the painted texture, Portrait for warm edge highlights, or Dusk for cool shadows. Key adjusts directional light. Fill lifts darker areas. The strength control affects both. Rim lights the outline independently.'),
        ('Organize collections', 'In Library, select a design and choose Move to. Use an existing collection or enter a new name. Unfile keeps the design. Renaming a collection also updates hidden members. Save the library to keep changes. Saving in 1.9 drops collection memberships.'),
        ('Compare scenes', 'Open Tools > Skin Inspector and choose Compare scenes to check the same outline against three Gateway views and neutral gray. Adjust the contrast threshold to compare how much of the outline blends into each backdrop.'),
        ('Rim light', 'In View, turn on Rim light to pick out edges against the background. Adjust the strength, direction and tone. Switch it off for ordinary color checks. This setting affects images and cards and stays out of skin JSON.'),
        ('Skin Inspector', 'Open Tools and choose Skin Inspector. Orange shows where the outline and the nearby backdrop have similar brightness. Lower the threshold to see only the closest matches. The ground shadow is excluded. This is a snapshot of the current Studio view. Visibility in game can differ.'),
        ('Frame a background', 'Choose scenery or a local image. Increase Background zoom, then hold the right mouse button and drag the picture behind the model. Only cropped areas can move. Fit restores the original framing. Left drag still turns the model. Portrait and card shapes can show different edges of the picture.'),
        ('Custom backgrounds', 'Choose Solid color or open a local PNG, JPEG or WebP still. The picture fills the frame and may be cropped. Studio keeps it in memory for this session. Saved pictures and skin cards show the backdrop. Projects and skin JSON contain no scene data.'),
        ('Scene preferences', 'Enable workspace preferences to remember built-in backdrops and custom colors. A local photo reopens as Graphite. Reset restores Graphite at 100% with a ground shadow. Classic at 100% matches the plain earlier preview.'),
        ('About the scenery', 'The three Gateway scenes are still compositions made with game assets. The model rotates and moves independently. The ground shadow follows the pose and is approximate. Palette examples, pattern thumbnails and test tools keep their own backgrounds.'),
        ('Palettes', 'Browse ready-made colors and preview them on your current model. The reference picture is an earlier example with its own settings. The model preview uses your selected pattern and growth. Check the locks option before applying. Eye colors stay as they were.'),
        ('Experiment Lab', 'Use a sweep to compare exact values, variations to explore nearby colors or discovery to rank candidates. Choose a result in the filmstrip. Hold the baseline button for a before-and-after view. Apply keeps one result. Undo returns to your previous skin. Save a recipe to repeat an experiment.'),
        ('Compare skins', 'View two skins under matching conditions. Checkpoints keep earlier versions in this session. Save a checkpoint set if you want to use it after closing Studio.'),
        ('My skin library', 'Search your saved designs, filter by favorites or sort the preview cards. Apply just the colors when trying a skin on another dinosaur. Restore the full entry to use its own model settings. Save the library file to keep your collection and test notes after closing Studio.'),
        ('See where colors act', 'Section influence tests one section and highlights where the picture changes. An unchanged picture does not always mean the section is unused; the effect may be hidden or already at its limit. Its percentage describes the whole picture, not the dinosaur’s body area.'),
        ('View settings', 'Change lighting to inspect your design. Preview detail controls how sharp the colored texture is while you work; higher settings can take longer. These controls do not change the exported skin colors.'),
        ('Design tools', 'Copy exact colors, save color combinations, check an export, or choose your usual workspace settings.'),
        ('Recovery copy', 'Choose a separate file to keep a rolling draft of your current design. Reopen that file after a restart. Turn recovery on again each session. Your library and Undo history are saved separately.'),
        ('The extra A value', 'A is preserved even when its field is hidden. On the tested body materials, changing it does not make the dinosaur transparent.'),
    ],
    'About': [
        ('Skin Studio', 'Created and directed by Pops.\nDiscord: _bruce.'),
        ('AI assistance', 'Development, research and testing assistance: OpenAI Codex (AI). Creative direction and project authorship: Pops.'),
        ('Game content', 'Dinosaur models, textures and other game content come from The Isle and belong to their respective owners. Pops’s authorship credit applies to Skin Studio, not to the original game assets.'),
        ('Independent project', 'Skin Studio is an independent tool and is not an official product of The Isle. All help is available offline.'),
    ],
}


class StudioHelp:
    def __init__(self, editor, page='Getting started'):
        self.editor = editor
        self.window = tk.Toplevel(editor.root)
        self.window.title('Skin Studio — Help & About')
        self.window.transient(editor.root)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        outer = ttk.Frame(self.window, padding=16); outer.pack(fill='both', expand=True)
        header=ttk.Frame(outer)
        header.pack(fill='x',pady=(0,12))
        ttk.Label(header,text='Studio help',font=('Segoe UI',17,'bold')).pack(side='left',padx=(0,22))
        ttk.Label(header,text='Find').pack(side='left')
        self.query=tk.StringVar()
        self.find=ttk.Entry(header,textvariable=self.query,width=16)
        self.find.pack(side='left',fill='x',expand=True,padx=8)
        self.count=ttk.Label(header,width=11,anchor='center')
        self.count.pack(side='left')
        self.previous=ttk.Button(header,text='Previous',command=lambda:self.step(-1),width=8)
        self.previous.pack(side='left',padx=(4,6))
        self.next=ttk.Button(header,text='Next',command=lambda:self.step(1),width=6)
        self.next.pack(side='left')
        self.tabs = ttk.Notebook(outer); self.tabs.pack(fill='both', expand=True)
        self.pages = {}; self.texts = {}
        for name in (*PAGES, 'Preview details'):
            frame = ttk.Frame(self.tabs, padding=10); self.tabs.add(frame, text=name)
            self.pages[name] = frame
            if name == 'Preview details':
                ttk.Label(frame, text='Optional technical notes for the current preview.').pack(anchor='w')
                ttk.Button(frame, text='Refresh notes', command=self.refresh_notes).pack(anchor='w', pady=(4, 8))
            text = tk.Text(frame, height=8, width=50, wrap='word', font=('Segoe UI', 11), relief='flat', padx=10, pady=8, background='#f7f9fb', foreground='#202c38')
            scroll = ttk.Scrollbar(frame, command=text.yview); scroll.pack(side='right', fill='y')
            text.configure(yscrollcommand=scroll.set); text.pack(fill='both', expand=True)
            text.tag_configure('heading', font=('Segoe UI', 12, 'bold'), foreground='#94e6c0',spacing1=14, spacing3=5)
            text.tag_configure('match',background='#614322',foreground='#fff4db')
            text.tag_configure('current',background='#ffbe76',foreground='#101921')
            self.texts[name] = text
            for heading, paragraph in PAGES.get(name, []):
                text.insert('end', heading+'\n', 'heading'); text.insert('end', paragraph+'\n\n')
            text.configure(state='disabled')
        self.close_button = ttk.Button(outer, text='Close', command=self.close)
        self.close_button.pack(anchor='e', pady=(12, 0))
        from studio_theme import prepare_window
        prepare_window(self.window,900,715,(740,530))
        self.tabs.bind('<<NotebookTabChanged>>',self.changed)
        self.window.bind('<Control-f>',self.focus_find)
        self.window.bind('<Escape>',self.escape)
        self.find.bind('<Return>',lambda event:self.step(1))
        self.find.bind('<Shift-Return>',lambda event:self.step(-1))
        watch(self.window,self.query,self.search)
        self.search()
        self.show(page)

    def changed(self,event):
        if self.tabs.select()==str(self.pages['Preview details']):
            self.refresh_notes()

    def focus_find(self,event):
        self.find.focus_set()
        self.find.selection_range(0,'end')
        return 'break'

    def escape(self,event):
        if self.query.get():self.query.set('')
        else:self.close()
        return 'break'

    def search(self,*_):
        # Only stable help topics are indexed. Preview details change as the
        # user edits the model and refresh independently of search results.
        term=self.query.get().strip()
        self.hits=[]
        self.position=-1
        for name in PAGES:
            text=self.texts[name]
            text.tag_remove('match','1.0','end')
            text.tag_remove('current','1.0','end')
            if not term:continue
            offset='1.0'
            while True:
                start=text.search(term,offset,stopindex='end',nocase=True,exact=True)
                if not start:break
                offset=text.index(f'{start}+{len(term)}c')
                self.hits.append((name,start,offset))
                text.tag_add('match',start,offset)
        for button in (self.previous,self.next):
            button.configure(state='normal' if self.hits else 'disabled')
        if self.hits:self.step(1)
        else:self.count.configure(text='No matches' if term else 'Ctrl+F')

    def step(self,delta):
        if self.hits:
            if self.position>=0:
                prior=self.hits[self.position][0]
                self.texts[prior].tag_remove('current','1.0','end')
            self.position=(self.position+delta)%len(self.hits)
            name,start,end=self.hits[self.position]
            self.tabs.select(self.pages[name])
            text=self.texts[name]
            text.tag_add('current',start,end)
            text.see(start)
            self.count.configure(text=f'{self.position+1} / {len(self.hits)}')
        return 'break'

    def refresh_notes(self):
        text = self.texts['Preview details']; text.configure(state='normal')
        text.delete('1.0', 'end')
        text.insert('end', self.editor.details.get('1.0', 'end').strip() or 'The preview is still loading.')
        text.insert('end', '\n\n'+self.editor.shape_note.cget('text')+'\n'+self.editor.animation_count.get())
        text.configure(state='disabled')

    def show(self, page='Getting started'):
        self.tabs.select(self.pages[page]); self.window.lift()
        if page == 'Preview details': self.refresh_notes()

    def close(self):
        self.editor.help_window = None; self.window.destroy()
