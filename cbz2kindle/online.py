"""Checks that need the internet (conversion itself never does).

Amazon is the source of truth for an ASIN. The checks read the product page of
the ASIN and compare it with what was given: is it a Kindle edition, is it this
book, is the cover the same. Open Library confirms an ISBN. Every check ends as
ok / warn / fail / unknown. "unknown" means the site did not answer or blocked
the request; it never counts as a pass.
"""

import html as htmllib
import json
import re
import socket
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .meta import isbn10_of, is_isbn, parse_date
from .pages import same_picture

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
TIMEOUT = 25
STOP_WORDS = {"the", "a", "an", "of", "and", "vol", "volume", "book", "tpb", "ebook",
              "kindle", "edition", "part", "no", "comic", "comics", "marvel", "dc"}


class Offline(Exception):
    """No answer from the internet (not the same as a site saying no)."""


@dataclass
class Check:
    status: str          # ok | warn | fail | unknown
    name: str
    text: str


@dataclass
class Listing:
    asin: str = ""
    title: str = ""
    authors: list[str] = field(default_factory=list)
    publisher: str = ""
    date: str = ""
    pages: int = 0
    isbn: str = ""
    language: str = ""
    collects: str = ""
    kindle: bool = False
    text: str = ""       # the page without markup, for matching names


def fetch(url: str, store: str = "amazon.com") -> tuple[int, bytes]:
    """(status, body). A site's refusal is a status; no connection is Offline."""
    lang = "ja-JP,ja;q=0.9,en;q=0.5" if store.endswith(".jp") else "en-US,en;q=0.8"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": lang})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read(8_000_000)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as e:
        raise Offline(str(getattr(e, "reason", e))) from e


# ------------------------------------------------------------------ parsing

def _plain(markup: str) -> str:
    markup = re.sub(r"<script.*?</script>|<style.*?</style>", " ", markup, flags=re.S)
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))
    return re.sub(r"\s+", " ", re.sub(r"[\u200e\u200f\u202a-\u202e]", "", text))


def parse_listing(markup: str) -> Listing | None:
    """Read an Amazon product page. None when it is not a product page
    (a robot check, an error page)."""
    title = re.search(r'id="productTitle"[^>]*>(.*?)<', markup, re.S)
    if not title:
        return None
    text = _plain(markup)
    page_title = re.search(r"<title>(.*?)</title>", markup, re.S)
    page_title = htmllib.unescape(page_title.group(1)) if page_title else ""
    out = Listing(text=text, title=re.sub(r"\s+", " ", htmllib.unescape(title.group(1))).strip())
    asin = re.search(r'"asin"\s*:\s*"([A-Z0-9]{10})"', markup) \
        or re.search(r"\bASIN\s*:\s*([A-Z0-9]{10})\b", text)
    out.asin = asin.group(1) if asin else ""
    out.kindle = bool(re.search(r"eBook|Kindle Store|Kindle edition", page_title, re.I))
    for name in re.findall(r'class="author[^"]*"[^>]*>.*?<a[^>]*>([^<]+)</a>', markup, re.S):
        name = htmllib.unescape(name).strip()
        if name and name not in out.authors:
            out.authors.append(name)
    if m := re.search(r"Publisher\s*:\s*(.+?)\s+(?:Accessibility|Publication date|Language|"
                      r"File size|Print length|Page Flip|\(|;)", text):
        out.publisher = m.group(1).strip()
    if m := re.search(r"Publication date\s*:?\s*([A-Z][a-z]+ \d{1,2}, \d{4})", text):
        out.date = parse_date(m.group(1))
    if m := re.search(r"Print length\s*:?\s*([\d,]+) pages", text):
        out.pages = int(m.group(1).replace(",", ""))
    if m := re.search(r"ISBN-13\s*:?\s*([\d-]{13,17})", text):
        out.isbn = m.group(1).replace("-", "")
    if m := re.search(r"Language\s*:\s*([A-Za-z]+)\b", text):
        out.language = m.group(1)
    if m := re.search(r"Collects\s+(.{3,200}?)\.\s", text):
        out.collects = m.group(1)
    return out


def kindle_asin_of_print_page(markup: str) -> str:
    """The Kindle edition a print listing points to, from its format switch.
    Other /dp/B... links on the page are recommendations, so they are not used."""
    m = re.search(r"/dp/(B[0-9A-Z]{9})/ref=tmm_kin_swatch", markup)
    return m.group(1) if m else ""


# --------------------------------------------------------------- comparing

def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", _fold(text))
            if w not in STOP_WORDS and not re.fullmatch(r"(19|20)\d\d", w)}


def title_matches(ours: str, listing: Listing) -> tuple[bool, str]:
    mine, theirs = _words(ours), _words(listing.title + " " + listing.collects)
    if not mine:
        return True, ""
    missing = {w for w in mine if not w.isdigit()} - theirs
    numbers = {w for w in mine if w.isdigit()} - theirs
    if numbers:
        return False, f"the number {', '.join(sorted(numbers))} is not in the listing"
    if len(missing) > len(mine) / 3:
        return False, f"'{' '.join(sorted(missing))}' is not in the listing's title"
    return True, ""


def name_in(name: str, listing: Listing) -> bool:
    last = (_fold(name).split() or [""])[-1]
    page = " ".join(listing.authors) or listing.text
    return name in listing.text or (len(last) > 2 and last in _fold(page))


# ------------------------------------------------------------------ checks

def check_listing(store: str, asin: str, ours, n_images: int, cover: Path | None,
                  tmp: Path) -> list[Check]:
    """Everything the product page of a Kindle ASIN can confirm."""
    url = f"https://www.{store}/dp/{asin}"
    status, body = fetch(url, store)
    if status == 404:
        return [Check("fail", "ASIN", f"Amazon ({store}) has no product {asin}. "
                      "A wrong or mistyped ASIN, or a book not sold in this store")]
    markup = body.decode("utf-8", "replace")
    listing = parse_listing(markup) if status == 200 else None
    if not listing:
        why = "asked for a captcha" if status == 200 or status == 503 else f"answered {status}"
        return [Check("unknown", "ASIN", f"Amazon {why}, so {asin} was not checked. "
                      f"Open {url} and check it by hand")]

    out = []
    if listing.asin and listing.asin != asin:
        out.append(Check("warn", "ASIN", f"the page shows {listing.asin}, not {asin}"))
    if not listing.kindle:
        out.append(Check("fail", "Kindle", f"{asin} is not a Kindle edition ('{listing.title}'). "
                         "Pick the Kindle format on the book's page and use that ASIN"))
    else:
        out.append(Check("ok", "Kindle", f"exists in {store} as a Kindle edition: "
                         f"{listing.title}" + (f", {listing.pages} pages" if listing.pages else "")
                         + (f", {listing.publisher}" if listing.publisher else "")
                         + (f", {listing.date}" if listing.date else "")))
    if listing.collects:
        out.append(Check("ok", "Collects", listing.collects))

    good, why = title_matches(ours.title, listing)
    out.append(Check("ok" if good else "warn", "Title", "matches the listing" if good else
                     f"does not match '{listing.title}': {why}"))
    if ours.authors:
        absent = [a for a in ours.authors if not name_in(a, listing)]
        out.append(Check("ok" if not absent else "warn", "Author",
                         "found on the listing" if not absent else
                         f"{', '.join(absent)} not on the listing (it has: "
                         f"{', '.join(listing.authors) or 'no authors'})"))
    if ours.publisher and listing.publisher:
        mine, theirs = _fold(ours.publisher).strip(), _fold(listing.publisher).strip()
        if mine and theirs:
            same = mine in theirs or theirs in mine
        else:                       # names the folding empties, such as Japanese ones
            same = ours.publisher in listing.publisher or listing.publisher in ours.publisher
        out.append(Check("ok" if same else "warn", "Publisher", "matches" if same else
                         f"is '{ours.publisher}', the listing says '{listing.publisher}'"))
    if ours.date and listing.date:
        gap = abs(int(ours.date[:4]) - int(listing.date[:4]))
        out.append(Check("ok" if gap <= 1 else "warn", "Date", "matches" if gap <= 1 else
                         f"is {ours.date}, the listing says {listing.date}"))
    if listing.pages and n_images:
        close = abs(n_images - listing.pages) <= max(10, listing.pages // 4)
        out.append(Check("ok" if close else "warn", "Pages", f"{n_images} images against "
                         f"{listing.pages} pages on the listing" + ("" if close else
                         ": a different edition, or a part is missing")))
    if ours.isbn and listing.isbn and ours.isbn != listing.isbn:
        out.append(Check("ok", "ISBN", f"yours is {ours.isbn}; the Kindle edition has its own, "
                         f"{listing.isbn}. That is normal"))
    if cover:
        out.append(check_cover(store, asin, cover, tmp))
    return out


def check_cover(store: str, asin: str, cover: Path, tmp: Path) -> Check:
    """Is the cover Amazon shows for the ASIN the same picture as ours?"""
    status, body = fetch(f"https://m.media-amazon.com/images/P/{asin}.01._SCLZZZZZZZ_.jpg", store)
    if status != 200 or len(body) < 3000:
        return Check("unknown", "Cover", "Amazon has no cover image for this ASIN")
    theirs = tmp / "amazon-cover.jpg"
    theirs.write_bytes(body)
    if same_picture(cover, theirs):
        return Check("ok", "Cover", "your cover looks like the one Amazon shows")
    return Check("warn", "Cover", "your cover differs from Amazon's. If the ASIN is right, "
                 "the Kindle will show Amazon's, not yours")


def find_kindle_edition(isbn: str, store: str) -> tuple[str, str]:
    """(ASIN, title) of the Kindle edition that Amazon lists for a print ISBN."""
    code = isbn10_of(isbn) if len(isbn) == 13 else isbn
    if not code:
        return "", ""
    status, body = fetch(f"https://www.{store}/dp/{code}", store)
    if status != 200:
        return "", ""
    markup = body.decode("utf-8", "replace")
    asin = kindle_asin_of_print_page(markup)
    title = re.search(r'id="productTitle"[^>]*>(.*?)<', markup, re.S)
    return asin, re.sub(r"\s+", " ", htmllib.unescape(title.group(1))).strip() if title else ""


def check_isbn(isbn: str, ours) -> Check:
    """Open Library knows the print edition of an ISBN; compare with the details."""
    if not is_isbn(isbn):
        return Check("fail", "ISBN", f"{isbn} is not a valid ISBN (the check digit is wrong)")
    url = ("https://openlibrary.org/api/books?format=json&jscmd=data&bibkeys=ISBN:"
           + urllib.parse.quote(isbn))
    status, body = fetch(url)
    record = {}
    if status == 200:
        try:
            record = next(iter(json.loads(body).values()), {})
        except (ValueError, StopIteration):
            record = {}
    if not record:
        return Check("unknown", "ISBN", f"{isbn} is valid, but Open Library has no record of it")
    named = Listing(title=record.get("title", ""),
                    authors=[a.get("name", "") for a in record.get("authors", [])])
    named.text = " ".join(named.authors)
    good, why = title_matches(ours.title, named)
    absent = [a for a in ours.authors if not name_in(a, named)] if named.authors else []
    if not good or (ours.authors and len(absent) == len(ours.authors)):
        return Check("warn", "ISBN", f"{isbn} is '{named.title}' by {', '.join(named.authors)}"
                     f" (Open Library), which does not match your details")
    return Check("ok", "ISBN", f"{isbn} is '{named.title}' by {', '.join(named.authors)} "
                 "(Open Library)")


def run_checks(meta, asin: str, kind: str, n_images: int, cover: Path | None,
               store: str, tmp: Path) -> list[Check]:
    """All online checks for one book. meta.asin has been split into asin/kind."""
    results: list[Check] = []

    def attempt(name: str, job):
        try:
            got = job()
        except Offline as e:
            return [Check("unknown", name, "no internet from here. Run this through the "
                          f"'online' service: docker compose run --rm online ... ({e})")]
        return got if isinstance(got, list) else [got]

    if meta.isbn:
        results += attempt("ISBN", lambda: check_isbn(meta.isbn, meta))
    if kind == "kindle":
        results += attempt("ASIN", lambda: check_listing(store, asin, meta, n_images,
                                                         cover, tmp))
    isbn = meta.isbn or (asin if kind == "print" else "")
    if isbn and (kind != "kindle" or asin):
        def edition():
            found, title = find_kindle_edition(isbn, store)
            if not found:
                return Check("unknown", "Edition", f"Amazon ({store}) does not list a Kindle "
                             f"edition on the page of ISBN {isbn}")
            if kind == "kindle" and found == asin:
                return Check("ok", "Edition", f"Amazon lists {asin} as the Kindle edition of "
                             f"ISBN {isbn}")
            if kind == "kindle":
                return Check("warn", "Edition", f"the print edition (ISBN {isbn}) lists "
                             f"{found} ('{title}') as its Kindle edition, not {asin}")
            return Check("warn", "Edition", f"the Kindle edition of ISBN {isbn} is {found} "
                         f"('{title}'). Run again with --asin {found} if that is your book")
        results += attempt("Edition", edition)
    return results
