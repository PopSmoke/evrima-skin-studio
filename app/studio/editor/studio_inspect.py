"""Model-space editing controls backed by fixed-frame material comparisons."""
import copy
import time
import tkinter as tk
import numpy as np
from PIL import Image, ImageTk, ImageDraw
from skin_document import SLOTS, as_hex
from skin_influence import probe_documents
from skin_preview_cache import PreviewCache
from studio_camera import preview_camera

MINT = '#94e6c0'
PANEL = '#16212b'
BG = '#101921'
TEXT = '#eef4f8'
MUTED = '#abc0cf'
EDGE = '#304251'
WARM = '#ffb369'


def auxiliary_material(assets, doc, size):
    """Run on the single editor worker. Protect the live edit's hot texture set."""
    assets.load(doc['species'])
    main = assets.preview
    # Keep just one compact cache per mesh so secondary work never holds onto
    # a previous species. Share immutable source images with the main editor.
    if getattr(main, 'secondary_mesh', None) is not assets.mesh:
        main.secondary_mesh = assets.mesh
        main.secondary = PreviewCache()
        main.secondary.LIMIT = 36 * 1024**2
    assets.preview = main.secondary
    try:
        return assets.material(doc, size)
    finally:
        assets.preview = main


class Inspector:
    def __init__(self, editor, view):
        self.e, self.view = editor, view
        self.timer = self.task = self.frame = None
        self.mode = None
        self.ratio = .5
        self.divider = False
        self.pressed = None
        self.masks = {}
        self.before = None
        self.queue = []
        self.dragged = False
        self.hover_rows = None
        self.hover_timer = None
        self.pointer = None
        self.quick = None
        self.photo_mode = None
        self.stretch = None

    def close_quick(self):
        if self.quick is not None:
            self.quick.destroy()
            self.quick = None

    def offer_colors(self, rows):
        """Anchor real picker buttons beside a spot, never inside a saved image."""
        from studio_workspace import block, label, button, SURFACE
        self.close_quick()
        e = self.e
        if not getattr(self.view,'chrome_visible',True):return
        canvas = e.canvas
        x,y = self.point
        width,height = canvas.winfo_width(),canvas.winfo_height()
        x += width//2 - e.image.width//2
        y += height//2 - e.image.height//2
        card = self.quick = block(canvas,PANEL,highlightthickness=1,highlightbackground=EDGE)
        bar = block(card)
        bar.pack(fill='x',padx=(9,4),pady=(3,2))
        label(bar,'Edit color',MINT,10,True).pack(side='left')
        button(bar,'\u00d7',self.clear,bg=PANEL,fg=MUTED,px=5,py=0,size=11).pack(side='right')
        for i,slot in enumerate(rows):
            row=block(card,SURFACE)
            row.pack(fill='x',padx=5,pady=(0,4))
            if slot=='e' and (e.doc['default_eyes'] or
                              e.assets.profiles[e.doc['species']]['eye']['kernel']=='source-texture'):
                fixed=e.assets.profiles[e.doc['species']]['eye']['kernel']=='source-texture'
                note='Fixed eye texture' if fixed else 'Uncheck Default eyes\nto edit the iris.'
                label(row,note,MUTED,9,padx=6,pady=3).pack(fill='x')
                continue
            swatch=block(row,as_hex(e.doc['colors'][slot]),width=19,height=17,
                         highlightthickness=1,highlightbackground=EDGE,cursor='hand2')
            swatch.pack(side='left',padx=(6,1))
            swatch.bind('<Button-1>',lambda ev,s=slot:e.pick(s))
            action=button(row,SLOTS[slot][0],lambda s=slot:e.pick(s),anchor='w',width=13,
                          size=9,py=2,px=5,fg=MINT if i==0 else TEXT)
            action.pack(side='left',expand=True,fill='x')
        # Defer measurement until Tk knows the selected font's pixel size.
        def position():
            if self.quick is not card:return
            w,h=card.winfo_reqwidth(),card.winfo_reqheight()
            left=x+18 if x+18+w<=width else x-w-18
            card.place(x=max(2,min(width-w-2,left)),y=max(2,min(height-h-2,y-h//2)))
        e.root.after_idle(position)

    def clear(self, repaint=True):
        e = self.e
        self.close_quick()
        if self.hover_timer is not None:
            e.root.after_cancel(self.hover_timer)
        self.hover_timer = self.hover_rows = self.pointer = None
        self.low = None
        if self.timer is not None:
            e.root.after_cancel(self.timer)
            self.timer = None
        if self.task is not None:
            self.task.cancel()
            self.task = None
        old = self.mode
        self.mode = self.before = self.frame = None
        self.queue.clear()
        self.masks.clear()
        self.divider = False
        self.view.inspect_style(None)
        if old and repaint and e.image is not None and not e.closed:
            self.present(e.image)
        if old:
            e.idle_last = time.monotonic()
            self.view.hint.set(self.view.default_hint)

    def ready(self):
        e = self.e
        if e.closed or e.root.grab_current() is not None:
            return False
        if not e.apply_controls():
            return False
        if e.compare.get():
            e.compare.set(False)
            e.request_preview()
        if e.image is None or e.render_generation != e.generation or e.pending:
            e.status.set('Wait for the current design to finish rendering, then try again.')
            return False
        return True

    def present_draft(self, image, size):
        e = self.e
        mode = getattr(e,'photo_mode',None)
        if mode is not None and mode.reference is not None:
            mode.refresh_reference()
        try:
            if self.stretch is None:
                from studio_motion import CanvasStretch
                self.stretch = CanvasStretch()
            if self.stretch.draw(e.canvas,image,size):
                return
        except (OSError, AttributeError):
            pass
        self.present(image.resize(size,Image.Resampling.NEAREST))

    def present(self, image):
        e = self.e
        mode = getattr(e,'photo_mode',None)
        if mode is not None and mode.reference is not None:
            mode.refresh_reference()
        center = (e.canvas.winfo_width() // 2, e.canvas.winfo_height() // 2)
        # Reuse only the Tk display buffer. The original PIL frame stays
        # independent of temporary overlays, exports and hit testing.
        if (e.photo is not None and self.photo_mode == image.mode == 'RGB'
                and (e.photo.width(), e.photo.height()) == image.size):
            e.photo.paste(image)
            e.canvas.coords(e._preview_item, *center)
            return
        e.photo = ImageTk.PhotoImage(image, master=e.root)
        self.photo_mode = image.mode
        if getattr(e, '_preview_item', None) is None:
            e._preview_item = e.canvas.create_image(*center, image=e.photo)
        else:
            e.canvas.coords(e._preview_item, *center)
            e.canvas.itemconfigure(e._preview_item, image=e.photo)

    def start(self, mode, point=None):
        self.close_quick()
        if mode == self.mode and point is None:
            self.clear()
            return
        profile=self.e.assets.profiles[self.e.doc['species']]
        if mode!='split' and profile.get('body_kernel')=='legacy-painted' and profile['eye']['kernel']=='source-texture':
            self.view.hint.set('This model uses fixed painted textures. Colors still save with your design.')
            return
        if not self.ready():
            return
        e = self.e
        # Each mask belongs to one frame. Reuse a finished probe for nearby
        # clicks or a label highlight until a camera or design edit clears it.
        if (self.frame and self.frame[0] is e.image and self.task is None
                and (mode in self.masks or (mode in ('spot','hover') and len(self.masks)==len(SLOTS)))):
            self.mode, self.point = mode, point
            self.hover_rows = self.pointer = None
            self.view.inspect_style(mode)
            self.finish()
            return
        self.clear()
        self.mode = mode
        self.view.inspect_style(mode)
        # A pose can move between mouse-down and worker completion. The image,
        # matrices and posed vertices must all come from the same displayed frame.
        self.frame = (e.image, e.last_camera, e.last_points, e.render_mesh)
        self.point = point
        if mode == 'split':
            original = copy.deepcopy(e.doc)
            original.update(colors=e.assets.defaults(e.doc['species']), default_eyes=True, extra_overrides={})
            self.queue = [('original', original)]
        else:
            aliases = list(SLOTS) if mode in ('spot','hover') else [mode]
            for slot in aliases:
                tests = probe_documents(e.doc, slot, 0., 1.)
                self.queue.extend([(slot, tests['Low probe']), (slot, tests['High probe'])])
        self.total = len(self.queue)
        self.next_job()

    def next_job(self):
        if not self.queue:
            self.finish()
            return
        e = self.e
        slot, doc = self.queue.pop(0)
        number = self.total - len(self.queue)
        self.view.hint.set('Preparing original colors…' if slot == 'original' else
                           f'Checking {SLOTS[slot][0].lower()}   ·   {number} / {self.total}')
        self.slot = slot
        self.first = number % 2 == 1
        self.task = e.pool.submit(auxiliary_material, e.assets, doc, e.render_quality if slot == 'original' else 256)
        self.timer = e.root.after(14, self.poll)

    def poll(self):
        self.timer = None
        e = self.e
        if e.closed or not self.mode:
            return
        if not self.task.done():
            self.timer = e.root.after(14, self.poll)
            return
        try:
            mat = self.task.result()
            self.task = None
            base, cam, points, mesh = self.frame
            if self.slot == 'original':
                self.before = e.scene.render(e.renderer,mesh,mat,points,cam,base.size)
                self.next_job()
                return
            # Influence masks must compare raw materials. A backdrop is
            # never a selectable color and cannot change the test score.
            im = e.renderer.draw(mesh, [], cam, *base.size, models=[(mat, points)])
            if self.first:
                self.low = im
            else:
                # Compare *two equal-resolution* renders, never the 256px probe
                # with the user's higher-resolution texture. That would select
                # sharp edges even for channels that do not affect the model.
                from PIL import ImageChops
                r, g, b = ImageChops.difference(self.low, im).split()
                strength = ImageChops.lighter(ImageChops.lighter(r, g), b)
                self.masks[self.slot] = np.asarray(strength)
                self.low = None
            self.next_job()
        except Exception as exc:
            self.clear()
            e.status.set('Inspection unavailable. ' + str(exc))

    def regions_at(self, x, y):
        # Integrate a small patch to avoid jumping between neighbors on a
        # single antialiased edge. The order is local, not whole-model area.
        scores = {}
        for slot, mask in self.masks.items():
            patch = mask[max(0,y-2):y+3, max(0,x-2):x+3]
            if np.count_nonzero(patch > 8) >= 3:
                scores[slot] = int(patch.sum())
        return tuple(sorted(scores, key=scores.get, reverse=True))

    def hover_motion(self, event=None):
        if self.mode != 'hover' or self.pressed:
            return
        self.pointer = self.local(event) if event else None
        # One fixed pose and one set of masks per inspection. Mouse motion
        # only samples those arrays and never queues more material bakes.
        if self.task is None and self.hover_timer is None:
            self.hover_timer = self.e.root.after(20, self.paint_hover)

    def paint_hover(self):
        self.hover_timer = None
        if self.mode != 'hover' or self.task or self.e.closed:
            return
        image = self.frame[0]
        x, y = self.pointer if self.pointer else (-1, -1)
        rows = self.regions_at(x,y) if 0 <= x < image.width and 0 <= y < image.height else ()
        if rows == self.hover_rows:
            return
        previous = self.hover_rows
        self.hover_rows = rows
        self.view.matches(rows, reveal=False)
        if not rows:
            self.view.hint.set('Move over the dinosaur to see which colors change it. Click to pin a spot. Esc exits.')
            self.present(image)
            return
        names = ', '.join(SLOTS[key][0] for key in rows)
        self.view.hint.set('Strongest first  ·  ' + names + '. Click to pin these colors.')
        if previous and previous[0] == rows[0]:
            return
        # Keep the model visible under the strongest region. Other possible
        # contributors stay visible in the sidebar and in the ordered list.
        strength = Image.fromarray(self.masks[rows[0]])
        overlay = image.copy()
        overlay.paste('#ffb757',(0,0,*image.size),strength.point(lambda v: 0 if v<=8 else min(190,65+v)))
        self.present(overlay)

    def finish(self):
        if self.mode == 'hover':
            self.paint_hover()
            return
        if self.mode == 'split':
            self.view.hint.set('Original on the left, design on the right. Drag to compare. Escape returns to editing.')
            self.wipe()
            return
        if self.mode == 'spot':
            x,y = self.point
            found = self.regions_at(x,y)
            if not found:
                self.clear()
                self.view.hint.set('No clear change here. Try a different spot or select a color row.')
                return
            self.view.matches(found)
            self.offer_colors(found)
            self.view.hint.set('Choose a color beside the spot to edit it. Strongest first. Esc to dismiss.')
            image = self.frame[0].copy()
            draw = ImageDraw.Draw(image)
            for r,c in ((9, BG),(8,'white'),(6,BG)):
                draw.ellipse((x-r,y-r,x+r,y+r),outline=c,width=2)
            self.present(image)
        else:
            from PIL import ImageOps
            im = self.frame[0]
            shade = ImageOps.grayscale(im).point(lambda n: int(n*.52)).convert('RGB')
            mask = self.masks[self.mode] > 8
            if not mask.any():
                self.clear()
                self.view.hint.set('No visible change at this angle. Rotate the model or try a different pattern.')
                return
            shade.paste('#ffac42', (0,0,*im.size), Image.fromarray(mask))
            self.present(shade)
            self.view.hint.set('Orange shows where changing '+SLOTS[self.mode][0].lower()+
                               ' affects this view. Escape clears the highlight.')

    def wipe(self):
        if self.before is None:
            return
        result = self.frame[0].copy()
        w,h = result.size
        x = int(w*self.ratio)
        result.paste(self.before.crop((0,0,x,h)), (0,0))
        draw = ImageDraw.Draw(result)
        draw.line((x,0,x,h),fill='#deeee9',width=2)
        y = h//2
        draw.ellipse((x-15,y-15,x+15,y+15),fill=MINT)
        for sign in (-1,1):
            draw.line((x+sign*4,y-4,x+sign*8,y,x+sign*4,y+4),fill=BG,width=2)
        for label,px in (('Original',8),('Design',w-68)):
            draw.rounded_rectangle((px,7,px+59,28),4,fill=PANEL)
            draw.text((px+30,17),label,fill=TEXT,anchor='mm')
        self.present(result)

    def local(self,event):
        e = self.e
        return (event.x - e.canvas.winfo_width()//2 + e.image.width//2,
                event.y - e.canvas.winfo_height()//2 + e.image.height//2)

    def press(self,event):
        e = self.e
        self.dragged = False
        self.pressed = (event.x,event.y)
        self.divider = self.mode == 'split' and self.before is not None
        if self.divider:
            self.move(event)
        else:
            e.drag = (event.x,event.y,e.yaw,e.pitch)

    def move(self,event):
        if self.divider:
            self.ratio = max(.06,min(.94,self.local(event)[0]/self.e.image.width))
            self.wipe()
        elif self.pressed and max(abs(event.x-self.pressed[0]),abs(event.y-self.pressed[1])) >= 4:
            self.dragged = True
            self.e.rotate(event)

    def release(self,event):
        e = self.e
        e.drag = None
        e.finish_orbit()
        clicked = self.pressed and not self.dragged and not self.divider
        self.pressed = None
        self.divider = False
        if not clicked or e.image is None:
            return
        x,y = self.local(event)
        if 0<=x<e.image.width and 0<=y<e.image.height:
            if not getattr(self.view,'chrome_visible',True):return
            # Background pixels can have any RGB value, including a perfect
            # match with a marking. Only depth tells us where the animal is.
            mask=e.scene.model_mask
            if mask is None or mask.size!=e.image.size or not mask.getpixel((x,y)):
                self.clear()
                return
            if self.mode == 'hover' and self.task is not None:
                # A click during the initial scan pins the requested position
                # without discarding completed regions and starting over.
                self.mode, self.point = 'spot', (x,y)
                self.view.inspect_style('spot')
                return
            self.start('spot',(x,y))


class PatternStrip:
    """Bake one small thumbnail at a time. Main edits always get the next turn."""
    def __init__(self, editor, view):
        self.e, self.view = editor, view
        self.timer = self.future = self.key = None
        self.cards = {}
        self.photos = {}
        self.offset = 0
        self.order = []
        self.count = 4

    def cancel(self):
        if self.timer is not None:
            self.e.root.after_cancel(self.timer)
            self.timer = None
        if self.future is not None:
            self.future.cancel()
            self.future = None

    def request(self, force=False):
        e = self.e
        key = (e.doc['species'], e.doc['growth'], e.doc['female'], e.doc['variation'],
               e.doc['default_eyes'], e.doc.get('prime'), repr(e.doc['colors']),
               repr(e.doc.get('extra_overrides')), e.renderer.lighting_label)
        if key != self.key or force:
            self.cancel()
            self.photos.clear()
            self.key = key
            self.order = list(e.pattern_indices)
            self.offset = self.order.index(e.doc['pattern'])//self.count*self.count
            self.draw_cards()
            self.timer = e.root.after(360, self.advance)
        else:
            if e.doc['pattern'] not in self.cards:
                self.offset = self.order.index(e.doc['pattern'])//self.count*self.count
                self.draw_cards()
            self.decorate()

    def page(self,step):
        if len(self.order)<=self.count:return
        self.offset = (self.offset+step*self.count) % (((len(self.order)+self.count-1)//self.count)*self.count)
        self.draw_cards()

    def draw_cards(self):
        for child in self.view.cards.winfo_children():
            child.destroy()
        self.cards.clear()
        e = self.e
        multi = len(self.order)>self.count
        for b in self.view.pagers:
            b.configure(state='normal' if multi else 'disabled')
        for i in self.order[self.offset:self.offset+self.count]:
            p = e.assets.profiles[e.doc['species']]['body']['patterns'][i]
            tag = {'asset-preview':'Preview', 'stored-material':'Stored'}.get(p.get('origin'),'Pattern')
            label = f'{tag} {i+1}'
            card = tk.Canvas(self.view.cards, width=1, height=93, bg=BG, highlightthickness=1,
                             cursor='hand2', takefocus=True, highlightcolor=MINT)
            card.pack(side='left',fill='both',expand=True,padx=4)
            card.bind('<Configure>',lambda ev,k=i:self.paint(k))
            for event in ('<Button-1>','<Return>','<space>'):
                card.bind(event,lambda ev,k=i:self.choose(k))
            self.cards[i]=(card,label)
        self.decorate()

    def choose(self,i):
        if not self.key or self.key[0]!=self.e.doc['species'] or i not in self.e.pattern_indices:
            self.e.status.set('Wait for the new model to load before choosing a pattern.')
            return
        if self.e.apply_controls():
            d = copy.deepcopy(self.e.doc)
            d['pattern'] = i
            self.e.commit(d,show_design=True)

    def decorate(self):
        for i in self.cards:
            self.paint(i)

    def paint(self,i):
        if i not in self.cards:return
        card,label = self.cards[i]
        selected=i==self.e.doc['pattern']
        w,h=card.winfo_width(),card.winfo_height()
        card.delete('all')
        card.configure(highlightbackground=MINT if selected else EDGE)
        if i in self.photos and min(w,h)>28:
            thumb=self.photos[i].copy()
            thumb.thumbnail((w-6,h-24),Image.Resampling.LANCZOS)
            card.photo=ImageTk.PhotoImage(thumb)
            card.create_image(w//2,(h-22)//2,image=card.photo)
        else:
            card.create_text(w//2,(h-22)//2,text='…',fill=MUTED)
        card.create_rectangle(0,h-23,w,h,fill='#20403c' if selected else PANEL,outline='')
        card.create_text(w//2,h-12,text=('✓  ' if selected else '')+label,fill=MINT if selected else TEXT,font=('Segoe UI',9))

    def advance(self):
        self.timer = None
        e = self.e
        if e.closed:return
        if e.future or e.hex_pending or e.render_generation!=e.generation or self.view.inspect.task:
            if e.future or e.hex_pending or self.view.inspect.task:
                self.timer=e.root.after(100,self.advance)
            return
        pending = [i for i in [*self.cards,*self.order] if i not in self.photos]
        if not pending:return
        self.index=pending[0]
        doc=copy.deepcopy(e.doc)
        doc['pattern']=self.index
        self.future=e.pool.submit(auxiliary_material,e.assets,doc,128)
        self.timer=e.root.after(25,self.poll)

    def poll(self):
        self.timer=None
        e=self.e
        if e.closed:return
        if not self.future.done():
            self.timer=e.root.after(25,self.poll)
            return
        try:
            mat=self.future.result()
            points=e.render_shape['points']
            cam=preview_camera(points,points,-72,7,360,162,.94)
            self.photos[self.index]=e.renderer.draw(e.render_mesh,[],cam,360,162,models=[(mat,points)])
            self.paint(self.index)
        except Exception as error:
            e.status.set('Pattern thumbnail unavailable. '+str(error))
            self.future=None
            return
        self.future=None
        self.timer=e.root.after(70,self.advance)
