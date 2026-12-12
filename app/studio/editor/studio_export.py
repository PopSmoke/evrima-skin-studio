"""Local exports. Only the selected design's public labels appear on a card."""
import json
import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog
from PIL import Image, ImageDraw, ImageFont, ImageTk
from skin_document import SLOTS, as_hex, export_filename, export_skin, importer_range_notes
from skin_workflow_ui import output_dir
from studio_workspace import block, label, button, BG, MINT, MUTED, PANEL, SURFACE, WARM, TEXT, ORDER


def face(size, bold=False):
    try:
        font='segoeuib.ttf' if bold else 'segoeui.ttf'
        return ImageFont.truetype(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/font), size)
    except OSError:
        return ImageFont.load_default(size=size)


def fitted_title(draw, name, maximum):
    title=' '.join(name.split()) or 'Untitled skin'
    for size in (65,55,45,38):
        heading=face(size,True)
        if draw.textlength(title,font=heading)<=maximum:
            return title,heading
    while title and draw.textlength(title+'…',font=heading)>maximum:
        title=title[:-1]
    return title+'…',heading


def design_card(editor):
    """Render directly from the held pose at card size, independent of window zoom."""
    e=editor
    d=e.doc
    if e.image is None or e.render_generation!=e.generation or e.compare.get():
        raise ValueError('Return to your rendered design to create a skin card.')
    if e.rendered_lighting!=e.renderer.lighting_label:
        raise ValueError('Wait for the new lighting to finish rendering.')
    model=e.scene.portrait(e,(1920,660))
    output=Image.new('RGB',(1920,1080),BG)
    output.paste(model,(0,158))
    draw=ImageDraw.Draw(output)
    for n in (0,14,28):
        draw.polygon([(73+n,76),(81+n,47),(92+n,40),(82+n,65)],fill=MINT)
    draw.text((134,57),'SKIN STUDIO',font=face(28,True),fill=MINT,anchor='lm')
    title,heading=fitted_title(draw,d['name'],1200)
    draw.text((72,117),title,font=heading,fill=TEXT,anchor='lm')
    profile=e.assets.profiles[d['species']]
    pattern=profile['body']['patterns'][d['pattern']]
    kind={'stored-material':'Stored','asset-preview':'Preview'}.get(pattern.get('origin'),'Pattern')
    text=f'{kind} {d["pattern"]+1}     /     {"Female" if d["female"] else "Male"}     /     {d["growth"]:.1%} growth'
    if d.get('prime'):text+='     /     Prime'
    draw.text((1848,68),d['species'],font=face(43,True),fill=TEXT,anchor='rm')
    draw.text((1848,125),text,font=face(25),fill=MUTED,anchor='rm')
    draw.line((72,157,1848,157),fill='#334651',width=2)
    draw.rectangle((0,818,1919,1079),fill=PANEL)
    colors=d['colors'].copy()
    if d['default_eyes']:colors['e']=e.assets.defaults(d['species'])['e']
    for n,k in enumerate(ORDER):
        x=72+n*256
        swatch=as_hex(colors[k])
        draw.rounded_rectangle((x,852,x+238,903),radius=6,fill=swatch,outline='#3c5060',width=1)
        draw.text((x,917),SLOTS[k][0],font=face(26,True),fill=TEXT)
        draw.text((x,954),swatch,font=face(23),fill=MUTED)
    limited=any(v<0 or v>1 for c in colors.values() for v in c[:3])
    caption='Display swatches are clipped to sRGB. Use the JSON for exact colors.' if limited else 'Display colors in sRGB'
    if profile.get('body_kernel')=='legacy-painted':
        caption='Painted texture. Swatches show the saved color settings.'
    draw.text((72,1029),caption,font=face(22),fill=MUTED,anchor='lm')
    draw.text((1848,1029),'Studio preview     /     '+e.renderer.lighting_label,font=face(22),fill=MUTED,anchor='rm')
    return output


class ExportWindow:
    def __init__(self,editor):
        self.e=editor
        self.closed=False
        self.job=None
        self.card=self.photo=None
        self.was_playing=editor.idle_playing.get()
        editor.idle_playing.set(False)
        editor.workspace.inspect.clear()
        self.data=export_skin(editor.doc,editor.assets.defaults(editor.doc['species']))
        w=self.window=tk.Toplevel(editor.root,bg=BG)
        w.title('Skin Studio  ·  Export')
        w.geometry('907x526')
        w.resizable(False,False)
        w.transient(editor.root)
        w.grab_set()
        w.protocol('WM_DELETE_WINDOW',self.close)
        w.bind('<Escape>',lambda ev:self.close())
        bar=block(w,PANEL)
        bar.pack(fill='x')
        label(bar,'Export skin',TEXT,16,True).pack(side='left',padx=17,pady=13)
        button(bar,'Close',self.close).pack(side='right',padx=14)
        self.status=tk.StringVar()
        self.note=label(w,textvariable=self.status,color=MUTED,size=10,height=2,wraplength=860)
        self.note.pack(side='bottom',fill='x',padx=18,pady=(0,10))
        page=block(w)
        page.pack(fill='both',expand=True,padx=17,pady=(16,6))
        left=block(page,PANEL)
        left.pack(side='left',fill='y')
        self.view=tk.Canvas(left,bg=BG,width=532,height=299,highlightthickness=0)
        self.view.pack(padx=10,pady=(10,0))
        self.view.create_text(266,148,text='Preparing skin card…',fill=MUTED,font=('Segoe UI',11))
        self.png=button(left,'Save skin card PNG…',self.save_card,state='disabled')
        self.png.pack(anchor='w',padx=10,pady=(11,3))
        label(left,'1920 × 1080    ·    Current pose, fitted to the card',MUTED,9).pack(anchor='w',padx=11,pady=(0,6))
        right=block(page)
        right.pack(side='left',fill='both',expand=True,padx=(17,0))
        label(right,'Skin colors',TEXT,13,True).pack(anchor='w')
        label(right,'Compact JSON includes your design name and exact color values. Model settings stay in the project.',
              MUTED,10,wraplength=283).pack(anchor='w',pady=7)
        label(right,export_filename(editor.doc['name']),MINT,10,width=1,wraplength=287,height=2).pack(fill='x',pady=(2,5))
        self.save_json=button(right,'Save skin JSON…',self.save_skin,bg=MINT,fg=BG)
        self.save_json.pack(fill='x')
        button(right,'Copy JSON',self.copy_json).pack(fill='x',pady=6)
        label(right,'Editable project',TEXT,13,True).pack(anchor='w',pady=(15,4))
        label(right,'Keep species, pattern, growth, variation and colors for future edits.',MUTED,10,wraplength=285).pack(anchor='w')
        button(right,'Save project…',self.save_project).pack(fill='x',pady=10)
        notes=importer_range_notes({k:list(v.values()) for k,v in self.data['raw'].items()})
        if notes:
            self.note.configure(fg=WARM)
            self.status.set(' '.join(notes))
        elif editor.doc['default_eyes']:
            self.status.set('Original eyes are enabled. Exports use the species’ default eye color.')
        else:self.status.set('Check the name and colors above before sharing your skin.')
        self.job=w.after(30,self.render)
        self.save_json.focus_set()

    def render(self):
        self.job=None
        if self.closed:return
        # The user can export immediately after changing a setting. Wait for
        # that edit to finish so a card never contains the preceding design.
        if self.e.future is not None or self.e.pending is not None or self.e.poll_id is not None:
            self.job=self.window.after(60,self.render)
            return
        self.view.delete('all')
        try:
            self.card=design_card(self.e)
            self.photo=ImageTk.PhotoImage(self.card.resize((532,299),Image.Resampling.LANCZOS))
            self.view.create_image(0,0,anchor='nw',image=self.photo)
            self.png.configure(state='normal')
        except Exception as exc:
            self.view.create_text(266,148,text=str(exc),width=460,fill=WARM,font=('Segoe UI',10))

    def copy_json(self):
        text=json.dumps(self.data,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        try:
            self.window.clipboard_clear()
            self.window.clipboard_append(text)
            self.status.set('Skin JSON copied. Your project is unchanged.')
        except tk.TclError:
            self.status.set('Clipboard unavailable. You can still save a JSON file.')

    def save_card(self):
        if self.card is None:return
        filename=export_filename(self.e.doc['name'])[:-5]+'-card.png'
        path=filedialog.asksaveasfilename(parent=self.window,title='Save skin card',initialdir=output_dir(self.e),
                 initialfile=filename,defaultextension='.png',filetypes=[('PNG image','*.png')])
        if not path:return
        try:
            if Path(path).suffix.lower()!='.png':raise ValueError('Choose a filename ending in .png.')
            if any(p and Path(path).resolve()==Path(p).resolve() for p in (self.e.path,self.e.recovery.path)):
                raise ValueError('Keep the image separate from your project and recovery copy.')
            self.card.save(path,format='PNG')
            self.status.set('Saved '+Path(path).name)
        except (OSError,ValueError) as exc:
            self.status.set('The card could not be saved. '+str(exc))

    def save_skin(self):
        self.close()
        self.e.export_file()

    def save_project(self):
        self.close()
        self.e.save_project()

    def close(self):
        if self.closed:return
        self.closed=True
        if self.job:self.window.after_cancel(self.job)
        self.window.grab_release()
        self.window.destroy()
        self.e.workspace.export_window=None
        self.card=self.photo=None
        if not self.e.closed:
            self.e.idle_playing.set(self.was_playing)
            self.e.toggle_idle()
