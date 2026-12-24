"""Read a KFX back with calibre, independently of the converter.

Run inside the image (calibre's own Python):
  calibre-debug verify_kfx.py FILE.kfx [--kind EBOK|PDOC] [--asin B...] [--title T]

Prints the key, title, authors and cover size. Exits 1 when the file has no
cover or does not match an expectation that was given.
"""
import sys

from calibre.ebooks.metadata.kfx import read_book_key_kfx, read_metadata_kfx

args = sys.argv[1:]
if "--" in args:
    args = args[args.index("--") + 1:]
path = next(a for a in args if not a.startswith("--") and args.index(a) % 2 == 0)
want = {args[i][2:]: args[i + 1] for i in range(len(args) - 1) if args[i].startswith("--")}

with open(path, "rb") as f:
    asin, kind = read_book_key_kfx(f)
    f.seek(0)
    meta = read_metadata_kfx(f)
cover = meta.cover_data[1] if meta.cover_data else b""
print(f"key: {asin} {kind}")
print(f"title: {meta.title} | authors: {meta.authors}")
print(f"cover: {len(cover)} bytes")

problems = []
if not cover:
    problems.append("no cover")
if "kind" in want and kind != want["kind"]:
    problems.append(f"kind is {kind}, wanted {want['kind']}")
if "asin" in want and asin != want["asin"]:
    problems.append(f"ASIN is {asin}, wanted {want['asin']}")
if "title" in want and meta.title != want["title"]:
    problems.append(f"title is {meta.title!r}, wanted {want['title']!r}")
print("RESULT:", "FAIL: " + "; ".join(problems) if problems else "OK")
sys.exit(1 if problems else 0)
