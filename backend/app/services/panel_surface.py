"""Colour analysis of a panel photo (Session 14): which part of the photo is panel surface, and how much of that
surface looks covered by deposits.

This is an APPROXIMATE ESTIMATE, not a measurement. There are no hand-drawn masks for the 73 project photos, so no
segmentation model could be trained or tested; the rules below are fixed colour and shape rules. Their error was
measured with `ml/images/evaluate_assessment.py` (models/image_assessment.json, docs/DATA_REPORT.md section 7):

- Panel surface = the photo minus recognisable background: sky that touches the top edge, vegetation and saturated
  red/orange roof tiles. Everything else is counted as panel surface (gravel or a grey roof are NOT recognised).
- Dusty: the share of the panel surface (without its thin bright lines: busbars, frame edges) that is not clean cell
  surface (blue, or near black). Tested on composites with a known share of dusty surface.
- Bird Droppings: the share of the panel surface covered by bright, low-saturation blobs that are thicker than the
  grid lines. Session 16: only COMPACT blobs inside the photo count (droppings are compact spots; frames, rails, sky
  reflections, distant panels and large glare areas are long bands or run off the photo edge), each with a ring of
  DEPOSIT_RING px for its less bright rim. Not validated against drawn masks (none exist).
- Physical Damage (Session 15): the share of the panel surface (tiles of TILE px) whose thin bright lines are dense
  AND point in many directions. Grid lines and busbars are long and straight, so their directions concentrate in one
  or two orientations; cracked or shattered glass spreads over many. Not validated against drawn masks (none exist);
  measured on Clean photos (noise floor) and on composites with shattered-glass quarters (DATA_REPORT section 7).
  Session 16: the pieces of glass enclosed by the crack network count too: the damaged tiles are closed by one tile
  and their holes filled (a shattered panel is damaged between its cracks, not only on them).
- Electrical Fault: not estimated (burn marks look like dark cells; most electrical faults show nothing).

The analysis runs on a copy reduced to at most ANALYSIS_SIDE pixels, so it takes a few tens of milliseconds.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage as ndi

ANALYSIS_SIDE = 384

# How the affected area of each class is obtained.
METHOD_NONE = "none"                    # Clean: no condition, 0 %
METHOD_DUST = "colour_dust"             # approximate colour estimate (tested on composites)
METHOD_DEPOSITS = "colour_deposits"     # approximate colour estimate (not validated)
METHOD_CRACKS = "pattern_cracks"        # approximate line-pattern estimate (Session 15, composites only)
METHOD_NOT_ESTIMATED = "not_estimated"  # Electrical Fault
AREA_METHODS = {
    "Clean": METHOD_NONE,
    "Dusty": METHOD_DUST,
    "Bird Droppings": METHOD_DEPOSITS,
    "Physical Damage": METHOD_CRACKS,
    "Electrical Fault": METHOD_NOT_ESTIMATED,
}

# Crack rule (Session 15). Fixed before the evaluation: the middle of the tried settings, not the best-looking one.
TILE = 24                 # px at ANALYSIS_SIDE
CRACK_TOPHAT = 0.12       # a crack line is at least this much brighter than its 5 x 5 surroundings (0-1 scale)
CRACK_DENSITY = 0.06      # share of a tile's pixels on such lines
CRACK_DOMINANCE = 0.62    # at most this share of the line edges in the two main directions (+-10 degrees each)
ORIENTATION_BINS = 18
CRACK_CLOSE_TILES = 1     # Session 16: gaps of up to this many tiles inside a crack network count as damaged

# Droppings (Session 16): which bright blobs count
DEPOSIT_MAX_ELONGATION = 4.0   # longer blobs are frames, rails, busbars or reflections
DEPOSIT_MAX_SHARE = 0.15       # one blob larger than this share of the panel is glare or sky, not a dropping


@dataclass
class SurfaceMasks:
    panel: np.ndarray      # panel surface (photo minus recognised background)
    cell: np.ndarray       # clean cell surface (blue or near black) on the panel
    thin: np.ndarray       # thin bright lines (busbars, frame edges)
    deposits: np.ndarray   # bright blobs thicker than the grid lines, on the panel
    cracks: np.ndarray     # panel tiles with dense, many-directional thin bright lines (Session 15)
    tiled: np.ndarray      # the panel part of the tiles that were examined for cracks (the crack share's surface)

    @property
    def panel_share(self) -> float:
        """Share of the photo recognised as panel surface (0-1)."""
        return float(self.panel.mean())


def _disk(r: int) -> np.ndarray:
    y, x = np.ogrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


def _hsv(im) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    a = np.asarray(im.convert("HSV"), dtype=np.float32) / 255.0
    return a[..., 0] * 360.0, a[..., 1], a[..., 2]


def analyse_surface(image) -> SurfaceMasks:
    """`image`: an upright RGB Pillow image (app.services.image_model.open_image)."""
    im = image.copy()
    im.thumbnail((ANALYSIS_SIDE, ANALYSIS_SIDE))
    h, s, v = _hsv(im)
    rows, cols = v.shape
    line_r = max(2, round(min(rows, cols) * 0.012))  # thicker than a busbar at this scale

    mean = ndi.uniform_filter(v, 7)
    texture = np.sqrt(np.maximum(ndi.uniform_filter(v * v, 7) - mean * mean, 0.0))
    vegetation = (h >= 65) & (h <= 170) & (s >= 0.20) & (v >= 0.15)
    sky_like = (((h >= 185) & (h <= 240) & (v >= 0.55)) | ((s <= 0.12) & (v >= 0.85))) & (texture < 0.04)
    labels, _ = ndi.label(sky_like)
    top = np.unique(labels[0][labels[0] > 0])  # sky must touch the top edge (a blue reflection inside a panel does not)
    sky = np.isin(labels, top) if top.size else np.zeros_like(sky_like)
    tiles = ((h <= 25) | (h >= 340)) & (s >= 0.45) & (v >= 0.35)
    background = ndi.binary_opening(vegetation | sky | tiles, structure=_disk(2))
    # dark gaps between leaves belong to the vegetation around them
    background = ndi.binary_closing(background, structure=_disk(3)) | background
    panel = ~background

    cell = (((h >= 180) & (h <= 270) & (s >= 0.18)) | (v <= 0.22)) & panel
    bright = (v >= 0.55) & (s <= 0.35)
    blobs = ndi.binary_opening(bright, structure=_disk(line_r))
    thin = bright & ~blobs
    cracks, tiled = _crack_tiles(np.asarray(im.convert("L"), dtype=np.float32) / 255.0, panel, thin)
    deposits = _compact_blobs(blobs & panel, int(panel.sum()))
    deposits = ndi.binary_dilation(deposits, structure=_disk(line_r)) & panel & ~cell  # the rim of each dropping
    return SurfaceMasks(panel=panel, cell=cell, thin=thin, deposits=deposits, cracks=cracks, tiled=tiled)


def _elongation(rows: np.ndarray, cols: np.ndarray) -> float:
    """Ratio of the long to the short axis of a pixel set (1 = round)."""
    if rows.size < 5:
        return 1.0
    ev = np.linalg.eigvalsh(np.cov(np.vstack([rows, cols]).astype(float)))
    return float(np.sqrt(max(ev[1], 1e-9) / max(ev[0], 1e-9)))


def _compact_blobs(mask: np.ndarray, panel_px: int) -> np.ndarray:
    """Session 16: the blobs that can be droppings: not touching the photo edge, not long, not huge."""
    labels, _ = ndi.label(mask)
    out = np.zeros_like(mask)
    for i, sl in enumerate(ndi.find_objects(labels), start=1):
        if sl is None or sl[0].start == 0 or sl[1].start == 0 or sl[0].stop == mask.shape[0] or \
                sl[1].stop == mask.shape[1]:
            continue
        comp = labels[sl] == i
        rr, cc = np.nonzero(comp)
        if comp.sum() > DEPOSIT_MAX_SHARE * panel_px or _elongation(rr, cc) >= DEPOSIT_MAX_ELONGATION:
            continue
        out[sl] |= comp
    return out


def _crack_tiles(v: np.ndarray, panel: np.ndarray, thin: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Tiles (at least half panel surface) whose bright thin lines are dense and not dominated by two directions."""
    tophat = v - ndi.grey_opening(v, footprint=np.ones((5, 5), bool))
    line = (tophat > CRACK_TOPHAT) & panel & thin
    gx, gy = ndi.sobel(v, 1), ndi.sobel(v, 0)
    weight = np.hypot(gx, gy) * ndi.binary_dilation(line)
    angle = np.degrees(np.arctan2(gy, gx)) % 180.0
    out = np.zeros_like(panel)
    tiled = np.zeros_like(panel)
    rows, cols = v.shape
    for r0 in range(0, rows - TILE + 1, TILE):
        for c0 in range(0, cols - TILE + 1, TILE):
            sl = (slice(r0, r0 + TILE), slice(c0, c0 + TILE))
            if panel[sl].mean() < 0.5:
                continue
            tiled[sl] = True
            if line[sl].mean() < CRACK_DENSITY:
                continue
            w = weight[sl].ravel()
            if w.sum() <= 0:
                continue
            hist = np.bincount((angle[sl].ravel() / (180.0 / ORIENTATION_BINS)).astype(int) % ORIENTATION_BINS,
                               weights=w, minlength=ORIENTATION_BINS)
            window = hist + np.roll(hist, 1) + np.roll(hist, -1)
            i = int(window.argmax())
            rest = hist.copy()
            for k in (-1, 0, 1):
                rest[(i + k) % ORIENTATION_BINS] = 0
            second = (rest + np.roll(rest, 1) + np.roll(rest, -1)).max()
            if (window[i] + second) / hist.sum() <= CRACK_DOMINANCE:
                out[sl] = True
    return _fill_network(out, tiled) & panel, tiled & panel


def _fill_network(cracked: np.ndarray, tiled: np.ndarray) -> np.ndarray:
    """Session 16: the examined tiles inside a crack network (gaps of up to CRACK_CLOSE_TILES tiles, enclosed
    pieces) count as damaged."""
    rows, cols = cracked.shape[0] // TILE, cracked.shape[1] // TILE
    if rows == 0 or cols == 0:
        return cracked
    grid = cracked[:rows * TILE, :cols * TILE].reshape(rows, TILE, cols, TILE).any(axis=(1, 3))
    examined = tiled[:rows * TILE, :cols * TILE].reshape(rows, TILE, cols, TILE).any(axis=(1, 3))
    pad = CRACK_CLOSE_TILES + 1
    closed = ndi.binary_closing(np.pad(grid, pad), structure=np.ones((3, 3), bool),
                                iterations=CRACK_CLOSE_TILES)[pad:-pad, pad:-pad]
    filled = ndi.binary_fill_holes(closed | grid) & examined
    out = np.zeros_like(cracked)
    out[:rows * TILE, :cols * TILE] = np.kron(filled, np.ones((TILE, TILE), bool)).astype(bool)
    return out


def affected_share(masks: SurfaceMasks, class_name: str) -> float | None:
    """Approximate affected share of the panel surface in percent (0-100), 0 for Clean, None when not estimated."""
    method = AREA_METHODS[class_name]
    if method == METHOD_NONE:
        return 0.0
    if method == METHOD_NOT_ESTIMATED:
        return None
    if method == METHOD_CRACKS:  # tile-level: thin lines belong to the tiles they cross
        surface = int(masks.tiled.sum())
        return float(masks.cracks.sum()) / surface * 100.0 if surface else None
    surface = int((masks.panel & ~masks.thin).sum())  # busbars and frame edges are not counted as surface
    if surface == 0:
        return None
    if method == METHOD_DUST:
        covered = masks.panel & ~masks.cell & ~masks.thin
    else:
        covered = masks.deposits
    return float(covered.sum()) / surface * 100.0
