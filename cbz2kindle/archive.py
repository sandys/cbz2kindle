"""Get the page images out of a comic archive, in reading order."""

import os
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import ConvertError

IMAGE_EXTS = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".webp", ".avif", ".jxl",
              ".gif", ".bmp", ".tif", ".tiff", ".jp2"}
COMIC_EXTS = {".cbz", ".cbr", ".cb7", ".cbt", ".zip", ".rar", ".7z", ".tar"}
JUNK_NAMES = {"__macosx", "thumbs.db", "desktop.ini", "@eadir"}
COVER_NAME = re.compile(r"^(front[ _.-]*)?cover([ _.-]*(front|0*1|a))?$", re.I)


@dataclass
class Source:
    """Pages as (name inside the archive, file on disk), plus extras."""
    pages: list[tuple[str, Path]]
    comicinfo: bytes | None = None
    warnings: list[str] = field(default_factory=list)


def natural_key(path: str) -> tuple:
    """'act. 2/9.jpg' sorts before 'act. 10/1.jpg', folder by folder."""
    return tuple(
        tuple((1, int(tok), "") if i % 2 else (0, 0, tok.casefold())
              for i, tok in enumerate(re.split(r"(\d+)", part)))
        for part in path.split("/"))


def _is_junk(name: str) -> bool:
    return any((p.startswith(".") and not p.startswith("..")) or p.lower() in JUNK_NAMES
               for p in name.split("/"))


def _kind(path: Path) -> str:
    """Identify the archive by content; '.cbr' files are often really ZIPs."""
    with open(path, "rb") as f:
        head = f.read(265)
    if head[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
        return "zip"
    if head.startswith(b"Rar!\x1a\x07"):
        return "rar"
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7z"
    if head[257:262] == b"ustar":
        return "tar"
    if head.startswith(b"%PDF"):
        raise ConvertError("this is a PDF with a comic extension, not a CBZ/CBR")
    if not head.strip(b"\0"):
        raise ConvertError("the file is empty (incomplete download?)")
    raise ConvertError("not a ZIP, RAR, 7z or TAR archive (damaged or wrongly named)")


def _zip_name(info: zipfile.ZipInfo) -> str:
    """Undo zipfile's cp437 guess for names written as UTF-8 or Shift-JIS."""
    name = info.filename
    if not info.flag_bits & 0x800:
        try:
            raw = name.encode("cp437")
        except UnicodeError:
            raw = None
        for codec in ("utf-8", "cp932") if raw else ():
            try:
                name = raw.decode(codec)
                break
            except UnicodeError:
                pass
    return "/".join(p for p in name.replace("\\", "/").split("/")
                    if p not in ("", ".", ".."))


def _unzip(path: Path, dest: Path) -> list[tuple[str, Path]]:
    files = []
    with zipfile.ZipFile(path) as zf:
        for n, info in enumerate(zf.infolist()):
            if info.is_dir():
                continue
            if info.flag_bits & 0x1:
                raise ConvertError("the archive is password-protected; unlock it first")
            name = _zip_name(info)
            if _is_junk(name):
                continue
            # Numbered files: names from the archive never touch the disk
            out = dest / f"{n:06d}"
            with zf.open(info) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            files.append((name, out))
    return files


def _walk(root: Path) -> list[tuple[str, Path]]:
    files = []
    for folder, _, names in os.walk(root):          # does not follow links
        for name in names:
            full = Path(folder, name)
            rel = full.relative_to(root).as_posix()
            if full.is_file() and not full.is_symlink() and not _is_junk(rel):
                files.append((rel, full))
    return files


def _run_extractor(kind: str, path: Path, dest: Path, skip_bad: bool) -> list[str]:
    """Unpack with unrar/7z. With skip_bad, returns a warning if it is damaged."""
    if kind == "rar":
        # -kb keeps files with a bad checksum so one bad page isn't fatal
        cmd = ["unrar", "x", "-y", "-p-", "-kb", "-idcd", str(path), f"{dest}/"]
    else:
        cmd = ["7z", "x", "-y", "-p", "-bd", "-bso0", f"-o{dest}", str(path)]
    if not shutil.which(cmd[0]):
        raise ConvertError(f"'{cmd[0]}' is not installed (use the Docker image)")
    run = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, errors="replace")
    if run.returncode == 0:
        return []
    log = run.stdout.lower()
    if "password" in log or "encrypted" in log:
        raise ConvertError("the archive is password-protected; unlock it first")
    if "cannot find volume" in log or "missing volume" in log:
        raise ConvertError("this is one part of a multi-part RAR and the other "
                           "parts are not next to it")
    if not _walk(dest):
        raise ConvertError("the archive is damaged and nothing could be unpacked")
    if not skip_bad:
        raise ConvertError("the archive is damaged (incomplete download?). Get a better "
                           "copy, or convert what is readable with --skip-bad")
    return ["the archive is damaged; pages may be missing"]


def read_source(path: Path, tmp: Path, skip_bad: bool = False) -> Source:
    """Unpack `path` (archive or folder of images) and sort its pages."""
    warnings: list[str] = []
    if path.is_dir():
        files = _walk(path)
    else:
        kind = _kind(path)
        dest = tmp / "raw"
        dest.mkdir()
        files = None
        if kind == "zip":
            try:
                files = _unzip(path, dest)
            except (zipfile.BadZipFile, NotImplementedError, EOFError, OSError,
                    zipfile.zlib.error):
                # Damaged, or a compression method Python lacks: 7z copes better
                shutil.rmtree(dest)
                dest.mkdir()
        if files is None:
            warnings = _run_extractor(kind, path, dest, skip_bad)
            files = _walk(dest)

    pages = [f for f in files if Path(f[0]).suffix.lower() in IMAGE_EXTS]
    if not pages:
        inner = [n for n, _ in files if Path(n).suffix.lower() in COMIC_EXTS | {".pdf"}]
        if inner:
            raise ConvertError(f"it holds {len(inner)} other archives "
                               f"(e.g. '{inner[0]}'); unpack it and convert those")
        raise ConvertError("there are no page images in it")
    pages.sort(key=lambda f: (natural_key(f[0]), f[0]))

    # 'cover.jpg' sorts after '001.jpg' (or after whole chapter folders)
    top = min(n.count("/") for n, _ in pages)
    for i, (name, _) in enumerate(pages):
        if name.count("/") == top and COVER_NAME.match(Path(name).stem):
            pages.insert(0, pages.pop(i))
            break

    info = next((f for n, f in files if n.split("/")[-1].lower() == "comicinfo.xml"), None)
    return Source(pages, info.read_bytes() if info else None, warnings)
