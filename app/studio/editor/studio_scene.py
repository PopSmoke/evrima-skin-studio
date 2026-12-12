"""Compositing for the editor, clean image exports and presentation cards.

Keep the raw renderer independent: measurements, probes and thumbnail tools
need the original clear color, never a user's photo or a projected shadow.
"""
import hashlib
import io
import math
import re
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter, ImageOps
from studio_camera import preview_camera

FOLDER = Path(__file__).resolve().parent / 'scenes'
PLATES = {
    'Fern hollow': ('grove.webp', '830030a3fadd066eea1460c82394afd71a4ba45928d1b1479abd46e3bb7d1c5c'),
    'Golden hour': ('amber.webp', 'e4eca0913b6607f93fa5c1313f0488d86482606093befd3b239cd83bf793ebdc'),
    'Mist ridge': ('ridge.webp', '94022946c225b246e159cf32d5e9ddf2d7fc9a7bcd2d73a3dd027e810f4a4f7e'),
}
STUDIOS = ('Graphite', 'Neutral gray', 'Porcelain', 'Classic')
CLEARING = 'Clearing 3D'
SUNLIT = 'Sunlit glade'
STAGES = {CLEARING:'clearing-tile.webp', SUNLIT:'sunlit-tile.webp'}
NAMES = (*PLATES, *STUDIOS, *STAGES, 'Solid color', 'Local image')
DEFAULTS = dict(name='Graphite', color='#586A72', brightness=100, blur=2, shadow=True,
                zoom=100, anchor_x=50, anchor_y=70)
ROOT_BG = '#101921'


class ClearingUnavailable(RuntimeError):
    """Allow the editor to recover a usable view on unsupported drivers."""


def validated(settings):
    if not isinstance(settings,dict) or set(settings)!=set(DEFAULTS):
        raise ValueError('Invalid scene preferences.')
    if settings['name'] not in NAMES or type(settings['shadow']) is not bool:
        raise ValueError('Unknown scene or shadow setting.')
    if not isinstance(settings['color'],str) or not re.fullmatch(r'#[A-Fa-f0-9]{6}',settings['color']):
        raise ValueError('Choose a six-digit background color.')
    for key,lo,hi in [('brightness',25,175),('blur',0,16),('zoom',100,200),
                      ('anchor_x',0,100),('anchor_y',0,100)]:
        if type(settings[key]) is not int or not lo<=settings[key]<=hi:
            raise ValueError('Invalid background adjustment.')
    return settings.copy()


def read_plate(name):
    filename,digest=PLATES[name]
    data=(FOLDER/filename).read_bytes()
    if hashlib.sha256(data).hexdigest()!=digest:
        raise ValueError('Backdrop file changed. Check the Studio installation.')
    with Image.open(io.BytesIO(data)) as im:
        return im.convert('RGB')


def read_local(path):
    """Decode a single still. Retain pixels only, with orientation resolved."""
    if Path(path).stat().st_size>48*1024**2:
        raise ValueError('Choose a picture under 48 MB.')
    with Image.open(path,formats=('PNG','JPEG','WEBP')) as im:
        if im.width*im.height>32_000_000 or max(im.size)>12000:
            raise ValueError('Choose a picture up to 32 megapixels and 12,000 pixels per side.')
        if getattr(im,'is_animated',False):
            raise ValueError('Select a still picture for the background.')
        im=ImageOps.exif_transpose(im)
        im.thumbnail((4096,4096),Image.Resampling.LANCZOS)
        rgba=im.convert('RGBA')
        clean=Image.new('RGB',rgba.size,ROOT_BG)
        clean.paste(rgba,mask=rgba.getchannel('A'))
        return clean


def gradient(name,size):
    if name=='Neutral gray':
        return Image.new('RGB',size,'#777777')
    if name=='Classic':
        return Image.new('RGB',size,ROOT_BG)
    # A broad cove, with the floor softened into the wall. Compute the
    # illumination at low resolution and enlarge only this smooth field.
    y,x=np.mgrid[0:1:240j,-1:1:420j]
    pool=np.exp(-1.45*x*x-3.5*(y-.43)**2)
    floor=np.exp(-1.55*x*x-29*(y-.86)**2)
    if name=='Porcelain':
        light=151+80*pool+49*floor
        colors=[light+3,light+3,light+1]
    else:
        light=15+46*pool+26*floor
        colors=[light*.93,light+4,light+9]
    return Image.fromarray(np.stack(colors,axis=-1).astype('uint8')).resize(size,Image.Resampling.BICUBIC)


def depth_mask(renderer,size):
    # A depth test preserves even pixels that happen to match the clear
    # color exactly. Read immediately, before any other OpenGL draw.
    w,h=size
    depth=np.empty((h,w),dtype=np.uint8)
    gl=renderer.gl
    gl.glReadPixels(0,0,w,h,0x1902,0x1401,depth.ctypes.data)
    if gl.glGetError():
        raise RuntimeError('The graphics driver could not read the model silhouette.')
    # Flip bottom-up GL rows while decoding, without another NumPy frame.
    return Image.frombytes('L',size,depth,'raw','L',0,-1).point([255]*255+[0])


def shadow_mask(points,camera,size):
    """Project the current pose onto its foot plane using the view basis.

    Downsample for speed. Near-ground vertices cast narrow contact shadows,
    while the body contributes a wider and softer patch of occlusion.
    """
    w,h=size
    right,up,_=camera.basis()
    scale=min(w,h)/camera.span
    xs=points[:,0]-camera.center[0]
    ys=points[:,1]-camera.center[1]
    floor=float(points[:,2].min())
    height=points[:,2]-floor
    unit=max(float(height.max()),1e-6)
    # At eye level the projected floor would collapse to a single row.
    pitch=max(.08,abs(math.sin(math.radians(camera.pitch))))
    dx=xs*right[0]+ys*right[1]
    dy=xs*up[0]+ys*up[1]+(floor-camera.center[2])*up[2]
    factor=min(1.,460/max(w,h))
    sw,sh=max(1,round(w*factor)),max(1,round(h*factor))
    contact=height<unit*.059
    patch=np.zeros((sh,sw),np.uint8)
    for near in (False,True):
        level=height[contact] if near else height
        x=dx[contact] if near else dx
        y=dy[contact] if near else dy
        px=np.rint(sw*.5+(x+level*.115)*scale*factor).astype(np.int32)
        py=np.rint(sh*.5-(y+level*.12*pitch)*scale*factor).astype(np.int32)
        inside=(px>=0)&(px<sw)&(py>=0)&(py<sh)
        if not inside.any():continue
        ink=np.zeros_like(patch)
        intensity=210 if near else np.clip(162-level/unit*93,60,162)[inside].astype(np.uint8)
        np.maximum.at(ink,(py[inside],px[inside]),intensity)
        penumbra=max(.65,min(9.,unit*scale*factor*(.014 if near else .065)))
        # A square maximum is separable. Spread first along rows, then
        # columns, keeping the source of each pass unchanged. Clipping
        # slices at the edges gives the same max as replicating the edge.
        radius=1 if near else 2
        rows=ink.copy()
        for offset in range(1,radius+1):
            np.maximum(rows[:,offset:],ink[:,:-offset],out=rows[:,offset:])
            np.maximum(rows[:,:-offset],ink[:,offset:],out=rows[:,:-offset])
        ink[:]=rows
        for offset in range(1,radius+1):
            np.maximum(ink[offset:],rows[:-offset],out=ink[offset:])
            np.maximum(ink[:-offset],rows[offset:],out=ink[:-offset])
        spot=Image.fromarray(ink)
        alpha=np.asarray(spot.filter(ImageFilter.GaussianBlur(penumbra)))
        np.maximum(patch,alpha,out=patch)
    return Image.fromarray(patch).resize(size,Image.Resampling.BILINEAR)


class Scene:
    def __init__(self):
        self.settings=DEFAULTS.copy()
        self.local=None
        self.plate=None
        self.plate_name=None
        self.cached=None
        self.key=None
        self.revision=0
        self.model_mask=None
        self.unsmoothed=None
        self.smooth=False

    def configure(self,**changes):
        candidate=validated({**self.settings,**changes})
        name=candidate['name']
        if name=='Local image' and self.local is None:
            raise ValueError('Choose a local image first.')
        if name in PLATES and name!=self.plate_name:
            self.plate=read_plate(name)
            self.plate_name=name
        self.settings=candidate
        self.cached=self.key=None
        self.revision+=1

    def preferences(self):
        settings=self.settings.copy()
        # Never serialize a personal picture, its name or an absolute path.
        if settings['name']=='Local image':
            for key in ('name','zoom','anchor_x','anchor_y'):settings[key]=DEFAULTS[key]
        return settings

    def framing(self,size):
        """Express the crop in source pixels so exports and the viewport share an anchor."""
        s=self.settings
        source=self.local if s['name']=='Local image' else self.plate
        w,h=size
        scale=max(w/source.width,h/source.height)*s['zoom']/100
        cw,ch=min(source.width,w/scale),min(source.height,h/scale)
        dx,dy=source.width-cw,source.height-ch
        left,top=dx*(s['anchor_x']/100),dy*(s['anchor_y']/100)
        return source,(left,top,min(source.width,left+cw),min(source.height,top+ch)),(dx*scale,dy*scale)

    def background(self,size,cache=True,*,camera=None,points=None,renderer=None):
        settings=self.settings
        name=settings['name']
        key=size
        if name in STAGES:
            if camera is None or renderer is None:
                raise ValueError('The 3D stage needs the model camera.')
            pose=(camera.yaw%360,camera.pitch,settings['zoom'])
            key=(size,pose,name)
        if self.key==key and self.cached is not None:return self.cached
        if name in STAGES:
            from studio_clearing import render
            try:
                plate=render(renderer,size,pose,sunlit=True) if name==SUNLIT else render(renderer,size,pose)
            except (RuntimeError,ValueError,OSError) as error:
                raise ClearingUnavailable('Check the graphics driver and installation.') from error
            radius=settings['blur']*min(size)/540
            if radius:plate=plate.filter(ImageFilter.GaussianBlur(radius))
        elif name in PLATES or name=='Local image':
            source,box,_=self.framing(size)
            plate=source.resize(size,Image.Resampling.BILINEAR,box=box)
            radius=settings['blur']*min(size)/540
            if radius:plate=plate.filter(ImageFilter.GaussianBlur(radius))
        elif name=='Solid color':
            plate=Image.new('RGB',size,settings['color'])
        else:
            plate=gradient(name,size)
        if settings['brightness']!=100:
            gain=settings['brightness']/100
            plate=plate.point([min(255,round(n*gain)) for n in range(256)]*3)
        if cache:self.key,self.cached=key,plate
        return plate

    def render(self,renderer,mesh,material,points,camera,size,*,cutout=False,cache=True,viewport=False):
        raw=renderer.draw(mesh,[],camera,*size,models=[(material,points)])
        # Keep the renderer's basic lighting fallback available for live
        # editing. A high-resolution export must report a shader failure.
        if not cache and renderer._surface_error:raise ValueError(str(renderer._surface_error))
        mask=depth_mask(renderer,size)
        # Keep the exact silhouette of the main viewport, even on Classic.
        # A picker, export or comparison can draw another pose between clicks.
        if viewport:
            self.model_mask=mask
            self.unsmoothed=raw if self.smooth else None
        if cutout:
            raw.putalpha(mask)
            return raw
        if self.settings['name']=='Classic' and self.settings['brightness']==100:
            result=raw
        else:
            plate=self.background(size,cache=cache,camera=camera,points=points,renderer=renderer)
            # A one-off export can paint directly onto its own fresh background.
            # A cache hit shares the live plate even if this draw opted out.
            result=plate.copy() if plate is self.cached else plate
            if self.settings['shadow'] and self.settings['name']!='Classic':
                shadow=shadow_mask(points,camera,size)
                box=shadow.getbbox()
                if box:result.paste((0,0,0),box,shadow.crop(box))
            # On ultrawide screens much of the frame is empty scenery.
            # Paste only the occupied rectangle unless the animal fills it.
            box=mask.getbbox()
            if box and (box[2]-box[0])*(box[3]-box[1])<size[0]*size[1]*.70:
                result.paste(raw.crop(box),box,mask.crop(box))
            elif box:result.paste(raw,(0,0),mask)
        if self.smooth:
            from studio_antialias import smooth
            result=smooth(result,mask)
        return result

    def portrait(self,editor,size,cutout=False):
        # Use the exact held pose and angle. Fitting the new aspect ratio
        # avoids cutting off the tail on wide screens or at extreme zoom.
        if (editor.image is None or editor.render_generation!=editor.generation
                or editor.compare.get() or editor.rendered_lighting!=editor.renderer.lighting_label):
            raise ValueError('Wait for your design or leave the original-only view first.')
        points=editor.last_points
        cam=editor.last_camera
        camera=preview_camera(points,points,cam.yaw,cam.pitch,*size,.91)
        return self.render(editor.renderer,editor.render_mesh,editor.material,points,camera,size,
                           cutout=cutout,cache=False)
