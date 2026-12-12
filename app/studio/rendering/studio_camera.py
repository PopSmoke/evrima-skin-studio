"""Orthographic framing for the editor, comparisons and exports."""
from dataclasses import dataclass, field
import math
import numpy as np


@dataclass
class Camera:
    center: list = field(default_factory=lambda: [0., 0., 0.])
    yaw: float = -35
    pitch: float = 60
    span: float = 5000

    def basis(self):
        y, p = math.radians(self.yaw), math.radians(self.pitch)
        # Studio axes: positive X is screen-right; negative Y is screen-up.
        # Reflect only screen-right, preserving north/south, height and depth.
        return ((math.cos(y), math.sin(y), 0),
                (math.sin(y) * math.sin(p), -math.cos(y) * math.sin(p), math.cos(p)),
                (-math.sin(y) * math.cos(p), math.cos(y) * math.cos(p), math.sin(p)))

# Fit both growth states together so switching proportions keeps a stable scale.
def preview_camera(base, full, yaw, pitch, width, height, zoom=1.):
    low = np.minimum(base.min(0), full.min(0))
    high = np.maximum(base.max(0), full.max(0))
    center = (low+high)/2
    camera = Camera(list(center), yaw, pitch, 1.)
    axes = np.asarray(camera.basis()[:2])
    extent = np.maximum(np.abs((base-center)@axes.T).max(0), np.abs((full-center)@axes.T).max(0))*2
    ratio = width/height
    camera.span = max(1., float(max(extent[1], extent[0]/ratio) if ratio >= 1 else max(extent[0], extent[1]*ratio))*1.2)*zoom
    return camera
