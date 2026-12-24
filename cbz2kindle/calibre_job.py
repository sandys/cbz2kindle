"""The calibre part. Runs inside calibre's own Python:

    calibre-debug calibre_job.py job.json

It does what you would do by hand in calibre:
  1. Edit metadata: title, author, series, tags, dates, the uploaded cover and
     the Ids field (isbn:..., amazon:B..., goodreads:...)
  2. Convert with the KFX Output plugin, as a book (EBOK) with that ASIN
  3. Embed metadata: the plugin writes the library's cover and details into the KFX
  4. Read the KFX back with calibre and compare
"""

import json
import os
import shutil
import subprocess
import sys

from calibre.customize.ui import find_plugin
from calibre.ebooks.metadata.book.base import Metadata
from calibre.ebooks.metadata.kfx import read_book_key_kfx, read_metadata_kfx
from calibre.library import db
from calibre.utils.date import parse_only_date
from calibre.utils.localization import canonicalize_lang


class JobError(Exception):
    pass


def library_record(job: dict) -> Metadata:
    mi = Metadata(job["title"], job["authors"] or ["Unknown"])
    if job["series"]:
        mi.series = job["series"]
        mi.series_index = float(job["number"] or 1)
    mi.tags = job["tags"]
    mi.publisher = job["publisher"] or None
    mi.comments = job["comments"] or None
    if job["date"]:
        mi.pubdate = parse_only_date(job["date"])
    lang = canonicalize_lang(job["language"].split("-")[0])
    mi.languages = [lang] if lang else []
    mi.set_identifiers(job["ids"])
    return mi


def find_existing(cache, job: dict):
    """The same book from an earlier run, so that it is updated, not doubled."""
    for book_id, ids in cache.all_field_for("identifiers", cache.all_book_ids()).items():
        if job["ids"].get("amazon") and ids.get("amazon") == job["ids"]["amazon"]:
            return book_id
    for book_id, title in cache.all_field_for("title", cache.all_book_ids()).items():
        authors = list(cache.field_for("authors", book_id))
        if title == job["title"] and authors == (job["authors"] or ["Unknown"]):
            return book_id
    return None


def kfx_output(job: dict) -> None:
    """Run the KFX Output plugin's documented command line on the KPF."""
    base = ["calibre-debug", "-r", "KFX Output", "--"]
    if job["asin"]:
        # Since version 2.15 the plugin makes personal documents unless told not to
        options = ["--book", "--asin", job["asin"]]
    else:
        options = ["--doc"]
    run = subprocess.run(base + options + [job["kpf"], job["kfx"]], text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace")
    with open(job["log"], "a", encoding="utf-8") as log:
        log.write(run.stdout)
    if run.returncode or not os.path.isfile(job["kfx"]):
        raise JobError("the KFX Output plugin failed:\n" + run.stdout[-1500:])


def check(path: str, job: dict, cover: bytes) -> None:
    """Compare what calibre reads from the finished file with what was asked."""
    with open(path, "rb") as f:
        asin, kind = read_book_key_kfx(f)
        f.seek(0)
        found = read_metadata_kfx(f)
    if job["asin"] and (asin, kind) != (job["asin"], "EBOK"):
        raise JobError(f"the KFX says {kind} {asin}, not EBOK {job['asin']}")
    if not job["asin"] and kind != "PDOC":
        raise JobError(f"the KFX is marked {kind}, not PDOC")
    if found.title != job["title"]:
        raise JobError(f"the title in the KFX is '{found.title}'")
    if not found.cover_data or found.cover_data[1] != cover:
        raise JobError("the cover in the KFX is not the one from the library")


def run(job: dict) -> dict:
    plugin = find_plugin("KFX Output")
    if plugin is None:
        raise JobError("the KFX Output plugin is not installed in calibre")
    with open(job["cover"], "rb") as f:
        cover = f.read()

    cache = db(job["library"]).new_api
    mi = library_record(job)
    mi.cover_data = ("jpeg", cover)
    book_id = find_existing(cache, job)
    if book_id is None:
        (book_id,), _ = cache.add_books([(mi, {})], run_hooks=False)
    else:
        cache.set_metadata(book_id, mi, force_changes=True)
    cache.set_cover({book_id: cover})

    kfx_output(job)

    if job["source"]:
        cache.add_format(book_id, job["source_format"], job["source"], run_hooks=False)
    cache.add_format(book_id, "KFX", job["kfx"], run_hooks=False)
    # With an amazon id present the plugin may turn a document into a book
    hide_asin = not job["asin"] and "amazon" in job["ids"]
    if hide_asin:
        others = {k: v for k, v in job["ids"].items() if k != "amazon"}
        cache.set_field("identifiers", {book_id: others})
    problems = []
    cache.embed_metadata((book_id,), only_fmts={"KFX"},
                         report_error=lambda mi, fmt, tb: problems.append(tb))
    if hide_asin:
        cache.set_field("identifiers", {book_id: job["ids"]})
    if problems:
        raise JobError("the plugin could not embed the metadata:\n" + problems[0][-1500:])

    kfx = cache.format_abspath(book_id, "KFX")
    check(kfx, job, cache.cover(book_id))
    shutil.copyfile(kfx, job["kfx"])

    record = cache.get_metadata(book_id)
    return {
        "plugin": ".".join(map(str, plugin.version)),
        "title_sort": record.title_sort, "author_sort": record.author_sort,
        "ids": ", ".join(f"{k}:{v}" for k, v in sorted(
            record.identifiers.items(), key=lambda x: (x[0] != "isbn", x[0]))),
    }


if __name__ == "__main__":
    with open(sys.argv[-1], encoding="utf-8") as f:
        job = json.load(f)
    # The plugin logs to stdout, so the answer goes into a file
    try:
        answer = run(job)
    except JobError as e:
        answer = {"error": str(e)}
    except Exception:
        import traceback
        answer = {"error": "calibre job failed:\n" + traceback.format_exc()[-1800:]}
    with open(job["answer"], "w", encoding="utf-8") as f:
        json.dump(answer, f)
