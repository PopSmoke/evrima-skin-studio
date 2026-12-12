"""Orbiting Gateway woodland sets. Render on a dedicated OpenGL surface.

The body pass uses its existing orthographic camera. The environment shares
its orientation, with perspective for parallax and a clear central floor.
The second context protects the model's material, depth and texture state.
"""
import ctypes as C
import hashlib
import io
import math
from pathlib import Path
import random
import threading

import numpy as np
from PIL import Image
from mesh_renderer import GLRenderer

ASSET = Path(__file__).resolve().parent/'scenes'/'clearing.npz'
DIGEST = '8fc3208a34b6475999406e08348fabf18548c2c3eb7558a0873fbadfe7df74ca'
MATERIALS = (25, 9, 16, 22, 15, 8, 20, 13, 14, 10, 12)
LEAVES = {8, 10, 12, 13, 14, 20}


def layout():
    """Keep the same tree, undergrowth and stone placements on every orbit."""
    rng=random.Random(202611)
    parts={key:[] for key in MATERIALS}
    def add(key, radius, a, scale, turn, z=0.):
        parts[key].append((radius*math.cos(a),radius*math.sin(a),z,scale,turn))
    add(25,0,0,1,0)
    for radius,n in ((9,13),(14,23),(20,32),(26,42),(33,48)):
        for j in range(n):
            angle=(j+rng.uniform(-.33,.33))*math.tau/n+radius
            if radius==9 and j in (3,8,11):continue
            args=(radius+rng.uniform(-1.4,1.4),angle,rng.uniform(.66,1.44),rng.random()*math.tau)
            for key in (8,9):add(key,*args)
    for key,n,lo,hi,small,big in (
            (16,22,7.5,17,.65,2.6),(22,11,7,15,.6,1.2),(15,88,4.4,10,.22,1.2),
            (20,67,8,17,.6,1.45),(14,117,6.4,14,.6,1.5),(13,110,5.6,12,.6,1.2),
            (12,210,4.6,9,.6,1.6),(10,184,4.7,11,.55,1.7)):
        for _ in range(n):
            add(key,rng.uniform(lo,hi),rng.random()*math.tau,rng.uniform(small,big),rng.random()*math.tau,-.03)
    return parts


def elevation(x,y):
    """Keep the center flat. Blend into low banks at the forest edge."""
    radius=np.sqrt(x*x+y*y)
    return np.clip((radius-5)*.11,0,1)*(.62+.32*np.sin(.52*x+.17*y)+.24*np.cos(.66*y-.29*x))


def glade_layout():
    """Frame open views of the valley with irregular groups of trees."""
    rng=random.Random(1207)
    parts={key:[] for key in MATERIALS}
    parts[25].append((0,0,0,1,0))
    # Keep the longest sightlines around the two default side views.
    for azimuth in (-147,-136,-72,-43,0,38,55,119,145,174):
        for i in range(rng.randint(2,4)):
            a=math.radians(azimuth+rng.uniform(-8,8))
            radius=rng.uniform(11.,19.)
            x,y=math.cos(a)*radius,math.sin(a)*radius
            tree=(x,y,elevation(x,y)-.17,rng.uniform(.47,.84),rng.random()*math.tau)
            for key in (8,9):parts[key].append(tree)
    for key,n,lo,hi,small,big in (
            (16,14,7.,13.,.8,2.15),(22,10,8.,15.,.45,1.12),
            (15,65,4.,10.,.28,1.16),(20,41,10.,16.,.5,1.35),
            (14,74,8.,16.,.5,1.27),(13,102,6.,15.,.55,1.12),
            (12,165,4.4,10.,.65,1.65),(10,213,4.9,12.,.53,1.45)):
        for _ in range(n):
            a=rng.random()*math.tau
            r=rng.uniform(lo,hi)+.64*math.cos(4*a)
            x,y=math.cos(a)*r,math.sin(a)*r
            parts[key].append((x,y,elevation(x,y)-.04,rng.uniform(small,big),rng.random()*math.tau))
    # Smaller trees fill the shoulder of the far bank. Their uneven heights
    # suggest a continuous canopy without blocking the open sky.
    for i in range(68):
        a=math.tau*(i+rng.uniform(-.42,.42))/68
        r=rng.uniform(16.,19.5)
        x,y=math.cos(a)*r,math.sin(a)*r
        tree=(x,y,elevation(x,y)-.16,rng.uniform(.12,.28),rng.random()*math.tau)
        for key in (8,9):parts[key].append(tree)
    return parts


def geometry(source,key,placements):
    mesh=source['mesh'+str(key)]
    p=mesh[:,:3]
    faces=source['index'+str(key)].astype('uint32')
    if faces.max()>=len(p):raise ValueError('Clearing geometry is incomplete.')
    normals=np.zeros_like(p)
    a,b,c=p[faces[:,0]],p[faces[:,1]],p[faces[:,2]]
    area=np.cross(b-a,c-a)
    for j in range(3):np.add.at(normals,faces[:,j],area)
    normals/=np.maximum(.000001,np.linalg.norm(normals,axis=1)[:,None])
    vertices=np.empty((len(placements),len(p),8),'f')
    indices=np.empty((len(placements),faces.size),'I')
    for i,(x,y,z,scale,turn) in enumerate(placements):
        cs,sn=math.cos(turn),math.sin(turn)
        mat=np.array([[cs,sn,0],[-sn,cs,0],[0,0,1]],dtype='f')
        vertices[i,:,:3]=(p@mat)*scale+(x,y,z)
        vertices[i,:,3:5]=mesh[:,3:5]
        light=(normals@mat)@np.array([.45,-.62,.64],'f')
        if key==25:
            shade=np.ones_like(light)
        elif key in LEAVES:
            shade=(.52+.46*np.abs(light))*(.48+.58*np.clip(p[:,2],0,1))
        else:
            shade=(.46+.58*np.maximum(0,light))*(.68+.32*np.clip(p[:,2]*3,0,1))
        vertices[i,:,5:]=shade[:,None]
        indices[i]=faces.ravel()+i*len(p)
    return vertices,indices


# World-space patches of sunlight remain fixed while the camera moves.
VERTEX = b"""#version 120
varying vec3 pos;
varying vec2 uv;
varying vec3 albedo;
void main(){
    gl_Position = gl_ModelViewProjectionMatrix * gl_Vertex;
    pos = gl_Vertex.xyz;
    uv = gl_MultiTexCoord0.xy;
    albedo = gl_Color.rgb;
}"""
FRAGMENT = b"""#version 120
varying vec3 pos;
varying vec2 uv;
varying vec3 albedo;
uniform sampler2D diffuse;
uniform float soil;
void main(){
    float depth = 1./gl_FragCoord.w;
    if(soil<.5 && depth<9.5) discard;
    vec4 tex = texture2D(diffuse,uv);
    if(tex.a<0.36) discard;
    vec2 p = pos.xy + vec2(-0.8,0.45)*pos.z;
    float cloud = sin(p.x*1.7+p.y*0.7)+sin(p.y*1.42-p.x*.24)+.6*cos(p.x*4.1+p.y*3.7);
    float sun = smoothstep(0.2,2.5,cloud);
    float pool = exp(-dot(pos.xy,pos.xy)*.066);
    vec3 rgb = tex.rgb*albedo*mix(vec3(.59,.78,.75),vec3(1.42,1.26,.79),sun);
    rgb += vec3(.014,.026,.035);
    if(soil>.5) {
        rgb *= .64 + .66*pool;
        rgb += vec3(.155,.164,.133)*pool;
    }
    float haze = 1.-exp(-.064*max(0.,depth-13.));
    float sky = clamp(.58+pos.z*.046+.12*cos(p.x*.52),.48,1.);
    vec3 air = mix(vec3(.27,.41,.40),vec3(.73,.83,.73),sky);
    gl_FragColor = vec4(mix(rgb,air,haze),1.);
}"""


GLADE_VERTEX = b"""#version 120
varying vec3 pos;
varying vec2 uv;
varying vec3 albedo;
uniform float soil;
void main(){
    uv = gl_MultiTexCoord0.xy;
    albedo = gl_Color.rrr;
    if (soil>1.5) {
        // Reconstruct world directions without camera translation.
        vec3 ray = (gl_ProjectionMatrixInverse * vec4(gl_Vertex.xy,1.,1.)).xyz;
        pos = (gl_ModelViewMatrixInverse * vec4(ray,0.)).xyz;
        gl_Position = vec4(gl_Vertex.xy,.99999,1.);
    } else {
        pos = gl_Vertex.xyz;
        // Sink the whole plant as one unit. Moving individual leaves by
        // their depth stretches branches near the sides of wide views.
        if (soil<.5) {
            vec2 root=(gl_Color.gb-.5)*48.;
            vec4 view = gl_ModelViewMatrix * vec4(root,0.,1.);
            pos.z -= (1.-smoothstep(10.,13.,-view.z))*max(1.,pos.z+1.);
        }
        gl_Position = gl_ModelViewProjectionMatrix * vec4(pos,1.);
    }
}"""


GLADE_FRAGMENT = b"""#version 120
varying vec3 pos;
varying vec2 uv;
varying vec3 albedo;
uniform sampler2D diffuse;
uniform float soil;
float hash(vec2 p){
    vec3 q = fract(p.xyx * vec3(.1031,.11369,.13787));
    q += dot(q,q.yzx + 19.19);
    return fract((q.x+q.y)*q.z);
}
float noise(vec2 p){
    vec2 a=floor(p), b=fract(p);
    b=b*b*(3.-2.*b);
    return mix(mix(hash(a),hash(a+vec2(1.,0.)),b.x),
               mix(hash(a+vec2(0.,1.)),hash(a+vec2(1.,1.)),b.x),b.y);
}
vec3 sky(vec3 ray){
    vec2 horizon=ray.xy/max(.001,length(ray.xy));
    float height=ray.z;
    float light=max(0.,dot(ray,normalize(vec3(-.93,-.44,.25))));
    vec3 color=mix(vec3(.97,.91,.78),vec3(.36,.68,.86),smoothstep(0.,.42,height));
    vec2 cloud=ray.xy/max(.09,.08+height)*vec2(1.35,1.9);
    float density=noise(cloud)+.48*noise(cloud*2.3)+.23*noise(cloud*4.8)+.12*noise(cloud*10.);
    color=mix(color,vec3(1.,.98,.9),smoothstep(.87,1.34,density)*.84);
    color+=vec3(.42,.25,.09)*pow(light,16.)+.5*pow(light,210.);
    // Sample the full circle in world space to avoid a seam at 360 degrees.
    float distant=.002+.13*noise(horizon*5.)+.042*noise(horizon*18.)+.015*noise(horizon*51.);
    float nearHill=-.021+.07*noise(horizon*8.)+.024*noise(horizon*33.)+.011*noise(horizon*250.);
    vec3 ridge=mix(vec3(.52,.66,.70),vec3(.86,.83,.74),pow(light,6.));
    ridge+=.15*smoothstep(0.,.12,distant-height);
    color=mix(color,ridge,smoothstep(-.001,.001,distant-height));
    vec2 slope=horizon*(1.+.73*height);
    float shade=noise(slope*25.)+.5*noise(slope*81.)+.48*noise(slope*280.);
    vec3 woods=mix(vec3(.35,.51,.53),vec3(.68,.73,.62),.26*shade+.4*light);
    woods+=.18*smoothstep(0.,.081,nearHill-height);
    return mix(color,woods,smoothstep(-.001,.001,nearHill-height));
}
void main(){
    if (soil>1.5) {
        gl_FragColor=vec4(sky(normalize(pos)),1.);
        return;
    }
    vec4 tex=texture2D(diffuse,uv);
    if(tex.a<.36) discard;
    vec2 p=pos.xy+vec2(.8,.42)*pos.z;
    float dapple=noise(p*.46)+.4*noise(p*1.62)+.16*noise(p*4.51);
    float pool=exp(-dot(pos.xy,pos.xy)*.067);
    float sun=smoothstep(.48,.89,dapple+.19*pool);
    vec3 rgb=tex.rgb*albedo;
    if (soil>.5) {
        rgb*=mix(vec3(1.04,1.21,.94),vec3(1.41,1.34,1.21),pool);
        rgb+=vec3(.082,.081,.072)*pool;
        rgb*=.82+.18*noise(p*13.)+.12*noise(p*32.);
    } else {
        rgb*=vec3(1.55,1.55,1.35);
    }
    rgb*=mix(vec3(.78,.91,1.),vec3(1.66,1.51,1.27),sun);
    rgb+=vec3(.037,.051,.057);
    rgb/=1.+max(0.,max(max(rgb.r,rgb.g),rgb.b)-.62)*.82;
    float haze=1.-exp(-.044*max(0.,1./gl_FragCoord.w-16.));
    vec3 air=mix(vec3(.73,.81,.69),vec3(1.,.91,.73),smoothstep(-5.,16.,-p.x-.48*p.y));
    gl_FragColor=vec4(mix(rgb,air,haze),1.);
}"""


def program(gl,vertex=VERTEX,fragment=FRAGMENT):
    """OpenGL 2.1 entry points are scoped to the current Windows context."""
    gl.wglGetProcAddress.argtypes=[C.c_char_p]
    gl.wglGetProcAddress.restype=C.c_void_p
    def proc(name,result,*args):
        addr=gl.wglGetProcAddress(name.encode())
        if addr in (None,0,1,2,3,C.c_void_p(-1).value):
            raise RuntimeError('Clearing 3D needs OpenGL shader support.')
        return C.WINFUNCTYPE(result,*args)(addr)
    u=C.c_uint
    i=C.c_int
    pid=proc('glCreateProgram',u)()
    status=i()
    for kind,code in ((0x8b31,vertex),(0x8b30,fragment)):
        shader=proc('glCreateShader',u,u)(kind)
        text=C.c_char_p(code)
        proc('glShaderSource',None,u,i,C.POINTER(C.c_char_p),C.c_void_p)(shader,1,C.byref(text),None)
        proc('glCompileShader',None,u)(shader)
        proc('glGetShaderiv',None,u,u,C.POINTER(i))(shader,0x8b81,C.byref(status))
        if not status.value:raise RuntimeError('Could not compile the clearing shader.')
        proc('glAttachShader',None,u,u)(pid,shader)
        proc('glDeleteShader',None,u)(shader)
    proc('glLinkProgram',None,u)(pid)
    proc('glGetProgramiv',None,u,u,C.POINTER(i))(pid,0x8b82,C.byref(status))
    if not status.value:raise RuntimeError('Could not link the clearing shader.')
    bind=proc('glUseProgram',None,u)
    soil=proc('glGetUniformLocation',i,u,C.c_char_p)(pid,b'soil')
    uniform=proc('glUniform1f',None,i,C.c_float)
    return lambda:bind(pid),lambda value:uniform(soil,value)


class Woodland:
    def __init__(self):
        data=ASSET.read_bytes()
        if hashlib.sha256(data).hexdigest()!=DIGEST:
            raise ValueError('Check the Clearing 3D installation files.')
        self.surface=GLRenderer(2048,1280)
        self.textures={}
        self.sets={}
        self.data=data
        try:
            gl=self.surface.gl
            gl.glDisable(0x0b50)
            gl.glDisable(0x0b44)
            for state in (0x8074,0x8076,0x8078):gl.glEnableClientState(state)
            gl.glEnable(0x0de1)
            with np.load(io.BytesIO(data),allow_pickle=False) as source:
                for key in MATERIALS:
                    tex=C.c_uint()
                    gl.glGenTextures(1,C.byref(tex))
                    gl.glBindTexture(0x0de1,tex.value)
                    image=Image.fromarray(source['color'+str(key)])
                    level=0
                    while True:
                        buf=np.ascontiguousarray(image,dtype='B')
                        gl.glTexImage2D(0x0de1,level,0x8058,image.width,image.height,0,0x1908,0x1401,buf.ctypes.data)
                        if image.size==(1,1):break
                        image=image.resize(tuple(max(1,n//2) for n in image.size),Image.Resampling.BOX)
                        level+=1
                    gl.glTexParameteri(0x0de1,0x2801,0x2703)
                    gl.glTexParameteri(0x0de1,0x2800,0x2601)
                    self.textures[key]=tex.value
            if gl.glGetError():raise RuntimeError('Clearing materials could not load.')
        except BaseException:
            self.close()
            raise

    def close(self):
        self.sets.clear()
        self.textures.clear()
        self.data=None
        self.surface.close()

    def prepare(self,sunlit):
        # Build each layout on first use. The textures and GL surface are
        # shared, but each lighting program and its geometry remain separate.
        positions=glade_layout() if sunlit else layout()
        batches=[]
        with np.load(io.BytesIO(self.data),allow_pickle=False) as source:
            for key in MATERIALS:
                vertices,indices=geometry(source,key,positions[key])
                if sunlit and key==25:
                    # Extend only the outermost terrain grid beyond the
                    # tree line for steep, ultrawide camera views.
                    xy=vertices[0,:,:2]
                    xy+=np.sign(xy)*np.maximum(np.abs(xy)-(18.,25.),0)*10.
                    x,y=vertices[0,:,:2].T
                    vertices[0,:,2]+=elevation(x,y)
                elif sunlit:
                    # The shade is monochrome. The two remaining channels
                    # carry each plant's ground anchor to the vertex shader.
                    anchors=np.array(positions[key],dtype='f')[:,:2]
                    vertices[:,:,6:]=.5+anchors[:,None,:]/48.
                batches.append((float(key==25),self.textures[key],vertices,indices))
        if sunlit:
            # Draw the sky last so depth testing skips covered pixels.
            quad=np.zeros((4,8),'f')
            quad[:,:2]=[(-1,-1),(1,-1),(1,1),(-1,1)]
            batches.append((2.,self.textures[25],quad,np.array([0,1,2,0,2,3],'I')))
            shader=program(self.surface.gl,GLADE_VERTEX,GLADE_FRAGMENT)
        else:
            shader=program(self.surface.gl)
        self.sets[sunlit]=(*shader,batches)

    def draw(self,size,pose,*,sunlit=False):
        yaw,pitch,zoom=pose
        w,h=size
        scale=min(1,2048/w,1280/h)
        w,h=max(1,round(w*scale)),max(1,round(h*scale))
        surface=self.surface
        if not surface.current(surface.dc,surface.context):raise RuntimeError('Clearing 3D unavailable.')
        gl=surface.gl
        if sunlit not in self.sets:self.prepare(sunlit)
        bind,soil,batches=self.sets[sunlit]
        bind()
        gl.glViewport(0,0,w,h)
        gl.glClearColor(.72,.83,.74,1.)
        gl.glClear(0x4000|0x100)
        # Cull foreground plants in the shader so the floor still fills the
        # lower edge when looking up from ground level.
        a=math.radians(yaw)
        b=math.radians(max(-3.,min(70.,pitch)))
        c,s=math.cos(a),math.sin(a)
        v,t=math.cos(b),math.sin(b)
        view=np.eye(4)
        view[:3,:3]=((c,s,0),(s*t,-c*t,v),(-s*v,c*v,t))
        view[:3,3]=(-view[:3,2]*2.24)
        view[2,3]-=13.
        f=3.0*zoom/100
        near=.5
        far=78.
        proj=np.array([[f*h/w,0,0,0],[0,f,0,0],[0,0,-(far+near)/(far-near),-2*far*near/(far-near)],[0,0,-1,0]])
        for mode,matrix in ((0x1701,proj),(0x1700,view)):
            gl.glMatrixMode(mode)
            buf=np.ascontiguousarray(matrix.T,dtype='d')
            gl.glLoadMatrixd(buf.ctypes.data_as(C.POINTER(C.c_double)))
        for layer,tex,verts,idx in batches:
            soil(layer)
            gl.glBindTexture(0x0de1,tex)
            gl.glVertexPointer(3,0x1406,32,verts.ctypes.data)
            gl.glTexCoordPointer(2,0x1406,32,verts.ctypes.data+12)
            gl.glColorPointer(3,0x1406,32,verts.ctypes.data+20)
            gl.glDrawElements(4,idx.size,0x1405,idx.ctypes.data)
        pixels=np.empty((h,w,3),'B')
        gl.glReadPixels(0,0,w,h,0x1907,0x1401,pixels.ctypes.data)
        if gl.glGetError():raise RuntimeError('Clearing render failed.')
        result=Image.frombytes('RGB',(w,h),pixels,'raw','RGB',0,-1)
        return result if (w,h)==size else result.resize(size,Image.Resampling.BILINEAR)


def render(renderer,size,pose,*,sunlit=False):
    if threading.get_ident()!=renderer.thread:raise RuntimeError('Draw the clearing on the editor thread.')
    try:
        if getattr(renderer,'woodland',None) is None:renderer.woodland=Woodland()
        return renderer.woodland.draw(size,pose,sunlit=sunlit)
    finally:
        # The next readback or picker must always see the dinosaur context.
        renderer.current(renderer.dc,renderer.context)
