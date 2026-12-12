"""Built-in compositions shared by Cinematic still and batch rendering.

Build fresh settings on each call so a user can reframe a preset without
changing another window's render plan. They use the portable file schema.
"""
from studio_composition import FORMAT, validate
from studio_scene import DEFAULTS
from studio_setups import FORMAT as SETUP


def shot(name, background, angle, frame, *, preset='Studio', direction='Left',
         key=92, fill=155, rim=42, side='Right', tone='Neutral', phase=.12,
         brightness=100, blur=2, shadow=True, look='Original', vignette=0):
    scene = dict(DEFAULTS, name=background, brightness=brightness, blur=blur, shadow=shadow)
    rig = dict(key=key, fill=fill, rim=rim, direction=side, tone=tone)
    setup = dict(format=SETUP, version=1, scene=scene, preset=preset, direction=direction,
                 strength=1.0, rig=rig, camera=[*angle, .88])
    # Store a fraction of a one-second reference clip. pose_points maps this
    # to the animal's own duration without embedding a species or file path.
    data = dict(format=FORMAT, version=1, setup=setup, pose=[phase, 1.0], detail=1024,
                smooth=True, frame=frame, look=look, vignette=vignette, zoom=100,
                shift=[0., 0.], grid=True)
    return {'name': name, 'data': validate(data)}


def builtins():
    """Favor whole-animal framing when switching between species."""
    return [
        shot('Daybreak', 'Sunlit glade', (-62, 7), 'Classic  16:9',
             brightness=93, fill=166, rim=52, tone='Warm', phase=.09, vignette=18),
        shot('Studio profile', 'Graphite', (-90, 4), 'Classic  16:9',
             key=62, fill=191, rim=36, side='Top', phase=.26),
        shot('Forest panorama', 'Clearing 3D', (76, 6), 'Scope  2.39:1',
             direction='Right', side='Left', tone='Cool', rim=66, phase=.45, vignette=22),
        shot('Amber hour', 'Golden hour', (-34, 10), 'Square  1:1',
             tone='Warm', blur=3, look='Amber', fill=172, phase=.66, vignette=26),
        shot('Alpine mist', 'Mist ridge', (26, 15), 'Portrait  4:5',
             preset='Soft neutral', direction='Right', side='Left', tone='Cool',
             look='Glacier', fill=180, phase=.32, vignette=14),
        shot('Silver study', 'Porcelain', (-9, 5), 'Story  9:16',
             key=120, fill=128, side='Top', rim=70, look='Silver', phase=.54, vignette=16),
    ]
