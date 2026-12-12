"""Depth-tested rendering of decoded owned mesh geometry using Windows OpenGL."""
import ctypes as C
from ctypes import wintypes as W
import json
import math
from pathlib import Path
import threading
import numpy as np
from PIL import Image


def matrix(transform):
    x,y,z,w=transform[:4]
    q=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]],dtype=np.float64)
    out=np.eye(4);out[:3,:3]=q*np.array(transform[7:]);out[:3,3]=transform[4:7]
    return out


def component_matrices(bones, transforms):
    result=[]
    if len(bones)!=len(transforms):raise ValueError('Bone/transform mismatch')
    for i,((_,parent),transform) in enumerate(zip(bones,transforms)):
        if not (-1<=parent<i) or (i>0 and parent==-1):raise ValueError('Invalid bone hierarchy')
        value=matrix(transform)
        result.append(value if parent==-1 else result[parent]@value)
    return np.asarray(result)


class Mesh:
    def __init__(self,path):
        path=Path(path)
        if path.stat().st_size>64*1024*1024:raise ValueError('Mesh cache exceeds size limit')
        self.data=json.loads(path.read_text(encoding='utf-8'))
        if self.data['format']!='evrima-render-mesh-1':raise ValueError('Unsupported mesh cache')
        self.positions=np.asarray(self.data['positions'],dtype=np.float64)
        self.indices=np.ascontiguousarray(self.data['indices'],dtype=np.uint32)
        if self.positions.ndim!=2 or self.positions.shape[1]!=3 or not np.isfinite(self.positions).all():raise ValueError('Invalid positions')
        if len(self.indices)%3 or np.any(self.indices>=len(self.positions)):raise ValueError('Invalid indices')
        self.bones=self.data['bones']
        self.bind=component_matrices(self.bones,self.data['reference_local_transforms'])
        self.inverse_bind=np.linalg.inv(self.bind)
        self.bone_indices=np.asarray(self.data['bone_indices'],dtype=np.int32)
        self.weights=np.asarray(self.data['weights'],dtype=np.float64)/self.data['weight_denominator']
        if self.bone_indices.shape!=self.weights.shape or len(self.weights)!=len(self.positions):raise ValueError('Invalid weights')
        if np.any(self.bone_indices<0) or np.any(self.bone_indices>=len(self.bones)):raise ValueError('Invalid bone index')
        if not np.allclose(self.weights.sum(axis=1),1) or np.any(self.weights<0):raise ValueError('Invalid weight sum')
        self.homogeneous=np.column_stack((self.positions,np.ones(len(self.positions))))
        self.colors=np.empty((len(self.positions),3),dtype=np.float32)
        self.colors[:]=(0.43,0.58,0.64)
        for section in self.data['sections']:
            if section['material']==1:
                start=section['base_vertex'];self.colors[start:start+section['vertices']]=(0.8,0.57,0.22)

    def skin(self,component,positions=None):
        """Blend each bone’s change from bind pose onto the selected growth shape."""
        component=np.asarray(component,dtype=np.float64)
        if component.shape!=self.bind.shape or not np.isfinite(component).all():raise ValueError('Invalid pose matrices')
        delta=component@self.inverse_bind
        homogeneous=self.homogeneous
        if positions is not None:
            positions=np.asarray(positions,dtype=np.float64)
            if positions.shape!=self.positions.shape or not np.isfinite(positions).all():raise ValueError('Invalid morphed positions')
            homogeneous=np.column_stack((positions,np.ones(len(positions))))
        result=np.zeros((len(self.positions),3),dtype=np.float64)
        for influence in range(self.weights.shape[1]):
            selected=delta[self.bone_indices[:,influence]]
            transformed=np.einsum('nij,nj->ni',selected,homogeneous)[:,:3]
            result+=transformed*self.weights[:,influence,None]
        return result

    def normals(self,positions):
        tri=self.indices.reshape(-1,3)
        a,b,c=positions[tri[:,0]],positions[tri[:,1]],positions[tri[:,2]]
        face=np.cross(b-a,c-a)
        normals=np.zeros_like(positions)
        # NumPy can use its fast one-dimensional scatter path per axis.
        # Preserve corner and face order so even shared vertices accumulate
        # the same floating-point sums as the vector version.
        for i in range(3):
            for axis in range(3):
                np.add.at(normals[:,axis],tri[:,i],face[:,axis])
        normals/=np.maximum(np.linalg.norm(normals,axis=1)[:,None],1e-20)
        return normals


class PixelFormat(C.Structure):
    _fields_=[('size',W.WORD),('version',W.WORD),('flags',W.DWORD),
              ('pixel_type',C.c_ubyte),('color_bits',C.c_ubyte),('red_bits',C.c_ubyte),('red_shift',C.c_ubyte),
              ('green_bits',C.c_ubyte),('green_shift',C.c_ubyte),('blue_bits',C.c_ubyte),('blue_shift',C.c_ubyte),
              ('alpha_bits',C.c_ubyte),('alpha_shift',C.c_ubyte),('accum_bits',C.c_ubyte),('accum_red',C.c_ubyte),
              ('accum_green',C.c_ubyte),('accum_blue',C.c_ubyte),('accum_alpha',C.c_ubyte),('depth',C.c_ubyte),
              ('stencil',C.c_ubyte),('aux',C.c_ubyte),('layer_type',C.c_ubyte),('reserved',C.c_ubyte),
              ('layer_mask',W.DWORD),('visible_mask',W.DWORD),('damage_mask',W.DWORD)]


class GLRenderer:
    """Own hidden rendering surface; no game process, browser, or external window capture."""
    def __init__(self,width=1600,height=1000):
        self.thread=threading.get_ident();self.width=width;self.height=height
        self.user=C.WinDLL('user32',use_last_error=True);self.gdi=C.WinDLL('gdi32',use_last_error=True);self.gl=C.WinDLL('opengl32',use_last_error=True)
        self.hwnd=self.dc=self.context=None
        self._skin_cache={}
        self._readback=None
        self.wet_direction_preview=0.
        self.surface_detail=True;self.skin_shine=True;self.wetness_preview=0.;self.injury_preview=0.;self.blood_preview=0.;self.dry_blood_preview=0.;self._surface=None;self._surface_error=None
        def bind(dll,name,result,args):
            fn=getattr(dll,name);fn.restype=result;fn.argtypes=args;return fn
        self.create=bind(self.user,'CreateWindowExW',W.HWND,[W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,C.c_int,C.c_int,C.c_int,C.c_int,W.HWND,W.HMENU,W.HINSTANCE,C.c_void_p])
        self.getdc=bind(self.user,'GetDC',W.HDC,[W.HWND]);self.releasedc=bind(self.user,'ReleaseDC',C.c_int,[W.HWND,W.HDC])
        self.destroy=bind(self.user,'DestroyWindow',W.BOOL,[W.HWND])
        self.resize=bind(self.user,'SetWindowPos',W.BOOL,[W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT])
        choose=bind(self.gdi,'ChoosePixelFormat',C.c_int,[W.HDC,C.POINTER(PixelFormat)])
        setformat=bind(self.gdi,'SetPixelFormat',W.BOOL,[W.HDC,C.c_int,C.POINTER(PixelFormat)])
        createcontext=bind(self.gl,'wglCreateContext',C.c_void_p,[W.HDC])
        self.current=bind(self.gl,'wglMakeCurrent',W.BOOL,[W.HDC,C.c_void_p])
        self.deletecontext=bind(self.gl,'wglDeleteContext',W.BOOL,[C.c_void_p])
        self.hwnd=self.create(0,'STATIC','Skin Studio rendering surface',0x80000000,0,0,width,height,None,None,None,None)
        if not self.hwnd:raise C.WinError(C.get_last_error())
        try:
            self.dc=self.getdc(self.hwnd)
            p=PixelFormat();p.size=C.sizeof(p);p.version=1;p.flags=0x4|0x20|0x1;p.color_bits=24;p.depth=24
            index=choose(self.dc,C.byref(p))
            if not index or not setformat(self.dc,index,C.byref(p)):raise C.WinError(C.get_last_error())
            self.context=createcontext(self.dc)
            if not self.context or not self.current(self.dc,self.context):raise C.WinError(C.get_last_error())
            specifications={
                'glGetString':(C.c_char_p,[C.c_uint]),'glGetError':(C.c_uint,[]),
                'glGetIntegerv':(None,[C.c_uint,C.POINTER(C.c_int)]),
                'glGetFloatv':(None,[C.c_uint,C.POINTER(C.c_float)]),
                'glGenTextures':(None,[C.c_int,C.POINTER(C.c_uint)]),'glDeleteTextures':(None,[C.c_int,C.POINTER(C.c_uint)]),
                'glBindTexture':(None,[C.c_uint,C.c_uint]),'glTexParameteri':(None,[C.c_uint,C.c_uint,C.c_int]),
                'glTexParameterf':(None,[C.c_uint,C.c_uint,C.c_float]),
                'glTexEnvi':(None,[C.c_uint,C.c_uint,C.c_int]),'glAlphaFunc':(None,[C.c_uint,C.c_float]),
                'glTexImage2D':(None,[C.c_uint,C.c_int,C.c_int,C.c_int,C.c_int,C.c_int,C.c_uint,C.c_uint,C.c_void_p]),
                'glTexCoordPointer':(None,[C.c_int,C.c_uint,C.c_int,C.c_void_p]),
                'glViewport':(None,[C.c_int]*4),'glClearColor':(None,[C.c_float]*4),'glClear':(None,[C.c_uint]),'glPointSize':(None,[C.c_float]),
                'glEnable':(None,[C.c_uint]),'glDisable':(None,[C.c_uint]),'glFrontFace':(None,[C.c_uint]),'glMatrixMode':(None,[C.c_uint]),
                'glLoadIdentity':(None,[]),'glOrtho':(None,[C.c_double]*6),'glLoadMatrixd':(None,[C.POINTER(C.c_double)]),
                'glLightfv':(None,[C.c_uint,C.c_uint,C.POINTER(C.c_float)]),'glColorMaterial':(None,[C.c_uint,C.c_uint]),
                'glLightModeli':(None,[C.c_uint,C.c_int]),'glEnableClientState':(None,[C.c_uint]),'glDisableClientState':(None,[C.c_uint]),
                'glVertexPointer':(None,[C.c_int,C.c_uint,C.c_int,C.c_void_p]),'glNormalPointer':(None,[C.c_uint,C.c_int,C.c_void_p]),
                'glColorPointer':(None,[C.c_int,C.c_uint,C.c_int,C.c_void_p]),'glDrawElements':(None,[C.c_uint,C.c_int,C.c_uint,C.c_void_p]),
                'glBlendFunc':(None,[C.c_uint,C.c_uint]),'glDepthFunc':(None,[C.c_uint]),'glDepthMask':(None,[C.c_ubyte]),
                'glReadPixels':(None,[C.c_int,C.c_int,C.c_int,C.c_int,C.c_uint,C.c_uint,C.c_void_p]),
                'glPixelStorei':(None,[C.c_uint,C.c_int]),'glFinish':(None,[]),'glReadBuffer':(None,[C.c_uint]),'glDrawBuffer':(None,[C.c_uint])}
            for name,(result,args) in specifications.items():bind(self.gl,name,result,args)
            self.info={k:self.gl.glGetString(v).decode('ascii','replace') for k,v in [('vendor',0x1f00),('renderer',0x1f01),('version',0x1f02)]}
            self.gl.glEnable(0x0b71);self.gl.glEnable(0x0b50);self.gl.glEnable(0x4000);self.gl.glEnable(0x0ba1)
            self.gl.glLightModeli(0x0b52,1)
            # The shared camera reflects screen-right, reversing projected winding.
            self.gl.glFrontFace(0x0900)
            self.gl.glEnable(0x0b57);self.gl.glColorMaterial(0x0408,0x1602)
            for key,values in ((0x1200,(.30,.30,.30,1)),(0x1201,(.80,.80,.80,1)),(0x1203,(-.3,.7,1.,0))):self.gl.glLightfv(0x4000,key,(C.c_float*4)(*values))
            self.gl.glPixelStorei(0x0d05,1);self.gl.glDrawBuffer(0x0405);self.gl.glReadBuffer(0x0405)
        except Exception:
            self.close();raise

    def draw(self,mesh,instances,camera,width,height,models=()):
        if threading.get_ident()!=self.thread:raise RuntimeError('OpenGL renderer used on another thread')
        if not (0<width<=8192 and 0<height<=8192):raise ValueError('Frame exceeds 8192-pixel rendering limit')
        if width>self.width or height>self.height:
            self.width=max(width,self.width);self.height=max(height,self.height)
            if not self.resize(self.hwnd,None,0,0,self.width,self.height,0x2|0x4|0x10):raise C.WinError(C.get_last_error())
        if not self.context or not self.current(self.dc,self.context):raise RuntimeError('Rendering context is closed')
        gl=self.gl;self.info['dinosaur_surface_detail']='Basic lighting';gl.glViewport(0,0,width,height);gl.glClearColor(16/255,25/255,33/255,1);gl.glClear(0x4000|0x100)
        half=camera.span/2;ratio=width/height
        xhalf,yhalf=(half*ratio,half) if width>=height else (half,half/ratio)
        depth_range=max(10000,camera.span*10)
        gl.glMatrixMode(0x1701);gl.glLoadIdentity();gl.glOrtho(-xhalf,xhalf,-yhalf,yhalf,-depth_range,depth_range)
        right,up,depth=camera.basis();view=np.eye(4);view[:3,:3]=np.array([right,up,depth])
        gl.glMatrixMode(0x1700);v=np.ascontiguousarray(view.T);gl.glLoadMatrixd(v.ctypes.data_as(C.POINTER(C.c_double)))
        gl.glEnableClientState(0x8074);gl.glEnableClientState(0x8075);gl.glEnableClientState(0x8076)
        # A material references the original topology. Only the posed vertex
        # buffer changes per frame. Keep the full-precision source untouched.
        batches = [(mesh, instances)] + [(g, [p]) for g, p in models]
        for geometry,placements in batches:
            gl.glDisable(0x0bc0);gl.glDisable(0x0de1);gl.glDisableClientState(0x8078)
            gl.glColorPointer(3,0x1406,0,geometry.colors.ctypes.data)
            for positions in placements:
                vertices=np.ascontiguousarray(np.asarray(positions)-np.asarray(camera.center),dtype=np.float32)
                normals=np.ascontiguousarray(geometry.normals(np.asarray(positions)),dtype=np.float32)
                gl.glVertexPointer(3,0x1406,0,vertices.ctypes.data);gl.glNormalPointer(0x1406,0,normals.ctypes.data)
                if getattr(geometry,'skin_texture',None) is not None:
                    gl.glDisable(0x0de1);gl.glDisableClientState(0x8078)
                if getattr(geometry,'eye_texture',None) is not None:
                    self._bind_skin(geometry,eye=True)
                # Eye triangles use their own texture. The body pass below
                # binds a separate shader and handles masked feathers last.
                gl.glDrawElements(0x0004,len(geometry.indices),0x1405,geometry.indices.ctypes.data)
                if getattr(geometry,'skin_texture',None) is not None:
                    self._bind_skin(geometry)
                    surface=getattr(geometry,'surface',None)
                    active=surface is not None and self.surface_detail and self._surface_error is None
                    if active and self._surface is None:
                        from dinosaur_surface import SurfaceRenderer
                        try:self._surface=SurfaceRenderer(gl,surface['kernel'])
                        except RuntimeError as error:self._surface_error=str(error);active=False
                    self.info['dinosaur_surface_detail']=('Recovered normal maps'+(' and dry skin shine' if self.skin_shine and 'roughness' in surface else '')+' with preview lighting') if active else ('Basic lighting: '+self._surface_error if self._surface_error else 'Basic lighting')
                    wetness, direction = self.wetness_preview, self.wet_direction_preview
                    blood, dry_blood, injury = self.blood_preview, self.dry_blood_preview, self.injury_preview
                    if active:self._surface.begin(surface,self.skin_shine,wetness,injury,blood,dry_blood)
                    try:
                        if active and direction!=0.:
                            source_normals=getattr(geometry,'wet_source_normals',None)
                            if source_normals is None or len(source_normals)!=len(vertices):raise ValueError('Wet normal vertex count mismatch')
                            self._surface.direction(direction,source_normals)
                        gl.glDrawElements(0x0004,len(geometry.skin_indices),0x1405,geometry.skin_indices.ctypes.data)
                        cutout=getattr(geometry,'skin_cutout_indices',None)
                        if cutout is not None and len(cutout):
                            threshold=geometry.skin_cutout_threshold
                            if not math.isfinite(threshold) or not 0<=threshold<=1:raise ValueError('Invalid body cutoff')
                            if cutout.dtype!=np.uint32 or not cutout.flags.c_contiguous or cutout.ndim!=1 or len(cutout)%3 or np.any(cutout>=len(vertices)):raise ValueError('Invalid body cutout indices')
                            if active:self._surface.cutout(threshold)
                            else:gl.glAlphaFunc(0x0206,threshold);gl.glEnable(0x0bc0)
                            gl.glDrawElements(0x0004,len(cutout),0x1405,cutout.ctypes.data)
                    finally:
                        gl.glDisable(0x0bc0)
                        if active:self._surface.end()
        gl.glDisable(0x0bc0);gl.glDisable(0x0de1);gl.glDisableClientState(0x8078)
        # Client-memory glReadPixels waits for the draw itself. Keep one
        # reusable RGB transfer buffer, large enough for the main viewport
        # even when small thumbnails are drawn between animation frames.
        count=height*width*3
        pixels=self._readback
        if pixels is None or pixels.size<count:
            pixels=np.empty(count,dtype=np.uint8)
            if count<=36*1024**2:self._readback=pixels
        gl.glReadPixels(0,0,width,height,0x1907,0x1401,pixels.ctypes.data)
        error=gl.glGetError()
        if error:raise RuntimeError(f'OpenGL error 0x{error:x}')
        # Decode bottom-up into independent PIL storage. A later GPU draw
        # cannot alter a held frame, comparison, color edit or saved card.
        image=Image.new('RGB',(width,height),None)
        image.frombytes(pixels[:count],'raw','RGB',0,-1)
        return image

    def _bind_skin(self,geometry,eye=False):
        pixels = geometry.eye_texture if eye else geometry.skin_texture
        uv = geometry.skin_uv
        indices = geometry.indices if eye else geometry.skin_indices
        if pixels.dtype!=np.uint8 or pixels.ndim!=3 or pixels.shape[2]!=4 or (pixels.shape[0]!=pixels.shape[1]) or any(n not in (128,256,512,1024) for n in pixels.shape[:2]) or not pixels.flags.c_contiguous:raise ValueError('Invalid surface texture')
        if uv.shape!=(len(geometry.positions),2) or uv.dtype!=np.float32 or not uv.flags.c_contiguous or not np.isfinite(uv).all():raise ValueError('Invalid dinosaur texture coordinates')
        if indices.dtype!=np.uint32 or indices.ndim!=1 or len(indices)%3 or not indices.flags.c_contiguous or np.any(indices>=len(geometry.positions)):raise ValueError('Invalid dinosaur body indices')
        # A strong reference to pixels keeps id(pixels) unique for the
        # lifetime of the GL texture, even during a rapid series of edits.
        gl=self.gl;key=id(pixels);entry=self._skin_cache.pop(key,None)
        if entry is None:
            from skin_texture_filter import mip_chain
            texture=C.c_uint();gl.glGenTextures(1,C.byref(texture));gl.glBindTexture(0x0de1,texture.value)
            try:
                levels = mip_chain(pixels)
                for level,mip in enumerate(levels):
                    gl.glTexImage2D(0x0de1,level,0x8058,mip.shape[1],mip.shape[0],0,0x1908,0x1401,mip.ctypes.data)
                gl.glTexParameteri(0x0de1,0x813d,level) # Last valid mip; atlas tiles must never merge.
                for setting,value in ((0x2801,0x2703),(0x2800,0x2601),(0x2802,0x2901),(0x2803,0x2901)):gl.glTexParameteri(0x0de1,setting,value)
                error=gl.glGetError()
                if error:raise RuntimeError(f'Dinosaur texture upload failed: 0x{error:x}')
            except BaseException:gl.glDeleteTextures(1,C.byref(texture));raise
            if len(self._skin_cache) >= 16:
                old = self._skin_cache.pop(next(iter(self._skin_cache)))
                gl.glDeleteTextures(1,C.byref(old[1]))
            entry=(pixels,texture)
        self._skin_cache[key]=entry;gl.glBindTexture(0x0de1,entry[1].value)
        gl.glDisable(0x0bc0);gl.glEnable(0x0de1);gl.glTexEnvi(0x2300,0x2200,0x2100);gl.glEnableClientState(0x8078)
        gl.glTexCoordPointer(2,0x1406,0,uv.ctypes.data)

    def close(self):
        self._readback=None
        if self.context:
            self.current(self.dc,self.context)
            if self._surface is not None:self._surface.close();self._surface=None
            for pixels,texture in self._skin_cache.values():self.gl.glDeleteTextures(1,C.byref(texture))
            self._skin_cache.clear()
            self.current(None,None);self.deletecontext(self.context);self.context=None
        if self.dc:self.releasedc(self.hwnd,self.dc);self.dc=None
        if self.hwnd:self.destroy(self.hwnd);self.hwnd=None
