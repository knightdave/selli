#!/usr/bin/env python3
"""Generate Selli's launcher icon from the approved painting.

Usage (from the repository root):

    nix develop .#icon -c python3 scripts/make-launcher-icon.py [--preview DIR]

The source is branding/selli-mammoth-ochre.png, a mammoth painted in ochre on
limestone. The script keeps its pixels and only reframes and resamples them:

- The mammoth (the ochre paint, tusk, trunk and tail included) is centred on its
  bounding box and scaled so that all of it lies within CONTENT_RADIUS_DP of the
  centre: inside the 66dp safe zone of adaptive icons, so no launcher mask
  (circle, squircle, rounded square, teardrop) cuts the tusk, trunk or tail.
- The painting is a rounded tile with paler corners. The stone outside that tile
  and outside the image, which the 108dp adaptive layer needs, is quilted from
  blocks of the painting's own clean limestone (image quilting: each block is
  picked among those that best match the stone already there, and blended into
  it), matched to the colour of the nearby stone and feathered into the
  original. Blocks are compared in exact integer arithmetic and picked with a
  fixed seed, so the same tools (the `icon` shell of flake.nix) write the same
  files on every machine.
- The themed (monochrome) icon is a vector silhouette traced from the paint with
  potrace: thin slits in the paint are closed, the tusk is solid and cut free of
  the trunk and the face, and the eye and the ear outline are kept open.
- The debug build gets the same icon in greyscale, so it is easy to tell apart
  from the release build installed next to it.
- The notification small icon and the welcome-screen logo are the same
  silhouette, simplified for their size (for 24dp: eye and ear filled, a wider
  gap around the tusk). The script rasterises both at several pixel sizes. It
  fails unless the notification icon has exactly its body, tusk and trunk, the
  tusk gap stays open at 24px and the icon stays in its live area, and it fails
  if the logo leaves its viewport or shows stray specks.

It writes, keeping the resource names the manifest and the adaptive icon
definitions (mipmap-anydpi-v26/ic_launcher*.xml) use:

  mastodon/src/main/res/mipmap-*/ic_launcher_foreground.webp  adaptive layer, 108dp
  mastodon/src/main/res/mipmap-*/ic_launcher.webp             legacy icon, 48dp (API 23-25)
  mastodon/src/main/res/mipmap-*/ic_launcher_round.webp       legacy round icon, 48dp (API 25)
  mastodon/src/main/res/drawable/ic_launcher_monochrome.xml   themed icon (API 33+)
  mastodon/src/main/res/values/ic_launcher_background.xml     adaptive background colour
  mastodon/src/debug/res/...                                  the launcher bitmaps and colour, greyscale
  mastodon/src/main/res/drawable-anydpi-v24/ic_ntf_logo.xml   notification small icon, 24dp
  mastodon/src/main/res/drawable-*dpi/ic_ntf_logo.png         its bitmap fallbacks (API 23)
  mastodon/src/main/res/drawable/logo.xml                     welcome-screen toolbar logo

The launcher bitmaps are lossless WebP (Android 4.2.1 and later, minSdk is 23):
the same pixels as PNG in about two thirds of the size.

With --preview DIR it also renders previews of the result into DIR.
"""
import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont
from scipy import ndimage as ndi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "branding", "selli-mammoth-ochre.png")
SOURCE_SHA256 = "b2fe42ecdf403a9529b28c8bab11af984754b2feb7fdd2facb8d1f0a8fdd3055"
MAIN_RES = os.path.join(ROOT, "mastodon", "src", "main", "res")
DEBUG_RES = os.path.join(ROOT, "mastodon", "src", "debug", "res")

DENSITIES = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
LAYER_DP = 108.0  # adaptive icon layer
VIEWPORT_DP = 72.0  # part of the layer a launcher shows
SAFE_RADIUS_DP = 33.0  # content inside this circle is never masked
CONTENT_RADIUS_DP = 31.0  # the mammoth stays inside this circle
LEGACY_DP = 48.0
LEGACY_SQUARE_DP = 38.0  # material keylines, as the Moshidon icons used
LEGACY_SQUARE_CORNER_DP = 3.0
LEGACY_CIRCLE_DP = 44.0

# Paint: ochre is much redder than the limestone (R - B about 105 against 45).
PAINT_THRESHOLD = 80
PAINT_MIN_AREA = 5000
EDGE_MARGIN_PX = 4  # soft, dry-brushed paint edge beyond the threshold
# The painting is a tile with rounded, paler corners (radius about 195 px); only
# the stone inside this rounded rectangle is used as it is.
TILE_INSET_PX = 6
TILE_RADIUS_PX = 215
TILE_FEATHER_PX = 16
PAD_PX = 360
# Quilting the extra stone.
QUILT_BLOCK_PX = 40
QUILT_OVERLAP_PX = 12
QUILT_DONOR_STRIDE_PX = 10
QUILT_PAINT_CLEARANCE_PX = 14  # donor blocks keep this far from the paint
QUILT_TOLERANCE = 0.15  # pick among blocks within 15% of the best match
QUILT_SEED = 1
STONE_LOWPASS_PX = 24
STONE_MATCH_REACH_PX = 120  # colour matching fades out this far from the original

# Themed icon silhouette.
MONO_PAINT_THRESHOLD = 72
MONO_SMOOTH_PX = 2.0
MONO_TUSK_GREEN = 100  # the tusk is a lighter, yellower ochre than the body
MONO_TUSK_REGION = (60, 430, 365, 640)  # x0, y0, x1, y1
MONO_TUSK_GAP_PX = 15  # about 1dp between the tusk and the trunk or face
MONO_SLIT_CLOSE_PX = 4  # closes slits narrower than about 8 px (fur and leg lines)
MONO_SLIVER_OPEN_PX = 5  # removes slivers left between the tusk gap and the face
MONO_MIN_PART_PX = 1500
MONO_MIN_HOLE_PX = 300  # keeps the eye and the ear outline
MONO_EAR_REGION = (405, 285, 540, 485)
MONO_EAR_WIDEN_PX = 3  # the ear outline is 3-5 px wide; widen it to stay visible
POTRACE_ARGS = ["--turdsize", "40", "--alphamax", "1.0", "--opttolerance", "0.3"]

# Notification small icon: the silhouette simplified for 24dp.
NTF_DP = 24.0
NTF_CONTENT_DP = 22.0  # live area of a Material notification icon: 22 x 22dp, centred
NTF_GAP_DP = 1.0  # between the tusk and the trunk or face; at least one 24 px pixel wide
NTF_SLIT_CLOSE_PX = 12  # closes slits narrower than about 0.6dp
NTF_SMOOTH_PX = 8.0  # about 0.2dp: drops the fur and the dry-brushed edge
NTF_OPEN_PX = 10  # removes slivers narrower than about 0.5dp (left by the gap)
NTF_MIN_PART_PX = 3000  # about 2dp^2
NTF_POTRACE_ARGS = ["--turdsize", "200", "--alphamax", "1.2", "--opttolerance", "1.0"]
NTF_PNG_DENSITIES = ("mdpi", "hdpi", "xhdpi", "xxhdpi")  # fallbacks for API 23
# Welcome-screen toolbar logo: the full silhouette at the height of Moshidon's wordmark.
LOGO_HEIGHT_DP = 18.02
LOGO_GAP_DP = 0.65  # the themed icon's tusk gap, as large on screen
LOGO_EAR_WIDEN_PX = 5  # the ear outline about 0.45dp wide
LOGO_SLIT_CLOSE_PX = 6
LOGO_SMOOTH_PX = 4.0
LOGO_OPEN_PX = 6
LOGO_MIN_PART_PX = 3000
LOGO_MIN_HOLE_PX = 1000  # keeps the ear outline; the eye, about a pixel at this size, is filled
LOGO_FILL = "#282c37"  # as the wordmark; CustomWelcomeFragment tints it with textColorPrimary

GENERATED_NOTE = "Generated by scripts/make-launcher-icon.py from branding/selli-mammoth-ochre.png. Do not edit."


def die(msg):
    print(f"make-launcher-icon: {msg}", file=sys.stderr)
    sys.exit(1)


def load_source():
    with open(SOURCE, "rb") as f:
        data = f.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != SOURCE_SHA256:
        die(f"{SOURCE} has SHA-256 {digest}, expected the approved {SOURCE_SHA256}")
    im = Image.open(SOURCE)
    im.load()
    return np.asarray(im.convert("RGB")).astype(np.float64)


def largest_parts(mask, min_area):
    lab, n = ndi.label(mask)
    if n == 0:
        return mask
    sizes = ndi.sum(mask, lab, range(1, n + 1))
    return np.isin(lab, 1 + np.nonzero(sizes >= min_area)[0])


def paint_mask(src):
    m = (src[..., 0] - src[..., 2]) > PAINT_THRESHOLD
    m = ndi.binary_opening(m)
    return largest_parts(m, PAINT_MIN_AREA)


def geometry(paint):
    ys, xs = np.nonzero(paint)
    cx = (xs.min() + xs.max() + 1) / 2.0
    cy = (ys.min() + ys.max() + 1) / 2.0
    reach = np.sqrt((xs + 0.5 - cx) ** 2 + (ys + 0.5 - cy) ** 2).max() + np.sqrt(0.5) + EDGE_MARGIN_PX
    scale = CONTENT_RADIUS_DP / reach  # dp per source pixel
    return (cx, cy), reach, scale, (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)


def tile_sdf(xx, yy, size):
    """Signed distance to the clean rounded tile (negative inside), in source pixels."""
    half = size / 2.0
    h = half - TILE_INSET_PX - TILE_RADIUS_PX
    dx = np.abs(xx + 0.5 - half) - h
    dy = np.abs(yy + 0.5 - half) - h
    return np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - TILE_RADIUS_PX


def window_sums(a, w):
    """Sum of a over every w x w window, indexed by the window's top-left corner."""
    c = np.pad(a, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    return c[w:, w:] - c[:-w, w:] - c[w:, :-w] + c[:-w, :-w]


def half_size(block):
    """2x2 sums: exact integers, a quarter of the values to compare."""
    h, w = block.shape[-3] // 2, block.shape[-2] // 2
    return block.reshape(*block.shape[:-3], h, 2, w, 2, 3).sum(axis=(-4, -2))


def blend_textures(a, b, w, mean_a, mean_b):
    """(1 - w) a + w b that keeps the grain: the detail of two unrelated stone textures
    is rescaled so that it does not fade where they mix."""
    k = np.sqrt(w * w + (1 - w) * (1 - w))
    return (1 - w) * mean_a + w * mean_b + ((1 - w) * (a - mean_a) + w * (b - mean_b)) / k


def quilt(placed, known, donor_ok, rng):
    """Fills everything outside `known` with blocks of donor stone (image quilting)."""
    full = placed.shape[0]
    b, o = QUILT_BLOCK_PX, QUILT_OVERLAP_PX
    w = b + 2 * o

    ok = window_sums(donor_ok.astype(np.int64), w) == w * w
    ys, xs = np.nonzero(ok[::QUILT_DONOR_STRIDE_PX, ::QUILT_DONOR_STRIDE_PX])
    ys, xs = ys * QUILT_DONOR_STRIDE_PX, xs * QUILT_DONOR_STRIDE_PX
    donors = np.stack([placed[y:y + w, x:x + w] for y, x in zip(ys, xs)])
    # Integer-valued float64: sums of products stay exact, whatever the BLAS.
    small = half_size(donors.astype(np.float64)).reshape(len(donors), -1)
    small_sq = small * small

    ramp = np.minimum(np.clip((np.arange(w) + 0.5) / o, 0, 1), np.clip((w - np.arange(w) - 0.5) / o, 0, 1))
    ramp = ramp * ramp * (3 - 2 * ramp)
    weight = np.outer(ramp, ramp)[..., None]

    out = placed.astype(np.float64)
    filled = known.copy()
    distance = ndi.distance_transform_edt(~known)
    blocks = []
    for y0 in range(o, full - b - o + 1, b):
        for x0 in range(o, full - b - o + 1, b):
            if not known[y0:y0 + b, x0:x0 + b].all():
                blocks.append((distance[y0 + b // 2, x0 + b // 2], y0, x0))
    blocks.sort()
    for _, y0, x0 in blocks:
        win = (slice(y0 - o, y0 + b + o), slice(x0 - o, x0 + b + o))
        have = filled[win]
        have_small = (half_size(np.repeat(have[..., None], 3, 2).astype(np.float64)) == 4).astype(np.float64).reshape(-1)
        if have_small.any():
            target = half_size(out[win]).reshape(-1) * have_small
            ssd = small_sq @ have_small - 2 * (small @ target) + float(target @ target)
            pool = np.nonzero(ssd <= ssd.min() * (1 + QUILT_TOLERANCE))[0]
        else:
            pool = np.arange(len(donors))
        patch = donors[pool[rng.integers(len(pool))]].astype(np.float64)
        cur = out[win]
        if have.any():
            mixed = blend_textures(cur, patch, weight, cur[have].mean(axis=0), patch.mean(axis=(0, 1)))
            mixed = np.where(have[..., None], mixed, patch)
        else:
            mixed = patch
        out[win] = np.rint(np.where(known[win][..., None], cur, mixed))
        filled[win] = True
    return out


def masked_lowpass(img, weight, sigma):
    den = ndi.gaussian_filter(weight, sigma)
    num = np.stack([ndi.gaussian_filter(img[..., c] * weight, sigma) for c in range(3)], axis=-1)
    return num / np.maximum(den, 1e-9)[..., None], den


def stone_canvas(src, paint):
    """The painting on a larger slab: original pixels inside the clean tile, quilted limestone outside."""
    size = src.shape[0]
    full = size + 2 * PAD_PX
    coords = np.arange(full) - PAD_PX
    yy, xx = np.meshgrid(coords, coords, indexing="ij")
    inner = (slice(PAD_PX, PAD_PX + size), slice(PAD_PX, PAD_PX + size))

    d = tile_sdf(xx, yy, size)
    known = d < -TILE_FEATHER_PX
    near_paint = np.zeros((full, full), bool)
    near_paint[inner] = ndi.binary_dilation(paint, iterations=QUILT_PAINT_CLEARANCE_PX)
    placed = np.zeros((full, full, 3), np.uint8)
    placed[inner] = src.astype(np.uint8)
    stone = quilt(placed, known, known & ~near_paint, np.random.default_rng(QUILT_SEED))

    # Carry the local colour of the real stone across the seam, fading out further away.
    clean = (d < 0) & ~near_paint
    real, den = masked_lowpass(placed.astype(np.float64), clean.astype(np.float64), STONE_LOWPASS_PX)
    reach = den > 0.2
    _, (iy, ix) = ndi.distance_transform_edt(~reach, return_indices=True)
    real = np.stack([ndi.gaussian_filter(real[..., c][iy, ix], STONE_LOWPASS_PX) for c in range(3)], axis=-1)
    quilted, _ = masked_lowpass(stone, (~near_paint).astype(np.float64), STONE_LOWPASS_PX)
    fade = np.clip(1 - ndi.distance_transform_edt(~known) / STONE_MATCH_REACH_PX, 0, 1)[..., None]
    stone += fade * (real - quilted)

    t = np.clip(-d / TILE_FEATHER_PX, 0, 1)
    alpha = (t * t * (3 - 2 * t))[..., None]
    detail = 6
    mean_src = np.zeros((full, full, 3))
    mean_src[inner] = np.stack([ndi.gaussian_filter(src[..., c], detail) for c in range(3)], axis=-1)
    mean_stone = np.stack([ndi.gaussian_filter(stone[..., c], detail) for c in range(3)], axis=-1)
    out = blend_textures(stone, placed.astype(np.float64), alpha, mean_stone, mean_src)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def background_colour(src, paint):
    size = src.shape[0]
    sy, sx = np.mgrid[0:size, 0:size]
    clean = (tile_sdf(sx, sy, size) < 0) & ~ndi.binary_dilation(paint, iterations=12)
    return tuple(int(v) for v in np.rint(np.median(src[clean], axis=0)))


def greyscale(rgb):
    a = np.asarray(rgb).astype(np.float64)
    y = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    return np.repeat(np.clip(np.rint(y), 0, 255).astype(np.uint8)[..., None], 3, axis=2)


class Framing:
    def __init__(self, canvas, centre, scale):
        self.image = Image.fromarray(canvas)
        self.cx = centre[0] + PAD_PX
        self.cy = centre[1] + PAD_PX
        self.scale = scale

    def render(self, span_dp, px):
        """The square of span_dp around the centre, as a px x px RGB image."""
        h = span_dp / 2.0 / self.scale
        box = (self.cx - h, self.cy - h, self.cx + h, self.cy + h)
        if box[0] < 0 or box[1] < 0 or box[2] > self.image.width or box[3] > self.image.height:
            die("the stone canvas is too small for the layer; raise PAD_PX")
        return self.image.resize((px, px), Image.LANCZOS, box=box)


def shape_alpha(kind, size, ss, corner=0.0):
    """Antialiased alpha of a centred shape on a size x size canvas, drawn ss times larger."""
    big = Image.new("L", (size * ss, size * ss), 0)
    draw = ImageDraw.Draw(big)
    if kind == "circle":
        draw.ellipse((0, 0, size * ss - 1, size * ss - 1), fill=255)
    else:
        draw.rounded_rectangle((0, 0, size * ss - 1, size * ss - 1), radius=corner * ss, fill=255)
    return big.resize((size, size), Image.LANCZOS)


def legacy_icon(framing, density, kind):
    """A 48dp legacy launcher icon: the 72dp viewport in a square or circle, with a soft shadow."""
    n = round(LEGACY_DP * density)
    ss = 4
    big = n * ss
    shape_dp = LEGACY_SQUARE_DP if kind == "square" else LEGACY_CIRCLE_DP
    side = round(shape_dp * density * ss)
    off = (big - side) // 2
    content = framing.render(VIEWPORT_DP, side)
    mask = shape_alpha("circle" if kind == "circle" else "rounded", side, 1,
                       LEGACY_SQUARE_CORNER_DP * density * ss)
    layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    layer.paste(content, (off, off), mask)
    alpha = np.zeros((big, big))
    alpha[off:off + side, off:off + side] = np.asarray(mask) / 255.0
    shift = round(0.5 * density * ss)
    shadow = ndi.gaussian_filter(np.roll(alpha, shift, axis=0), 0.8 * density * ss) * 0.35
    out = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    out.putalpha(Image.fromarray(np.uint8(np.rint(shadow * 255))))
    out = Image.alpha_composite(out, layer)
    return out.convert("RGBa").resize((n, n), Image.LANCZOS).convert("RGBA")


def write_bitmap(im, res_dir, name):
    """Writes res_dir/name.webp (lossless) and removes an older name.png, which would clash with it."""
    os.makedirs(res_dir, exist_ok=True)
    im.save(os.path.join(res_dir, name + ".webp"), "WEBP", lossless=True, quality=100, method=6)
    old = os.path.join(res_dir, name + ".png")
    if os.path.exists(old):
        os.remove(old)


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def colour_resource(rgb):
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            f"<!-- {GENERATED_NOTE} -->\n"
            "<resources>\n"
            f'    <color name="ic_launcher_background">#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}</color>\n'
            "</resources>\n")


# Themed icon ----------------------------------------------------------------

def disk(r):
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


def in_box(shape, box):
    m = np.zeros(shape, bool)
    x0, y0, x1, y1 = box
    m[y0:y1, x0:x1] = True
    return m


def mono_mask(src, gap_px=MONO_TUSK_GAP_PX, ear_widen_px=MONO_EAR_WIDEN_PX, keep_openings=True,
              slit_close_px=MONO_SLIT_CLOSE_PX, min_part_px=MONO_MIN_PART_PX, smooth_px=1.5, parts=False):
    """The paint silhouette: the tusk solid and cut free of the trunk and the face by
    gap_px, the eye and the ear outline kept open (or filled), in source pixels.
    The defaults draw the themed icon. With parts=True, returns (body, tusk) unsmoothed."""
    redness = ndi.gaussian_filter(src[..., 0] - src[..., 2], MONO_SMOOTH_PX)
    green = ndi.gaussian_filter(src[..., 1], MONO_SMOOTH_PX)
    paint = largest_parts(redness > MONO_PAINT_THRESHOLD, PAINT_MIN_AREA // 2)

    # Openings worth keeping (eye, ear outline), taken before the slits are closed.
    holes = ndi.binary_fill_holes(paint) & ~paint
    lab, n = ndi.label(holes)
    sizes = ndi.sum(holes, lab, range(1, n + 1))
    keep = np.isin(lab, 1 + np.nonzero(sizes >= MONO_MIN_HOLE_PX)[0])
    ear = in_box(keep.shape, MONO_EAR_REGION)
    keep = (keep & ~ear) | (ndi.binary_dilation(keep & ear, structure=disk(ear_widen_px)) & ear)
    if not keep_openings:
        keep[:] = False

    tusk = paint & (green > MONO_TUSK_GREEN) & in_box(paint.shape, MONO_TUSK_REGION)
    tusk = ndi.binary_opening(tusk, structure=disk(2))
    tusk = largest_parts(tusk, 1500)
    tusk = ndi.binary_fill_holes(ndi.binary_closing(tusk, structure=disk(4)))

    solid = ndi.binary_closing(paint, structure=disk(slit_close_px), border_value=0) | paint
    solid = ndi.binary_fill_holes(solid)
    gap = ndi.binary_dilation(tusk, structure=disk(gap_px))
    body = solid & ~gap & ~keep
    opened = ndi.binary_opening(body, structure=disk(MONO_SLIVER_OPEN_PX))
    near_gap = ndi.binary_dilation(gap, structure=disk(MONO_SLIVER_OPEN_PX * 3))
    body = largest_parts(body & (opened | ~near_gap), min_part_px)
    if parts:
        return body, tusk
    mono = body | tusk  # the tusk stays solid; its pale highlight would read as a split
    return ndi.gaussian_filter(mono.astype(np.float64), smooth_px) > 0.5


def trace(mask, potrace_args=POTRACE_ARGS):
    """potrace the mask; returns subpaths of absolute points in source pixels."""
    h, w = mask.shape
    with tempfile.TemporaryDirectory() as tmp:
        pbm = os.path.join(tmp, "mask.pbm")
        with open(pbm, "wb") as f:
            f.write(f"P4\n{w} {h}\n".encode())
            f.write(np.packbits(mask, axis=1).tobytes())
        svg = subprocess.run(["potrace", "--svg", "--flat", *potrace_args, "-o", "-", pbm],
                             check=True, capture_output=True, text=True).stdout
    m = re.search(r'transform="translate\(([-\d.]+),([-\d.]+)\) scale\(([-\d.]+),([-\d.]+)\)"', svg)
    tx, ty, sx, sy = (float(v) for v in m.groups())
    d = " ".join(re.findall(r'<path d="([^"]*)"', svg, re.S))
    tokens = re.findall(r"[MmCcLlZz]|-?\d+(?:\.\d+)?", d)
    subpaths, cur, start, cmd, i = [], None, None, None, 0
    pos = np.zeros(2)

    def num():
        nonlocal i
        v = float(tokens[i])
        i += 1
        return v

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in "Zz":
                cur.append(("Z",))
                pos = start.copy()
                continue
        rel = cmd.islower()
        base = pos if rel else np.zeros(2)
        if cmd in "Mm":
            pos = base + (num(), num())
            start = pos.copy()
            cur = [("M", pos.copy())]
            subpaths.append(cur)
            cmd = "l" if rel else "L"
        elif cmd in "Ll":
            pos = base + (num(), num())
            cur.append(("L", pos.copy()))
        elif cmd in "Cc":
            p1 = base + (num(), num())
            p2 = base + (num(), num())
            pos = base + (num(), num())
            cur.append(("C", p1, p2, pos.copy()))
    to_src = lambda p: np.array([tx + sx * p[0], ty + sy * p[1]])
    return [[(seg[0], *[to_src(p) for p in seg[1:]]) for seg in sp] for sp in subpaths]


def monochrome_xml(subpaths, centre, scale):
    def fmt(p):
        x = LAYER_DP / 2 + (p[0] - centre[0]) * scale
        y = LAYER_DP / 2 + (p[1] - centre[1]) * scale
        return f"{x:.2f},{y:.2f}".replace("-0.00", "0.00")

    parts = []
    for sp in subpaths:
        for seg in sp:
            if seg[0] == "Z":
                parts.append("Z")
            else:
                parts.append(seg[0] + " ".join(fmt(p) for p in seg[1:]))
    data = "".join(parts)
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            f"<!-- {GENERATED_NOTE} -->\n"
            '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    android:width="108dp"\n'
            '    android:height="108dp"\n'
            '    android:viewportWidth="108"\n'
            '    android:viewportHeight="108">\n'
            "    <path\n"
            '        android:fillColor="#FF000000"\n'
            f'        android:pathData="{data}"/>\n'
            "</vector>\n")


# Notification icon and welcome logo ------------------------------------------

def simplified_mask(src, gap_px, keep_openings, ear_widen_px, slit_close_px, smooth_px, open_px, min_part_px,
                    min_hole_px=0):
    """The silhouette for small sizes: slits closed, edges smoothed, slivers opened away, and
    the gap around the tusk cut again after smoothing so that it stays open. The eye and
    the ear outline are kept (holes of min_hole_px or more) or filled."""
    body, tusk = mono_mask(src, gap_px=gap_px, ear_widen_px=ear_widen_px, keep_openings=keep_openings,
                           slit_close_px=slit_close_px, parts=True)

    def smooth(m):
        return ndi.gaussian_filter(m.astype(np.float64), smooth_px) > 0.5

    def fill(m):
        holes = ndi.binary_fill_holes(m) & ~m
        return m | (holes & ~largest_parts(holes, min_hole_px) if keep_openings else holes)

    tusk = largest_parts(ndi.binary_fill_holes(smooth(tusk)), min_part_px)
    body = fill(smooth(body)) & ~ndi.binary_dilation(tusk, structure=disk(gap_px))
    body = fill(ndi.binary_opening(body, structure=disk(open_px)))
    return largest_parts(body, min_part_px) | tusk


def notification_mask(src, gap_px):
    """The silhouette for 24dp: eye and ear filled, a wider tusk gap, smoother edges."""
    return simplified_mask(src, gap_px, False, MONO_EAR_WIDEN_PX, NTF_SLIT_CLOSE_PX, NTF_SMOOTH_PX, NTF_OPEN_PX,
                           NTF_MIN_PART_PX)


def logo_mask(src, gap_px):
    """The silhouette for the 18dp logo: eye and ear open, lightly smoothed."""
    return simplified_mask(src, gap_px, True, LOGO_EAR_WIDEN_PX, LOGO_SLIT_CLOSE_PX, LOGO_SMOOTH_PX, LOGO_OPEN_PX,
                           LOGO_MIN_PART_PX, LOGO_MIN_HOLE_PX)


def flatten(subpaths, steps=16):
    """The traced subpaths as closed polylines (arrays of points, source pixels)."""
    out = []
    for sp in subpaths:
        pts = []
        for seg in sp:
            if seg[0] in "ML":
                pts.append(seg[1])
            elif seg[0] == "C":
                p0 = pts[-1]
                for t in np.linspace(0, 1, steps + 1)[1:]:
                    pts.append((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * seg[1] + 3 * (1 - t) * t ** 2 * seg[2]
                               + t ** 3 * seg[3])
        out.append(np.array(pts))
    return out


def bounds(polylines):
    pts = np.concatenate(polylines)
    return pts.min(axis=0), pts.max(axis=0)


def path_data(subpaths, origin, scale, offset):
    """Absolute M/L/C/Z path data; source point p goes to offset + (p - origin) * scale."""
    def fmt(p):
        x, y = offset + (p - origin) * scale
        return f"{x:.2f},{y:.2f}".replace("-0.00", "0.00")

    parts = []
    for sp in subpaths:
        for seg in sp:
            parts.append("Z" if seg[0] == "Z" else seg[0] + " ".join(fmt(p) for p in seg[1:]))
    return "".join(parts)


def vector_xml(width, height, data, fill, tint=None, comment=None):
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             f"<!-- {GENERATED_NOTE} -->"]
    if comment:
        lines.append(f"<!-- {comment} -->")
    lines += ['<vector xmlns:android="http://schemas.android.com/apk/res/android"',
              f'    android:width="{width:g}dp"',
              f'    android:height="{height:g}dp"',
              f'    android:viewportWidth="{width:g}"',
              f'    android:viewportHeight="{height:g}"' + ("" if tint else ">")]
    if tint:
        lines.append(f'    android:tint="{tint}">')
    lines += ["    <path",
              f'        android:fillColor="{fill}"',
              f'        android:pathData="{data}"/>',
              "</vector>", ""]
    return "\n".join(lines)


def notification_xml(subpaths):
    """The 24dp notification icon: the silhouette centred, as wide as the live area allows."""
    lo, hi = bounds(flatten(subpaths))
    scale = NTF_CONTENT_DP / (hi - lo).max()
    offset = NTF_DP / 2 - (hi - lo) * scale / 2
    data = path_data(subpaths, lo, scale, offset)
    return vector_xml(NTF_DP, NTF_DP, data, "#FFFFFFFF", tint="#FFFFFF",
                      comment="Notification small icon; drawable-*/ic_ntf_logo.png are its fallbacks for API 23.")


def logo_xml(subpaths):
    """The welcome-screen toolbar logo: LOGO_HEIGHT_DP high, as wide as the silhouette."""
    lo, hi = bounds(flatten(subpaths))
    scale = LOGO_HEIGHT_DP / (hi[1] - lo[1])
    width = round(float(hi[0] - lo[0]) * scale, 2)
    data = path_data(subpaths, lo, scale, np.zeros(2))
    return vector_xml(width, LOGO_HEIGHT_DP, data, LOGO_FILL,
                      comment="Welcome-screen toolbar logo; CustomWelcomeFragment tints it with textColorPrimary.")


def read_vector(path):
    """(viewport width, height, flattened subpaths) of a written single-path vector drawable."""
    with open(path, encoding="utf-8") as f:
        xml = f.read()
    vw = float(re.search(r'android:viewportWidth="([\d.]+)"', xml).group(1))
    vh = float(re.search(r'android:viewportHeight="([\d.]+)"', xml).group(1))
    data = re.search(r'android:pathData="([^"]*)"', xml).group(1)
    return vw, vh, parse_path_data(data)


def coverage(polylines, unit, w, h, ss=16, rule="nonzero"):
    """Antialiased fill (area coverage, 0-1) on a w x h image, a viewport unit being `unit` px:
    each pixel is sampled at the centres of ss x ss subpixels, with Android's default nonzero
    winding rule (or even-odd)."""
    W, H = w * ss, h * ss
    edges = []
    for sp in polylines:
        p = np.asarray(sp, dtype=np.float64) * unit * ss
        edges.append(np.concatenate([p, np.roll(p, -1, axis=0)], axis=1))
    x0, y0, x1, y1 = np.concatenate(edges).T
    lo, hi = np.minimum(y0, y1), np.maximum(y0, y1)
    r0 = np.clip(np.ceil(lo - 0.5), 0, H).astype(np.int64)  # rows whose centre is in [lo, hi)
    r1 = np.clip(np.ceil(hi - 0.5), 0, H).astype(np.int64)
    n = r1 - r0
    e = np.repeat(np.arange(len(x0)), n)
    rows = np.repeat(r0, n) + np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    yc = rows + 0.5
    xc = x0[e] + (yc - y0[e]) * (x1[e] - x0[e]) / (y1[e] - y0[e])
    first = np.clip(np.ceil(xc - 0.5), 0, W).astype(np.int64)  # first subpixel centre right of the crossing
    turns = np.zeros((H, W + 1), np.int64)
    np.add.at(turns, (rows, first), np.where(y1[e] > y0[e], 1, -1) if rule == "nonzero" else 1)
    winding = np.cumsum(turns, axis=1)[:, :W]
    inside = winding != 0 if rule == "nonzero" else (winding % 2) == 1
    return inside.reshape(h, ss, w, ss).mean(axis=(1, 3))


def white_png(alpha):
    a = np.uint8(np.rint(alpha * 255))
    rgba = np.zeros(a.shape + (4,), np.uint8)
    rgba[..., :3] = np.where(a[..., None] > 0, 255, 0)
    rgba[..., 3] = a
    return Image.fromarray(rgba, "RGBA")


def write_png(im, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path, "PNG", optimize=True)


# Checks -----------------------------------------------------------------------

CHECK_PX = (24, 36, 48, 72, 96)


def signed_area(p):
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def bridge_alpha(alpha, a, b):
    """The highest alpha t at which regions a and b are joined in alpha >= t (8-connected):
    0 when they are apart even at the faintest edge pixels, 1 when solidly joined."""
    def joined(t):
        lab, _ = ndi.label(alpha >= t, structure=np.ones((3, 3)))
        return bool((set(np.unique(lab[a])) & set(np.unique(lab[b]))) - {0})

    levels = np.unique(alpha[alpha > 0])[::-1]
    if not len(levels) or not joined(levels[-1]):
        return 0.0
    lo, hi = 0, len(levels) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if joined(levels[mid]) else (mid + 1, hi)
    return float(levels[lo])


def parts_report(alpha):
    """Solid parts (alpha >= 0.5, 8-connected) and faint islands without a solid pixel."""
    eight = np.ones((3, 3))
    lab, n = ndi.label(alpha >= 0.5, structure=eight)
    sizes = sorted((int(v) for v in ndi.sum(np.ones_like(alpha), lab, range(1, n + 1))), reverse=True)
    any_lab, m = ndi.label(alpha > 0, structure=eight)
    solid_max = ndi.maximum(alpha, any_lab, range(1, m + 1)) if m else []
    faint = int(sum(1 for v in solid_max if v < 0.5))
    holes = ndi.binary_fill_holes(alpha >= 0.5) & (alpha < 0.5)
    hole_lab, nh = ndi.label(holes)
    hole_sizes = sorted((int(v) for v in ndi.sum(holes, hole_lab, range(1, nh + 1))), reverse=True)
    return sizes, faint, hole_sizes


def outside_live_area(alpha, px, lo_dp, hi_dp, view_dp):
    """Ink in pixels that lie wholly outside [lo_dp, hi_dp] on both axes."""
    k = px / view_dp
    idx = np.arange(alpha.shape[0])
    out = (idx + 1 <= lo_dp * k) | (idx >= hi_dp * k)
    return float(alpha[out, :].max(initial=0)), float(alpha[:, out].max(initial=0))


def check_outputs(ntf_path, logo_path):
    """Rasterises the written vectors and the PNG fallbacks and checks them; returns report lines."""
    lines, problems = [], []
    margin = (NTF_DP - NTF_CONTENT_DP) / 2

    vw, vh, polys = read_vector(ntf_path)
    polys = [np.array(p) for p in polys]
    areas = [signed_area(p) for p in polys]
    lo, hi = bounds(polys)
    lines.append(f"notification: {len(polys)} subpaths, bounds x {lo[0]:.2f}-{hi[0]:.2f}, y {lo[1]:.2f}-{hi[1]:.2f}dp "
                 f"({hi[0] - lo[0]:.2f} x {hi[1] - lo[1]:.2f}dp) in {vw:g} x {vh:g}; "
                 f"live area {margin:g}-{NTF_DP - margin:g}dp")
    if (lo < margin - 0.01).any() or (hi > NTF_DP - margin + 0.01).any():
        problems.append("notification icon outside the live area")
    if any(a * areas[0] < 0 for a in areas):
        problems.append("notification icon has holes; expected a solid silhouette")
    # The parts: the body is the largest; the tusk and the trunk are the two in front of it,
    # the tusk above the trunk.
    if len(polys) != 3:
        problems.append(f"notification icon has {len(polys)} parts; expected the body, the tusk and the trunk")
    order = sorted(range(len(polys)), key=lambda i: -abs(areas[i]))
    body = order[0]
    front = sorted(order[1:3], key=lambda i: polys[i][:, 1].min())
    named = {"body": body, "tusk": front[0], "trunk": front[1]} if len(front) == 2 else {"body": body}
    for name, i in named.items():
        a, b = polys[i].min(axis=0), polys[i].max(axis=0)
        lines.append(f"  {name}: x {a[0]:.2f}-{b[0]:.2f}, y {a[1]:.2f}-{b[1]:.2f}dp, area {abs(areas[i]):.1f}dp^2")
    if len(named) == 3:
        def gap(i, j):  # nearest vertices of two flattened outlines
            d = polys[i][:, None, :] - polys[j][None, :, :]
            return float(np.sqrt((d ** 2).sum(-1)).min())
        g_trunk, g_body = gap(named["tusk"], named["trunk"]), gap(named["tusk"], named["body"])
        lines.append(f"  gap: tusk-trunk {g_trunk:.2f}dp, tusk-body {g_body:.2f}dp, "
                     f"trunk-body {gap(named['trunk'], named['body']):.2f}dp")
        if min(g_trunk, g_body) < 0.8:
            problems.append("tusk gap narrower than 0.8dp")
    for px in CHECK_PX:
        unit = px / NTF_DP
        alpha = coverage(polys, unit, px, px)
        sizes, faint, holes = parts_report(alpha)
        ox, oy = outside_live_area(alpha, px, margin, NTF_DP - margin, NTF_DP)
        ink = np.argwhere(alpha > 0)
        (y0, x0), (y1, x1) = ink.min(axis=0), ink.max(axis=0) + 1
        fill = alpha.sum() / px / px
        box_fill = alpha.sum() / ((x1 - x0) * (y1 - y0))
        msg = (f"  {px:3d} px: ink x {x0 / unit:.2f}-{x1 / unit:.2f}, y {y0 / unit:.2f}-{y1 / unit:.2f}dp; "
               f"outside live area {max(ox, oy):.2f}; fill {fill:.1%} of the icon, {box_fill:.1%} of the ink box; "
               f"solid parts {sizes}, faint islands {faint}, holes {holes}")
        if len(named) == 3:
            masks = {k: coverage([polys[i]], unit, px, px) > 0.9 for k, i in named.items()}
            bt = bridge_alpha(alpha, masks["tusk"], masks["trunk"])
            bb = bridge_alpha(alpha, masks["tusk"], masks["body"])
            msg += f"; tusk joined to trunk at alpha {bt:.2f}, to body at {bb:.2f}"
            if px == 24 and max(bt, bb) >= 0.5:
                problems.append("the tusk gap closes at 24 px")
        lines.append(msg)
        if max(ox, oy) > 0:
            problems.append(f"notification ink outside the live area at {px} px")
        if faint or min(sizes) < max(2, 0.01 * sum(sizes)) or holes:
            problems.append(f"notification specks or holes at {px} px")
    for name in NTF_PNG_DENSITIES:
        path = os.path.join(MAIN_RES, f"drawable-{name}", "ic_ntf_logo.png")
        im = Image.open(path)
        px = round(NTF_DP * DENSITIES[name])
        rgba = np.asarray(im.convert("RGBA"))
        want = coverage(polys, px / NTF_DP, px, px)
        diff = np.abs(rgba[..., 3] / 255.0 - want).max()
        ref = np.asarray(path_alpha(polys, px, 0, px / NTF_DP), dtype=np.float64) / 255.0
        ref_diff = np.abs(rgba[..., 3] / 255.0 - ref)
        white = bool((rgba[..., :3][rgba[..., 3] > 0] == 255).all())
        lines.append(f"  png {name}: {im.size[0]}x{im.size[1]} {im.mode}, white {white}, alpha vs vector max diff "
                     f"{diff:.4f}; vs the 4x preview rasteriser mean {ref_diff.mean():.4f}, max {ref_diff.max():.3f}")
        if im.size != (px, px) or im.mode != "RGBA" or not white or diff > 1 / 255:
            problems.append(f"{path} does not match the vector")

    vw, vh, polys = read_vector(logo_path)
    polys = [np.array(p) for p in polys]
    areas = [signed_area(p) for p in polys]
    lo, hi = bounds(polys)
    big = max(range(len(polys)), key=lambda i: abs(areas[i]))
    n_holes = sum(1 for a in areas if a * areas[big] < 0)
    lines.append(f"logo: {len(polys)} subpaths ({n_holes} holes, wound against the outlines), bounds x {lo[0]:.2f}-"
                 f"{hi[0]:.2f}, y {lo[1]:.2f}-{hi[1]:.2f}dp in {vw:g} x {vh:g}")
    if (lo < -0.01).any() or hi[0] > vw + 0.01 or hi[1] > vh + 0.01:
        problems.append("logo outside its viewport")
    unit = 96 / vh
    w = int(np.ceil(vw * unit))
    rule_diff = np.abs(coverage(polys, unit, w, 96) - coverage(polys, unit, w, 96, rule="evenodd")).max()
    lines.append(f"  nonzero (Android's default) and even-odd fills differ by {rule_diff:.4f} at 96 px")
    if rule_diff > 0:
        problems.append("logo holes wound the wrong way for the nonzero rule")
    for px in CHECK_PX + tuple(round(LOGO_HEIGHT_DP * d) for d in DENSITIES.values()):
        unit = px / vh
        w = int(np.ceil(vw * unit))
        alpha = coverage(polys, unit, w, px)
        sizes, faint, holes = parts_report(alpha)
        fill = alpha.sum() / (w * px)
        lines.append(f"  {w:3d}x{px:<3d} px: fill {fill:.1%}; solid parts {sizes}, faint islands {faint}, "
                     f"open holes {holes}")
        # Below 36 px (xhdpi) the thin tusk tip may break up; mdpi and hdpi are only reported.
        if faint or (px >= 36 and min(sizes) < max(2, 0.01 * sum(sizes))):
            problems.append(f"logo specks at {px} px")
    return lines, problems


# Previews -------------------------------------------------------------------

def parse_path_data(data):
    """Subpaths (lists of points) of an M/L/C/Z absolute path, curves flattened."""
    tokens = re.findall(r"[MLCZ]|-?\d+(?:\.\d+)?", data)
    subpaths, cur, i, cmd = [], None, 0, None
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd == "Z":
                continue
        if cmd == "M":
            cur = [(float(tokens[i]), float(tokens[i + 1]))]
            subpaths.append(cur)
            i += 2
            cmd = "L"
        elif cmd == "L":
            cur.append((float(tokens[i]), float(tokens[i + 1])))
            i += 2
        elif cmd == "C":
            p0 = np.array(cur[-1])
            p1, p2, p3 = (np.array([float(tokens[i + k]), float(tokens[i + k + 1])]) for k in (0, 2, 4))
            i += 6
            for t in np.linspace(0, 1, 13)[1:]:
                q = (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3
                cur.append((q[0], q[1]))
    return subpaths


def path_alpha(subpaths, px, origin, unit, ss=4):
    """Even-odd fill of the subpaths on a px x px image; point p maps to (p - origin) * unit."""
    big = px * ss
    acc = Image.new("1", (big, big), 0)
    for sp in subpaths:
        layer = Image.new("1", (big, big), 0)
        pts = [((x - origin) * unit * ss, (y - origin) * unit * ss) for x, y in sp]
        ImageDraw.Draw(layer).polygon(pts, fill=1)
        acc = ImageChops.logical_xor(acc, layer)
    return acc.convert("L").resize((px, px), Image.LANCZOS)


def aosp_mask(name, px, ss=4):
    """Launcher masks from AOSP's icon shape overlays, on a px x px viewport."""
    big = px * ss
    if name == "square":
        return Image.new("L", (px, px), 255)
    if name == "circle":
        return shape_alpha("circle", px, ss)
    if name == "rounded square":
        return shape_alpha("rounded", px, ss, corner=px * 0.08)
    if name == "squircle":
        p = [(50, 0), (10, 0), (0, 10), (0, 50), (0, 90), (10, 100), (50, 100),
             (90, 100), (100, 90), (100, 50), (100, 10), (90, 0), (50, 0)]
        pts = []
        for k in range(0, 12, 3):
            p0, p1, p2, p3 = (np.array(p[k + j], float) for j in range(4))
            for t in np.linspace(0, 1, 40):
                q = (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3
                pts.append(tuple(q * big / 100))
        im = Image.new("L", (big, big), 0)
        ImageDraw.Draw(im).polygon(pts, fill=255)
        return im.resize((px, px), Image.LANCZOS)
    if name == "teardrop":
        y, x = (np.mgrid[0:big, 0:big] + 0.5) * 100 / big
        inside = (x - 50) ** 2 + (y - 50) ** 2 <= 2500
        corner = (x >= 50) & (y >= 50) & ((np.maximum(x - 85, 0) ** 2 + np.maximum(y - 85, 0) ** 2) <= 225)
        im = Image.fromarray(np.uint8((inside | corner) * 255))
        return im.resize((px, px), Image.LANCZOS)
    raise ValueError(name)


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def adaptive_preview(layer, bg, px, mask_name):
    """Adaptive icon as a launcher draws it: background and the 108dp layer, viewport px wide, masked."""
    full = round(px * LAYER_DP / VIEWPORT_DP)
    fg = layer.resize((full, full), Image.LANCZOS) if layer.width != full else layer
    off = (full - px) // 2
    view = Image.new("RGB", (px, px), bg)
    view.paste(fg.crop((off, off, off + px, off + px)).convert("RGB"))
    out = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    out.paste(view, (0, 0), aosp_mask(mask_name, px))
    return out


def themed_preview(subpaths, px, mask_name, bg, fg):
    tile = Image.new("RGBA", (px, px), bg)
    ink = path_alpha(subpaths, px, (LAYER_DP - VIEWPORT_DP) / 2, px / VIEWPORT_DP)
    tile.paste(Image.new("RGBA", (px, px), fg), (0, 0), ink)
    out = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    out.paste(tile, (0, 0), aosp_mask(mask_name, px))
    return out


def label(draw, xy, text, size=14, fill=(40, 40, 40)):
    draw.text(xy, text, font=font(size), fill=fill)


def make_previews(outdir, big_framing, debug_framing, bg, debug_bg, subpaths):
    os.makedirs(outdir, exist_ok=True)
    big_layer = big_framing.render(LAYER_DP, 768)  # 512 px viewport
    written = []

    def save(im, name):
        path = os.path.join(outdir, name)
        im.save(path, "PNG", optimize=True)
        written.append(path)

    full = adaptive_preview(big_layer, bg, 512, "square")
    save(full, "selli-launcher-full.png")
    save(adaptive_preview(big_layer, bg, 512, "circle"), "selli-launcher-round.png")

    # The whole 108dp layer with the guides: viewport (72dp), safe zone (66dp), mammoth (31dp radius).
    px = 648
    unit = px / LAYER_DP
    guide = big_framing.render(LAYER_DP, px).convert("RGBA")
    over = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    c = px / 2
    v = VIEWPORT_DP / 2 * unit
    d.rectangle((c - v, c - v, c + v, c + v), outline=(0, 90, 200, 255), width=2)
    for r_dp, col in ((VIEWPORT_DP / 2, (0, 90, 200, 255)), (SAFE_RADIUS_DP, (0, 160, 60, 255)),
                      (CONTENT_RADIUS_DP, (200, 30, 30, 255))):
        r = r_dp * unit
        d.ellipse((c - r, c - r, c + r, c + r), outline=col, width=2)
    guide = Image.alpha_composite(guide, over)
    sheet = Image.new("RGB", (px, px + 70), (250, 250, 250))
    sheet.paste(guide, (0, 0))
    dd = ImageDraw.Draw(sheet)
    label(dd, (10, px + 8), "108dp layer. Blue: 72dp viewport (square and circle). Green: 66dp safe zone.")
    label(dd, (10, px + 30), f"Red: mammoth content, radius {CONTENT_RADIUS_DP:g}dp (tusk, trunk and tail inside).")
    save(sheet, "selli-launcher-layer-guides.png")

    # Masks, shipped xxxhdpi layer.
    shipped = Image.open(os.path.join(MAIN_RES, "mipmap-xxxhdpi", "ic_launcher_foreground.webp"))
    names = ["square", "circle", "squircle", "rounded square", "teardrop"]
    cell = 288
    sheet = Image.new("RGB", (len(names) * (cell + 24) + 24, cell + 60), (250, 250, 250))
    dd = ImageDraw.Draw(sheet)
    for k, name in enumerate(names):
        icon = adaptive_preview(shipped, bg, cell, name)
        x = 24 + k * (cell + 24)
        sheet.paste(icon, (x, 20), icon)
        label(dd, (x, cell + 30), name)
    save(sheet, "selli-launcher-masks.png")

    # Small sizes on light and dark wallpapers: shipped layers at their own density.
    sizes = [("xxxhdpi", 192), ("xxhdpi", 144), ("xhdpi", 96), ("hdpi", 72), ("mdpi", 48)]
    extra = [36, 24]
    rows = [((236, 236, 240), "light"), ((32, 36, 44), "dark")]
    width = 24 + sum(s + 24 for _, s in sizes) + sum(s + 24 for s in extra) + 24
    row_h = 192 + 50
    sheet = Image.new("RGB", (width, 40 + len(rows) * 4 * row_h), (255, 255, 255))
    dd = ImageDraw.Draw(sheet)
    label(dd, (24, 10), "48dp launcher icon at each density (shipped mipmaps), then 36 and 24 px. "
          "Rows: circle, squircle, themed (monochrome), legacy round (API 25).")
    y = 40
    themed_light = ((211, 227, 253, 255), (4, 30, 73, 255))
    themed_dark = ((31, 46, 72, 255), (211, 227, 253, 255))
    for wall, wname in rows:
        for kind in ("circle", "squircle", "themed", "legacy"):
            dd.rectangle((0, y, width, y + row_h - 1), fill=wall)
            x = 24
            items = [(dn, s) for dn, s in sizes] + [("xxxhdpi", s) for s in extra]
            for dn, s in items:
                if kind == "themed":
                    bgc, fgc = themed_light if wname == "light" else themed_dark
                    icon = themed_preview(subpaths, s, "circle", bgc, fgc)
                elif kind == "legacy":
                    leg = Image.open(os.path.join(MAIN_RES, f"mipmap-{dn}", "ic_launcher_round.webp")).convert("RGBA")
                    icon = leg if leg.width == s else leg.resize((s, s), Image.LANCZOS)
                else:
                    layer = Image.open(os.path.join(MAIN_RES, f"mipmap-{dn}", "ic_launcher_foreground.webp"))
                    icon = adaptive_preview(layer, bg, s, kind)
                sheet.paste(icon, (x, y + (192 - s) // 2 + 10), icon)
                x += s + 24
            label(dd, (24, y + row_h - 26), f"{kind}, {wname} wallpaper",
                  fill=(200, 200, 200) if wname == "dark" else (60, 60, 60))
            y += row_h
    save(sheet, "selli-launcher-small.png")

    # Themed icon and the debug variant, large.
    cell = 288
    sheet = Image.new("RGB", (4 * (cell + 24) + 24, cell + 60), (250, 250, 250))
    dd = ImageDraw.Draw(sheet)
    items = [
        (themed_preview(subpaths, cell, "circle", *themed_light), "themed, light"),
        (themed_preview(subpaths, cell, "squircle", *themed_dark), "themed, dark"),
        (adaptive_preview(debug_framing.render(LAYER_DP, 432), debug_bg, cell, "circle"), "debug build"),
        (Image.open(os.path.join(MAIN_RES, "mipmap-xxxhdpi", "ic_launcher.webp")).convert("RGBA")
         .resize((cell, cell), Image.LANCZOS), "legacy square (API 23-24)"),
    ]
    for k, (icon, name) in enumerate(items):
        x = 24 + k * (cell + 24)
        sheet.paste(icon, (x, 20), icon)
        label(dd, (x, cell + 30), name)
    save(sheet, "selli-launcher-themed-debug-legacy.png")
    save(notification_and_logo_preview(), "selli-notification-and-logo.png")
    return written


def ink(alpha, bg, fg, scale=1):
    """fg drawn with alpha on bg, optionally magnified (nearest neighbour) to show the pixels."""
    h, w = alpha.shape
    tile = Image.new("RGB", (w, h), bg)
    tile.paste(Image.new("RGB", (w, h), fg), (0, 0), Image.fromarray(np.uint8(np.rint(alpha * 255))))
    return tile.resize((w * scale, h * scale), Image.NEAREST) if scale > 1 else tile


def notification_and_logo_preview():
    _, _, ntf = read_vector(os.path.join(MAIN_RES, "drawable-anydpi-v24", "ic_ntf_logo.xml"))
    lw, lh, logo = read_vector(os.path.join(MAIN_RES, "drawable", "logo.xml"))
    bars = [((32, 33, 36), (255, 255, 255), "dark status bar"), ((241, 243, 244), (60, 64, 67), "light status bar")]
    toolbars = [((255, 251, 254), (28, 27, 31), "light toolbar"), ((28, 27, 31), (230, 225, 229), "dark toolbar")]
    width, pad = 1180, 24
    sheet = Image.new("RGB", (width, 1060), (250, 250, 250))
    dd = ImageDraw.Draw(sheet)
    y = 10
    label(dd, (pad, y), "Notification small icon (ic_ntf_logo), 24dp at mdpi, hdpi, xhdpi, xxhdpi, xxxhdpi; "
          "the dashed square is the 22dp live area. Then the PNG fallbacks (API 23).")
    y += 30
    for bg, fg, name in bars:
        dd.rectangle((0, y, width, y + 130), fill=bg)
        x = pad
        for dn, d in DENSITIES.items():
            px = round(NTF_DP * d)
            sheet.paste(ink(coverage(ntf, px / NTF_DP, px, px), bg, fg), (x, y + 10))
            label(dd, (x, y + 112), dn, size=12, fill=fg)
            x += px + pad
        for dn in NTF_PNG_DENSITIES:
            png = Image.open(os.path.join(MAIN_RES, f"drawable-{dn}", "ic_ntf_logo.png")).convert("RGBA")
            sheet.paste(ink(np.asarray(png)[..., 3] / 255.0, bg, fg), (x, y + 10))
            label(dd, (x, y + 112), f"png {dn}", size=12, fill=fg)
            x += png.width + pad
        y += 140
    label(dd, (pad, y), "24 px (mdpi) and 48 px (xhdpi), magnified 8x and 4x to show the pixels.")
    y += 26
    bg, fg, _ = bars[0]
    x = pad
    for px, mag in ((24, 8), (48, 4)):
        big = ink(coverage(ntf, px / NTF_DP, px, px), bg, fg, mag)
        d = ImageDraw.Draw(big)
        k = px * mag / NTF_DP
        m = (NTF_DP - NTF_CONTENT_DP) / 2
        for t in range(0, round(NTF_CONTENT_DP * k), 8):
            for a, b in (((m * k + t, m * k), (m * k + t + 3, m * k)), ((m * k + t, (NTF_DP - m) * k),
                         (m * k + t + 3, (NTF_DP - m) * k)), ((m * k, m * k + t), (m * k, m * k + t + 3)),
                         (((NTF_DP - m) * k, m * k + t), ((NTF_DP - m) * k, m * k + t + 3))):
                d.line((a, b), fill=(230, 80, 60))
        sheet.paste(big, (x, y))
        x += big.width + pad
    y += 192 + 20
    label(dd, (pad, y), "Welcome-screen toolbar logo (logo), 18.02dp high, tinted with textColorPrimary, "
          "at mdpi, hdpi, xhdpi, xxhdpi, xxxhdpi.")
    y += 26
    for bg, fg, name in toolbars:
        bar_h = 56 * 4
        dd.rectangle((0, y, width, y + bar_h), fill=bg)
        x = pad
        for dn, d in DENSITIES.items():
            px = round(LOGO_HEIGHT_DP * d)
            unit = px / lh
            alpha = coverage(logo, unit, int(np.ceil(lw * unit)), px)
            sheet.paste(ink(alpha, bg, fg), (x, y + (round(56 * d) - px) // 2 + 10))
            label(dd, (x, y + bar_h - 22), f"{dn}, {name}", size=12, fill=fg)
            x += alpha.shape[1] + 2 * pad
        y += bar_h + 10
    return sheet.crop((0, 0, width, y))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--preview", metavar="DIR", help="also render previews into DIR")
    args = parser.parse_args()

    src = load_source()
    paint = paint_mask(src)
    centre, reach, scale, bbox = geometry(paint)
    canvas = stone_canvas(src, paint)
    bg = background_colour(src, paint)
    debug_bg = tuple(greyscale(np.array([[bg]], float))[0, 0])
    framing = Framing(canvas, centre, scale)
    debug_framing = Framing(greyscale(canvas), centre, scale)

    for res, fr, colour in ((MAIN_RES, framing, bg), (DEBUG_RES, debug_framing, debug_bg)):
        for name, density in DENSITIES.items():
            d = os.path.join(res, f"mipmap-{name}")
            write_bitmap(fr.render(LAYER_DP, round(LAYER_DP * density)), d, "ic_launcher_foreground")
            write_bitmap(legacy_icon(fr, density, "square"), d, "ic_launcher")
            write_bitmap(legacy_icon(fr, density, "circle"), d, "ic_launcher_round")
        write_text(os.path.join(res, "values", "ic_launcher_background.xml"), colour_resource(colour))

    subpaths = trace(mono_mask(src))
    xml = monochrome_xml(subpaths, centre, scale)
    write_text(os.path.join(MAIN_RES, "drawable", "ic_launcher_monochrome.xml"), xml)

    # Notification icon and welcome logo, from the same mask pipeline. Their tusk gaps are
    # set in dp, through the scale the paint's bounding box will have.
    width_px, height_px = bbox[2] - bbox[0], bbox[3] - bbox[1]
    ntf_gap_px = round(NTF_GAP_DP * max(width_px, height_px) / NTF_CONTENT_DP)
    ntf_subpaths = trace(notification_mask(src, ntf_gap_px), NTF_POTRACE_ARGS)
    ntf_path = os.path.join(MAIN_RES, "drawable-anydpi-v24", "ic_ntf_logo.xml")
    ntf_xml = notification_xml(ntf_subpaths)
    write_text(ntf_path, ntf_xml)
    _, _, ntf_polys = read_vector(ntf_path)
    for name in NTF_PNG_DENSITIES:
        px = round(NTF_DP * DENSITIES[name])
        write_png(white_png(coverage(ntf_polys, px / NTF_DP, px, px)),
                  os.path.join(MAIN_RES, f"drawable-{name}", "ic_ntf_logo.png"))
    logo_gap_px = round(LOGO_GAP_DP * height_px / LOGO_HEIGHT_DP)
    logo_subpaths = trace(logo_mask(src, logo_gap_px))
    logo_path = os.path.join(MAIN_RES, "drawable", "logo.xml")
    logo = logo_xml(logo_subpaths)
    write_text(logo_path, logo)

    view = VIEWPORT_DP / 2 / scale
    print(f"mammoth: bbox x {bbox[0]}-{bbox[2]}, y {bbox[1]}-{bbox[3]}; centre ({centre[0]:.1f}, {centre[1]:.1f}); "
          f"reach {reach:.1f} px")
    print(f"scale: {scale:.5f} dp/px; mammoth within {CONTENT_RADIUS_DP:g}dp of the centre "
          f"(safe zone {SAFE_RADIUS_DP:g}dp, circle mask {VIEWPORT_DP / 2:g}dp); "
          f"viewport covers x {centre[0] - view:.0f}-{centre[0] + view:.0f}, y {centre[1] - view:.0f}-{centre[1] + view:.0f}")
    print(f"background #{bg[0]:02X}{bg[1]:02X}{bg[2]:02X}, debug #{debug_bg[0]:02X}{debug_bg[1]:02X}{debug_bg[2]:02X}; "
          f"monochrome path {len(subpaths)} subpaths, {len(xml)} bytes")
    print(f"notification icon: tusk gap {ntf_gap_px} px, {len(ntf_subpaths)} subpaths, {len(ntf_xml)} bytes; "
          f"logo: tusk gap {logo_gap_px} px, {len(logo_subpaths)} subpaths, {len(logo)} bytes")
    report, problems = check_outputs(ntf_path, logo_path)
    for line in report:
        print(line)
    if problems:
        die("checks failed: " + "; ".join(problems))

    if args.preview:
        mono_data = re.search(r'android:pathData="([^"]*)"', xml).group(1)
        for p in make_previews(args.preview, framing, debug_framing, bg, debug_bg, parse_path_data(mono_data)):
            print(f"preview: {p}")


if __name__ == "__main__":
    main()
