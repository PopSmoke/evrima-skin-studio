"""Per-editor preview cache. Only accessed on the serial baking worker."""
from collections import OrderedDict
import numpy as np


class ColorSource:
    """Keep native bytes. Convert sampled corners before interpolation as in 1.4.2."""
    def __init__(self, pixels, srgb):
        self.pixels = pixels
        self.srgb = srgb
        self.shape = pixels.shape
        self.nbytes = pixels.nbytes

    def __getitem__(self, index):
        pixels = self.pixels[index]
        linear = pixels.astype(np.float32) / 255
        if self.srgb is not None:
            linear[..., :3] = self.srgb[pixels[..., :3]]
        return linear


class PreviewCache:
    LIMIT = 128 * 1024 * 1024

    def __init__(self):
        self.clear()

    def clear(self):
        self.secondary_mesh = self.secondary = None
        self.tiles = OrderedDict()
        self.bytes = 0
        self.body_key = self.body = None
        self.eye_key = self.eyes = None
        self.geometry = None
        self.alpha = None
        self.hits = self.misses = 0

    def sample(self, source, size, y, u, v, x, yy, bilinear):
        # Source objects are immutable for their lifetime. Keep a unique token
        # instead of id(source), which Python can reuse after an eviction.
        if size > 1024:
            return bilinear(source, x, yy)
        if not hasattr(source, 'token'):
            source.token = object()
        coords = None if x is u and yy is v else (
            x.shape, x.dtype.str, x.tobytes(), yy.shape, yy.dtype.str, yy.tobytes())
        key = (source.token, size, y, coords)
        if key in self.tiles:
            self.hits += 1
            self.tiles.move_to_end(key)
            return self.tiles[key][0]
        self.misses += 1
        value = bilinear(source, x, yy)
        weight = value.nbytes + (0 if coords is None else x.nbytes + yy.nbytes)
        if weight <= self.LIMIT:
            while self.bytes + weight > self.LIMIT:
                self.bytes -= self.tiles.popitem(last=False)[1][1]
            value.setflags(write=False)
            self.tiles[key] = (value, weight)
            self.bytes += weight
        return value


def image_bytes(value):
    return (value[0] if isinstance(value, tuple) else value).nbytes
