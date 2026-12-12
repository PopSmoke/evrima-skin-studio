"""Post-process a displayed RGB silhouette using the binary depth mask."""
import numpy as np
from PIL import Image
from numpy.lib.stride_tricks import sliding_window_view

# Triangular support over a nine-pixel span. Along a straight vertical or
# horizontal edge, the center column or row carries exactly 1/5 of the mass.
# The row of samples immediately inside sees 3/5, the one outside sees 2/5.
_TENT = np.array([1, 2, 3, 4, 5, 4, 3, 2, 1], dtype=np.int16)
_WEIGHTS = np.outer(_TENT, _TENT).ravel()


def _boundary(mask):
    """Both sides of a depth discontinuity. Never treat screen edges as scenery."""
    edge = np.zeros_like(mask, dtype=bool)
    change = mask[1:] != mask[:-1]
    edge[1:] = change
    edge[:-1] |= change
    change = mask[:, 1:] != mask[:, :-1]
    edge[:, 1:] |= change
    edge[:, :-1] |= change
    return np.flatnonzero(edge)


def _blend(image, output, ids, patches, width, left, top):
    # Sample just the 9x9 windows on the outline. The sliding-window view
    # itself costs no additional image-sized allocation.
    samples = patches[np.divmod(ids, width)].reshape(-1, 81)
    mass = np.einsum('ij,j->i', samples, _WEIGHTS, dtype=np.int16)
    inside = samples[:, 40]
    # 625 units of mass, 125 between pure outside and pure inside.
    # Cap at half a pixel to preserve narrow spines and small holes.
    opposite = np.where(inside, 625 - mass, mass)
    keep = opposite > 250
    if not keep.any():
        return
    targets = ids[keep]
    a = np.minimum(opposite[keep] - 250, 62).astype(np.int32)[:, None]
    # Four direct neighbors in row-major order. Every boundary pixel has
    # at least one opposite neighbor. Replicated screen borders never count.
    crossing = samples[keep][:, [39, 41, 31, 49]] != inside[keep, None]
    i, j = np.nonzero(crossing)
    neighbors = targets[i] + np.array([-1, 1, -width, width])[j]
    count = crossing.sum(axis=1, dtype=np.int32)

    # Transfer a narrow strip of RGB samples instead of converting a whole
    # ultrawide display to a second RGB array on each animation frame.
    y, x = np.divmod(np.concatenate((targets, neighbors)), width)
    xs, ys = (x + left).tolist(), (y + top).tolist()
    pixels = image.load()
    strip = Image.new('RGB', (len(xs), 1))
    strip.putdata([pixels[x, y] for x, y in zip(xs, ys)])
    rgb = np.asarray(strip).reshape(-1, 3)
    colors, adjacent = rgb[:len(targets)], rgb[len(targets):]
    # Average only neighbors across the silhouette. Same-side samples
    # would smear pattern details along the edge.
    other = np.add.reduceat(adjacent, np.cumsum(count) - count, axis=0, dtype=np.int32)
    n = count[:, None]
    total = colors * ((125 - a) * n) + other * a
    c = (total + (125*n)//2) // (125*n)
    # Pillow accepts RGB as a packed integer, low byte red. This avoids
    # thousands of separate Python tuple allocations for every upload.
    packed = c[:, 0] + (c[:, 1] << 8) + (c[:, 2] << 16)
    out = output.load()
    for x, y, value in zip(xs, ys, packed.tolist()):
        out[x, y] = value


def smooth(image, mask):
    """Return the displayed image with coverage estimated at its contour only.

    Neither input is edited. Reuse the input image if there is no contour.
    Interior pattern pixels and all background texture away from the silhouette
    retain their original bytes. This is a display filter, not supersampling.
    """
    if image.mode != 'RGB' or mask.mode != 'L' or image.size != mask.size:
        raise ValueError('Expected an RGB frame and a matching depth mask.')
    w, h = image.size
    left = top = 0
    if w*h > 2_000_000:
        # On a wide monitor the model often occupies only the middle
        # third. Include one outside pixel on every side of the bounds.
        box = mask.getbbox()
        if box is None:
            return image
        l, t, r, b = box
        if (r - l) * (b - t) < w*h*.7:
            left, top = max(l-1, 0), max(t-1, 0)
            mask = mask.crop((left, top, min(r+1, w), min(b+1, h)))
            w, h = mask.size
    shape = np.asarray(mask, dtype=bool)
    ids = _boundary(shape)
    if ids.size == 0:
        return image

    # Replicating border pixels also handles a clipped head or tail. Only
    # mask samples are extended. Color samples never cross a frame boundary.
    field = np.pad(shape, 4, mode='edge')
    patches = sliding_window_view(field, (9, 9))
    output = image.copy()
    # Chunk large, highly fragmented silhouettes to cap temporary memory.
    for start in range(0, len(ids), 8192):
        _blend(image, output, ids[start:start+8192], patches, w, left, top)
    return output
