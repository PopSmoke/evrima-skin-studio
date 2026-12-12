"""Studio lighting controls in camera space, independent of the skin material."""
import ctypes as C
import math
import threading
from mesh_renderer import GLRenderer

# Ambient, directional diffuse, global fill. These are authored inspection
# presets, not decoded Unreal environment/exposure settings.
PRESETS = {
    'Studio': ((.30,.30,.30),(.80,.80,.80),(.20,.20,.20)),
    'Soft neutral': ((.40,.40,.40),(.35,.35,.35),(.20,.20,.20)),
    'Warm light': ((.20,.16,.12),(.95,.65,.35),(.10,.10,.10)),
    'Cool light': ((.12,.18,.30),(.35,.50,.80),(.08,.08,.08)),
    'Dim neutral': ((.02,.02,.02),(.08,.08,.08),(.01,.01,.01)),
}
DIRECTIONS = {
    'Original': (-.3,.7,1.),
    'Front': (0.,.2,1.),
    'Left': (-1.,.35,.6),
    'Right': (1.,.35,.6),
    'Behind': (0.,.5,-1.),
}

# The rim comes from behind the animal. All positions are relative to the
# screen, so a favorite lighting setup still works when the model rotates.
RIM_DIRECTIONS = {
    'Top': (0., 1., -.50),
    'Left': (-1., .30, -.50),
    'Right': (1., .30, -.50),
}
RIM_TONES = {
    'Neutral': (1., 1., 1.),
    'Warm': (1., .65, .32),
    'Cool': (.38, .72, 1.),
}

# Key and fill are relative to the selected preset. At 100% the existing
# five lighting presets retain their exact channel values.
DEFAULT_RIG = dict(key=100, fill=100, rim=0, direction='Top', tone='Neutral')
RIG_PRESETS = {
    # Studio's two neutral ambient terms sum to .5. Doubling just the fill
    # illuminates every body normal equally without directional highlights.
    'Flat color': ('Studio', 'Original', dict(DEFAULT_RIG, key=0, fill=200)),
    'Portrait': ('Studio', 'Left', dict(key=90, fill=105, rim=50, direction='Right', tone='Warm')),
    'Dusk': ('Cool light', 'Right', dict(key=95, fill=80, rim=70, direction='Top', tone='Warm')),
}


def validate_rig(data):
    """Validate the whole rig before changing either the controls or the renderer."""
    if not isinstance(data, dict) or data.keys() != DEFAULT_RIG.keys():
        raise ValueError('Invalid lighting controls.')
    for field, limit in (('key', 200), ('fill', 200), ('rim', 100)):
        if type(data[field]) is not int or not 0 <= data[field] <= limit:
            raise ValueError(f'{field.title()} must be between 0 and {limit} percent.')
    for field, choices in (('direction', RIM_DIRECTIONS), ('tone', RIM_TONES)):
        if not isinstance(data[field], str) or data[field] not in choices:
            raise ValueError('Choose a listed rim direction and tone.')
    return data.copy()


class StudioRenderer(GLRenderer):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.lighting = ('Studio','Original',1.)
        self.set_rig(DEFAULT_RIG)
        self.gl.glLightModelfv.restype=None
        self.gl.glLightModelfv.argtypes=[C.c_uint,C.POINTER(C.c_float)]

    @property
    def lighting_label(self):
        preset,direction,strength=self.lighting
        result = f'{preset} / {direction} / {strength:g}x'
        if (self.key, self.fill) != (100, 100):
            # Frame and thumbnail caches both use this label as a key.
            result += f' / Key {self.key}% Fill {self.fill}%'
        amount,side,tone = self.rim
        if amount:
            result += f' / Rim {amount}% {side.lower()} {tone.lower()}'
        return result

    def set_rim(self, strength=0, direction='Top', tone='Neutral'):
        self.set_rig(dict(key=self.key, fill=self.fill, rim=strength, direction=direction, tone=tone))

    def set_rig(self, settings):
        data = validate_rig(settings)
        self.key, self.fill = data['key'], data['fill']
        self.rim = data['rim'], data['direction'], data['tone']

    def set_lighting(self,preset='Studio',direction='Original',strength=1.):
        if preset not in PRESETS or direction not in DIRECTIONS:
            raise ValueError('Choose a listed lighting preset and direction.')
        if type(strength) not in (int,float) or not math.isfinite(strength) or not 0<=strength<=2:
            raise ValueError('Light strength must be from 0 to 2.')
        self.lighting=(preset,direction,float(strength))

    def draw(self,*args,**kwargs):
        if threading.get_ident()!=self.thread:raise RuntimeError('OpenGL renderer used on another thread')
        if not self.context or not self.current(self.dc,self.context):raise RuntimeError('Rendering context is closed')
        preset,direction,strength=self.lighting
        ambient,diffuse,fill=PRESETS[preset];gl=self.gl
        # Define the light in camera space each frame; the shared draw routine
        # installs its camera view afterward. Defaults match the original path.
        gl.glMatrixMode(0x1700);gl.glLoadIdentity()
        gl.glLightfv(0x4000,0x1203,(C.c_float*4)(*DIRECTIONS[direction],0.))
        # The key drives both diffuse and specular light. Scale the two
        # ambient terms together so a zero fill leaves no hidden front light.
        key_gain = strength * (self.key / 100)
        fill_gain = strength * (self.fill / 100)
        for slot,values,gain in ((0x1200,ambient,fill_gain),(0x1201,diffuse,key_gain)):
            gl.glLightfv(0x4000,slot,(C.c_float*4)(*(v*gain for v in values),1.))
        gl.glLightModelfv(0x0b53,(C.c_float*4)(*(v*fill_gain for v in fill),1.))
        # Light 1 feeds only the body shader. Leave fixed-function lighting
        # disabled for this slot to keep eye materials and helpers unchanged.
        amount,side,tone = self.rim
        rim_rgb = (v * amount * .0035 for v in RIM_TONES[tone])
        gl.glLightfv(0x4001,0x1203,(C.c_float*4)(*RIM_DIRECTIONS[side],0.))
        gl.glLightfv(0x4001,0x1201,(C.c_float*4)(*rim_rgb,1.))
        self.info['studio_lighting']=self.lighting_label
        return super().draw(*args,**kwargs)
