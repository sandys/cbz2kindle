"""Command line: python -m cbz2kindle BOOK.cbz --asin B0XXXXXXXX --cover COVER.jpg"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "_vendor"))

from kpf_generator import generate_kpf                              # noqa: E402

from PIL import Image                                               # noqa: E402

from . import ConvertError, __version__                             # noqa: E402
from .archive import COMIC_EXTS, read_source                        # noqa: E402
from .meta import (Meta, is_isbn, isbn10_of, parse_asin, parse_comicinfo,      # noqa: E402
                   parse_date, parse_details, parse_goodreads,
                   parse_language, split_authors)
from .online import run_checks                                      # noqa: E402
from .pages import Options, is_wide, prepare, same_picture          # noqa: E402

LIBRARY = Path(os.environ.get("CBZ2KINDLE_LIBRARY", "/library"))
COVER_EXTS = (".jpg", ".jpeg", ".png", ".webp")


def build_toc(names: list[str], bookmarks: dict[int, str], first: dict[int, int]
              ) -> list[dict]:
    """Chapters from ComicInfo bookmarks, or else from the archive's folders.

    `names` are the archive's pages, `first` maps their index to the page they
    start on in the book.
    """
    def landing(index: int) -> int | None:
        return next((first[i] for i in range(index, len(names)) if i in first), None)

    root: list[dict] = []
    if bookmarks:
        for index, title in sorted(bookmarks.items()):
            if (page := landing(index)) is not None:
                root.append({"title": title, "page": page, "children": []})
    else:
        folders = [n.split("/")[:-1] for n in names]
        while all(folders) and len({f[0] for f in folders}) == 1:
            folders = [f[1:] for f in folders]          # one folder around it all
        nodes: dict[tuple, list] = {(): root}
        for index, parts in enumerate(folders):
            for depth in range(1, len(parts) + 1):
                key = tuple(parts[:depth])
                if key not in nodes and (page := landing(index)) is not None:
                    node = {"title": key[-1].replace("_", " ").strip(), "page": page,
                            "children": []}
                    nodes[key[:-1]].append(node)
                    nodes[key] = node["children"]
    if len(root) < 2 and not (root and root[0]["children"]):
        return []
    if root[0]["page"] > 0:
        root.insert(0, {"title": "Cover", "page": 0, "children": []})
    return root


def safe_filename(title: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title)
    name = re.sub(r"\s+", " ", name).strip(" .")
    while len(name.encode()) > 180:                 # leave room below the 255 limit
        name = name[:-1]
    return name.rstrip(" .") or "comic"


def beside(path: Path, exts: tuple[str, ...]) -> Path | None:
    """The file next to vol1.cbz with the same name: vol1.jpg, vol1.txt."""
    stem = path.with_suffix("") if path.is_file() else path
    return next((f for f in (Path(f"{stem}{e}") for e in exts) if f.is_file()), None)


def gather_meta(args, path: Path, comicinfo: bytes | None) -> Meta:
    """Command line first, then the details file, ComicInfo.xml, the file name."""
    meta = Meta(title=args.title or "", publisher=args.publisher or "",
                asin=args.asin or "", series=args.series or "",
                number=args.number or "", description=args.comments or "",
                authors=[a for t in args.author or [] for a in split_authors(t)],
                tags=[t.strip() for t in (args.tags or "").split(",") if t.strip()])
    for name, parse, hint in (("date", parse_date, "use YYYY-MM-DD"),
                              ("language", parse_language, "use a code such as ja"),
                              ("goodreads", parse_goodreads, "use the book's number")):
        given = getattr(args, name) or ""
        setattr(meta, name, parse(given))
        if given and not getattr(meta, name):
            raise ConvertError(f"cannot understand --{name} '{given}'; {hint}")
    if args.isbn:
        meta.isbn = re.sub(r"[\s-]", "", args.isbn).upper()
        if not is_isbn(meta.isbn):
            raise ConvertError(f"'{args.isbn}' is not a valid ISBN")

    details = Path(args.details) if args.details else beside(path, (".txt",))
    if details and not details.is_file():
        raise ConvertError(f"no such file: {details}")
    if details:
        meta.fill_from(parse_details(details.read_text("utf-8-sig", "replace")))
    meta.fill_from(parse_comicinfo(comicinfo))
    if meta.number and not re.fullmatch(r"[0-9]+(\.[0-9]+)?", meta.number):
        if args.number:
            raise ConvertError(f"the number in the series must be a number, not '{meta.number}'")
        meta.number = ""            # from the file's own metadata, e.g. "1a": leave it out
    return meta


def place_cover(pages: list[tuple[str, Path]], uploaded: Path | None
                ) -> tuple[list[tuple[str, Path]], int, str]:
    """Make page 1 the cover. Returns the pages, the shift, and where it came from.

    calibre's KFX Output writes the library's cover over page 1 of a comic, so
    page 1 has to be the cover or a page of the story would be lost.
    """
    if uploaded:
        if not is_wide(pages[0][1]) and same_picture(pages[0][1], uploaded):
            return [("cover", uploaded)] + pages[1:], 0, "uploaded, replaces the same page 1"
        return [("cover", uploaded)] + pages, 1, "uploaded, added as page 1"
    if is_wide(pages[0][1]):        # an unfolded dust jacket or a two-page scan
        for name, file in pages[1:6]:
            if not is_wide(file):
                return [("cover", file)] + pages, 1, f"taken from the comic ({name})"
    return pages, 0, f"taken from the comic ({pages[0][0]})"


def run_calibre(job: dict, tmp: Path) -> dict:
    job |= {"answer": str(tmp / "answer.json"), "log": str(tmp / "calibre.log")}
    (tmp / "job.json").write_text(json.dumps(job), "utf-8")
    script = Path(__file__).with_name("calibre_job.py")
    # calibre runs its own Python; keep this image's PYTHONPATH out of it
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    run = subprocess.run(["calibre-debug", str(script), str(tmp / "job.json")],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         errors="replace", env=env)
    answer = tmp / "answer.json"
    if not answer.is_file():
        raise ConvertError("calibre stopped unexpectedly:\n" + run.stdout[-2000:])
    result = json.loads(answer.read_text("utf-8"))
    if "error" in result:
        raise ConvertError(result["error"])
    return result


def give_back(path: Path, like: Path) -> None:
    """Docker runs as root; hand new files to the owner of the mounted folder.

    Windows drives (/mnt/c in WSL) have no Linux owners and may refuse. That is
    fine: the files are usable there as they are.
    """
    if os.getuid() == 0 and path.exists():
        owner = like.stat()
        for item in [path, *(path.rglob("*") if path.is_dir() else ())]:
            try:
                os.chown(item, owner.st_uid, owner.st_gid)
            except OSError:
                return


def convert(path: Path, args, taken: set[Path]) -> Path | None:
    if not path.exists():
        raise ConvertError("no such file. It must be inside the folder that is "
                           "mounted into the container (books/)")
    if path.is_file() and path.suffix.lower() not in COMIC_EXTS:
        raise ConvertError(f"'{path.suffix}' files are not supported; this tool takes "
                           + ", ".join(sorted(COMIC_EXTS)))

    with tempfile.TemporaryDirectory(prefix="cbz2kindle-") as tmp_name:
        tmp = Path(tmp_name)
        source = read_source(path, tmp, args.skip_bad)
        notes = list(source.warnings)
        warnings: list[str] = []
        meta = gather_meta(args, path, source.comicinfo)
        meta.asin, asin_kind = parse_asin(meta.asin)
        if not meta.title:
            meta.title = re.sub(r"[\s_]+", " ", path.stem).strip()
            notes.append(f"no title given, using the file name '{meta.title}' (--title)")
        # Manga is the default; a comic that says it is not Japanese/Chinese/Korean reads left to right
        western = bool(meta.language) and meta.language.split("-")[0] not in ("ja", "zh", "ko")
        meta.language = meta.language or "ja"
        direction = args.direction or meta.direction or ("ltr" if western else "rtl")

        is_book = asin_kind == "kindle" and args.type != "document"
        if asin_kind == "print":
            twin = meta.isbn and isbn10_of(meta.isbn) == meta.asin
            meta.isbn = meta.isbn or meta.asin
            warnings.append(
                f"{meta.asin} is NOT a Kindle ASIN. It is the ISBN of the print edition"
                + (" (the ISBN-10 of this book's own ISBN-13, which Goodreads and Amazon "
                   "list as 'ASIN' for paperbacks)" if twin else "")
                + ". KFX Output only takes Kindle ASINs, so this is a personal document, "
                "not a book: the Kindle shows the cover inside the file and does not fetch "
                "it. Open the Kindle edition on Amazon and pass its ASIN (B...)")
        if args.type == "book" and not is_book:
            raise ConvertError("--type book needs the ASIN of the Kindle edition (B...)")

        uploaded = Path(args.cover) if args.cover else beside(path, COVER_EXTS)
        if uploaded and not uploaded.is_file():
            raise ConvertError(f"no such file: {uploaded}")
        originals = [n for n, _ in source.pages]
        sources, shift, cover_from = place_cover(source.pages, uploaded)

        online: list[tuple[str, str]] = []
        if args.online or args.check_only or args.strict:
            checks = run_checks(meta, meta.asin, asin_kind, len(originals), sources[0][1],
                                args.store, tmp)
            tags = {"ok": "OK     ", "warn": "WARN   ", "fail": "FAIL   ", "unknown": "?      "}
            online = [("Online", f"{tags[c.status]}{c.name}: {c.text}") for c in checks]
            problems = [c for c in checks if c.status == "fail" or
                        (args.strict and c.status == "warn")]
            if args.strict and checks and all(c.status == "unknown" for c in checks):
                problems.append(checks[0])
            if args.check_only or problems:
                for label, text in [*(('WARNING', w) for w in warnings), *online]:
                    print(f"  {label:<9}{text}")
            if problems:
                raise ConvertError("stopped by the online checks above. Fix the details, or "
                                   "leave out --online / --strict to convert anyway")
            if args.check_only:
                return None

        pages, page_notes = prepare(sources, tmp / "pages",
                                    Options(args.spreads, direction, args.gamma),
                                    args.skip_bad, whole_first=bool(uploaded or shift))
        notes += page_notes
        if pages[0].source != 0:
            raise ConvertError(f"the cover cannot be read: {sources[0][1].name}")

        first: dict[int, int] = {}
        for i, page in enumerate(pages):
            if page.source >= shift:
                first.setdefault(page.source - shift, i)
        toc = [] if args.no_toc else build_toc(originals, meta.bookmarks, first)

        kpf = tmp / "comic.kpf"
        generate_kpf([str(p.path) for p in pages], str(kpf), reading_direction=direction,
                     language=meta.language, toc=toc)

        ids = {"isbn": meta.isbn, "amazon": meta.asin if asin_kind == "kindle" else "",
               "goodreads": meta.goodreads}
        kfx = tmp / "comic.kfx"
        LIBRARY.mkdir(parents=True, exist_ok=True)
        result = run_calibre({
            "library": str(LIBRARY), "title": meta.title, "authors": meta.authors,
            "series": meta.series, "number": meta.number, "tags": meta.tags,
            "publisher": meta.publisher, "comments": meta.description,
            "date": meta.date, "language": meta.language,
            "ids": {k: v for k, v in ids.items() if v},
            "asin": meta.asin if is_book else "", "cover": str(pages[0].path),
            "kpf": str(kpf), "kfx": str(kfx),
            "source": str(path.resolve()) if path.is_file() else "",
            "source_format": path.suffix[1:].upper(),
        }, tmp)
        give_back(LIBRARY, LIBRARY)

        out_dir = Path(args.output) if args.output else path.parent
        fresh = not out_dir.exists()
        out_dir.mkdir(parents=True, exist_ok=True)
        if fresh:
            give_back(out_dir, path.parent)     # not left owned by root
        stem = safe_filename(meta.title)
        target, n = out_dir / f"{stem}.kfx", 2
        while target in taken:                      # two inputs, one title
            target, n = out_dir / f"{stem} ({n}).kfx", n + 1
        taken.add(target)
        part = target.with_name(target.name + ".part")
        try:
            shutil.copyfile(kfx, part)
            give_back(part, path)
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)

    count = f"{len(pages)} page" + "s" * (len(pages) != 1)
    if len(pages) != len(originals):
        count += f" from {len(originals)} images"
    width, height = pages[0].width, pages[0].height
    rows = [
        ("Title", f"{meta.title}  (sort: {result['title_sort']})"),
        ("Author", f"{' & '.join(meta.authors) or 'Unknown'}  (sort: {result['author_sort']})"),
        ("Series", f"{meta.series} [{meta.number or 1}]" if meta.series else ""),
        ("Cover", f"{width} x {height}, {cover_from}"),
        ("Ids", result["ids"] or "none"),
        *online,
        ("Verify", f"not checked against Amazon. Run again with --online (needs the "
         f"'online' service), or open https://www.amazon.com/dp/{meta.asin} and confirm it "
         "is the Kindle edition of THIS book; a wrong ASIN shows another book's cover"
         if is_book and not online else ""),
        ("Type", "book (EBOK); the Kindle fetches the cover for this ASIN" if is_book else
         "personal document (PDOC); the Kindle shows the cover inside the file"),
        ("Pages", f"{count}, {'right to left' if direction == 'rtl' else 'left to right'}"),
        ("Chapters", f"{len(toc)}: {', '.join(t['title'] for t in toc[:4])}"
         + (", ..." if len(toc) > 4 else "") if toc else ""),
        *(("WARNING", w) for w in warnings),
        *(("Note", n) for n in notes),
        ("Checked", f"calibre reads the cover and ids back from the file "
         f"(KFX Output {result['plugin']})"),
        ("Saved", f"{target.name} ({target.stat().st_size / 1e6:.1f} MB)"),
    ]
    for label, text in rows:
        if text:
            print(f"  {label:<9}{text}")
    return target


def online_parser_works() -> bool:
    """The online checks read Amazon's HTML; make sure the readers still work on
    a sample (no internet needed here)."""
    from .online import kindle_asin_of_print_page, parse_listing, title_matches
    page = ('<title>Amazon.com: Sample (Series) eBook : Doe, Jane: Kindle Store</title>'
            '<span id="productTitle"> Sample Book 2 </span>{"asin":"B012345678"}'
            '<span class="author notFaded"><a class="a-link-normal">Jane Doe</a></span>'
            '<div>Print length : 287 pages Publisher : Acme Accessibility '
            'Publication date : March 16, 2016 ISBN-13 : 978-0-7851-9895-6 '
            'Collects Sample #1-9. More text.</div>')
    got = parse_listing(page)
    return bool(got and got.asin == "B012345678" and got.kindle and got.pages == 287
                and got.publisher == "Acme" and got.date == "2016-03-16"
                and got.isbn == "9780785198956" and got.authors == ["Jane Doe"]
                and title_matches("Sample Book 2", got)[0]
                and not title_matches("Sample Book 3", got)[0]
                and kindle_asin_of_print_page('/dp/B0AAAAAAAA/ref=tmm_kin_swatch_0')
                == "B0AAAAAAAA")


def self_test() -> int:
    """Convert a tiny comic. Run while the image is built, so that a plugin
    update that changes something fails there and not on your books."""
    global LIBRARY
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        LIBRARY = tmp / "library"
        for chapter in (1, 2):
            (tmp / f"book/ch {chapter}").mkdir(parents=True)
            for n in range(3):
                Image.new("RGB", (800, 1200), (70 * n, 90 * chapter, 120)).save(
                    tmp / f"book/ch {chapter}/{n}.jpg")
        Image.linear_gradient("L").resize((1066, 1600)).convert("RGB").save(tmp / "c.png")
        args = [str(tmp / "book"), "-o", str(tmp), "--title", "Test", "--author", "Ann Lee",
                "--cover", str(tmp / "c.png"), "--date", "2001-06-29"]
        if main(args + ["--asin", "B000000000"]) or main(args):
            return 1
        if not online_parser_works():
            print("self-test: the Amazon page parser failed on its sample page")
            return 1
        # A print ISBN given as the ASIN must be refused as a Kindle ASIN, loudly
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(args + ["--asin", "0785198954", "--isbn", "9780785198956"])
        print(out.getvalue(), end="")
        if code or "NOT a Kindle ASIN" not in out.getvalue() \
                or "ISBN-10 of this book" not in out.getvalue():
            print("self-test: the print-ISBN warning did not appear")
            return 1
        return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="cbz2kindle",
        description="Turn CBZ/CBR comics into KFX files for a Kindle Colorsoft, with "
                    "calibre and its KFX Output plugin.")
    ap.add_argument("files", nargs="+", metavar="FILE",
                    help="CBZ, CBR, CB7, CBT, ZIP, RAR, 7Z, TAR, or a folder of images")
    ap.add_argument("--asin", help="Kindle ASIN (B...), or an Amazon product link")
    ap.add_argument("--cover", metavar="IMAGE",
                    help="cover to upload (default: FILE's name + .jpg/.png, else page 1)")
    ap.add_argument("--title")
    ap.add_argument("--author", action="append", help="repeat for several authors")
    ap.add_argument("--series")
    ap.add_argument("--number", help="number in the series")
    ap.add_argument("--isbn")
    ap.add_argument("--goodreads", help="Goodreads book number or link")
    ap.add_argument("--tags", help="separated by commas")
    ap.add_argument("--publisher")
    ap.add_argument("--date", help="publication date, YYYY-MM-DD")
    ap.add_argument("--language", help="ja, en, Japanese ... (default: ja)")
    ap.add_argument("--comments", help="description")
    ap.add_argument("--details", metavar="TXT",
                    help="text pasted from Goodreads/Amazon (default: FILE's name + .txt)")
    ap.add_argument("--type", choices=["auto", "book", "document"], default="auto",
                    help="auto: book (EBOK) with a Kindle ASIN, otherwise document (PDOC)")
    ap.add_argument("--direction", choices=["rtl", "ltr"],
                    help="default: ComicInfo.xml's setting, else rtl (manga)")
    ap.add_argument("--spreads", choices=["split", "rotate", "both", "keep"],
                    default="split", help="two-page spreads (default: split in reading "
                    "order; both: whole page sideways, then the halves)")
    ap.add_argument("--gamma", type=float, default=1.0,
                    help="above 1 brightens pages that look too dark, e.g. 1.4")
    ap.add_argument("--online", action="store_true",
                    help="check the ASIN, ISBN and cover against Amazon and Open Library "
                         "(needs internet: use the 'online' service). Stops on a wrong ASIN")
    ap.add_argument("--strict", action="store_true",
                    help="with --online, also stop on any mismatch or when nothing "
                         "could be checked")
    ap.add_argument("--check-only", action="store_true",
                    help="only run the online checks, do not convert")
    ap.add_argument("--store", default="amazon.com", metavar="DOMAIN",
                    help="Amazon store to check, e.g. amazon.co.uk (default: amazon.com)")
    ap.add_argument("--no-toc", action="store_true", help="no chapter list")
    ap.add_argument("--skip-bad", action="store_true",
                    help="convert what is readable from a damaged file")
    ap.add_argument("-o", "--output", metavar="DIR", help="default: next to the input")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)

    if len(args.files) > 1:
        single = [f"--{n}" for n in ("asin", "title", "details", "cover", "isbn",
                                     "goodreads", "number", "comments") if getattr(args, n)]
        if single:
            ap.error(f"{' / '.join(single)} can only be used with one FILE. For several "
                     "books, put each one's details in a .txt file next to it")
    if not 0.2 <= args.gamma <= 5:
        ap.error("--gamma must be between 0.2 and 5")

    failed, taken = 0, set()
    for name in args.files:
        print(name)
        try:
            convert(Path(name), args, taken)
        except ConvertError as e:
            failed += 1
            print(f"  FAILED   {e}")
        except OSError as e:
            failed += 1
            print(f"  FAILED   {e.strerror or e}: {e.filename or name}")
        except Exception as e:                      # one bad book must not stop the rest
            failed += 1
            print(f"  FAILED   unexpected {type(e).__name__}: {e}")
    if len(args.files) > 1:
        print(f"{len(args.files) - failed} of {len(args.files)} converted")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(self_test() if sys.argv[1:] == ["--self-test"] else main())
