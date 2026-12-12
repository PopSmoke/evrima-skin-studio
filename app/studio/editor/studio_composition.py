"""Portable cinematic camera settings. No documents, filenames or textures."""
import json
from pathlib import Path

import numpy as np

from skin_document import finite
from studio_camera import Camera
from studio_setups import validate_setup
from studio_turntable import write_result

EXTENSION = '.composition.json'
FORMAT = 'skin-studio-composition'
LIMIT = 64 * 1024
FORMATS = {
    'Scope  2.39:1': (2390, 1000),
    'Classic  16:9': (1920, 1080),
    'Square  1:1': (1800, 1800),
    'Portrait  4:5': (1440, 1800),
    'Story  9:16': (1080, 1920),
}
LOOKS = ('Original', 'Amber', 'Glacier', 'Silver')


def validate(data):
    fields = {'format', 'version', 'setup', 'pose', 'detail', 'smooth',
              'frame', 'look', 'vignette', 'zoom', 'shift', 'grid'}
    if (not isinstance(data, dict) or set(data) != fields or data['format'] != FORMAT
            or type(data['version']) is not int or data['version'] != 1):
        raise ValueError('Select a Skin Studio composition file.')
    setup = validate_setup(data['setup'])
    if (not isinstance(data['frame'], str) or data['frame'] not in FORMATS or data['look'] not in LOOKS
            or type(data['detail']) is not int or data['detail'] not in (256, 512, 1024)
            or type(data['smooth']) is not bool or type(data['grid']) is not bool):
        raise ValueError('Invalid frame, look or quality.')
    for key, low, high in [('vignette', 0, 75), ('zoom', 70, 350)]:
        if type(data[key]) is not int or not low <= data[key] <= high:
            raise ValueError('Invalid composition '+key+'.')
    shift = data['shift']
    if not isinstance(shift, list) or len(shift) != 2 or not all(finite(x) and abs(x) <= .48 for x in shift):
        raise ValueError('Invalid frame position.')
    pose = data['pose']
    if pose is not None and (not isinstance(pose, list) or len(pose) != 2 or not all(map(finite, pose))
                             or not 0 <= pose[0] <= pose[1] <= 86400 or pose[1] <= 0):
        raise ValueError('Invalid animation time.')
    return {**data, 'setup': setup, 'pose': pose and pose.copy(), 'shift': shift.copy()}


def read(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(LIMIT+1)
    if len(raw) > LIMIT:
        raise ValueError('Compositions must be 64 KB or smaller.')
    return validate(json.loads(raw.decode('utf-8-sig')))


def write(path, data, editor):
    target = Path(path).resolve()
    if not target.name.lower().endswith(EXTENSION):
        raise ValueError('Choose a filename ending in '+EXTENSION+'.')
    for origin in (editor.path, editor.recovery.path, editor.library_path,
                   editor.preferences_path, editor.presets_path):
        if origin and (Path(origin).resolve() == target or
                       (target.exists() and Path(origin).exists() and target.samefile(origin))):
            raise ValueError('Choose a separate file for the composition.')
    content = json.dumps(validate(data), allow_nan=False, indent=2)
    write_result(target, (content+'\n').encode('utf-8'))


def pose_points(shape, clip, pose):
    """Reuse exact time for the same clip. Transfer phase to other lengths."""
    points = shape['points']
    if pose is None or clip is None:
        return points
    seconds, duration = pose
    if clip.duration != duration:
        seconds = seconds / duration * clip.duration
    return clip.vertices(seconds, points, shape['scale'])


class Frame:
    """Frame one design for a still or a sheet without moving the editor."""
    def __init__(self, scene, points, material, mesh, setup):
        self.scene, self.points, self.material, self.mesh = scene, points, material, mesh
        self.setup = setup
        yaw, pitch, _ = setup['camera']
        self.camera = Camera(yaw=yaw, pitch=pitch)
        self.axes = np.asarray(self.camera.basis()[:2])
        # Fit the projected animal rather than the model-space bounding box.
        # Asymmetrical horns and tails stay centered across different species.
        origin = (points.min(0) + points.max(0)) * .5
        plane = (points - origin) @ self.axes.T
        low, high = plane.min(0), plane.max(0)
        self.center = origin + ((low + high) * .5) @ self.axes
        self.extent = high - low

    def shoot(self, renderer, size, zoom, shift, draft=False):
        span = max(self.extent / size) * min(size) * 1.1 * 100 / zoom
        self.camera.span = float(span)
        offset = np.asarray(shift) * size * [-1, 1] * (span / min(size))
        self.camera.center = (self.center + offset @ self.axes).tolist()
        # Only this synchronous draw owns the shared renderer. Always return
        # the exact original lighting, even if the shader or backdrop fails.
        light = renderer.lighting
        strength, direction, tone = renderer.rim
        rig = dict(key=renderer.key, fill=renderer.fill, rim=strength, direction=direction, tone=tone)
        try:
            renderer.set_lighting(self.setup['preset'], self.setup['direction'], self.setup['strength'])
            renderer.set_rig(self.setup['rig'])
            return self.scene.render(renderer, self.mesh, self.material, self.points, self.camera,
                                     size, cache=draft)
        finally:
            renderer.set_lighting(*light)
            renderer.set_rig(rig)
