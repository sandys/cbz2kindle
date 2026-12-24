"""Turn whatever images the archive held into Kindle-ready JPEG pages.

A JPEG that is already fine is passed through byte for byte. Header fixes are
done losslessly with jpegtran. Pixels are only re-encoded when they have to be:
other formats, two-page spreads, oversized scans, CMYK, rotated photos...
"""

import io
import os
import shutil
import subprocess
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from statistics import median

from PIL import Image, ImageCms, ImageFile, ImageOps

try:
    import pillow_jxl  # noqa: F401  (registers JPEG XL with Pillow)
except ImportError:
    pass

from . import ConvertError

SCREEN = (1272, 1696)               # Colorsoft, portrait
MAX_BOX = (2 * SCREEN[0], 2 * SCREEN[1])   # still sharp at 2x pinch-zoom
QUALITY = 95
PAGE_ASPECT = 0.7                   # width / height of an ordinary page
SPREAD = (1.6, 2.6)                 # how many pages wide a spread may be
STRIP = 2.5                         # taller than this many widths = webtoon strip

Image.MAX_IMAGE_PIXELS = 400_000_000


@dataclass
class Page:
    path: Path
    width: int
    height: int
    source: int          # index into the list of source pages


@dataclass
class Options:
    spreads: str = "split"      # split | rotate | both | keep
    direction: str = "rtl"
    gamma: float = 1.0
    overlap: bool = True


def _measure(path: Path) -> tuple[int, int] | None:
    """Size as displayed (after EXIF rotation), without decoding the pixels."""
    try:
        with Image.open(path) as im:
            w, h = im.size
            return (h, w) if im.getexif().get(0x0112, 1) >= 5 else (w, h)
    except Exception:
        return None


def _open(path: Path) -> tuple[Image.Image, bool]:
    """Decode fully. The flag says that the file was cut short."""
    im = Image.open(path)
    try:
        im.load()
        return im, False
    except (OSError, SyntaxError):
        ImageFile.LOAD_TRUNCATED_IMAGES = True      # own process, so no races
        try:
            im = Image.open(path)
            im.load()
            return im, True
        finally:
            ImageFile.LOAD_TRUNCATED_IMAGES = False


def _to_srgb(im: Image.Image) -> Image.Image:
    """Upright, 8-bit, L or RGB, no transparency, sRGB."""
    icc = im.info.get("icc_profile")
    im = ImageOps.exif_transpose(im)
    if im.mode.startswith("I") or im.mode == "F":       # 16-bit grayscale
        im = im.convert("I").point(lambda v: v / 256).convert("L")
    if im.mode in ("P", "PA") or "transparency" in im.info:
        im = im.convert("RGBA")
    if im.mode in ("RGBA", "LA", "La", "RGBa"):
        im = im.convert("RGBA")
        paper = Image.new("RGBA", im.size, "white")
        im = Image.alpha_composite(paper, im).convert("RGB")
    if im.mode == "1":
        im = im.convert("L")
    if icc and im.mode in ("RGB", "CMYK"):
        try:
            im = ImageCms.profileToProfile(
                im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                ImageCms.createProfile("sRGB"), outputMode="RGB")
        except (ImageCms.PyCMSError, OSError):
            pass                                        # broken profile: ignore it
    return im if im.mode in ("L", "RGB") else im.convert("RGB")


def _foreign_colors(im: Image.Image) -> bool:
    icc = im.info.get("icc_profile")
    if not icc or im.mode == "L":
        return False
    try:
        name = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc)))
        return "srgb" not in name.lower()
    except (ImageCms.PyCMSError, OSError):
        return False


def _needs_encoding(im: Image.Image) -> bool:
    return (im.format != "JPEG" or im.mode not in ("L", "RGB")
            or im.getexif().get(0x0112, 1) != 1 or _foreign_colors(im))


def _fit(im: Image.Image) -> Image.Image:
    box = MAX_BOX if im.height >= im.width else MAX_BOX[::-1]
    if im.width > box[0] or im.height > box[1]:
        im = im.copy()
        im.thumbnail(box, Image.Resampling.LANCZOS)
    return im


def _strip_cuts(im: Image.Image) -> list[int]:
    """Rows at which to cut a webtoon strip, preferring blank gaps."""
    full = round(im.width * SCREEN[1] / SCREEN[0])
    thin = im.convert("L").resize((64, im.height), Image.Resampling.BOX).tobytes()

    def blank(y: int) -> bool:
        row = thin[y * 64:(y + 1) * 64]
        return max(row) - min(row) < 6

    cuts, top = [0], 0
    while im.height - top > full * 1.15:
        target = top + full
        cut = next((y for y in range(target, top + full // 2, -1) if blank(y)), target)
        cuts.append(cut)
        top = cut
    return cuts + [im.height]


def _halves(im: Image.Image, overlap: bool) -> list[Image.Image]:
    """Left and right half of a spread.

    A half is narrower than the 3:4 screen, so each one is widened into the
    other until it fills the screen. Speech bubbles on the fold stay whole,
    and the page is shown no smaller for it.
    """
    width = im.width / 2
    if overlap:
        width = max(width, min(im.height * SCREEN[0] / SCREEN[1], im.width * 0.58))
    width = round(width)
    return [im.crop((0, 0, width, im.height)),
            im.crop((im.width - width, 0, im.width, im.height))]


def _process(job: tuple[int, Path, bool, bool], out: Path, opt: Options
             ) -> tuple[list[Page], str]:
    """Handle one source image. Runs in a worker process."""
    index, path, spread, strip = job
    try:
        im, damaged = _open(path)
    except Exception as e:
        return [], f"cannot be read ({type(e).__name__})"
    note = "is cut short; kept the part that was readable" if damaged else ""

    fits = _fit(im) is im
    touch = damaged or _needs_encoding(im) or not fits or abs(opt.gamma - 1) > 1e-3
    split = spread and opt.spreads != "keep"
    if not (touch or split or strip):
        target = out / f"{index:05d}_0.jpg"
        with open(path, "rb") as f:
            jfif = f.read(4) == b"\xff\xd8\xff\xe0"
        if jfif and not im.info.get("progressive"):
            shutil.copyfile(path, target)
        else:
            # Lossless: baseline scan order plus the JFIF header that the
            # Kindle lock screen wants. Falls back to the original bytes.
            run = subprocess.run(["jpegtran", "-copy", "none", "-optimize",
                                  "-outfile", str(target), str(path)],
                                 capture_output=True)
            if run.returncode:
                shutil.copyfile(path, target)
        return [Page(target, *im.size, index)], note

    im = _to_srgb(im)
    parts = []
    if strip:
        cuts = _strip_cuts(im)
        parts = [im.crop((0, a, im.width, b)) for a, b in zip(cuts, cuts[1:])]
    elif split:
        if opt.spreads in ("rotate", "both"):
            parts.append(im.transpose(Image.Transpose.ROTATE_90))
        if opt.spreads in ("split", "both"):
            halves = _halves(im, opt.overlap)
            parts += halves[::-1] if opt.direction == "rtl" else halves
    else:
        parts = [im]

    pages = []
    for n, part in enumerate(parts):
        part = _fit(part)
        if abs(opt.gamma - 1) > 1e-3:
            lut = [round(255 * (i / 255) ** (1 / opt.gamma)) for i in range(256)]
            part = part.point(lut * len(part.getbands()))
        target = out / f"{index:05d}_{n}.jpg"
        part.save(target, "JPEG", quality=QUALITY, subsampling=0)
        pages.append(Page(target, *part.size, index))
    return pages, note


def same_picture(a: Path, b: Path) -> bool:
    """Do two files show the same picture, whatever their size or quality?"""
    small, shapes = [], []
    for path in (a, b):
        try:
            im = _to_srgb(_open(path)[0]).convert("L")
        except Exception:
            return False
        shapes.append(im.width / im.height)
        data = im.resize((16, 16), Image.Resampling.BOX).tobytes()
        mean = sum(data) / 256
        small.append([v - mean for v in data])
    if not 0.85 < shapes[0] / shapes[1] < 1.18:
        return False
    x, y = small
    power = (sum(v * v for v in x) * sum(v * v for v in y)) ** 0.5
    return power > 0 and sum(v * w for v, w in zip(x, y)) / power > 0.9


def is_wide(path: Path) -> bool:
    size = _measure(path)
    return bool(size) and size[0] > size[1]


def prepare(sources: list[tuple[str, Path]], out: Path, opt: Options,
            skip_bad: bool = False, whole_first: bool = False
            ) -> tuple[list[Page], list[str]]:
    """Process all pages in parallel; returns them in order, plus warnings.

    whole_first: the first page is a cover, so do not split it.
    """
    out.mkdir(exist_ok=True)
    sizes = [_measure(p) for _, p in sources]
    aspects = [w / h for w, h in filter(None, sizes)]
    typical = median(aspects) if aspects else PAGE_ASPECT
    warnings = []
    if typical > 1:
        # Every image is landscape: normally a book scanned two pages at a time
        typical = PAGE_ASPECT
        opt = replace(opt, overlap=False)       # those have a real gutter
        if opt.spreads != "keep":
            warnings.append("most images are landscape, so they are treated as "
                            "two-page scans; use --spreads keep if they are single pages")
    typical = max(typical, 0.5)         # don't let webtoon strips skew this

    jobs = []
    for i, (_, path) in enumerate(sources):
        aspect = sizes[i][0] / sizes[i][1] if sizes[i] else PAGE_ASPECT
        may_split = i > 0 or not whole_first
        spread = may_split and aspect > 1 and SPREAD[0] <= aspect / typical <= SPREAD[1]
        jobs.append((i, path, spread, may_split and 1 / aspect > STRIP))

    pages, bad = [], []
    with ProcessPoolExecutor(max_workers=min(os.cpu_count() or 2, 4)) as pool:
        for (name, _), (made, note) in zip(
                sources, pool.map(partial(_process, out=out, opt=opt), jobs, chunksize=4)):
            pages += made
            if not made:
                bad.append(f"{name} {note}")
            elif note:
                warnings.append(f"{name} {note}")
    if bad and not (skip_bad and pages):
        shown = "\n    ".join(bad[:10]) + ("\n    ..." if len(bad) > 10 else "")
        raise ConvertError(f"{len(bad)} of {len(sources)} pages are unreadable:\n"
                           f"    {shown}\n  Get a better copy, or leave those pages "
                           "out with --skip-bad")
    return pages, warnings + [f"left out: {b}" for b in bad]
