"""Book details: ASIN checks, Goodreads/Amazon text, ComicInfo.xml."""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime

from . import ConvertError

LANGUAGES = {
    "japanese": "ja", "english": "en", "korean": "ko", "french": "fr",
    "german": "de", "spanish": "es", "italian": "it", "portuguese": "pt",
    "dutch": "nl", "russian": "ru", "polish": "pl", "turkish": "tr",
    "hindi": "hi", "arabic": "ar", "indonesian": "id", "vietnamese": "vi",
    "thai": "th", "chinese": "zh", "chinese (simplified)": "zh-hans",
    "simplified chinese": "zh-hans", "chinese (traditional)": "zh-hant",
    "traditional chinese": "zh-hant", "日本語": "ja", "英語": "en",
}


@dataclass
class Meta:
    title: str = ""
    authors: list[str] = field(default_factory=list)
    publisher: str = ""
    date: str = ""            # ISO: YYYY-MM-DD
    language: str = ""        # BCP 47
    asin: str = ""
    isbn: str = ""
    goodreads: str = ""
    series: str = ""
    number: str = ""
    tags: list[str] = field(default_factory=list)
    description: str = ""
    direction: str = ""       # rtl / ltr, only when the source says so
    bookmarks: dict[int, str] = field(default_factory=dict)

    def fill_from(self, other: "Meta") -> None:
        """Take over the values this one lacks."""
        for name in self.__dataclass_fields__:
            if not getattr(self, name):
                setattr(self, name, getattr(other, name))


# --------------------------------------------------------------------- ASIN

def is_isbn(code: str) -> bool:
    if re.fullmatch(r"\d{9}[\dX]", code):
        return sum((10 - i) * (10 if c == "X" else int(c))
                   for i, c in enumerate(code)) % 11 == 0
    if re.fullmatch(r"97[89]\d{10}", code):
        return sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(code)) % 10 == 0
    return False


def isbn10_of(isbn13: str) -> str:
    """The ISBN-10 that matches a 978... ISBN-13 ('' when there is none)."""
    if not (is_isbn(isbn13) and len(isbn13) == 13 and isbn13.startswith("978")):
        return ""
    body = isbn13[3:12]
    check = -sum((10 - i) * int(c) for i, c in enumerate(body)) % 11
    return body + ("X" if check == 10 else str(check))


def parse_asin(text: str) -> tuple[str, str]:
    """Return (code, kind); kind is 'kindle', 'print' or '' when absent.

    Accepts a bare code, calibre's 'amazon:B0...' or an Amazon product link.
    """
    text = text.strip()
    if not text:
        return "", ""
    link = re.search(r"/(?:dp|gp/product|d)/([A-Za-z0-9]{10})(?![A-Za-z0-9])", text)
    code = link.group(1) if link else re.sub(r"^[a-z_-]+:", "", text, flags=re.I)
    code = re.sub(r"[\s-]", "", code).upper()
    if re.fullmatch(r"B[0-9A-Z]{9}", code):
        return code, "kindle"
    if is_isbn(code):
        return code, "print"
    raise ConvertError(
        f"'{text}' is not an ASIN. A Kindle ASIN is 10 characters starting with B, "
        "such as B00DMULE78 (see 'Product details' on the Kindle edition's page)")


# ------------------------------------------------------------ small parsers

def parse_date(text: str) -> str:
    text = re.sub(r"\b(\d+)(st|nd|rd|th)\b", r"\1", text.strip())
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%B %d, %Y", "%b %d, %Y", "%d %B %Y",
                "%d %b %Y", "%d %b. %Y", "%b. %d, %Y", "%Y年%m月%d日",
                "%B %Y", "%b %Y", "%Y-%m", "%Y/%m", "%Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


def parse_language(text: str) -> str:
    text = text.strip().lower()
    if text in LANGUAGES:
        return LANGUAGES[text]
    if re.fullmatch(r"[a-z]{2}(-[a-z0-9]{2,8})*", text):
        return {"zh-tw": "zh-hant", "zh-hk": "zh-hant", "zh-cn": "zh-hans"}.get(text, text)
    return ""


def parse_goodreads(text: str) -> str:
    """The number from '40648810', 'goodreads:40648810' or a book link."""
    m = re.search(r"(?:/book/show/|^\s*(?:goodreads:)?\s*)(\d+)", text)
    return m.group(1) if m else ""


def split_authors(text: str) -> list[str]:
    names = re.split(r"\s*(?:[;&、|]|\band\b)\s*", text)
    if len(names) == 1 and text.count(",") > 1:
        names = text.split(",")
    return [n.strip() for n in names if n.strip()]


# --------------------------------------- pasted Goodreads / Amazon details

_LABELS = {
    "title": "title", "original title": "title", "author": "authors",
    "authors": "authors", "by": "authors", "publisher": "publisher",
    "published": "published", "publication date": "date", "language": "language",
    "edition language": "language", "asin": "asin", "description": "description",
    "isbn": "isbn", "isbn-13": "isbn", "isbn13": "isbn", "isbn-10": "isbn", "isbn10": "isbn",
    "goodreads": "goodreads", "series": "series", "number": "number", "tags": "tags",
    "genres": "tags", "comments": "description",
    "format": "", "print length": "", "file size": "", "comic": "",
}


def _keep(found: dict[str, str], label: str, value: str) -> None:
    """First value wins, except that repeated author lines add up."""
    if _LABELS[label] == "authors" and label in found:
        found[label] += "; " + value
    else:
        found.setdefault(label, value)


def parse_details(text: str) -> Meta:
    """Read 'Label' / value lines as copied from Goodreads, or 'Label : value'."""
    # Amazon pads its labels with invisible direction marks
    lines = [re.sub(r"[\u200e\u200f\u202a-\u202e\ufeff]", "", ln).strip(" \t•*")
             for ln in text.splitlines()]
    found: dict[str, str] = {}
    label = None
    for line in filter(None, lines):
        head, sep, value = re.sub(r"\s*[:\uff1a]\s*", ":", line, count=1).partition(":")
        if sep and head.lower() in _LABELS:
            _keep(found, head.lower(), value.strip())
            label = None
        elif not sep and line.lower() in _LABELS:
            label = line.lower()
        elif label is not None:
            _keep(found, label, line)
            label = None

    meta = Meta()
    for key, value in found.items():
        target = _LABELS[key]
        if target == "authors":
            meta.authors = split_authors(value)
        elif target == "published":              # "June 29, 2001 by Hakusensha"
            when, _, who = value.partition(" by ")
            meta.date = parse_date(when)
            meta.publisher = meta.publisher or who.strip()
        elif target == "date":
            meta.date = parse_date(value)
        elif target == "publisher":              # Amazon: "Name (June 29, 2001)"
            m = re.match(r"(.*?)\s*[(\uff08]([^()]*\d{4}[^()]*)[)\uff09]$", value)
            meta.publisher = m.group(1) if m else value
            if m and not meta.date:
                meta.date = parse_date(m.group(2))
        elif target == "language":
            meta.language = parse_language(value)
        elif target == "isbn":                   # "9784592137412 (ISBN10: 4592137418)"
            code = re.sub(r"[^\dXx]", "", value.split("(")[0]).upper()
            if is_isbn(code) and len(code) > len(meta.isbn):
                meta.isbn = code
        elif target == "goodreads":
            meta.goodreads = parse_goodreads(value)
        elif target == "series":                 # "Fire Force #10", "Holyland (1)"
            m = re.match(r"(.*?)[\s,]*(?:#|\(#?|vol\.?\s*)(\d+(?:\.\d+)?)\)?$", value, re.I)
            meta.series = m.group(1) if m else value
            meta.number = meta.number or (m.group(2) if m else "")
        elif target == "tags":
            meta.tags = [t.strip() for t in value.split(",") if t.strip()]
        elif target:
            setattr(meta, target, value)
    return meta


# ------------------------------------------------------------ ComicInfo.xml

def parse_comicinfo(data: bytes | None) -> Meta:
    meta = Meta()
    if not data:
        return meta
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, ValueError, LookupError):
        return meta

    def get(tag: str) -> str:
        return (root.findtext(tag) or "").strip()

    series, volume, number = get("Series"), get("Volume"), get("Number")
    title = get("Title")
    if series:
        # Volume is sometimes a year ("2014"); that is not a book number
        vol = volume if volume.isdigit() and 0 < int(volume) < 1900 else ""
        part = f", Vol. {vol}" if vol else f" #{number}" if number else ""
        extra = f": {title}" if title and series.lower() not in title.lower() else ""
        title = f"{series}{part}{extra}"
    meta.title = title
    for tag in ("Writer", "Penciller"):
        for name in get(tag).split(","):
            if name.strip() and name.strip() not in meta.authors:
                meta.authors.append(name.strip())
    meta.publisher = get("Publisher")
    meta.series = series
    meta.number = vol if series and vol else number
    meta.tags = [t.strip() for t in get("Genre").split(",") if t.strip()]
    if get("Year").isdigit():
        month = int(get("Month")) if get("Month").isdigit() else 1
        day = int(get("Day")) if get("Day").isdigit() else 1
        meta.date = parse_date(f"{get('Year')}-{month:02d}-{day:02d}")
    meta.language = parse_language(get("LanguageISO"))
    meta.description = get("Summary")
    meta.direction = {"yesandrighttoleft": "rtl", "yes": "rtl",
                      "no": "ltr"}.get(get("Manga").lower(), "")
    for page in root.iterfind("Pages/Page"):
        mark = (page.get("Bookmark") or "").strip()
        if mark and (page.get("Image") or "").isdigit():
            meta.bookmarks[int(page.get("Image"))] = mark
    return meta
